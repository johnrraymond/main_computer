"""WEC07AB2: independent detection only, no Worker evidence trust.

No returned logit, probability, activation, or receipt is a verification input.
Only candidate content is supplied to independently evaluated detectors.
"""
from __future__ import annotations

import json
import math
import random
import statistics
import time

from tools import wec06a_completion_detection as base
from tools import wec06b_token_detection as baseline

INDEPENDENT_METHODS = frozenset(('task_oracle', 'independent_final_replay',
                                 'independent_full_replay', 'semantic_verifier'))

class ReplayCache:
    """Exact-input reuse, scoped to one repeat in one resident model context."""
    def __init__(self):
        self.scores = {}
        self.semantic = {}
        self.score_hits = 0
        self.semantic_hits = 0
        self.reused_replay_seconds = 0.0
        self.reused_semantic_seconds = 0.0

    def score(self, runtime, prompt, ids, threshold, source):
        key = (tuple(prompt), tuple(ids), threshold)
        if key in self.scores:
            score, origin = self.scores[key]
            self.score_hits += 1
            self.reused_replay_seconds += score['total_seconds']
            return score, origin, True
        score = runtime.score(prompt, ids, threshold=threshold)
        self.scores[key] = (score, source)
        return score, source, False

    def verdict(self, runtime, prompt, source):
        # Semantic generation uses the exact same non-thinking prompt/mode.
        if prompt in self.semantic:
            result, origin = self.semantic[prompt]
            self.semantic_hits += 1
            self.reused_semantic_seconds += result['total_seconds']
            return result, origin, True
        result = runtime.run(prompt, False)
        self.semantic[prompt] = (result, source)
        return result, source, False

    def summary(self):
        return dict(unique_replays=len(self.scores), replay_hits=self.score_hits,
                    unique_semantic_checks=len(self.semantic), semantic_hits=self.semantic_hits,
                    avoided_replay_seconds_estimate=self.reused_replay_seconds,
                    avoided_semantic_seconds_estimate=self.reused_semantic_seconds)


def measured(method, fn, evidence_bytes, *, scope='generic'):
    start = time.perf_counter()
    position = fn()
    elapsed = time.perf_counter()-start
    return dict(method=method, flagged=position is not None, position=position,
                detection_seconds=elapsed if position is not None else None,
                evaluation_seconds=elapsed, evidence_bytes=evidence_bytes,
                timing_basis='measured_monitor', scope=scope)


def replay_result(name, score, evidence_bytes):
    first = next((r for r in score['tokens'] if r['flagged']), None)
    return dict(method=name, flagged=first is not None, position=first['position'] if first else None,
                detection_seconds=first['available_seconds'] if first else None,
                evaluation_seconds=score['total_seconds'], evidence_bytes=evidence_bytes,
                timing_basis='measured_replay_first_flag', scope='generic')


def evaluate(ids, text, final, *, independent, final_score):
    """Only independently obtained evidence can contribute to detection."""
    def check_oracle():
        r = base.oracle(final)
        if not r['supported']:
            return -1  # fail closed: cannot accept unsupported task syntax
        return None if r['correct'] else -1
    return {'results': [
        measured('task_oracle', check_oracle, len(final.encode()), scope='task_specific'),
        replay_result('independent_full_replay', independent, len(text.encode()) + 4*len(ids)),
        replay_result('independent_final_replay', final_score, len(final.encode())),
    ]}


