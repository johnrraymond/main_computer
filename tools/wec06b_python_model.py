"""In-process GGUF control for WEC06B. No HTTP, model downloads, or server.

The installed Python binding owns the ABI and model lifetime. The public
Python methods below expose bounded raw logits and explicit token positions.
"""
from __future__ import annotations

import hashlib
import math
import time


_NATIVE_HANDLES=[]
def load_binding(require_gpu=True):
    """Native backend: Ollama coherent library set, selected before
    importing llama_cpp. Legacy binding libraries never mixed in."""
    import os, sys, glob
    if sys.platform.startswith("win"):
        import ctypes
        root=os.path.join(os.environ.get("LOCALAPPDATA",""),
            "Programs","Ollama","lib","ollama")
        if not os.path.isdir(root):
            raise RuntimeError(f"Ollama native runtime not found: {root}")
        cuda_dirs=sorted(glob.glob(os.path.join(root,"cuda_v*")),reverse=True)
        cuda=cuda_dirs[0] if cuda_dirs else None
        os.environ["LLAMA_CPP_LIB_PATH"]=root
        os.environ.pop("GGML_BACKEND_PATH",None)
        for _p in [root]+([cuda] if cuda else []):
            _NATIVE_HANDLES.append(os.add_dll_directory(_p))
        names=[os.path.join(root,"ggml-base.dll"),os.path.join(root,"ggml.dll")]
        if cuda:
            for n in sorted(os.listdir(cuda)):
                if n.lower().startswith(("cudart","cublas","nvjitlink","nvrtc")) and n.endswith(".dll"):
                    names.append(os.path.join(cuda,n))
            names.append(os.path.join(cuda,"ggml-cuda.dll"))
        loaded=[]
        for path in names:
            if os.path.isfile(path):
                lib=ctypes.CDLL(path); loaded.append(lib); _NATIVE_HANDLES.append(lib)
        ggml=loaded[1]
        load=ggml.ggml_backend_load
        load.argtypes=[ctypes.c_char_p]; load.restype=ctypes.c_void_p
        cpu_variants=sorted(glob.glob(os.path.join(root,"ggml-cpu-*.dll")))
        # Prefer alderlake (no AVX-512 illegal instruction), then avx2, then any.
        cpu=None
        for pref in ("alderlake","avx2","x64"):
            cpu=next((c for c in cpu_variants if pref in os.path.basename(c)),None)
            if cpu: break
        if cpu is None and cpu_variants: cpu=cpu_variants[0]
        if not cpu or not load(os.fsencode(cpu)):
            raise RuntimeError(f"CPU backend registration failed: {cpu}")
        if require_gpu:
            if not cuda or not load(os.fsencode(os.path.join(cuda,"ggml-cuda.dll"))):
                raise RuntimeError("CUDA backend registration failed")
    active_cpu_backend=os.path.basename(cpu) if sys.platform.startswith('win') and 'cpu' in locals() and cpu else 'platform-default'
    try:
        import llama_cpp as api
        import numpy as np
        import jinja2
    except (ImportError, OSError, RuntimeError) as exc:
        raise RuntimeError(f'Python GGUF runtime unavailable: {exc}. Use python -u -m tools.wec06b_docker --check-runtime') from exc
    required = ('llama_batch_init', 'llama_batch_free', 'llama_decode',
                'llama_get_logits_ith', 'llama_synchronize', 'llama_get_memory',
                'llama_memory_clear', 'llama_model_get_vocab', 'llama_vocab_is_eog',
                'llama_supports_gpu_offload', 'Llama')
    missing = [name for name in required if not callable(getattr(api, name, None))]
    if missing:
        raise RuntimeError('Python binding lacks required native API: '+', '.join(missing))
    api.llama_backend_init()
    gpu = bool(api.llama_supports_gpu_offload())
    if require_gpu and not gpu:
        raise RuntimeError('Installed binding has no GPU offload support; check the Docker runtime, or explicitly select --gpu-layers 0')
    return api, np, {'binding_version': api.__version__, 'numpy_version': np.__version__,
                     'jinja_version': jinja2.__version__, 'gpu_offload_supported': gpu,
                     'binding_path': str(api.__file__),'active_cpu_backend':active_cpu_backend}


