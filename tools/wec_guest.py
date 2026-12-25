"""WEC guest service: qwen stays in the container.

The host pane never loads the model. It spawns the retained WEC runtime
image and speaks JSON lines over the container's stdin/stdout:

  {"id": 1, "op": "health"}
  {"id": 2, "op": "generate", "prompt": "..."}
  {"id": 3, "op": "score_text", "prompt": "...", "text": "..."}
  {"id": 4, "op": "completion_check", "prompt": "...", "text": "..."}

Each response echoes the id with {"ok": true, "result": {...}} or
{"ok": false, "error": "..."}. Repo and model mount read-only, no
network, same containment as the WEC scheduler smoke guest.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

MODEL_TAG = "qwen3:0.6b"
REAL_MODEL_TAG = "qwen4:35b-a3b-q4_K_M"


def _log(msg):
    print(f"WEC GUEST {msg}", file=sys.stderr, flush=True)


def serve(runtime, stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    _log(f"serving runtime={runtime.name}")
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        rid = req.get("id")
        try:
            op = req.get("op")
            if op == "health":
                result = {"runtime": runtime.name, "model": runtime.name}
            elif op == "generate":
                result = runtime.generate(req["prompt"])
            elif op == "score_ids":
                result = runtime.score(req["prompt_ids"],
                                       req["completion_ids"])
            elif op == "score_text":
                prompt_ids = runtime.tokenize_text(req["prompt"])
                completion_ids = runtime.tokenize_text(req["text"])
                result = runtime.score(prompt_ids, completion_ids)
            elif op == "tokenize":
                result = {"ids": runtime.tokenize_text(req["text"])}
            elif op == "kv_copy_test":
                result = runtime.kv_copy_test(req["prompt"])
            elif op == "completion_check":
                result = runtime.completion_check(req["prompt"], req["text"])
            else:
                raise ValueError(f"unknown op {op!r}")
            resp = {"id": rid, "ok": True, "result": result}
        except Exception as exc:  # loud per-request, service stays up
            resp = {"id": rid, "ok": False,
                    "error": f"{type(exc).__name__}: {exc}"}
        stdout.write(json.dumps(resp) + "\n")
        stdout.flush()


class GuestUnavailable(RuntimeError):
    pass


class WecGuestClient:
    """Host side: one container, request/response over JSON lines."""

    def __init__(self, command=None, model_tag=MODEL_TAG):
        self.model_tag = model_tag
        self._proc = None
        self._lock = threading.Lock()
        self._next_id = 0
        self._command = command

    def _docker_command(self):
        import shutil
        from tools.wec06a_completion_detection import model_file
        from tools import wec06c_smoke as wec06c
        _log("resolving docker, image, model")
        docker = shutil.which("docker")
        if not docker:
            raise GuestUnavailable("Docker CLI unavailable")
        image = wec06c.inspect_image(docker, wec06c.RUNTIME_IMAGE)
        if not image:
            image = wec06c.load_runtime_archive(docker)
        if not image:
            raise GuestUnavailable(
                "WEC runtime image missing and no archive to load; "
                "run python -u -m tools.wec06c_smoke --check-runtime first")
        gguf, _info = model_file(model_tag=self.model_tag,
                                 trust_model_manifest=True)
        _log(f"image ready, model {gguf}")
        repo = Path(__file__).resolve().parents[1]
        name = "wec-guest-" + uuid.uuid4().hex[:12]
        return [docker, "run", "--rm", "-i", "--pull", "never",
                "--name", name, "--network", "none", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--gpus", "all",
                "-v", f"{repo}:/work:ro", "-v", f"{gguf}:/model.gguf:ro",
                "--workdir", "/work", "--entrypoint", "python",
                wec06c.RUNTIME_IMAGE, "-u", "-X", "faulthandler", "-c",
                wec06c.BACKENDS + "import sys; sys.path.insert(0, '/work');"
                "from tools.wec_guest import main;"
                f"sys.exit(main(['--serve', '--gguf', '/model.gguf',"
                f" '--model', {self.model_tag!r}]))"]

    def start(self):
        if self._proc is not None:
            return self
        cmd = self._command or self._docker_command()
        _log("spawning guest container")
        self._proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        # Drain guest stderr continuously: llama.cpp logging fills an
        # unread pipe and blocks the guest mid model-load.
        def drain():
            # llama.cpp graph dumps drown the signal; keep stage lines
            # and errors, drop tensor/graph chatter.
            keep = ("WEC", "error", "Error", "failed", "Traceback",
                    "Model desc", "serving")
            for line in self._proc.stderr:
                text = line.rstrip()
                if any(k in text for k in keep):
                    _log(f"guest: {text[:200]}")
        threading.Thread(target=drain, daemon=True).start()
        return self

    def request(self, op, **fields):
        with self._lock:
            self.start()
            self._next_id += 1
            rid = self._next_id
            _log(f"request {rid} {op}, waiting for guest")
            import time as _time
            _started = _time.monotonic()
            _stop = threading.Event()
            def _heartbeat():
                while not _stop.wait(15):
                    _log(f"still waiting on {op}, "
                         f"{int(_time.monotonic() - _started)}s elapsed")
            threading.Thread(target=_heartbeat, daemon=True).start()
            try:
                self._proc.stdin.write(
                    json.dumps({"id": rid, "op": op, **fields}) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
            except (BrokenPipeError, OSError) as exc:
                raise GuestUnavailable(f"WEC guest pipe failed: {exc}")
            # Guest startup (backend banner, model load) may print to
            # stdout before serving; skip non-JSON lines until the
            # response for this request arrives.
            resp = None
            noise = []
            while line:
                try:
                    candidate = json.loads(line)
                except ValueError:
                    _log(f"guest: {line.strip()[:200]}")
                    noise.append(line.strip())
                    line = self._proc.stdout.readline()
                    continue
                if isinstance(candidate, dict) and "ok" in candidate:
                    resp = candidate
                    break
                noise.append(line.strip())
                line = self._proc.stdout.readline()
            if resp is None:
                err = ""
                raise GuestUnavailable(
                    ("WEC guest exited with no response. "
                     + " ".join(noise[-3:]) + " " + err).strip())
            _stop.set()
            _log(f"response {rid} ok={resp.get('ok')} "
                 f"after {int(_time.monotonic() - _started)}s")
            if resp.get("id") != rid:
                raise GuestUnavailable(
                    f"WEC guest response id {resp.get('id')} != {rid}")
            if not resp.get("ok"):
                raise GuestUnavailable(
                    f"WEC guest {op} failed: {resp.get('error')}")
            return resp["result"]

    def health(self):
        return self.request("health")

    def generate(self, prompt):
        return self.request("generate", prompt=prompt)

    def score_text(self, prompt, text):
        return self.request("score_text", prompt=prompt, text=text)

    def score_ids(self, prompt_ids, completion_ids):
        return self.request("score_ids", prompt_ids=prompt_ids,
                            completion_ids=completion_ids)

    def tokenize(self, text):
        return self.request("tokenize", text=text)["ids"]

    def completion_check(self, prompt, text):
        return self.request("completion_check", prompt=prompt, text=text)

    def close(self):
        if self._proc is not None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=10)
            except Exception:
                self._proc.kill()
            self._proc = None


class LlamaServerRuntime:
    """Managed llama-server runtime. Default for larger model; Docker
    guest remains available as opt-in verification path."""
    def __init__(self, model_tag=REAL_MODEL_TAG, port=18766):
        self.name=model_tag; self.model_tag=model_tag; self.port=port
        self.base=f"http://127.0.0.1:{port}"; self._proc=None; self._log=None
        self._lock=threading.Lock()
    def start(self):
        if self._proc is not None:
            return self
        import os, subprocess, time, urllib.request
        from tools.wec06a_completion_detection import model_file
        model_path,_info=model_file(model_tag=self.model_tag,trust_model_manifest=True)
        root=Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"Ollama"/"lib"/"ollama"
        server=root/"llama-server.exe"
        if not server.exists():
            raise GuestUnavailable(f"llama-server not found at {server}")
        slots=Path("runtime/reports/kv_native_probe/slots"); slots.mkdir(parents=True,exist_ok=True)
        env=dict(os.environ)
        env["PATH"]=os.pathsep.join([str(root),str(root/"cuda_v13"),env.get("PATH","")])
        env["GGML_BACKEND_PATH"]=str(root/"cuda_v13"/"ggml-cuda.dll")
        self._log=open("runtime/reports/kv_native_probe/wec-llama-server.log","w",encoding="utf-8")
        _log(f"starting llama-server model={self.model_tag} port={self.port}")
        self._proc=subprocess.Popen([str(server),"--model",str(model_path),
            "--host","127.0.0.1","--port",str(self.port),"--ctx-size","32768",
            "--n-gpu-layers","1","--parallel","1","--slots",
            "--slot-save-path",str(slots.resolve()),"--cache-ram","512"],
            env=env,stdout=self._log,stderr=subprocess.STDOUT)
        for _i in range(900):
            if self._proc.poll() is not None:
                raise GuestUnavailable(f"llama-server exited {self._proc.returncode}")
            try:
                with urllib.request.urlopen(self.base+"/health",timeout=2) as r:
                    if r.status==200:
                        _log("llama-server healthy"); return self
            except Exception:
                time.sleep(1)
        raise GuestUnavailable("llama-server health timeout")
    def _post(self,endpoint,data):
        import time, urllib.request
        self.start(); t0=time.perf_counter()
        req=urllib.request.Request(self.base+endpoint,data=json.dumps(data).encode(),
            headers={"Content-Type":"application/json"},method="POST")
        with urllib.request.urlopen(req,timeout=1800) as r:
            return json.load(r),time.perf_counter()-t0
    def health(self):
        self.start(); return {"runtime":"llama-server","model":self.model_tag}
    def tokenize_text(self,text):
        result,_s=self._post("/tokenize",{"content":text}); return result["tokens"]
    def generate(self,prompt,think=False,cache_prompt=True):
        # Render chat template, then raw completion, so prompt_ids,
        # completion_ids and score() all share the same context.
        # Chat endpoint returned empty content on larger model.
        try:
            templated,_s=self._post("/apply-template",{
                "messages":[{"role":"user","content":prompt}],
                "chat_template_kwargs":{"enable_thinking":bool(think)}})
            rendered=templated.get("prompt") or prompt
        except Exception:
            rendered=prompt
        result,secs=self._post("/completion",{
            "prompt":rendered,"n_predict":256 if think else 64,"temperature":0,"seed":42,
            "cache_prompt":cache_prompt,"return_tokens":True,"stream":False,
            "timings_per_token":True})
        text=result.get("content","")
        if not text.strip():
            raise GuestUnavailable(f"llama-server generation empty: {result!r:.300}")
        completion_ids=result.get("tokens") or self.tokenize_text(text)
        timings=result.get("timings") or {}
        return {"prompt_ids":self.tokenize_text(rendered),
                "completion_ids":completion_ids,
                "text":text,"generation_seconds":secs,
                "timings":timings,
                "prefill_seconds":(timings.get("prompt_ms") or 0)/1000,
                "decode_seconds":(timings.get("predicted_ms") or 0)/1000,
                "predicted_tps":timings.get("predicted_per_second"),
                "prompt_tps":timings.get("prompt_per_second")}
    def score(self,prompt_ids,completion_ids):
        # Exact token logprobs via /completion n_probs, proven on user
        # machine 2026-12-22: full vocabulary returns every token and
        # probabilities sum to ~1. Top-1000 first, escalate only when
        # the actual token is missing (rare tampered tokens).
        import time
        if isinstance(prompt_ids,list) and prompt_ids and isinstance(prompt_ids[0],int):
            prompt=list(prompt_ids)
        else:
            prompt=self.tokenize_text(str(prompt_ids))
        if isinstance(completion_ids,list) and completion_ids and isinstance(completion_ids[0],int):
            completion=list(completion_ids)
        else:
            completion=self.tokenize_text(str(completion_ids))
        surprisals=[]; margins=[]; top_tokens=[]; uncertainties=[]; t0=time.perf_counter()
        for i,token in enumerate(completion):
            logprob=None
            for n_probs in (1000,248320):
                result,_s=self._post("/completion",{
                    "prompt":prompt+completion[:i],"n_predict":1,
                    "temperature":0,"seed":42,"n_probs":n_probs,
                    "post_sampling_probs":False,"cache_prompt":True,
                    "stream":False})
                entries=result["completion_probabilities"][0]["top_logprobs"]
                lookup={e["id"]:e["logprob"] for e in entries}
                if token in lookup:
                    logprob=lookup[token]; break
            if logprob is None:
                raise GuestUnavailable(f"score token {token} missing from full vocabulary")
            surprisals.append(-float(logprob))
            ranked=sorted(entries,key=lambda e:e["logprob"],reverse=True)
            top_tokens.append(ranked[0]["id"] if ranked else None)
            uncertainties.append(-float(ranked[0]["logprob"]) if ranked else 0.0)
            alt=[e["logprob"] for e in ranked if e["id"]!=token]
            margins.append(float(logprob)-float(alt[0]) if alt else 0.0)
        mean=sum(surprisals)/len(surprisals) if surprisals else 0.0
        def worst_window(width):
            if not surprisals:
                return 0.0,None
            width=min(width,len(surprisals))
            best=-1.0; best_i=0
            running=sum(surprisals[:width])
            for i in range(len(surprisals)-width+1):
                if i:
                    running+=surprisals[i+width-1]-surprisals[i-1]
                value=running/width
                if value>best:
                    best=value; best_i=i
            return best,best_i
        w4,w4_i=worst_window(4); w8,w8_i=worst_window(8); w16,w16_i=worst_window(16)
        top3=sorted(surprisals,reverse=True)[:3]
        return {"flagged":mean>=1.85,"check_seconds":time.perf_counter()-t0,
                "max_surprisal_nats":max(surprisals,default=0.0),
                "mean_surprisal_nats":mean,"token_surprisals":surprisals,
                "top3_mean_nats":sum(top3)/len(top3) if top3 else 0.0,
                "window4_mean_nats":w4,"window4_index":w4_i,
                "window8_mean_nats":w8,"window8_index":w8_i,
                "window16_mean_nats":w16,"window16_index":w16_i,
                "tokens_scored":len(surprisals),
                "token_margins":margins,"top_tokens":top_tokens,"token_uncertainties":uncertainties,
                "window_coverage":"every token belongs to a scored window"}


    def audit_completion(self,prompt_ids,completion_ids,sidecar_budget=3):
        """Certainty audit: rank endpoints weakest first, sidecar-redo
        the weakest endpoints deterministically."""
        scored=self.score(prompt_ids,completion_ids)
        surprisals=scored["token_surprisals"]; margins=scored.get("token_margins",[]); uncertainties=scored.get("token_uncertainties",[0.0]*len(surprisals))
        endpoints=[]
        for i,(surp,margin,unc) in enumerate(zip(surprisals,margins,uncertainties)):
            # Weak = low margin (model uncertain) or high surprisal.
            weakness=surp-max(margin,0.0)
            endpoints.append({"index":i,"surprisal_nats":surp,"uncertainty_nats":unc,
                              "margin_nats":margin,"weakness":weakness,
                              "certain":margin>2.0 and surp<1.0})
        weakest=sorted(endpoints,key=lambda e:e["weakness"],reverse=True)[:sidecar_budget]
        if isinstance(prompt_ids,list) and prompt_ids and isinstance(prompt_ids[0],int):
            prompt=list(prompt_ids)
        else:
            prompt=self.tokenize_text(str(prompt_ids))
        if isinstance(completion_ids,list) and completion_ids and isinstance(completion_ids[0],int):
            completion=list(completion_ids)
        else:
            completion=self.tokenize_text(str(completion_ids))
        checks=[]
        for ep in weakest:
            i=ep["index"]
            result,secs=self._post("/completion",{
                "prompt":prompt+completion[:i],"n_predict":1,
                "temperature":0,"seed":42,"cache_prompt":True,
                "return_tokens":True,"stream":False})
            regen=(result.get("tokens") or [None])[0]
            checks.append({**ep,"original_token":completion[i],
                           "sidecar_token":regen,
                           "sidecar_match":regen==completion[i],
                           "check_seconds":secs})
        total_uncertainty=sum(e.get("uncertainty_nats",0.0) for e in endpoints)
        checked_uncertainty=sum(e.get("uncertainty_nats",0.0) for e in weakest)
        remainder=max(total_uncertainty-checked_uncertainty,0.0)
        coverage=(checked_uncertainty/total_uncertainty) if total_uncertainty>0 else 1.0
        return {"total_uncertainty":total_uncertainty,
                "checked_uncertainty":checked_uncertainty,
                "uncertainty_remainder":remainder,
                "uncertainty_coverage":coverage,
                "closed_out":bool(coverage>=0.9 or remainder<0.5),"tamper_spike":max([e["weakness"] for e in endpoints],default=0.0),
                "mean_surprisal_nats":scored["mean_surprisal_nats"],
                "window8_mean_nats":scored.get("window8_mean_nats"),
                "top3_mean_nats":scored.get("top3_mean_nats"),
                "endpoints":endpoints,"weakest":weakest,
                "sidecar_checks":checks,
                "sidecar_all_match":all(c["sidecar_match"] for c in checks)}
    def localized_redo(self,prompt_ids,completion_ids):
        """Find most surprising completion token, regenerate greedily
        from just before it, compare. Surprisal locates suspicion;
        divergence on redo is the evidence."""
        scored=self.score(prompt_ids,completion_ids)
        surprisals=scored["token_surprisals"]
        if not surprisals:
            return {"index":None,"match":True,"surprisal_nats":0.0}
        index=max(range(len(surprisals)),key=lambda i:surprisals[i])
        if isinstance(prompt_ids,list) and prompt_ids and isinstance(prompt_ids[0],int):
            prompt=list(prompt_ids)
        else:
            prompt=self.tokenize_text(str(prompt_ids))
        if isinstance(completion_ids,list) and completion_ids and isinstance(completion_ids[0],int):
            completion=list(completion_ids)
        else:
            completion=self.tokenize_text(str(completion_ids))
        prefix=prompt+completion[:index]
        result,secs=self._post("/completion",{
            "prompt":prefix,"n_predict":max(1,len(completion)-index),
            "temperature":0,"seed":42,"cache_prompt":True,
            "return_tokens":True,"stream":False})
        regen_ids=result.get("tokens") or self.tokenize_text(result.get("content",""))
        original_token=completion[index]
        regen_token=regen_ids[0] if regen_ids else None
        return {"index":index,"surprisal_nats":surprisals[index],
                "mean_surprisal_nats":scored["mean_surprisal_nats"],
                "original_token":original_token,"regen_token":regen_token,
                "match":regen_token==original_token,
                "regen_text":result.get("content",""),
                "check_seconds":secs}
    def generate_thinking_only(self,prompt):
        """Generate thinking tokens, stop at natural boundary, never
        generate the standard completion."""
        try:
            templated,_s=self._post("/apply-template",{
                "messages":[{"role":"user","content":prompt}],
                "chat_template_kwargs":{"enable_thinking":True}})
            rendered=templated.get("prompt") or prompt
        except Exception:
            rendered=prompt
        result,secs=self._post("/completion",{
            "prompt":rendered,"n_predict":4096,"temperature":0,"seed":42,
            "cache_prompt":True,"return_tokens":True,"stream":False,
            "stop":["</think>"],"timings_per_token":True})
        text=result.get("content","")
        ids=result.get("tokens") or self.tokenize_text(text)
        timings=result.get("timings") or {}
        return {"prompt":prompt,"rendered_prompt":rendered,
                "prompt_ids":self.tokenize_text(rendered),
                "thinking_ids":list(ids),"thinking_text":text,
                "generation_seconds":secs,
                "decode_seconds":(timings.get("predicted_ms") or 0)/1000,
                "stopped_at_boundary":bool(result.get("stopping_word")) or result.get("stop_type") in ("word","eos"),"stop_fields":{k:result.get(k) for k in ("stopping_word","stop_type","truncated","tokens_predicted","tokens_evaluated")}}
    def evaluate_batched(self,ids):
        """Batched prompt evaluation, cache off. Returns server timing;
        fails unless every token was actually evaluated."""
        result,secs=self._post("/completion",{
            "prompt":list(ids),"n_predict":0,"temperature":0,
            "cache_prompt":False,"return_tokens":True,"stream":False,
            "timings_per_token":True})
        timings=result.get("timings") or {}
        evaluated=timings.get("prompt_n")
        if evaluated is None:
            evaluated=result.get("tokens_evaluated")
        if evaluated!=len(ids):
            raise GuestUnavailable(f"batched evaluation evaluated {evaluated} of {len(ids)} tokens; timings={timings}")
        if timings.get("cache_n"):
            raise GuestUnavailable(f"batched evaluation used cache: cache_n={timings.get('cache_n')}")
        prompt_ms=timings.get("prompt_ms")
        return {"seconds":(prompt_ms/1000 if prompt_ms else secs),
                "wall_seconds":secs,"tokens_evaluated":evaluated,
                "timings":timings}
    def evaluate_batched_probabilities(self,prompt_ids,token_ids):
        """Batched evaluation extracting supplied-token logprobs via
        native prompt_logprobs. Exact alignment, cache off."""
        result,secs=self._post("/completion",{
            "prompt":list(prompt_ids)+list(token_ids),
            "n_predict":0,"temperature":0,"cache_prompt":False,
            "prompt_logprobs":248320,"return_tokens":True,"stream":False,
            "timings_per_token":True})
        timings=result.get("timings") or {}
        if timings.get("prompt_n") not in (None,len(prompt_ids)+len(token_ids)):
            raise GuestUnavailable(f"probability evaluation prompt_n={timings.get('prompt_n')}")
        if timings.get("cache_n"):
            raise GuestUnavailable("probability evaluation used cache")
        raw=result.get("prompt_logprobs")
        if not isinstance(raw,list):
            raise GuestUnavailable(f"no prompt_logprobs in response; keys={sorted(result.keys())}")
        if len(raw)!=len(prompt_ids)+len(token_ids):
            raise GuestUnavailable(f"alignment mismatch {len(raw)} vs {len(prompt_ids)+len(token_ids)}")
        vals=[]
        for entry,token in zip(raw[len(prompt_ids):],token_ids):
            v=None
            if isinstance(entry,dict):
                if str(token) in entry:
                    e=entry[str(token)]; v=float(e["logprob"] if isinstance(e,dict) else e)
                elif "logprob" in entry and entry.get("id")==token:
                    v=float(entry["logprob"])
            elif isinstance(entry,list):
                for e in entry:
                    if isinstance(e,dict) and e.get("id")==token:
                        v=float(e["logprob"]); break
            if v is None:
                raise GuestUnavailable(f"token {token} missing from batched probabilities; entry={str(entry)[:300]}")
            vals.append(v)
        prompt_ms=timings.get("prompt_ms")
        return {"logprobs":vals,"seconds":(prompt_ms/1000 if prompt_ms else secs),
                "wall_seconds":secs,"timings":timings}
    def peak_memory_bytes(self):
        if self._proc is None:
            return None
        try:
            import psutil
            return psutil.Process(self._proc.pid).memory_info().rss
        except Exception:
            return None
    def completion_check(self,prompt,text):
        regen=self.generate(prompt)
        return {"match":regen["text"].strip()==str(text).strip(),
                "check_seconds":regen["generation_seconds"]}
    def close(self):
        if self._proc is not None:
            self._proc.terminate()
            try: self._proc.wait(timeout=30)
            except Exception: self._proc.kill()
            self._proc=None
        if self._log is not None:
            self._log.close(); self._log=None

class NativeRuntime:
    """Direct native backend: generation and batched scoring, no server."""
    backend="native"
    def __init__(self,model_tag=REAL_MODEL_TAG):
        from tools.wec06a_completion_detection import model_file
        from tools.wec06b_python_model import PythonModel
        self.model_tag=model_tag
        gguf,_=model_file(model_tag=model_tag,trust_model_manifest=True)
        self.model=PythonModel(gguf,context=32768,gpu_layers=1,batch=2048,ubatch=512,
            max_tokens=4096,kv_overrides={'tokenizer.ggml.pre':'qwen2'})
    def health(self): return {"runtime":"native","model":self.model_tag,"backend":"native"}
    def tokenize_text(self,text): return self.model.tokenize(text)
    def generate(self,prompt,think=False,cache_prompt=True):
        result=self.model.run(prompt,think)
        tokens=result["output_token_ids"]
        return {"prompt_ids":result["prompt_token_ids"],"completion_ids":tokens,
                "thinking_ids":tokens[:result["reasoning_tokens_including_markers"]],
                "text":result["final"],"raw_completion":result["raw_completion"],
                "generation_seconds":result["total_seconds"],
                "prefill_seconds":result["prefill_seconds"],
                "decode_seconds":result["decode_seconds"],
                "predicted_tps":(len(tokens)/result["decode_seconds"] if result["decode_seconds"] else None),
                "backend":"native"}
    def generate_thinking_only(self,prompt):
        gen=self.generate(prompt,think=True)
        return {"prompt_ids":gen["prompt_ids"],"thinking_ids":gen["thinking_ids"],
                "generation_seconds":gen["generation_seconds"],"backend":"native"}
    def score(self,prompt_ids,completion_ids):
        import time
        prompt=list(prompt_ids) if isinstance(prompt_ids,list) else self.tokenize_text(str(prompt_ids))
        completion=list(completion_ids) if isinstance(completion_ids,list) else self.tokenize_text(str(completion_ids))
        seq=prompt+completion; self.model.reset(); stats=[]; t0=time.perf_counter()
        for i in range(0,len(seq)-1,self.model.batch_size):
            chunk=seq[i:i+self.model.batch_size]
            if i+len(chunk)>=len(seq): chunk=chunk[:len(seq)-1-i]
            if not chunk: break
            targets=[seq[i+j+1] if i+j>=len(prompt)-1 else None for j in range(len(chunk))]
            stats.extend(self.model.decode_score(chunk,targets))
        surprisals=[-x["logprob"] for x in stats]
        mean=sum(surprisals)/len(surprisals) if surprisals else 0.0
        def worst(width):
            width=min(width,len(surprisals)); best=-1.0; best_i=0
            for i in range(len(surprisals)-width+1):
                value=sum(surprisals[i:i+width])/width
                if value>best: best,best_i=value,i
            return best,best_i
        w4,w4_i=worst(4); w8,w8_i=worst(8); w16,w16_i=worst(16)
        top3=sorted(surprisals,reverse=True)[:3]
        return {"flagged":mean>=1.85,"check_seconds":time.perf_counter()-t0,
                "max_surprisal_nats":max(surprisals,default=0.0),"mean_surprisal_nats":mean,
                "token_surprisals":surprisals,"top3_mean_nats":sum(top3)/len(top3) if top3 else 0.0,
                "window4_mean_nats":w4,"window4_index":w4_i,"window8_mean_nats":w8,"window8_index":w8_i,
                "window16_mean_nats":w16,"window16_index":w16_i,"tokens_scored":len(surprisals),
                "token_margins":[x["margin"] for x in stats],"top_tokens":[x["top_token"] for x in stats],
                "token_uncertainties":[x["uncertainty"] for x in stats],"backend":"native",
                "window_coverage":"every token belongs to a scored window"}
    def audit_completion(self,prompt_ids,completion_ids,sidecar_budget=3):
        scored=self.score(prompt_ids,completion_ids)
        surprisals=scored["token_surprisals"]; margins=scored["token_margins"]
        uncertainties=scored["token_uncertainties"]; tops=scored["top_tokens"]
        completion=list(completion_ids)
        endpoints=[{"index":i,"surprisal_nats":surp,"uncertainty_nats":unc,
                    "margin_nats":margin,"weakness":surp-max(margin,0.0),
                    "certain":margin>2.0 and surp<1.0}
                   for i,(surp,margin,unc) in enumerate(zip(surprisals,margins,uncertainties))]
        weakest=sorted(endpoints,key=lambda e:e["weakness"],reverse=True)[:sidecar_budget]
        checks=[{**ep,"original_token":completion[ep["index"]],
                 "sidecar_token":tops[ep["index"]],
                 "sidecar_match":tops[ep["index"]]==completion[ep["index"]],
                 "check_seconds":0.0} for ep in weakest]
        total=sum(e["uncertainty_nats"] for e in endpoints)
        checked=sum(e["uncertainty_nats"] for e in weakest)
        remainder=max(total-checked,0.0)
        coverage=checked/total if total>0 else 1.0
        return {"total_uncertainty":total,"checked_uncertainty":checked,
                "uncertainty_remainder":remainder,"uncertainty_coverage":coverage,
                "closed_out":bool(coverage>=0.9 or remainder<0.5),
                "tamper_spike":max([e["weakness"] for e in endpoints],default=0.0),
                "mean_surprisal_nats":scored["mean_surprisal_nats"],
                "window8_mean_nats":scored["window8_mean_nats"],
                "top3_mean_nats":scored["top3_mean_nats"],
                "endpoints":endpoints,"weakest":weakest,"sidecar_checks":checks,
                "sidecar_all_match":all(c["sidecar_match"] for c in checks),
                "backend":"native"}
    def localized_redo(self,prompt_ids,completion_ids):
        scored=self.score(prompt_ids,completion_ids)
        surprisals=scored["token_surprisals"]
        if not surprisals: return {"index":None,"match":True,"surprisal_nats":0.0}
        index=max(range(len(surprisals)),key=lambda i:surprisals[i])
        completion=list(completion_ids); regen=scored["top_tokens"][index]
        return {"index":index,"surprisal_nats":surprisals[index],
                "mean_surprisal_nats":scored["mean_surprisal_nats"],
                "original_token":completion[index],"regen_token":regen,
                "match":regen==completion[index],"regen_text":"",
                "check_seconds":scored["check_seconds"],"backend":"native"}
    def close(self): self.model.close()

def default_runtime(model_tag=REAL_MODEL_TAG):
    """Native by default; legacy-server or docker only when selected."""
    import os
    choice=os.environ.get("WEC_RUNTIME","native").lower()
    if choice=="docker": return GuestRuntime(model_tag=model_tag)
    if choice in ("legacy-server","llama-server","server"):
        return LlamaServerRuntime(model_tag=model_tag)
    return NativeRuntime(model_tag=model_tag)


_SHARED = {}


def shared_guest_runtime(model_tag=REAL_MODEL_TAG):
    """One container per model, shared by every live chat: each guest
    loads the full model, so per-chat guests OOM each other."""
    if model_tag not in _SHARED:
        _SHARED[model_tag] = default_runtime(model_tag=model_tag)
    return _SHARED[model_tag]


class GuestRuntime:
    """Engine runtime backed by the container guest. Prompt/text ride
    in the id fields; tokenization happens inside the guest."""

    def __init__(self, model_tag=REAL_MODEL_TAG, command=None):
        self.name = model_tag
        self.client = WecGuestClient(command=command, model_tag=model_tag)

    def generate(self, prompt):
        result = self.client.generate(prompt)
        return {"prompt_ids": result.get("prompt_ids", prompt),
                "completion_ids": result.get("completion_ids", result["text"]),
                "text": result["text"],
                "generation_seconds": result.get("generation_seconds", 0)}

    def score(self, prompt_ids, completion_ids):
        if isinstance(prompt_ids, list) and isinstance(completion_ids, list):
            return self.client.score_ids(prompt_ids, completion_ids)
        return self.client.score_text(prompt_ids, completion_ids)

    def tokenize_text(self, text):
        return self.client.tokenize(text)

    def completion_check(self, prompt, text):
        return self.client.completion_check(prompt, text)

    def kv_copy_test(self, prompt):
        return self.client.request("kv_copy_test", prompt=prompt)

    def close(self):
        self.client.close()


def threshold_probe(model_tag, samples=12, think=False):
    """Natural vs digit-flipped surprisal separation at this model."""
    import random
    from tools.wec_scheduler_smoke import tamper_text
    runtime = default_runtime(model_tag=model_tag)
    rng = random.Random(20261221)
    natural, tampered = [], []
    try:
        for i in range(samples):
            value = rng.randint(0, 90)
            prompt = (f"Write the math phrase for this: add 1 to {value}. "
                      f"Answer with only the phrase, like: {value} + 1 = "
                      f"{value + 1}")
            try:
                gen = runtime.generate(prompt, think=think)
            except TypeError:
                gen = runtime.generate(prompt)
            flipped = tamper_text(gen["text"], rng)
            n = runtime.score(gen["prompt_ids"], gen["completion_ids"])
            t = runtime.score(gen["prompt_ids"],
                              runtime.tokenize_text(flipped))
            natural.append(n)
            tampered.append(t)
            try:
                rn=runtime.localized_redo(gen["prompt_ids"],gen["completion_ids"])
                rt=runtime.localized_redo(gen["prompt_ids"],runtime.tokenize_text(flipped))
                n["redo_match"]=rn["match"]; t["redo_match"]=rt["match"]
                _log(f"redo natural_match={rn['match']} tampered_match={rt['match']} "
                     f"index={rt['index']} surprisal={rt['surprisal_nats']:.2f}")
            except Exception as exc:
                _log(f"redo unavailable: {type(exc).__name__}: {exc}")
            _log(f"probe {i + 1}/{samples} "
                 f"mean {n.get('mean_surprisal_nats', 0):.2f}/"
                 f"{t.get('mean_surprisal_nats', 0):.2f} "
                 f"last {(n.get('token_surprisals') or [0])[-1]:.2f}/"
                 f"{(t.get('token_surprisals') or [0])[-1]:.2f} "
                 f"text={gen['text']!r}")
    finally:
        runtime.close()
    def stat(rows, key):
        vals = [r.get(key, 0.0) for r in rows]
        return max(vals), min(vals)
    n_mean_max, _ = stat(natural, "mean_surprisal_nats")
    _, t_mean_min = stat(tampered, "mean_surprisal_nats")
    n_last = [(r.get("token_surprisals") or [0])[-1] for r in natural]
    t_last = [(r.get("token_surprisals") or [0])[-1] for r in tampered]
    return {"model": model_tag, "samples": samples, "think": think,
            "natural_mean_max_nats": n_mean_max,
            "tampered_mean_min_nats": t_mean_min,
            "mean_separates": n_mean_max < t_mean_min,
            "natural_last_max_nats": max(n_last),
            "tampered_last_min_nats": min(t_last),
            "last_separates": max(n_last) < min(t_last),
            "redo_natural_match": sum(1 for r in natural if r.get("redo_match")),
            "redo_tampered_match": sum(1 for r in tampered if r.get("redo_match")),
            "redo_samples": len(natural),
            "window8_natural_max": max((r.get("window8_mean_nats",0) for r in natural),default=0),
            "window8_tampered_min": min((r.get("window8_mean_nats",0) for r in tampered),default=0),
            "window8_separates": bool(natural and tampered and
                max(r.get("window8_mean_nats",0) for r in natural) <
                min(r.get("window8_mean_nats",0) for r in tampered)),
            "top3_natural_max": max((r.get("top3_mean_nats",0) for r in natural),default=0),
            "top3_tampered_min": min((r.get("top3_mean_nats",0) for r in tampered),default=0),
            "top3_separates": bool(natural and tampered and
                max(r.get("top3_mean_nats",0) for r in natural) <
                min(r.get("top3_mean_nats",0) for r in tampered))}


def threshold_report(results):
    """Slug-protected report.html for threshold probe, SVG graphs."""
    import datetime, html as _html, secrets
    slug=(datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
          +"-threshold-"+secrets.token_hex(4))
    out=Path("runtime/reports/wec-audit")/slug/"report.html"
    out.parent.mkdir(parents=True,exist_ok=False)
    def bars(pairs):
        peak=max((v for _,v in pairs),default=1) or 1
        row_h=22; label_w=360; plot_w=420; height=row_h*len(pairs)+34
        parts=[f"<svg width='{label_w+plot_w+110}' height='{height}' "
               "style='background:#fff;border:1px solid #888'>"]
        for frac in (0.0,0.5,1.0):
            x=label_w+int(plot_w*frac)
            parts.append(f"<line x1='{x}' y1='18' x2='{x}' y2='{height-16}' stroke='#ccc'/>")
            parts.append(f"<text x='{x}' y='12' font-size='11' text-anchor='middle'>{peak*frac:.3f}</text>")
        for i,(label,value) in enumerate(pairs):
            w=max(2,int(plot_w*value/peak)); y=22+i*row_h
            parts.append(f"<text x='4' y='{y+13}' font-size='12'>{_html.escape(label)}</text>")
            parts.append(f"<rect x='{label_w}' y='{y}' width='{w}' height='15' fill='#2e7d32'/>")
            parts.append(f"<text x='{label_w+w+6}' y='{y+13}' font-size='12'>{value:.4f}</text>")
        parts.append("</svg>")
        return "\n".join(parts)
    sections=[]
    for regime,result in results.items():
        pairs=[
            (f"{regime} natural mean max",result["natural_mean_max_nats"]),
            (f"{regime} tampered mean min",result["tampered_mean_min_nats"]),
            (f"{regime} natural window8 max",result["window8_natural_max"]),
            (f"{regime} tampered window8 min",result["window8_tampered_min"]),
            (f"{regime} natural top3 max",result["top3_natural_max"]),
            (f"{regime} tampered top3 min",result["top3_tampered_min"]),
            (f"{regime} redo natural match",float(result["redo_natural_match"])),
            (f"{regime} redo tampered match",float(result["redo_tampered_match"])),
        ]
        sections.append(f"<h2>{regime} model results</h2>"+bars(pairs)
            +f"<p>mean separates {result['mean_separates']}; "
            f"window8 separates {result['window8_separates']}; "
            f"top3 separates {result['top3_separates']}.</p>")
    html=("<!doctype html><meta charset='utf-8'>"
          "<title>WEC threshold</title>"
          f"<h1>WEC threshold {slug}</h1><p>Actual model results, "
          "no-think and thinking regimes. Moving window and top-three "
          "must separate where mean dilutes on long completions; "
          "localized redo must match natural and diverge tampered. "
          "This connects to audit accounting, duty cycle, paranoia "
          "priority, burst backfilling, and spot-check bound as one "
          "closed loop.</p>"+"".join(sections)
          +f"<pre>{_html.escape(str(results))}</pre>")
    out.write_text(html,encoding="utf-8")
    print(out.resolve())
    return {"report":str(out.resolve()),"slug":slug,"results":results}


def audit_thinking_only_smoke(model_tag):
    """Qualify batched evaluation on a short known sequence."""
    runtime=default_runtime(model_tag=model_tag)
    try:
        ids=runtime.tokenize_text("The capital of France is Paris")
        ev=runtime.evaluate_batched(ids)
        print(f"SMOKE evaluated {ev['tokens_evaluated']}/{len(ids)} tokens in {ev['seconds']}s")
        return ev
    finally:
        runtime.close()

def audit_thinking_only(model_tag):
    """Computational benchmark only: generating thinking tokens
    autoregressively vs evaluating the known sequence batched."""
    runtime=default_runtime(model_tag=model_tag)
    prompt="Explain step by step why the sum of the first 100 positive integers is 5050, then give the final answer."
    try:
        gen=runtime.generate_thinking_only(prompt)
        if not gen["stopped_at_boundary"]:
            raise GuestUnavailable(f"generation did not stop at thinking boundary: {gen.get('stop_fields')}")
        thinking=len(gen["thinking_ids"])
        gen_secs=gen["decode_seconds"] or gen["generation_seconds"]
        prompt_ev=runtime.evaluate_batched(gen["prompt_ids"])
        full_ev=runtime.evaluate_batched(gen["prompt_ids"]+gen["thinking_ids"])
        eval_secs=full_ev["seconds"]-prompt_ev["seconds"]
        if eval_secs<=0:
            raise GuestUnavailable(f"thinking evaluation time not positive: full={full_ev['seconds']} prompt={prompt_ev['seconds']}")
        peak=runtime.peak_memory_bytes()
    finally:
        runtime.close()
    report={
        "Thinking tokens":thinking,
        "Thinking generation seconds":gen_secs,
        "Thinking generation tokens/sec":thinking/gen_secs,
        "Prompt evaluation seconds":prompt_ev["seconds"],
        "Thinking evaluation seconds":eval_secs,
        "Thinking evaluation tokens/sec":thinking/eval_secs,
        "Evaluation speedup":gen_secs/eval_secs,
        "Peak memory":peak,
        "tokens_evaluated":full_ev["tokens_evaluated"],
        "stopped_at_boundary":gen["stopped_at_boundary"]}
    for key,value in report.items():
        print(f"{key}: {value}")
    return report

def _compare_probabilities(runtime,prompt_ids,token_ids,label):
    ref=runtime.score(prompt_ids,token_ids)
    ref_lp=[-v for v in ref["token_surprisals"]]
    plain=runtime.evaluate_batched(prompt_ids+token_ids)
    batched=runtime.evaluate_batched_probabilities(prompt_ids,token_ids)
    diffs=[abs(a-b) for a,b in zip(ref_lp,batched["logprobs"])]
    tol=0.5
    result={"label":label,"tokens":len(token_ids),
            "reference_logprobs":ref_lp,"batched_logprobs":batched["logprobs"],
            "max_abs_diff_nats":max(diffs,default=0.0),"tolerance_nats":tol,
            "agreement":all(d<=tol for d in diffs),
            "plain_evaluation_seconds":plain["seconds"],
            "probability_evaluation_seconds":batched["seconds"],
            "extraction_overhead_seconds":batched["seconds"]-plain["seconds"]}
    print(json.dumps(result,indent=2))
    if not result["agreement"]:
        raise GuestUnavailable(f"{label} probability disagreement max {result['max_abs_diff_nats']} > {tol}")
    return result

def audit_probabilities_smoke(model_tag):
    runtime=default_runtime(model_tag=model_tag)
    try:
        prompt_ids=runtime.tokenize_text("The capital of France is")
        token_ids=runtime.tokenize_text(" Paris")
        return _compare_probabilities(runtime,prompt_ids,token_ids,"short-known")
    finally:
        runtime.close()

def audit_thinking_probabilities(model_tag):
    """Exhaustive token probability verification cost vs generation,
    thinking and regular completion, no other machinery."""
    runtime=default_runtime(model_tag=model_tag)
    prompt="Explain step by step why the sum of the first 100 positive integers is 5050, then give the final answer."
    try:
        # Qualify short first inside same runtime.
        _compare_probabilities(runtime,runtime.tokenize_text("The capital of France is"),
                               runtime.tokenize_text(" Paris"),"short-known")
        gen=runtime.generate_thinking_only(prompt)
        if not gen["stopped_at_boundary"]:
            raise GuestUnavailable(f"no thinking boundary: {gen.get('stop_fields')}")
        thinking=len(gen["thinking_ids"]); gen_secs=gen["decode_seconds"] or gen["generation_seconds"]
        prompt_ev=runtime.evaluate_batched(gen["prompt_ids"])
        full=runtime.evaluate_batched_probabilities(gen["prompt_ids"],gen["thinking_ids"])
        eval_secs=full["seconds"]-prompt_ev["seconds"]
        # Regular completion tokens, same mechanism.
        reg=runtime.generate(prompt,think=False)
        reg_cmp=_compare_probabilities(runtime,reg["prompt_ids"],reg["completion_ids"][:16],"regular-completion")
        report={"Thinking tokens":thinking,"Thinking generation seconds":gen_secs,
                "Thinking probability evaluation seconds":eval_secs,
                "Thinking probability tokens/sec":thinking/eval_secs if eval_secs>0 else None,
                "Exhaustive verification speedup":gen_secs/eval_secs if eval_secs>0 else None,
                "regular_completion_agreement":reg_cmp["agreement"],
                "regular_completion_max_diff":reg_cmp["max_abs_diff_nats"]}
        print(json.dumps(report,indent=2)); return report
    finally:
        runtime.close()

def _direct_probabilities(model,prompt_ids,token_ids):
    """Batched direct logits scored in place; no full rows retained."""
    import time
    seq=list(prompt_ids)+list(token_ids)
    model.reset(); t0=time.perf_counter(); logprobs=[]
    for i in range(0,len(seq)-1,model.batch_size):
        chunk=seq[i:i+model.batch_size]
        if i+len(chunk)>=len(seq): chunk=chunk[:len(seq)-1-i]
        if not chunk: break
        targets=[seq[i+j+1] if i+j>=len(prompt_ids)-1 else None for j in range(len(chunk))]
        logprobs.extend(x["logprob"] for x in model.decode_score(chunk,targets))
    secs=time.perf_counter()-t0
    if len(logprobs)!=len(token_ids):
        raise GuestUnavailable(f"direct alignment {len(logprobs)} vs {len(token_ids)}")
    return {"logprobs":logprobs,"evaluation_seconds":secs,"extraction_seconds":0.0}

def audit_direct_probabilities(model_tag,full=False):
    """Direct llama-cpp-python batched probability extraction.
    Reference: existing WEC checker via llama-server."""
    from tools.wec06a_completion_detection import model_file
    from tools.wec06b_python_model import PythonModel
    runtime=default_runtime(model_tag=model_tag)
    try:
        prompt_ids=runtime.tokenize_text("The capital of France is")
        token_ids=runtime.tokenize_text(" Paris")
        ref=runtime.score(prompt_ids,token_ids)
        ref_lp=[-v for v in ref["token_surprisals"]]
        gguf,_info=model_file(model_tag=model_tag,trust_model_manifest=True)
        # Server config equivalent: ctx 8192, gpu layers 99 disclosed.
        model=PythonModel(gguf,context=8192,gpu_layers=99,batch=512,max_tokens=4096,kv_overrides={'tokenizer.ggml.pre':'qwen2'})
        try:
            direct=_direct_probabilities(model,prompt_ids,token_ids)
            diffs=[abs(a-b) for a,b in zip(ref_lp,direct["logprobs"])]
            tol=0.5
            smoke={"label":"short-known","reference":ref_lp,"direct":direct["logprobs"],
                   "max_abs_diff_nats":max(diffs,default=0.0),"tolerance_nats":tol,
                   "agreement":all(d<=tol for d in diffs),
                   "evaluation_seconds":direct["evaluation_seconds"],
                   "extraction_seconds":direct["extraction_seconds"],
                   "config":{"context":8192,"gpu_layers":99,"batch":512}}
            print(json.dumps(smoke,indent=2))
            if not smoke["agreement"]:
                raise GuestUnavailable("direct probability disagreement")
            if not full:
                return smoke
            prompt="Explain step by step why the sum of the first 100 positive integers is 5050, then give the final answer."
            gen=runtime.generate_thinking_only(prompt)
            if not gen["stopped_at_boundary"]:
                raise GuestUnavailable(f"no thinking boundary {gen.get('stop_fields')}")
            thinking=len(gen["thinking_ids"]); gen_secs=gen["decode_seconds"] or gen["generation_seconds"]
            prompt_only=_direct_probabilities(model,gen["prompt_ids"],gen["thinking_ids"][:1])
            full_direct=_direct_probabilities(model,gen["prompt_ids"],gen["thinking_ids"])
            eval_secs=full_direct["evaluation_seconds"]+full_direct["extraction_seconds"]
            reg=runtime.generate(prompt,think=False)
            reg_direct=_direct_probabilities(model,reg["prompt_ids"],reg["completion_ids"][:16])
            reg_ref=runtime.score(reg["prompt_ids"],reg["completion_ids"][:16])
            reg_diff=max(abs(-a-b) for a,b in zip(reg_ref["token_surprisals"],reg_direct["logprobs"]))
            report={"Thinking tokens":thinking,"Thinking generation seconds":gen_secs,
                    "Direct probability evaluation seconds":eval_secs,
                    "Direct probability tokens/sec":thinking/eval_secs,
                    "Exhaustive verification speedup":gen_secs/eval_secs,
                    "regular_completion_max_diff_nats":reg_diff,
                    "regular_completion_agreement":reg_diff<=0.5,"backend":"native"}
            print(json.dumps(report,indent=2))
            import pathlib,datetime
            out=pathlib.Path("runtime/reports/wec-native"); out.mkdir(parents=True,exist_ok=True)
            stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            path=out/f"direct-thinking-probabilities-{stamp}.json"
            path.write_text(json.dumps(report,indent=2),encoding="utf-8")
            print(f"REPORT {path.resolve()}")
            print(f"SUMMARY tokens={thinking} generation={gen_secs:.2f}s evaluation={eval_secs:.2f}s speedup={gen_secs/eval_secs:.2f}x")
            return report
        finally:
            model.close()
    finally:
        runtime.close()

def audit_native_qualify(model_tag="qwen3:0.6b"):
    """Sequential vs batched native probabilities, batch boundary,
    low-probability token, misalignment negative control."""
    from tools.wec06a_completion_detection import model_file
    from tools.wec06b_python_model import PythonModel, token_stats
    gguf,_info=model_file(model_tag=model_tag,trust_model_manifest=True)
    results={}
    for label,gpu_layers in (("cpu",0),("cuda",99)):
        model=PythonModel(gguf,context=2048,gpu_layers=gpu_layers,batch=8,max_tokens=512)
        try:
            prompt=model.tokenize("The capital of France is")
            targets=model.tokenize(" Paris is a city in Europe and banana")
            batched=_direct_probabilities(model,prompt,targets)["logprobs"]
            # Sequential reference: one token at a time.
            model.reset(); model.prefill(prompt); seq=[]
            # prefill row predicts first target; decode each target singly
            row=model.decode([prompt[-1]],all_logits=True)[-1] if False else None
            model.reset()
            rows=[]
            seq_ids=prompt+targets
            for i in range(len(seq_ids)-1):
                r=model.decode([seq_ids[i]],all_logits=True)[-1]
                if i>=len(prompt)-1: rows.append(r)
            seq=[token_stats(r,t)["log_probability"] for r,t in zip(rows,targets)]
            diffs=[abs(a-b) for a,b in zip(seq,batched)]
            # Misalignment negative: shift targets by one must disagree.
            shifted=[token_stats(r,t)["log_probability"] for r,t in zip(rows,targets[1:]+targets[:1])]
            mis=max(abs(a-b) for a,b in zip(seq,shifted))
            results[label]={"tokens":len(targets),"per_token_diff_nats":diffs,
                            "sequential_logprobs":seq,"batched_logprobs":batched,
                            "max_abs_diff_nats":max(diffs),
                            "tolerance_nats":0.5,"agreement":max(diffs)<=0.5,
                            "misalignment_max_diff_nats":mis,
                            "misalignment_detected":mis>0.5,"backend":"native"}
            print(json.dumps(results[label],indent=2))
            if not results[label]["agreement"] or not results[label]["misalignment_detected"]:
                raise GuestUnavailable(f"native qualification failed {label}: {results[label]}")
        finally:
            model.close()
    return results

def audit_smoke(model_tag,think=False):
    simulation=audit_simulation()
    import random
    from tools.wec_scheduler_smoke import tamper_text
    runtime=default_runtime(model_tag=model_tag)
    rng=random.Random(20261222); rows=[]; audit_started=time.perf_counter()
    try:
        for i in range(6):
            value=rng.randint(0,90)
            prompt=(f"Write the math phrase for this: add 1 to {value}. "
                    f"Answer with only the phrase, like: {value} + 1 = {value+1}")
            row_started=time.perf_counter()
            gen=runtime.generate(prompt,think=think)
            generate_seconds=time.perf_counter()-row_started
            flipped=tamper_text(gen["text"],rng)
            natural=runtime.audit_completion(gen["prompt_ids"],gen["completion_ids"])
            tampered=runtime.audit_completion(gen["prompt_ids"],runtime.tokenize_text(flipped))
            row={"text":gen["text"],"flipped":flipped,
                 "generate_seconds":generate_seconds,
                 "audit_seconds":time.perf_counter()-row_started,  
                 "natural_sidecar_match":natural["sidecar_all_match"],
                 "tampered_sidecar_match":tampered["sidecar_all_match"],
                 "natural_window8":natural["window8_mean_nats"],
                 "tampered_window8":tampered["window8_mean_nats"],
                 "tampered_weakest":tampered["weakest"][:1],
                 "natural_total_uncertainty":natural["total_uncertainty"],
                 "natural_coverage":natural["uncertainty_coverage"],
                 "natural_closed_out":natural["closed_out"],
                 "tampered_total_uncertainty":tampered["total_uncertainty"],
                 "tampered_coverage":tampered["uncertainty_coverage"],
                 "tampered_closed_out":tampered["closed_out"],
                 "tampered_remainder":tampered["uncertainty_remainder"]}
            rows.append(row); _log(f"audit {i+1}/6 {row}")
    finally:
        runtime.close()
    predicted=[r for r in simulation["rows"] if r["length"]==16 and r["budget"]==3][0]
    simulation_check={
        "predicted_coverage_length16_budget3":predicted["coverage"],
        "predicted_remainder_length16_budget3":predicted["remainder"],
        "predicted_bisection_jumps_length16":predicted["bisection_jumps"],
        "observed_natural_coverage_min":min(r["natural_coverage"] for r in rows),
        "observed_tampered_remainder_max":max(r["tampered_remainder"] for r in rows),
        "coverage_meets_prediction":all(r["natural_coverage"]>=predicted["coverage"]-0.25 for r in rows),
        "remainder_bounded":all(r["tampered_remainder"]<0.5 for r in rows),
        "report":simulation["report"]}
    passed=(all(r["natural_sidecar_match"] and not r["tampered_sidecar_match"] for r in rows)
            and simulation_check["coverage_meets_prediction"]
            and simulation_check["remainder_bounded"])
    # Slug-protected live audit report.html, connected to simulation.
    import hashlib, secrets, datetime, html as _html
    slug=(datetime.datetime.now().strftime("%Y%m%d-%H%M%S")+"-audit-"
          +secrets.token_hex(4))
    report_path=Path("runtime/reports/wec-audit")/slug/"report.html"
    report_path.parent.mkdir(parents=True,exist_ok=False)
    timing={"total_seconds":time.perf_counter()-audit_started,
            "mean_generate_seconds":sum(r["generate_seconds"] for r in rows)/len(rows),
            "mean_audit_seconds":sum(r["audit_seconds"] for r in rows)/len(rows),
            "scripts":len(rows)}
    def _bars(pairs):
        peak=max((v for _,v in pairs),default=1) or 1
        return "".join(
            f"<div>{_html.escape(label)} "
            f"<span style='display:inline-block;background:#4682b4;"
            f"height:15px;width:{max(2,int(420*value/peak))}px'></span> "
            f"{value:.4f}</div>" for label,value in pairs)
    window_pairs=[]
    coverage_pairs=[]
    timing_pairs=[]
    for r in rows:
        window_pairs.append((f"{r['text']} natural window8",r["natural_window8"]))
        window_pairs.append((f"{r['flipped']} tampered window8",r["tampered_window8"]))
        coverage_pairs.append((f"{r['text']} natural coverage",r["natural_coverage"]))
        coverage_pairs.append((f"{r['flipped']} tampered coverage",r["tampered_coverage"]))
        timing_pairs.append((f"{r['text']} generate seconds",r["generate_seconds"]))
        timing_pairs.append((f"{r['text']} audit seconds",r["audit_seconds"]))
    report_path.write_text(
        "<!doctype html><meta charset='utf-8'><title>WEC audit</title>"
        f"<h1>WEC audit {slug}</h1><p>Model {model_tag}. These are the "
        "actual model results from this run, graphed below: natural "
        "versus tampered moving-window surprisal, uncertainty coverage "
        "closed out per script, and real generate versus audit timing "
        "in seconds. Simulation expectation was checked against live "
        "branchpoints; duty cycle, burst backfilling, paranoia "
        "priority, and spot-check bound are in the simulation report. "
        "Each piece feeds the next; that is the closed loop.</p>"
        "<h2>Model results: window8 natural vs tampered</h2>"
        +_bars(window_pairs)
        +"<h2>Model results: uncertainty coverage</h2>"
        +_bars(coverage_pairs)
        +"<h2>Model results: timing seconds</h2>"
        +_bars(timing_pairs)
        +f"<p>Timing summary: {_html.escape(str(timing))}</p>"
        f"<p>Simulation check: {_html.escape(str(simulation_check))}</p>"
        f"<pre>{_html.escape(str(rows))}</pre>",encoding="utf-8")
    # Closed loop means ONE report: append actual model results to
    # the simulation report the user opens first, so expectation and
    # measurement are in the same slug-protected report.html.
    combined=Path(simulation["report"])
    actual_html=report_path.read_text(encoding="utf-8")
    with combined.open("a",encoding="utf-8") as fh:
        fh.write("<hr><h1>Actual model data</h1>"+actual_html)
    print(combined.resolve())
    print(report_path.resolve())
    return {"model":model_tag,"rows":rows,"timing":timing,
            "combined_report":str(combined.resolve()),
            "report":str(report_path.resolve()),"slug":slug,
            "simulation_check":simulation_check,
            "verdict":"PASS" if passed else "FAIL"}


def audit_simulation():
    """Simulation of the deterministic completion audit math.

    Synthetic branchpoint uncertainty over completion lengths, sidecar
    budget coverage, backward bisection jump count, random spot-check
    pollution bound, and inversion search cost exp(accumulated nats).
    Writes HTML with graphs and numbers; no model required.
    """
    import math, random
    from pathlib import Path
    rng=random.Random(20261222)
    rows=[]
    for length in (16,64,256,1024):
        uncertainties=sorted((rng.expovariate(4.0) for _ in range(length)),reverse=True)
        total=sum(uncertainties)
        for budget in (1,3,8,16,32):
            checked=sum(uncertainties[:budget])
            rows.append({"length":length,"budget":budget,"total":total,
                         "coverage":checked/total if total else 1.0,
                         "remainder":total-checked,
                         "bisection_jumps":math.ceil(math.log2(max(length,2)))})
    spot=[]
    for k in (1,3,8,16,32,64):
        # 95% upper bound on polluted fraction after k clean random checks
        bound=1.0-(0.05)**(1.0/k)
        spot.append({"checks":k,"pollution_bound_95":bound})
    inversion=[{"nats":n,"search_multiplier":math.exp(n)} for n in (0,2,5,10,15,20)]
    # Backfile use case: new scripts arrive, get priority until under
    # threshold, idle cycles backfile whole scripts largest remainder
    # first, holding total open uncertainty under threshold.
    threshold=1.0
    scripts=[]; timeline=[]
    arrivals={0:3,4:2,9:4,15:1,22:3}
    for cycle in range(32):
        for _ in range(arrivals.get(cycle,0)):
            total=rng.expovariate(2.0)+0.2
            scripts.append({"total":total,"remainder":total,"closed":False})
        # Priority: bring newest / largest remainder under threshold.
        # Idle budget: 3 endpoint checks per cycle, each closes 60%
        # of a script remainder (falloff: biggest branchpoints first).
        budget=3
        while budget>0:
            open_scripts=[x for x in scripts if x["remainder"]>0.01]
            if not open_scripts:
                break
            target=max(open_scripts,key=lambda x:x["remainder"])
            target["remainder"]*=0.4
            if target["remainder"]<=0.01:
                target["remainder"]=0.0; target["closed"]=True
            budget-=1
        timeline.append({"cycle":cycle,"arrivals":arrivals.get(cycle,0),
                         "scripts":len(scripts),
                         "closed":sum(1 for x in scripts if x["closed"]),
                         "open_remainder":sum(x["remainder"] for x in scripts),
                         "under_threshold":sum(x["remainder"] for x in scripts)<=threshold})
    # Burst use case: many completions hit at once, load into GPU,
    # pre-proof in process, write script+proof packet to disk, then
    # duty cycle closes scripts. One cheater hides in the burst;
    # lowering threshold forces deeper checking and catches it.
    burst=[]; disk=[]
    for i in range(24):
        total=rng.expovariate(2.0)+0.2
        cheater=(i==17)
        disk.append({"id":f"script-{i}","total":total,"remainder":total,
                     "spike":14.0 if cheater else 0.05,"cheater":cheater,
                     "on_disk":True,"closed":False,"caught":False})
    threshold_burst=1.0; cycle=0
    while cycle<40 and not all(x["closed"] or x["caught"] for x in disk):
        open_scripts=[x for x in disk if not x["closed"] and not x["caught"]]
        total_remainder=sum(x["remainder"] for x in open_scripts)
        # Lower threshold when remainder stalls: deeper checking.
        if cycle in (8,16):
            threshold_burst*=0.5
        budget=4
        while budget>0 and open_scripts:
            target=max(open_scripts,key=lambda x:x["remainder"])
            target["remainder"]*=0.4
            # Cheater caught when its remainder is driven low enough
            # that the spike endpoint is checked.
            if target["cheater"] and target["remainder"]<threshold_burst:
                target["caught"]=True
            elif target["remainder"]<=0.01:
                target["remainder"]=0.0; target["closed"]=True
            budget-=1
            open_scripts=[x for x in disk if not x["closed"] and not x["caught"]]
        burst.append({"cycle":cycle,"threshold":threshold_burst,
                      "open_remainder":sum(x["remainder"] for x in disk if not x["closed"] and not x["caught"]),
                      "closed":sum(1 for x in disk if x["closed"]),
                      "caught":sum(1 for x in disk if x["caught"]),
                      "on_disk":len(disk)})
        cycle+=1
    from tools.monitor_subchats import paranoia_priority_smoke
    paranoia=paranoia_priority_smoke()
    def bars(items,label,value,fmt="{:.3f}"):
        # Real SVG graph: axis line, tick labels at 0, peak/2, peak,
        # one bar per row with its exact value. Visible in browser,
        # not a span that can collapse.
        peak=max((value(x) for x in items),default=1.0) or 1.0
        row_h=22; label_w=340; plot_w=420; height=row_h*len(items)+34
        parts=[f"<svg width='{label_w+plot_w+110}' height='{height}' "
               f"role='img' style='background:#fff;border:1px solid #888'>"]
        for frac in (0.0,0.5,1.0):
            x=label_w+int(plot_w*frac)
            parts.append(f"<line x1='{x}' y1='18' x2='{x}' y2='{height-16}' stroke='#ccc'/>")
            parts.append(f"<text x='{x}' y='12' font-size='11' text-anchor='middle'>{fmt.format(peak*frac)}</text>")
        for i,x in enumerate(items):
            v=value(x); w=max(2,int(plot_w*v/peak)); y=22+i*row_h
            parts.append(f"<text x='4' y='{y+13}' font-size='12'>{label(x)}</text>")
            parts.append(f"<rect x='{label_w}' y='{y}' width='{w}' height='15' fill='#2e7d32'/>")
            parts.append(f"<text x='{label_w+w+6}' y='{y+13}' font-size='12'>{fmt.format(v)}</text>")
        parts.append("</svg>")
        return "\n".join(parts)
    coverage_rows=[r for r in rows if r["length"]==256]
    html=f"""<!doctype html><meta charset='utf-8'>
