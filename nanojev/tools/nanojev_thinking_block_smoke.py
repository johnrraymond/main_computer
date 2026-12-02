"""Read-only Qwen thinking-block survey in NanoJev's frozen LM backbone.
No checkpoint writes, training, network downloads, or trained-head inference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import uuid
from pathlib import Path

MODEL = 'Qwen/Qwen3-0.6B'
REVISION = 'c1899de289a04d12100db370d81485cdf75e47ca'
OPEN = '<think>'
CLOSE = '</think>'
EMPTY = '<think>\n\n</think>\n\n'
CASES = (
    ('math', 'What is 7 + 5? Return the integer.', '12', 'Identify the operation before calculating.'),
    ('causal', 'X=2 and Y=3*X. Replace X with 4. What is the new value of Y? Return the integer.', '12', 'Replace the intervened variable, then evaluate its dependent variable.'),
)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def ids(tok, value):
    return list(tok(value, add_special_tokens=False)['input_ids'])


def positions(sequence, needle):
    return [i for i in range(len(sequence)-len(needle)+1) if sequence[i:i+len(needle)] == needle] if needle else []


def describe(tok, tokens, markers):
    return {'text': tok.decode(tokens, skip_special_tokens=False, clean_up_tokenization_spaces=False),
            'token_ids': tokens, 'token_count': len(tokens), 'sha256': digest(tokens),
            'opening_offsets': positions(tokens, markers['open']),
            'closing_offsets': positions(tokens, markers['close'])}


def arrangements(tok, question, seed):
    messages = [{'role': 'user', 'content': question}]
    def render(**kwargs):
        return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, **kwargs)
    enabled, disabled, default = render(enable_thinking=True), render(enable_thinking=False), render()
    # Strip only a verified *trailing* literal block, never occurrences in the question.
    if not disabled.endswith(EMPTY):
        raise ValueError('LOCAL_TEMPLATE_EMPTY_BLOCK_DIFFERS: inspect template before manual prefill')
    base = disabled[:-len(EMPTY)]
    if enabled not in (base, base + OPEN + '\n', base + OPEN + '\n\n'):
        raise ValueError('LOCAL_TEMPLATE_ENABLED_PREFIX_DIFFERS: inspect template before manual prefill')
    return {'native_default': default, 'native_enabled': enabled, 'native_disabled': disabled,
            'manual_empty': base + EMPTY, 'manual_open': base + OPEN + '\n',
            'manual_populated': base + OPEN + '\n' + seed + '\n' + CLOSE + '\n\n'}


def boundary(prompt, generated, markers):
    full = prompt + generated
    opens, closes = positions(full, markers['open']), positions(full, markers['close'])
    new_closes = [p for p in closes if p + len(markers['close']) > len(prompt)]
    close_end = new_closes[0]+len(markers['close']) if new_closes else None
    return {'opening_offsets': opens, 'closing_offsets': closes,
            'generated_close_end': close_end,
            'prompt_preclosed': bool(closes and closes[0]+len(markers['close']) <= len(prompt)),
            'generated_opening': any(p >= len(prompt) for p in opens),
            'multiple_blocks': len(opens)>1 or len(closes)>1,
            'generated_after_close': full[close_end:] if close_end is not None else None}


def run_survey(tok, generate, max_new, replay=True, emit=lambda *args: None):
    markers = {'open': ids(tok, OPEN), 'close': ids(tok, CLOSE)}
    if any(len(v)!=1 for v in markers.values()) or markers['open']==markers['close']:
        raise ValueError('EXPECTED_DISTINCT_QWEN_MARKER_TOKENS_NOT_FOUND')
    rows = []
    for domain, question, expected, seed in CASES:
        variants = arrangements(tok, question, seed)
        prior = {}
        for lane, prompt_text in variants.items():
            prompt = ids(tok, prompt_text)
            # Identical token inputs under greedy decoding are one experimental condition.
            key = tuple(prompt)
            if key in prior:
                previous = prior[key]
                rows.append({'domain': domain, 'lane': lane, 'prompt': describe(tok,prompt,markers),
                             'alias_of': previous, 'status': 'IDENTICAL_TOKEN_INPUT'})
                emit(domain, lane, 'IDENTICAL_TOKEN_INPUT', previous)
                continue
            prior[key] = lane
            start = time.perf_counter()
            generated = generate(prompt, max_new)
            info = boundary(prompt, generated, markers)
            row = {'domain': domain, 'lane': lane, 'question': question, 'reference_answer': expected,
                   'prompt': describe(tok,prompt,markers), 'generated': describe(tok,generated,markers),
                   'boundary': info, 'elapsed_s': time.perf_counter()-start,
                   'status': 'OBSERVED', 'budget_exhausted': len(generated)==max_new}
            # Recompute from the exact original token prefix, not a detokenized approximation.
            # Replay only the native enabled/default condition, not every manual intervention.
            if replay and lane in ('native_default','native_enabled') and info['generated_close_end'] is not None:
                cut = info['generated_close_end']
                original_suffix = (prompt+generated)[cut:]
                if original_suffix:
                    resumed = generate((prompt+generated)[:cut],len(original_suffix))
                    row['replay'] = {'prefix_sha256':digest((prompt+generated)[:cut]),
                                     'prefix_token_ids':(prompt+generated)[:cut],
                                     'original_suffix': describe(tok,original_suffix,markers),
                                     'resumed_suffix': describe(tok,resumed,markers),
                                     'exact_token_match': resumed==original_suffix,
                                     'mode':'exact token prefix recomputation; no KV-cache restoration'}
                else:
                    row['replay'] = {'status':'NOT_OBSERVED_NO_POST_CLOSE_TOKENS'}
            rows.append(row)
            emit(domain,lane,'OBSERVED',f"generated={len(generated)} close={info['generated_close_end']} replay={row.get('replay',{}).get('exact_token_match')}")
    return {'marker_ids':markers,'rows':rows}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default=MODEL,help='Cached model ID or explicit local full LM directory')
    p.add_argument('--revision',default=None)
    p.add_argument('--device',choices=['cpu','cuda'],default='cpu')
    p.add_argument('--max-new-tokens',type=int,default=384)
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--template-only',action='store_true')
    p.add_argument('--no-replay',action='store_true')
    a=p.parse_args(argv)
    if not 16<=a.max_new_tokens<=2048 or not 1<=a.threads<=16:
        p.error('max-new-tokens 16..2048; threads 1..16')
    root=Path(__file__).resolve().parents[2]
    output=root/'runtime'/'reports'/'nanojev_thinking_block_smoke'/uuid.uuid4().hex
    output.mkdir(parents=True,exist_ok=False)
    revision=a.revision or (REVISION if a.model==MODEL else None)
    report={'schema':'nanojev.thinking-block-smoke.v1','status':'INCOMPLETE','model':a.model,
            'revision':revision,'device':a.device,'greedy':True,'template_only':a.template_only,
            'max_new_tokens':a.max_new_tokens,'scope':'Frozen Qwen LM backbone only; no numerical head or LoRA',
            'limitations':['No model training or downloads.','No accuracy or cross-question transfer certification.',
                           'Replay recomputes the token prefix; it does not restore KV cache.']}
    try:
        import torch
        import transformers
        from transformers import AutoTokenizer, AutoModelForCausalLM
        torch.set_num_threads(a.threads)
        opts={'local_files_only':True,'trust_remote_code':False}
        if revision:opts['revision']=revision
        tok=AutoTokenizer.from_pretrained(a.model,**opts)
        report['transformers_version']=transformers.__version__
        report['torch_version']=torch.__version__
        report['chat_template']=tok.chat_template
        report['template_sha256']=digest(tok.chat_template)
        markers={'open':ids(tok,OPEN),'close':ids(tok,CLOSE)}
        report['marker_ids']=markers
        report['template_survey']=[{'domain':d,'lanes':{k:describe(tok,ids(tok,v),markers) for k,v in arrangements(tok,q,s).items()}} for d,q,_,s in CASES]
        if a.template_only:
            report['status']='TEMPLATE_SURVEY_COMPLETE'
        else:
            model=AutoModelForCausalLM.from_pretrained(a.model,torch_dtype=torch.float32,**opts).to(a.device).eval()
            model.requires_grad_(False)
            report['model_commit']=getattr(model.config,'_commit_hash',None)
            def generate(prefix,budget):
                x=torch.tensor([prefix],dtype=torch.long,device=a.device)
                with torch.inference_mode():
                    out=model.generate(input_ids=x,attention_mask=torch.ones_like(x),max_new_tokens=budget,
                                       do_sample=False,use_cache=True,pad_token_id=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id)
                return out[0,len(prefix):].tolist()
            report.update(run_survey(tok,generate,a.max_new_tokens,not a.no_replay,lambda *items:print('THINK_BLOCK',*items,flush=True)))
            report['status']='SURVEY_COMPLETE'
    except Exception as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
        print('THINK_BLOCK BLOCKED',report['error'],flush=True)
    finally:
        path=output/'report.json'
        path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        print('THINK_BLOCK',report['status'],'report='+str(path),flush=True)
    return 0 if report['status'] in ('SURVEY_COMPLETE','TEMPLATE_SURVEY_COMPLETE') else 1


if __name__=='__main__':
    raise SystemExit(main())