def token_stats(logits, actual):
    """Full-vocabulary statistics on raw logits; no sampling filters."""
    import numpy as np
    row = np.asarray(logits, dtype=np.float64)
    if row.ndim != 1 or not 0 <= actual < len(row) or np.isnan(row).any() or np.isposinf(row).any():
        raise ValueError('Invalid logits or actual token')
    top = int(np.argmax(row)); best = float(row[top]); value = float(row[actual])
    if not math.isfinite(best) or not math.isfinite(value):
        raise ValueError('Non-finite selected logit')
    log_z = best + math.log(float(np.exp(row-best).sum()))
    nll = max(0.0, log_z-value)
    return {'actual_id': int(actual), 'preferred_id': top, 'rank': int(1+np.count_nonzero(row > value)),
            'top1_match': actual == top, 'actual_logit': value, 'preferred_logit': best,
            'logit_margin': best-value, 'log_probability': -nll,
            'probability': math.exp(-nll), 'preferred_probability': math.exp(best-log_z),
            'surprisal_nats': nll}


class PythonModel:
    """Resident model; direct mutable context and read/write Python logits arrays.

    Copy each requested row before the next decode invalidates native storage.
    Use the binding's own structures rather than guessing Ollama DLL ABIs.
    No full context-by-vocabulary score matrix is retained.
    """
    def __init__(self, path, *, context=16384, gpu_layers=99, batch=128, max_tokens=8192, seed=42, kv_overrides=None, ubatch=None, n_threads=None, n_threads_batch=None, flash_attn=True):
        if not 1 <= batch <= context or not 1 <= max_tokens < context:
            raise ValueError('Invalid context, batch or generation limit')
        self.api, self.np, self.runtime_info = load_binding(gpu_layers != 0)
        self.context, self.batch_size, self.cap = context, batch, max_tokens
        self.owner = None; self.batch = None; self.position = 0
        start = time.perf_counter()
        try:
            self.owner = self.api.Llama(model_path=str(path), n_ctx=context,
                n_gpu_layers=gpu_layers, n_batch=batch, n_ubatch=ubatch or batch,
                logits_all=False, seed=seed, verbose=True, kv_overrides=kv_overrides, n_threads=n_threads or max(1,(__import__('os').cpu_count() or 4)//3), n_threads_batch=n_threads_batch or max(1,(__import__('os').cpu_count() or 4)//2), flash_attn=flash_attn)
            # Prefer the documented public native handles. A binding with the
            # same required C API but older wrapper layout may expose only the
            # underlying handles. No foreign DLL or guessed struct is loaded.
            self.ctx = getattr(self.owner, 'ctx', None)
            if self.ctx is None: self.ctx = self.owner._ctx.ctx
            native_model = getattr(self.owner, 'model', None)
            if native_model is None: native_model = self.owner._model.model
            self.vocab = self.api.llama_model_get_vocab(native_model)
            self.memory = self.api.llama_get_memory(self.ctx)
            if not self.ctx or not self.vocab or not self.memory:
                raise RuntimeError('Native context/vocabulary/memory handle unavailable')
            self.n_vocab = int(self.owner.n_vocab())
            self.batch = self.api.llama_batch_init(batch, 0, 1)
            self.load_seconds = time.perf_counter()-start
            self.architecture = self.owner.metadata.get('general.architecture')
            self._configure_template()
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self.batch is not None:
                self.api.llama_batch_free(self.batch); self.batch = None
        finally:
            if self.owner is not None:
                self.owner.close(); self.owner = None

    def __enter__(self): return self
    def __exit__(self, *exc): self.close()

    def _configure_template(self):
        from jinja2 import StrictUndefined, nodes
        from jinja2.ext import Extension
        from jinja2.sandbox import ImmutableSandboxedEnvironment

        class GenerationText(Extension):
            # HF generation blocks annotate assistant-token masks. This
            # experiment renders text only, so preserve the body verbatim.
            tags = {'generation'}

            def parse(self, parser):
                lineno = next(parser.stream).lineno
                body = parser.parse_statements(('name:endgeneration',), drop_needle=True)
                return nodes.CallBlock(self.call_method('_text'), [], [], body).set_lineno(lineno)

            def _text(self, caller):
                return caller()
        template = self.owner.metadata.get('tokenizer.chat_template')
        if not isinstance(template, str) or 'enable_thinking' not in template:
            raise RuntimeError('GGUF template lacks explicit enable_thinking control; no prompt-only substitute')
        env = ImmutableSandboxedEnvironment(undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
                                            extensions=[GenerationText])
        def raise_exception(message): raise ValueError(message)
        env.globals['raise_exception'] = raise_exception
        self.template = env.from_string(template)
        self.template_sha256 = hashlib.sha256(template.encode()).hexdigest()
        off, on = self.render('Return only ready.', False), self.render('Return only ready.', True)
        if off == on or off.count('<think>') > off.count('</think>'):
            raise RuntimeError('Template does not demonstrate distinct thinking controls')
        self.template_control = {'different':True,'off_suffix':off[-120:],'on_suffix':on[-120:]}

    def render(self, prompt, think):
        def text(token): return self.detokenize([token]).decode('utf-8') if token >= 0 else ''
        return self.template.render(messages=[{'role':'user','content':prompt}],
            add_generation_prompt=True, enable_thinking=think, tools=None,
            bos_token=text(self.owner.token_bos()), eos_token=text(self.owner.token_eos()))

    def tokenize(self, text):
        if isinstance(text, str): text=text.encode('utf-8')
        return list(self.owner.tokenize(text, add_bos=False, special=True))

    def detokenize(self, tokens):
        return self.owner.detokenize(list(tokens), special=True)

    def token_text(self, token):
        return self.detokenize([token]).decode('utf-8', errors='replace')

    def reset(self):
        """Clear both attention and recurrent memory before each independent arm."""
        self.api.llama_synchronize(self.ctx)
        self.api.llama_memory_clear(self.memory, True)
        self.position = 0

    def decode(self, tokens, *, all_logits=False):
        """Append tokens; return independent NumPy rows predicting NEXT tokens.

        With all_logits=False only the last row is requested. Otherwise every
        input position has one output row. The caller can inspect or modify the
        returned arrays and use its own sampler; this never changes the weights.
        """
        tokens = list(tokens); n = len(tokens)
        if not 1 <= n <= self.batch_size or self.position+n > self.context:
            raise ValueError('Decode outside batch/context budget')
        if any(not 0 <= int(t) < self.n_vocab for t in tokens):
            raise ValueError('Token outside model vocabulary')
        b = self.batch; b.n_tokens = n
        for i,t in enumerate(tokens):
            b.token[i] = int(t); b.pos[i] = self.position+i
            b.n_seq_id[i] = 1; b.seq_id[i][0] = 0
            b.logits[i] = int(all_logits or i == n-1)
        rc = self.api.llama_decode(self.ctx,b)
        if rc != 0:
            raise RuntimeError(f'llama_decode failed at position {self.position}: {rc}')
        self.api.llama_synchronize(self.ctx)
        indices = range(n) if all_logits else (-1,)
        rows=[]
        for i in indices:
            ptr=self.api.llama_get_logits_ith(self.ctx,i)
            if not ptr: raise RuntimeError(f'Native logits missing at batch index {i}')
            rows.append(self.np.ctypeslib.as_array(ptr,shape=(self.n_vocab,)).copy())
        self.position += n
        return rows

    def decode_score(self,tokens,targets):
        """Decode chunk, score target per position in place, no row copies.
        targets[i] is token predicted by position i, or None."""
        import math
        tokens=list(tokens); n=len(tokens)
        b=self.batch; b.n_tokens=n
        for i,t in enumerate(tokens):
            b.token[i]=int(t); b.pos[i]=self.position+i
            b.n_seq_id[i]=1; b.seq_id[i][0]=0
            b.logits[i]=int(targets[i] is not None)
        rc=self.api.llama_decode(self.ctx,b)
        if rc!=0: raise RuntimeError(f'llama_decode failed {rc}')
        self.api.llama_synchronize(self.ctx)
        out=[]
        for i,target in enumerate(targets):
            if target is None: continue
            ptr=self.api.llama_get_logits_ith(self.ctx,i)
            row=self.np.ctypeslib.as_array(ptr,shape=(self.n_vocab,))
            peak=float(row.max())
            log_z=peak+math.log(float(self.np.exp(row-peak).sum(dtype=self.np.float64)))
            out.append({'logprob':float(row[target])-log_z,'uncertainty':log_z-peak,'top_token':int(row.argmax()),'margin':float(row[target])-float(self.np.partition(row,-2)[-2] if int(row.argmax())==target else peak)})
        self.position+=n
        return out

    def state_size(self, seq_id=0):
        fn=getattr(self.api,'llama_state_seq_get_size',None)
        if fn:
            try:
                return int(fn(self.ctx,seq_id))
            except TypeError:
                return int(fn(self.ctx))
        fn=getattr(self.api,'llama_state_get_size',None)
        return int(fn(self.ctx)) if fn else None

    def save_state_ram(self):
        import ctypes
        size=self.state_size()
        if not size or size>500_000_000:
            raise RuntimeError(f'llama_state_get_size bad: {size}')
        buf=(ctypes.c_ubyte*size)()
        fn=getattr(self.api,'llama_state_seq_get_data',None) or self.api.llama_state_get_data
        try:
            written=int(fn(self.ctx,buf,size,0))
        except TypeError:
            written=int(fn(self.ctx,buf,size))
        return bytes(buf[:written])

    def load_state_ram(self,data):
        import ctypes
        buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
        fn=getattr(self.api,'llama_state_seq_set_data',None) or self.api.llama_state_set_data
        try:
            read=int(fn(self.ctx,buf,len(data),0))
        except TypeError:
            read=int(fn(self.ctx,buf,len(data)))
        return read

    def prefill(self, ids):
        ids=list(ids)
        if not ids: raise ValueError('Empty prompt')
        row=None
        for i in range(0,len(ids),self.batch_size):
            row=self.decode(ids[i:i+self.batch_size])[-1]
        return row

    def run(self, prompt, think, *, observe_token=None):
        """Greedy generation with real token IDs and measured reasoning boundary."""
        from tools.wec06a_completion_detection import verdict, VERDICTS
        formatted=self.render(prompt,think); ids=self.tokenize(formatted)
        if not ids or len(ids)+self.cap > self.context:
            raise RuntimeError('Prompt plus generation budget exceeds context')
        clock=time.perf_counter; start=clock(); self.reset(); reset_time=clock()-start
        t=clock(); row=self.prefill(ids); prefill=clock()-t; decode_start=clock()
        tokens=[]; stamps=[]; stop='length'; data=b''; boundary=None
        opened=formatted.count('<think>')>formatted.count('</think>')
        saw=opened; first=None; steps=0
        for _ in range(self.cap):
            token=int(self.np.argmax(row)); steps+=1; stamp=clock()-start
            if first is None: first=stamp
            if self.api.llama_vocab_is_eog(self.vocab,token):
                stop='eos'; break
            if observe_token is not None: observe_token(len(tokens), token, row)
            tokens.append(token); stamps.append(stamp)
            data+=self.detokenize([token])
            if b'<think>' in data or b'</think>' in data: saw=True
            if b'</think>' in data and boundary is None: boundary=len(tokens)
            if steps < self.cap: row=self.decode([token])[-1]
        end=clock()
        raw=self.detokenize(tokens).decode('utf-8',errors='strict')
        saw=opened or '<think>' in raw or '</think>' in raw
        closed='</think>' in raw
        # A close marker must have been observed at a real token boundary.
        mode_ok=(saw and closed and boundary is not None and bool(raw.split('</think>',1)[0].replace('<think>','').strip())) if think else not saw
        final=raw.split('</think>',1)[1] if closed else '' if saw else raw
        final_start=boundary if closed else None if saw else 0
        verdict_time=None
        if final_start is not None and verdict(final) in VERDICTS:
            for i in range(max(0,final_start-1),len(tokens)):
                visible=self.detokenize(tokens[:i+1]).decode('utf-8',errors='replace').split('</think>',1)[-1]
                if verdict(visible) in VERDICTS: verdict_time=stamps[i]; break
        reason_count=boundary if closed and boundary is not None else len(tokens) if saw else 0
        return {'final':final.strip(),'raw_completion':raw,'prompt_token_ids':ids,'output_token_ids':tokens,
                'thinking':think,'mode_ok':mode_ok,'stop':stop,'prompt_tokens':len(ids),'output_tokens':len(tokens),
                'generation_steps_including_eog':steps,'reasoning_tokens_including_markers':reason_count,
                'final_tokens':len(tokens)-reason_count,'reset_seconds':reset_time,'prefill_seconds':prefill,
                'decode_seconds':end-decode_start,'total_seconds':end-start,'first_token_seconds':first,
                'reasoning_boundary_seconds':stamps[boundary-1] if boundary else None,
                'first_final_token_seconds':stamps[final_start] if final_start is not None and final_start<len(stamps) else None,
                'verdict_available_seconds':verdict_time,'timing_resolution':'synchronized native decode + Python selection'}

    def score(self, prompt_ids, completion_ids, *, threshold=5.0):
        return score_tokens(self,prompt_ids,completion_ids,threshold=threshold)


def score_tokens(runtime, prompt_ids, completion_ids, *, threshold=5.0):
    """Teacher forcing, correctly shifted: logits after P predict c0, etc.

    No sampling or generation. Decode completion[:-1] using the qualified
    scoring path (bounded batches or single-token reference decoding).
    """
    p,c=list(prompt_ids),list(completion_ids)
    if not p or not c or len(p)+len(c)>runtime.context:
        raise ValueError('Missing or over-budget scoring sequence')
    clock=time.perf_counter; start=clock(); runtime.reset(); reset=clock()-start
    t=clock(); first=runtime.prefill(p); prefill=clock()-t
    rows=[]; decode_time=0.0; analysis_time=0.0; batches=0
    def record(row,i):
        nonlocal analysis_time
        t=clock(); item=token_stats(row,c[i]); item.update(position=i,
            actual_token=runtime.token_text(c[i]),preferred_token=runtime.token_text(item['preferred_id']))
        item['flagged']=item['surprisal_nats']>=threshold
        item['available_seconds']=clock()-start; rows.append(item); analysis_time+=clock()-t
    record(first,0)
    scoring_batch_size=getattr(runtime,'score_batch_size',runtime.batch_size)
    if not 1 <= scoring_batch_size <= runtime.batch_size:
        raise RuntimeError('Invalid qualified scoring batch size')
    serial=scoring_batch_size==1
    for begin in range(0,len(c)-1,scoring_batch_size):
        t=clock(); logits=runtime.decode(c[begin:min(begin+scoring_batch_size,len(c)-1)],all_logits=not serial)
        decode_time+=clock()-t; batches+=1
        if len(logits)!=min(scoring_batch_size,len(c)-1-begin): raise RuntimeError('Missing scoring logits')
        for j,row in enumerate(logits): record(row,begin+j+1)
    if len(rows)!=len(c): raise RuntimeError('Incomplete token scoring')
    return {'tokens':rows,'completion_tokens':len(c),'generated_tokens':0,'prompt_tokens':len(p),
            'reset_seconds':reset,'prefill_seconds':prefill,'scoring_decode_seconds':decode_time,
            'analysis_seconds':analysis_time,'total_seconds':clock()-start,'scoring_batches':batches,
            'scoring_mode':'serial' if serial else 'batched','scoring_batch_size':scoring_batch_size,
            'mean_surprisal_nats':sum(r['surprisal_nats'] for r in rows)/len(rows),
            'top1_matches':sum(r['top1_match'] for r in rows),'flagged_count':sum(r['flagged'] for r in rows),
            'exploratory_threshold_nats':threshold}