<title>Deterministic completion audit simulation</title>
<h1>Deterministic completion audit simulation</h1>
<p>Surprisals add: total surprisal is the negative log probability of
the whole completion path. Branchpoint uncertainty accumulates over
endpoints; coverage is checked uncertainty divided by total; the
remainder is total minus checked, always. Closing out a script means
driving the remainder below a stated bound. Backward jumps bisect a
hassled script in about log2(length) checks because departure is
monotone. Random spot checks bound unseen pollution: after k clean
checks, the 95% upper bound on the polluted fraction is
1 - 0.05^(1/k). Inversion cost multiplies by e for each additional
nat of accumulated certainty the adversary must fight.</p>
<h2>Coverage vs sidecar budget, length 256</h2>
{bars(coverage_rows,lambda r:f"budget {r['budget']}",lambda r:r['coverage'])}
<h2>Remainder vs budget, length 256</h2>
{bars(coverage_rows,lambda r:f"budget {r['budget']}",lambda r:r['remainder'])}
<h2>Bisection jumps vs length</h2>
{bars([r for r in rows if r['budget']==3],lambda r:f"length {r['length']}",lambda r:r['bisection_jumps'],"{:.0f}")}
<h2>Pollution bound after clean spot checks</h2>
{bars(spot,lambda r:f"checks {r['checks']}",lambda r:r['pollution_bound_95'])}
<h2>Backfile: open remainder held under threshold</h2>
<p>New scripts arrive and take priority. Idle cycles backfile whole
scripts, largest remainder first, each check closing sixty percent of
a script remainder because uncertainty falls off sharply after the
biggest branchpoints. Threshold is 1.0 nat total open remainder.</p>
{bars(timeline,lambda r:f"cycle {r['cycle']} arrivals {r['arrivals']} closed {r['closed']}/{r['scripts']}",lambda r:r['open_remainder'])}
<h2>Burst: completions hitting at once, pre-proof to disk, close out</h2>
<p>Twenty-four completions arrive together, are loaded, pre-proofed
in process, and written to disk with proof packets. The duty cycle
closes scripts largest remainder first. One cheater hides in the
burst with a large tamper spike; lowering the threshold at cycles 8
and 16 forces deeper checking until the spike endpoint is checked
and the cheater is caught. Otherwise scripts complete in order
until the next arrival.</p>
{bars(burst,lambda r:f"cycle {r['cycle']} threshold {r['threshold']:.2f} closed {r['closed']} caught {r['caught']}",lambda r:r['open_remainder'])}
<h2>Paranoia priority metric</h2>
<p>The last agent flag is paranoia per chat. Identical scripts compete
for one check per cycle; the paranoid script must close faster with
lower remainder area under curve. This connects the audit accounting
to the agent duty cycle: simulation states expectation, live audit
measures branchpoints, duty cycle spends checks, paranoia lowers
threshold and claims priority, burst backfilling closes scripts from
disk with proof packets, and spot checks bound unseen pollution.
Each piece feeds the next; that is the closed-loop approach.</p>
{bars([{"id":"paranoid","cycles":paranoia["metrics"]["paranoid"]["cycles_to_close"],"auc":paranoia["metrics"]["paranoid"]["remainder_auc"]},
       {"id":"ordinary","cycles":paranoia["metrics"]["ordinary"]["cycles_to_close"],"auc":paranoia["metrics"]["ordinary"]["remainder_auc"]}],
      lambda r:f"{r['id']} cycles to close",lambda r:r['cycles'],"{:.0f}")}
{bars([{"id":"paranoid","auc":paranoia["metrics"]["paranoid"]["remainder_auc"]},
       {"id":"ordinary","auc":paranoia["metrics"]["ordinary"]["remainder_auc"]}],
      lambda r:f"{r['id']} remainder AUC",lambda r:r['auc'])}
