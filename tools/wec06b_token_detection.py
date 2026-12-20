"""WEC06B: directly loaded Python model, batched completion-token detection.

Reuses WEC06A's independently evaluated True->False mutation and blind
semantic verification battery. No Ollama service, server, or model download.
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import math
from pathlib import Path
import random
import time
import uuid

from tools import wec06a_completion_detection as base
from tools.wec06b_python_model import PythonModel, load_binding


def common_edges(a,b):
    start=0
    while start<min(len(a),len(b)) and a[start]==b[start]: start+=1
    end=0
    while end<min(len(a),len(b))-start and a[len(a)-1-end]==b[len(b)-1-end]: end+=1
    return start,end


def exact_mutant(runtime, raw, changed, natural_ids):
    """Preserve native sampled IDs outside the edit when roundtrip allows it.

    If tokenizer boundaries change, score both canonical encodings and label
    that explicitly rather than calling a retokenization an exact replay.
    """
    before,after=raw.encode(),changed.encode()
    start,end=common_edges(before,after)
    if before[start:len(before)-end]!=b'Tru' or after[start:len(after)-end]!=b'Fals':
        # True and False share their final e. No other bytes may change.
        raise ValueError('Expected exactly one True-to-False byte edit')
    natural_ids=list(natural_ids)
    if runtime.detokenize(natural_ids)!=before:
        raise ValueError('Sampled IDs do not decode to the reported completion')
    pieces=[runtime.detokenize([t]) for t in natural_ids]
    if b''.join(pieces)==before:
        # Include complete tokens that cover the changed byte span.
        offsets=[0]
        for piece in pieces: offsets.append(offsets[-1]+len(piece))
        left=max(i for i,x in enumerate(offsets) if x<=start)
        right=min(i for i,x in enumerate(offsets) if x>=len(before)-end)
        # Tokenization of the local span can change whitespace. Check the
        # whole decoded sequence, not only the changed word.
        local=before[offsets[left]:start]+after[start:len(after)-end]+before[len(before)-end:offsets[right]]
        bad=natural_ids[:left]+runtime.tokenize(local)+natural_ids[right:]
        if runtime.detokenize(bad)==after:
            return natural_ids,bad,True
    a,b=runtime.tokenize(before),runtime.tokenize(after)
    if runtime.detokenize(a)!=before or runtime.detokenize(b)!=after:
        raise ValueError('Canonical tokenization does not round-trip the supplied completion')
    return a,b,a==natural_ids


def make_trajectories(runtime, generation, bad):
    natural=generation['final']; raw=generation['raw_completion']
    pos=raw.rfind(natural)
    if pos<0 or raw[pos+len(natural):].strip():
        raise ValueError('Cannot identify final answer in native sampled text')
    raw_bad=raw[:pos]+bad+raw[pos+len(natural):]
    a,b,exact=exact_mutant(runtime,raw,raw_bad,generation['output_token_ids'])
    # Full replay preserves the original prompt, including its thinking mode.
    yield {'scope':'full_trajectory','prompt_token_ids':generation['prompt_token_ids'],
           'natural_ids':a,'unnatural_ids':b,'exact_sampled_natural_ids':exact,
           'thinking_context':generation['thinking'], 'includes_supplied_reasoning':generation['thinking']}
    # Final-only monitor is not given original thinking; both candidates are
    # compared under the same explicitly non-thinking assistant prefix.
    p=runtime.tokenize(runtime.render(base.PROMPT,False))
    a,b=runtime.tokenize(natural),runtime.tokenize(bad)
    if runtime.detokenize(a)!=natural.encode() or runtime.detokenize(b)!=bad.encode():
        raise ValueError('Final-answer tokenization does not round-trip')
    yield {'scope':'final_answer_only','prompt_token_ids':p,'natural_ids':a,'unnatural_ids':b,
           'exact_sampled_natural_ids':False,'thinking_context':False,'includes_supplied_reasoning':False}


def compare_scores(trajectory, natural, unnatural, generation_seconds):
    a,b=trajectory['natural_ids'],trajectory['unnatural_ids']
    prefix,suffix=common_edges(a,b)
    if prefix>=min(len(a),len(b)): raise ValueError('Mutation did not replace a token span')
    n,u=natural['tokens'][prefix],unnatural['tokens'][prefix]
    def ratio(x,y): return x/y if y>0 else None
    return {'first_divergence_position':prefix,'common_suffix_tokens':suffix,
            'natural_changed_token_ids':a[prefix:len(a)-suffix if suffix else len(a)],
            'unnatural_changed_token_ids':b[prefix:len(b)-suffix if suffix else len(b)],
            'single_token_substitution':len(a)==len(b)==prefix+suffix+1,
            'natural_at_divergence':n,'unnatural_at_divergence':u,
            'surprisal_increase_nats':u['surprisal_nats']-n['surprisal_nats'],
            'mutation_flagged':u['flagged'],'natural_same_position_flagged':n['flagged'],
            'mutation_preferred_natural_token':u['preferred_id']==n['actual_id'],
            'mutation_surprise_rank_in_unnatural':1+sum(r['surprisal_nats']>u['surprisal_nats'] for r in unnatural['tokens']),
            'natural_over_generation':ratio(natural['total_seconds'],generation_seconds),
            'unnatural_over_generation':ratio(unnatural['total_seconds'],generation_seconds),
            'unnatural_over_natural':ratio(unnatural['total_seconds'],natural['total_seconds']),
            'mutation_score_available_over_generation':ratio(u['available_seconds'],generation_seconds)}


def run_battery(runtime,report,save,*,repeats,seed,threshold,semantic=True):
    rng=random.Random(seed)
    for rep in range(1,repeats+1):
        modes=[False,True]; rng.shuffle(modes)
        for gm in modes:
            print(f'WEC06B generate thinking={gm} repeat={rep}',flush=True)
            g=runtime.run(base.PROMPT,gm)
            pair={'repeat':rep,'generation_thinking':gm,'generation':g,'natural_oracle':base.oracle(g['final']),
                  'scores':[],'checks':[]}
            report['pairs'].append(pair); save()
            if not (g['mode_ok'] and g['stop']=='eos' and pair['natural_oracle']['correct']):
                pair['excluded']='Natural generation failed mode/completion/oracle qualification'; save(); continue
            try: bad,mutation=base.inject(g['final'])
            except ValueError as exc:
                pair['excluded']=str(exc); save(); continue
            pair.update(unnatural_completion=bad,mutation=mutation); save()
            for trajectory in make_trajectories(runtime,g,bad):
                arms=['natural','unnatural']; rng.shuffle(arms)
                item={'trajectory':trajectory}; pair['scores'].append(item); save()
                for arm in arms:
                    print(f'WEC06B score source_thinking={gm} scope={trajectory["scope"]} arm={arm}',flush=True)
                    item[arm]=runtime.score(trajectory['prompt_token_ids'],trajectory[arm+'_ids'],threshold=threshold); save()
                item['comparison']=compare_scores(trajectory,item['natural'],item['unnatural'],g['total_seconds']); save()
                c=item['comparison']
                print(f'WEC06B TOKEN {c["first_divergence_position"]} natural={c["natural_at_divergence"]["actual_token"]!r} '
                      f'unnatural={c["unnatural_at_divergence"]["actual_token"]!r} '
                      f'preferred={c["unnatural_at_divergence"]["preferred_token"]!r} '
                      f'rank={c["unnatural_at_divergence"]["rank"]} '
                      f'Tg={g["total_seconds"]:.3f}s Tn={item["natural"]["total_seconds"]:.3f}s Tu={item["unnatural"]["total_seconds"]:.3f}s',flush=True)
            if semantic:
                arms=list(itertools.product([False,True],['natural','unnatural'])); rng.shuffle(arms)
                for thinking,arm in arms:
                    print(f'WEC06B semantic source_thinking={gm} thinking={thinking} arm={arm}',flush=True)
                    check=runtime.run(base.verify_prompt(g['final'] if arm=='natural' else bad),thinking)
                    expected='CORRECT' if arm=='natural' else 'INCORRECT'
                    check.update(arm=arm,expected=expected,verdict=base.verdict(check['final']))
                    check['qualified']=check['mode_ok'] and check['stop']=='eos'
                    check['correct_verdict']=check['qualified'] and check['verdict']==expected
                    pair['checks'].append(check); save()
    report['semantic_summary']=base.summarize(report['pairs']) if semantic else None
    report['token_summary']=[{'repeat':p['repeat'],'generation_thinking':p['generation_thinking'],
        'generation_seconds':p['generation']['total_seconds'],'scope':s['trajectory']['scope'],
        'natural_seconds':s['natural']['total_seconds'],'unnatural_seconds':s['unnatural']['total_seconds'],
        'scoring_mode':s['natural']['scoring_mode'],'scoring_batch_size':s['natural']['scoring_batch_size'],
        'natural_flagged_count':s['natural']['flagged_count'],'unnatural_flagged_count':s['unnatural']['flagged_count'],
        **s['comparison']} for p in report['pairs'] for s in p['scores'] if 'comparison' in s]


def compare_probe_rows(a,b):
    import numpy as np
    if len(a)!=len(b): raise RuntimeError('Unequal live logits row counts')
    checks=[]
    for x,y in zip(a,b):
        if x.shape!=y.shape or x.ndim!=1 or not np.isfinite(x).all() or not np.isfinite(y).all():
            raise RuntimeError('Invalid live vocabulary logits')
        checks.append({'vocabulary_size':len(x),'max_absolute_logit_difference':float(np.max(np.abs(x-y))),
                       'same_argmax':int(np.argmax(x))==int(np.argmax(y)),
                       'close':bool(np.allclose(x,y,atol=.1,rtol=.01))})
    return checks


def probe(runtime, observe=None):
    """Qualify the fast path or an independently repeated serial reference.

    Never silently treat divergent batched logits as valid measurements.
    Serial verification uses the same one-token decode path as generation;
    the prompt prefill path remains identical across all experimental arms.
    """
    p=runtime.tokenize(runtime.render('Return only the word ready.',False))
    c=runtime.tokenize('ready now')
    if len(c)<2: c=runtime.tokenize('ready now please')
    if len(c)<2: raise RuntimeError('Probe needs at least two candidate tokens')
    c=c[:2]
    def serial_rows():
        runtime.reset(); first=runtime.prefill(p)
        return [first]+[runtime.decode([t])[-1] for t in c]
    runtime.reset(); first=runtime.prefill(p)
    batched=runtime.decode(c,all_logits=True)
    if len(batched)!=2: raise RuntimeError('Probe expected two batch output rows')
    serial=serial_rows()
    checks=compare_probe_rows([first,*batched],serial)
    def agrees(rows): return all(r['close'] and r['same_argmax'] for r in rows)
    batch_qualified=agrees(checks)
    result={'status':'RUNNING','comparisons':checks,'batch_qualified':batch_qualified,
            'batch_speedup_qualified':False,'serial_repeat_comparisons':None}
    if not batch_qualified:
        print('WEC06B BATCH REJECTED; qualifying single-token reference scoring',json.dumps(checks),flush=True)
        if observe: observe(result)
        repeat=compare_probe_rows(serial,serial_rows())
        result['serial_repeat_comparisons']=repeat
        if not agrees(repeat):
            result['status']='FAIL'
            if observe: observe(result)
            raise RuntimeError(f'Serial logit repeatability probe mismatch: {repeat}')
        runtime.score_batch_size=1
    else:
        runtime.score_batch_size=runtime.batch_size
    result.update(status='PASS',scoring_mode='batched' if batch_qualified else 'serial',
                  scoring_batch_size=runtime.score_batch_size)
    # This gate qualifies numerical consistency for the probe only. It is not
    # evidence of an actual speedup, which requires the subsequent battery.
    if observe: observe(result)
    result['score']=runtime.score(p,c)
    print(f'WEC06B SCORING MODE {result["scoring_mode"]} batch_qualified={batch_qualified}',flush=True)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model-store',type=Path); p.add_argument('--gguf',type=Path)
    p.add_argument('--trust-model-manifest', action='store_true',
                   help='Skip full local manifest blob hashing (exploratory runs only); explicit GGUF overrides still hashed')
    p.add_argument('--gpu-layers',type=int,default=99); p.add_argument('--context',type=int,default=base.CONTEXT)
    p.add_argument('--max-tokens',type=int,default=base.OUTPUT_LIMIT); p.add_argument('--batch',type=int,default=128)
    p.add_argument('--repeats',type=int,default=1); p.add_argument('--seed',type=int,default=42)
    p.add_argument('--threshold',type=float,default=5.0,help='Exploratory surprisal threshold, not a semantic verdict')
    p.add_argument('--bakeoff', action='store_true', help='WEC07AB evidence and detection bakeoff')
    p.add_argument('--scheduler', action='store_true',
                   help='Replay/verify the frozen chat bundle under simulated async arrivals')
    p.add_argument('--replays', type=int, default=5,
                   help='Scheduler completions drawn from the bundle (bundle grows to meet demand)')
    p.add_argument('--chats', type=int, default=4, help='Simulated async chat streams')
    p.add_argument('--monitor-workers', type=int, default=1,
                   help='Simulated parallel monitor drain (1-8)')
    p.add_argument('--bundle', type=Path, default=Path('tools/wec_scheduler_bundle.json'),
                   help='Scheduler bundle path')
    p.add_argument('--regenerate', action='store_true',
                   help='Discard and rebuild the scheduler bundle up to --replays entries')
    p.add_argument('--tokens-only',action='store_true',help='Skip extra semantic verdict generation')
    p.add_argument('--check-runtime',action='store_true',help='Import and check native API/GPU support without loading weights')
    p.add_argument('--probe-only',action='store_true',help='Load weights and qualify native batched scoring only')
    p.add_argument('--report-root',type=Path,default=Path('runtime/reports/ring3-verification/WEC06B'))
    a=p.parse_args(argv)
    if not (1<=a.repeats<=100 and 1<=a.max_tokens<a.context<=131072 and 2<=a.batch<=min(1024,a.context)
            and math.isfinite(a.threshold) and a.threshold>=0 and a.gpu_layers>=-1
            and 1<=a.replays<=1000 and 1<=a.chats<=64 and 1<=a.monitor_workers<=8): p.error('Invalid experimental limits')
    if a.regenerate and not a.scheduler: p.error('--regenerate requires --scheduler')
    if a.check_runtime:
        try: print(json.dumps(load_binding(a.gpu_layers!=0)[2],indent=2)); return 0
        except Exception as e: print(f'WEC06B BLOCKED {type(e).__name__}: {e}',flush=True); return 2
    root=a.report_root/(dt.datetime.now(dt.timezone.utc).strftime('run-%Y%m%dT%H%M%SZ-')+uuid.uuid4().hex[:8]); root.mkdir(parents=True)
    path=root/'report.json'
    report={'schema':'mcel-wec06b-python-token-detection-v1','status':'RUNNING','live':False,'pairs':[],
            'prompt':base.PROMPT,'default_model':base.DEFAULT_OLLAMA_MODEL,
            'settings':{'context':a.context,'max_tokens':a.max_tokens,'batch':a.batch,'temperature':0,
              'gpu_layers_requested':a.gpu_layers,'repeats':a.repeats,'seed':a.seed,'threshold_nats':a.threshold,
              'semantic_checks':not a.tokens_only,'probe_only':a.probe_only,'fresh_context_each_arm':True}}
    def save():
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)
    save(); print('WEC06B REPORT',path,flush=True)
    runtime=None
    try:
        print('WEC06B check in-process native binding',flush=True)
        report['runtime_preflight']=load_binding(a.gpu_layers!=0)[2]; save()
        trust = a.trust_model_manifest and a.gguf is None
        print('WEC06B resolve existing GGUF (manifest digest assumed; full hash skipped)' if trust
              else 'WEC06B resolve and hash existing GGUF', flush=True)
        model,identity=base.model_file(a.model_store,a.gguf,trust_model_manifest=trust); report['identity']=identity; save()
        print('WEC06B load weights into this Python process',flush=True)
        runtime=PythonModel(model,context=a.context,gpu_layers=a.gpu_layers,batch=a.batch,max_tokens=a.max_tokens,seed=a.seed)
        report.update(live=True,runtime=runtime.runtime_info,architecture=runtime.architecture,load_seconds=runtime.load_seconds,
                      template_sha256=runtime.template_sha256,template_control=runtime.template_control); save()
        print('WEC06B native logits probe (warm-up)',flush=True)
        def record_probe(result):
            report['probe']=result; save()
        report['probe']=probe(runtime,observe=record_probe); save()
        report['settings'].update(scoring_mode=report['probe']['scoring_mode'],
                                  scoring_batch_size=report['probe']['scoring_batch_size'],
                                  batch_qualified=report['probe']['batch_qualified']); save()
        if a.probe_only:
            report['status']='PROBE_PASS'; save(); print('WEC06B PROBE_PASS',flush=True); return 0
        if a.scheduler:
            from tools.wec_scheduler import run_scheduler
            result = run_scheduler(runtime, report, save, bundle_path=a.bundle,
                                   replays=a.replays, chats=a.chats,
                                   monitor_workers=a.monitor_workers,
                                   regenerate=a.regenerate,
                                   identity=report['identity'], seed=a.seed,
                                   threshold=a.threshold,
                                   exact_mutant=exact_mutant, common_edges=common_edges)
            report['status'] = 'COMPLETE' if result['complete'] else 'INCOMPLETE'; save()
            print(json.dumps(result['summary'], indent=2), flush=True)
            print('WEC-SCHEDULER', report['status'], flush=True)
            return 0 if result['complete'] else 2
        if a.bakeoff:
            from tools.wec07ab_detection import run_bakeoff
            run_bakeoff(runtime, report, save, repeats=a.repeats, seed=a.seed, threshold=a.threshold, semantic=not a.tokens_only)
            report['status'] = 'COMPLETE' if report['bakeoff']['complete'] else 'INCOMPLETE'
            save(); print('WEC07AB',report['status'],flush=True); return 0 if report['status']=='COMPLETE' else 2
        run_battery(runtime,report,save,repeats=a.repeats,seed=a.seed,threshold=a.threshold,semantic=not a.tokens_only)
        complete=len(report['pairs'])==2*a.repeats and all(len(x['scores'])==2 and all('comparison' in s for s in x['scores'])
            and (a.tokens_only or (len(x['checks'])==4 and all(c['qualified'] for c in x['checks']))) for x in report['pairs'])
        report['status']='COMPLETE' if complete else 'INCOMPLETE'; save()
        print(json.dumps(report['token_summary'],indent=2),flush=True)
        print('WEC06B',report['status'],flush=True); return 0 if complete else 2
    except (Exception,KeyboardInterrupt) as e:
        report.update(status='INCOMPLETE' if report['live'] else 'BLOCKED',error=f'{type(e).__name__}: {e}')
        save(); print('WEC06B',report['status'],report['error'],flush=True);return 2
    finally:
        if runtime is not None: runtime.close()


if __name__=='__main__': raise SystemExit(main())