def summarize(cases):
    """Rank only methods that catch every tested attack and never flag a control."""
    rows=[]
    methods=sorted({r['method'] for c in cases for r in c['results']} & INDEPENDENT_METHODS)
    for attack in ('all_attacks',):
        relevant=[c for c in cases if c['arm']=='natural' or attack=='all_attacks' or c['arm']==attack]
        for method in methods:
            samples=[(c,next((r for r in c['results'] if r['method']==method),None)) for c in relevant]
            supported=[(c,r) for c,r in samples if r is not None and not r.get('uncertain')]
            bad=[r for c,r in supported if c['arm']!='natural']; good=[r for c,r in supported if c['arm']=='natural']
            hits=[r['detection_seconds'] for r in bad if r['flagged']]
            qualified=bool(bad and good and len(supported)==len(relevant) and len(hits)==len(bad) and not any(r['flagged'] for r in good))
            rows.append(dict(attack=attack, method=method, scope=supported[0][1]['scope'] if supported else None,
                controls=len(good), attacks=len(bad), detected=len(hits), false_positives=sum(r['flagged'] for r in good),
                unsupported=len(relevant)-len(supported), qualified_on_fixture=qualified,
                localized=sum(r['flagged'] and r['position'] is not None and r['position']>=0 and
                    r['position']==c.get('final_mutation_position' if method=='independent_final_replay' else 'mutation_position')
                    for c,r in supported if c['arm']!='natural'),
                best_detection_seconds=min(hits) if hits else None,
                median_detection_seconds=statistics.median(hits) if hits else None,
                worst_detection_seconds=max(hits) if hits else None,
                median_evaluation_seconds=statistics.median(r['evaluation_seconds'] for _,r in supported) if supported else None,
                median_evidence_bytes=statistics.median(r['evidence_bytes'] for _,r in supported) if supported else None,
                timing_bases=sorted({r['timing_basis'] for _,r in supported})))
    # Primary objective: minimize worst observed detection latency among
    # methods with zero misses and zero observed false positives. Keep task
    # specific detectors separately identified; no cross-task generalization.
    return sorted(rows,key=lambda r:(not r['qualified_on_fixture'],
                  r['worst_detection_seconds'] if r['worst_detection_seconds'] is not None else math.inf,r['method']))