<p>Priority ratio cycles: {paranoia["priority_ratio_cycles"]}.
Verdict: {paranoia["verdict"]}.</p>
<h2>Inversion search multiplier vs accumulated nats</h2>
{bars(inversion,lambda r:f"nats {r['nats']}",lambda r:math.log10(r['search_multiplier']+1),"{:.2f} log10")}
<p>Recommendation: anchor-test the beginning always, spend sidecar
budget on the weakest branchpoints first, bisect backward when a
script looks hassled, and report total, checked, remainder, and
coverage on every script. NanoJev remains tabled until it beats
additional spot checks for the same cost.</p>
<pre>{rows}</pre><pre>{spot}</pre><pre>{inversion}</pre><pre>{timeline}</pre><pre>{burst}</pre><pre>{paranoia}</pre>"""
    # Slug-protected report: every run writes report.html inside a
    # unique slug directory, so runs never overwrite each other and
    # the path itself is the unguessable locator for that run.
    import hashlib, secrets, datetime
    slug=(datetime.datetime.now().strftime("%Y%m%d-%H%M%S")+"-"
          +hashlib.sha256(html.encode("utf-8")).hexdigest()[:8]+"-"
          +secrets.token_hex(4))
    out=Path("runtime/reports/wec-audit")/slug/"report.html"
    out.parent.mkdir(parents=True,exist_ok=False)
    out.write_text(html,encoding="utf-8")
    print(out.resolve())
    return {"report":str(out.resolve()),"slug":slug,"rows":rows,"spot":spot,"inversion":inversion,"backfile_timeline":timeline,"burst_timeline":burst,"paranoia":paranoia}


def combined_wec_report(model_tag, include_threshold=True, include_scheduler=True, include_think=True):
    """Bare run: audit combined HTML + threshold both regimes +
    scheduler confusion/lag/invalidation, one slug report."""
    import html as _html
    audit=audit_smoke(model_tag)
    combined=Path(audit["combined_report"])
    # Join 1 live wiring: real audit rows feed duty ledger.
    from tools.audit_duty_ledger import AuditDutyLedger
    ledger=AuditDutyLedger(threshold=1.0)
    for i,row in enumerate(audit["rows"]):
        ledger.arrive(f"script-{i}", row["natural_total_uncertainty"],
                      paranoia=(i==0), current=(i==0))
    duty_timeline=ledger.run_cycles()
    duty={"timeline":duty_timeline,
          "final_remainder":ledger.total_remainder(),
          "scripts":len(audit["rows"])}
    results={}
    threshold={"report":None}
    if include_threshold:
        results={"no_think":threshold_probe(model_tag,think=False)}
        if include_think:
            results["think"]=threshold_probe(model_tag,think=True)
        threshold=threshold_report(results)
    if include_scheduler:
        from tools.wec_scheduler_smoke import FakeRuntime, run as scheduler_run
        scheduler=scheduler_run(FakeRuntime())
    else:
        scheduler={"confusion":{"tampered_flagged":0,"tampered_missed":0,
                   "natural_flagged":0,"natural_passed":0,"expired":0},
                   "mean_lag_priority_s":0,"mean_lag_background_s":0,
                   "locally_invalidated_workers":[],"verdict":"SKIPPED",
                   "checks":{}}
    conf=scheduler["confusion"]
    pairs=[("tampered flagged",conf["tampered_flagged"]),
           ("tampered missed",conf["tampered_missed"]),
           ("natural flagged",conf["natural_flagged"]),
           ("natural passed",conf["natural_passed"]),
           ("expired",conf["expired"]),
           ("priority lag s",scheduler["mean_lag_priority_s"] or 0),
           ("background lag s",scheduler["mean_lag_background_s"] or 0)]
    peak=max(v for _,v in pairs) or 1
    bars="".join(
        f"<div>{label} <span style='display:inline-block;background:#2e7d32;"
        f"height:15px;width:{max(2,int(420*v/peak))}px'></span> {v}</div>"
        for label,v in pairs)
    with combined.open("a",encoding="utf-8") as fh:
        if include_threshold:
            fh.write("<hr><h1>Threshold probe</h1>"
                     +Path(threshold["report"]).read_text(encoding="utf-8"))
        else:
            fh.write("<hr><h1>Threshold probe skipped (--no-threshold)</h1>")
        duty_bars="".join(
            f"<div>cycle {t['cycle']} remainder "
            f"<span style='display:inline-block;background:#2e7d32;height:15px;"
            f"width:{max(2,int(420*t['total_remainder']/max((x['total_remainder'] for x in duty_timeline),default=1)))}px'></span> "
            f"{t['total_remainder']:.4f} closed {t['closed']}</div>"
            for t in duty_timeline)
        fh.write("<hr><h1>Audit duty ledger live</h1><p>Real audit "
                 "rows from this run fed the duty ledger. Current and "
                 "paranoia script first, largest remainder next, "
                 "total remainder driven to zero.</p>"+duty_bars
                 +f"<p>Final remainder {duty['final_remainder']:.4f} "
                 f"across {duty['scripts']} scripts.</p>")
        fh.write("<hr><h1>WEC scheduler</h1><p>Simulated scheduler "
                 "runtime in bare combined report; live scheduler "
                 "proven separately. Confusion, priority versus "
                 "background lag, expiry, worker invalidation.</p>"
                 +bars
                 +f"<p>Invalidated: {_html.escape(str(scheduler['locally_invalidated_workers']))}. "
                 f"Verdict {scheduler['verdict']}.</p>"
                 f"<pre>{_html.escape(str(scheduler['checks']))}</pre>")
    print(combined.resolve())
    return {"audit":audit,"threshold":results,
            "threshold_report":threshold["report"],
            "scheduler_verdict":scheduler["verdict"],"duty":duty,
            "combined_report":str(combined.resolve()),
            "verdict":audit["verdict"]}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--fake", action="store_true",
                        help="serve the deterministic fake runtime (tests)")
    parser.add_argument("--gguf")
    parser.add_argument("--model", default=REAL_MODEL_TAG)
    parser.add_argument("--threshold", action="store_true",
                        help="natural vs tampered surprisal separation")
    parser.add_argument("--health", action="store_true",
                        help="host side: start default runtime, print health, close")
    parser.add_argument("--audit-simulation", action="store_true",
                        help="audit math simulation HTML, no model required")
    parser.add_argument("--audit", action="store_true",
                        help="certainty audit + weak endpoint sidecar smoke")
    parser.add_argument("--audit-native-qualify", action="store_true")
    parser.add_argument("--audit-direct-probabilities-smoke", action="store_true")
    parser.add_argument("--audit-direct-thinking-probabilities", action="store_true")
    parser.add_argument("--audit-probabilities-smoke", action="store_true",
                        help="reference vs batched token probabilities, short known")
    parser.add_argument("--audit-thinking-probabilities", action="store_true",
                        help="exhaustive thinking token probability cost vs generation")
    parser.add_argument("--audit-thinking-only-smoke", action="store_true",
                        help="qualify batched verification on short known sequence")
    parser.add_argument("--audit-thinking-only", action="store_true",
                        help="generate thinking only, batched-verify it, report costs")
    parser.add_argument("--audit-thinking", action="store_true",
                        help="audit with thinking generation (long regime)")
    parser.add_argument("--no-threshold", action="store_true",
                        help="bare run: skip slow threshold probes")
    parser.add_argument("--no-think", action="store_true",
                        help="bare run: skip slow thinking threshold regime")
    parser.add_argument("--no-scheduler", action="store_true",
                        help="bare run: skip scheduler section")
    parser.add_argument("--docker", action="store_true",
                        help="opt-in Docker guest verification path")
    args = parser.parse_args(argv)
    if args.serve or args.fake:
        from tools.wec_scheduler_smoke import FakeRuntime, LiveRuntime
        if not args.fake:
            _log(f"loading model {args.model} from {args.gguf} "
                 "(large models take minutes, mostly CPU RAM)")
        runtime = FakeRuntime() if args.fake else LiveRuntime(gguf=args.gguf)
        if not args.fake:
            runtime.name = args.model
        serve(runtime)
        return 0
    if args.audit_simulation:
        result=audit_simulation()
        print(json.dumps({"report":result["report"],"spot":result["spot"]},indent=2))
        print("WEC AUDIT SIMULATION PASS")
        return 0
    if args.audit_native_qualify:
        try:
            audit_native_qualify(); print("WEC NATIVE QUALIFY PASS"); return 0
        except (GuestUnavailable,RuntimeError) as exc:
            print(f"WEC NATIVE QUALIFY FAIL: {exc}"); return 2
    if args.audit_direct_probabilities_smoke or args.audit_direct_thinking_probabilities:
        try:
            audit_direct_probabilities(args.model,full=args.audit_direct_thinking_probabilities)
            print("WEC DIRECT PROBABILITIES PASS"); return 0
        except (GuestUnavailable,RuntimeError) as exc:
            print(f"WEC DIRECT PROBABILITIES FAIL: {exc}"); return 2
    if args.audit_probabilities_smoke or args.audit_thinking_probabilities:
        try:
            if args.audit_probabilities_smoke:
                audit_probabilities_smoke(args.model); print("WEC PROBABILITY SMOKE PASS")
            else:
                audit_thinking_probabilities(args.model); print("WEC THINKING PROBABILITIES PASS")
            return 0
        except (GuestUnavailable,RuntimeError) as exc:
            print(f"WEC PROBABILITIES FAIL: {exc}"); return 2
    if args.audit_thinking_only_smoke:
        try:
            audit_thinking_only_smoke(args.model); print("WEC THINKING EVALUATE SMOKE PASS"); return 0
        except (GuestUnavailable,RuntimeError) as exc:
            print(f"WEC THINKING EVALUATE SMOKE FAIL: {exc}"); return 2
    if args.audit_thinking_only:
        try:
            result=audit_thinking_only(args.model)
            print(json.dumps(result,indent=2))
            return 0
        except (GuestUnavailable,RuntimeError) as exc:
            print(f"WEC AUDIT THINKING ONLY SMOKE: {exc}")
            return 2
    if args.audit or args.audit_thinking:
        try:
            result=audit_smoke(args.model,think=args.audit_thinking)
            print(json.dumps(result,indent=2))
            print(f"WEC AUDIT {result['verdict']}")
            return 0 if result["verdict"]=="PASS" else 2
        except GuestUnavailable as exc:
            print(f"WEC AUDIT SMOKE: {exc}")
            return 2
    if args.threshold:
        try:
            results={"no_think":threshold_probe(args.model,think=False),
                     "think":threshold_probe(args.model,think=True)}
            report=threshold_report(results)
            print(json.dumps({**results,"report":report["report"],
                              "slug":report["slug"]},indent=2))
            return 0
        except GuestUnavailable as exc:
            print(f"WEC GUEST SMOKE: {exc}")
            return 2
    if args.health:
        client = (WecGuestClient(model_tag=args.model) if args.docker
                  else default_runtime(model_tag=args.model))
        try:
            print(json.dumps(client.health()))
            return 0
        except GuestUnavailable as exc:
            print(f"WEC GUEST SMOKE: {exc}")
            return 2
        finally:
            client.close()
    # Bare run, no arguments: combined slug HTML (simulation
    # expectation + actual model data) on the project default
    # qwen model, qwen4:35b-a3b-q4_K_M.
    try:
        result=combined_wec_report(args.model,include_threshold=not args.no_threshold,include_scheduler=not args.no_scheduler,include_think=not args.no_think)
        print(json.dumps(result,indent=2,default=str))
        print(f"WEC AUDIT {result['verdict']}")
        print(result["combined_report"])
        return 0 if result["verdict"]=="PASS" else 2
    except GuestUnavailable as exc:
        print(f"WEC AUDIT SMOKE: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