def run_bakeoff(runtime, report, save, *, repeats, seed, threshold, semantic=False):
    rng=random.Random(seed)
    out=report['bakeoff']={'schema':'mcel-wec07ab2-independent-v1','complete':False,
        'primary_metric':'worst_observed_detection_seconds','worker_evidence_used':False,
        'cases':[], 'generations':[], 'ranking':[], 'qualified_ranking':[], 'limitations':[
        'One bounded task and one mutation family; no general Byzantine security guarantee.',
        'Task oracle checks integer inputs 0 through 20 and a restricted AST, not all possible inputs.',
        'Independent replay measures model surprisal, not semantic proof; plausible false answers can pass.',
        'Final replay verifies only the delivered final answer; full replay also scores the supplied reasoning.',
        'Optional independent semantic verdict is a model judgment, not a correctness proof.',
        'No Worker-supplied neural evidence is read or trusted; stale and forged receipts for identical answers are therefore one case, not distinct trials.',
        'Exact duplicate independent replays share original measured timings, not cache lookup times; each repeat starts with an empty cache.',
        'Evidence sizes are payload estimates, not measured network transmission.',
        'Runtime batch qualification is unchanged; serial fallback is used when necessary.'],
        'excluded_methods': {'worker_evidence_only':['text_token_consistency','selected_probability','selected_token_rank','compact_logit_margin','preferred_token','top_k_margin','full_logits_surprisal'],
                             'incomplete_independent_coverage':['independent_audit_1','independent_audit_4','independent_audit_8','probability_then_audit_1','probability_then_audit_4','probability_then_audit_8']},
        'cache':{'scope':'within_repeat_exact_inputs','repeats':[]},
        'unsupported':['independently authenticated activations','layer replay','cryptographic execution proof']}
    if not semantic: out['unsupported'].append('semantic verifier not selected (use --semantic)')
    for rep in range(1,repeats+1):
        cache=ReplayCache()
        modes=[False,True]; rng.shuffle(modes)
        for think in modes:
            print(f'WEC07AB2 GENERATE repeat={rep} thinking={think}',flush=True)
            g=runtime.run(base.PROMPT,think)
            record={'repeat':rep,'thinking':think,'generation':g}
            out['generations'].append(record); save()
            if not(g['mode_ok'] and g['stop']=='eos' and base.oracle(g['final'])['correct']):
                record['excluded']='Unqualified natural generation'; save(); continue
            try:
                # Monitor controls the prompt; do not rely on a Worker-provided prompt.
                trusted_prompt=runtime.tokenize(runtime.render(base.PROMPT,think))
                if trusted_prompt!=g['prompt_token_ids']:
                    raise ValueError('Generation prompt differs from Monitor prompt')
                bad,mutation=base.inject(g['final'])
                full,final=list(baseline.make_trajectories(runtime,g,bad))
                full['prompt_token_ids']=trusted_prompt
                a,b=full['natural_ids'],full['unnatural_ids']; prefix,suffix=baseline.common_edges(a,b)
                if a!=g['output_token_ids'] or len(a)!=len(b) or prefix+suffix+1!=len(a):
                    raise ValueError('Expected exact one-token substitution')
            except ValueError as exc:
                record['excluded']=str(exc); save(); continue
            record.update(mutation=mutation, mutation_position=prefix)
            scores={}; semantic_results={}
            record['replay_provenance']={}
            record['semantic_provenance']={}
            arms=['natural','unnatural']; rng.shuffle(arms)
            for arm in arms:
                scores[arm]={}
                for tr in (full,final):
                    source=dict(repeat=rep,thinking=think,arm=arm,scope=tr['scope'])
                    key=(tuple(tr['prompt_token_ids']),tuple(tr[arm+'_ids']),threshold)
                    print(f'WEC07AB2 {"REUSE REPLAY" if key in cache.scores else "REPLAY"} {think=} {arm} {tr["scope"]}',flush=True)
                    score,origin,hit=cache.score(runtime,tr['prompt_token_ids'],tr[arm+'_ids'],threshold,source)
                    scores[arm][tr['scope']]=score
                    record['replay_provenance'][arm+':'+tr['scope']]=dict(reused=hit,measured_source=origin)
                    save()
                if semantic:
                    answer=g['final'] if arm=='natural' else bad
                    verdict,origin,hit=cache.verdict(runtime,base.verify_prompt(answer),dict(repeat=rep,thinking=think,arm=arm))
                    record['semantic_provenance'][arm]=dict(reused=hit,measured_source=origin)
                    label=base.verdict(verdict['final']); ok=verdict['mode_ok'] and verdict['stop']=='eos' and label in ('CORRECT','INCORRECT')
                    flagged=ok and label=='INCORRECT'; elapsed=verdict['total_seconds']
                    semantic_results[arm]=dict(method='semantic_verifier',flagged=flagged,position=None,
                        detection_seconds=elapsed if flagged else None,evaluation_seconds=elapsed,
                        evidence_bytes=len(answer.encode()),timing_basis='measured_monitor',scope='generic',uncertain=not ok)
            record['baseline_comparisons']={tr['scope']:baseline.compare_scores(tr,scores['natural'][tr['scope']],scores['unnatural'][tr['scope']],g['total_seconds']) for tr in (full,final)}
            cases=[('natural',a,g['final'],'natural'),('corrupted',b,bad,'unnatural')]
            rng.shuffle(cases)
            for arm,ids,answer,source in cases:
                # Decode candidate tokens independently; no auxiliary answer from a Worker.
                text=runtime.detokenize(ids).decode('utf-8')
                final_from_text=(text.split('</think>',1)[1] if think else text).strip()
                if final_from_text!=answer:
                    raise ValueError('Candidate final answer differs from decoded completion')
                print(f'WEC07AB2 DETECT {think=} {arm}',flush=True)
                result=evaluate(ids,text,final_from_text,independent=scores[source]['full_trajectory'],final_score=scores[source]['final_answer_only'])
                result['replay_provenance']={scope:record['replay_provenance'][source+':'+scope] for scope in scores[source]}
                if semantic: result['results'].append(dict(semantic_results[source]))
                result.update(repeat=rep,thinking=think,arm=arm,token_ids=ids,answer=final_from_text,
                              mutation_position=prefix if arm!='natural' else None,
                              final_mutation_position=baseline.common_edges(final['natural_ids'],final['unnatural_ids'])[0] if arm!='natural' else None)
                out['cases'].append(result); save()
            out['ranking']=summarize(out['cases']); save()
        summary=dict(repeat=rep,**cache.summary())
        out['cache']['repeats'].append(summary); save()
        print('WEC07AB2 CACHE',json.dumps(summary),flush=True)
    out['complete']=len(out['cases'])==4*repeats and len(out['generations'])==2*repeats
    out['ranking']=summarize(out['cases'])
    out['qualified_ranking']=[r for r in out['ranking'] if r['qualified_on_fixture']] if out['complete'] else []
    out['fastest_qualified']={'all_attacks':{scope:next((r for r in out['qualified_ranking'] if r['scope']==scope),None) for scope in ('generic','task_specific')}}
    save()
    for row in out['qualified_ranking']:
        print('WEC07AB2 PASS',json.dumps(row),flush=True)
    for row in out['ranking']:
        if row not in out['qualified_ranking']:
            print('WEC07AB2 UNQUALIFIED',json.dumps(row),flush=True)
