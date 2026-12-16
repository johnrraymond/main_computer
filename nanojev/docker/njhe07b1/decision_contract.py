"""Decision-only SC26A dependency contract; no model, HE or game-law changes.

The research sampler and the calibrated game retain their existing behavior.
This module is the input authority for subsequent *decision-only HE tests*.
"""
from __future__ import annotations
import math
import statistics
from tools import nanojev_sc26a_execution_smoke as E
from tools import nanojev_sc26a_play as P

S,A,H=E.S,E.A,E.H


def required(row, phase, arm):
    """Keys in deterministic sampler order: channel, W, arm, reverse.

    Phase neutral is always the reference, even if the phase dial is zero.
    A neutral decision does not depend on any signed or other channel margin.
    Zero channel gain is not a reason to change the active-channel denominator.
    """
    A.need(phase in S.PHASES and arm in E.ARMS,'INVALID_DECISION_SCOPE')
    if arm=='off' or not S.active(row,phase):return ()
    active=set(S.active(row,phase))
    return tuple((c,w,a,rev) for c in S.CHANNELS for w in S.D.W
        for a in S.D.ARMS for rev in (False,True)
        if (a=='neutral' and (c=='phase' or (arm!='neutral' and c in active)))
        or (arm!='neutral' and a==arm and c in active))


def key(rec):
    arm=rec['arm']
    if type(arm) is int:arm={v:k for k,v in S.D.ARMS.items()}[arm]
    A.need(arm in S.D.ARMS and type(rec['reverse']) is bool,'INVALID_READOUT_KEY')
    return rec['channel'],rec['W'],arm,rec['reverse']


def index(rows):
    out={}
    for r in rows:
        k=key(r);A.need(k not in out,'DUPLICATE_READOUT')
        a,b=r['logits'];A.need(all(math.isfinite(v) for v in (a,b)),'NONFINITE_LOGIT')
        A.need(len(r['labelTokenIDs'])==2 and len(set(r['labelTokenIDs']))==2,'LABEL_IDENTITY')
        out[k]=r
    return out


def selected(case, row, phase, arm, rows):
    """Exact selected-arm dependency of S.evaluate, without invented arms.

    `rows` must contain *only* the required inputs. Uses the existing bounded
    signal and readout math, active weights, gain routing and mean of five W.
    """
    keys=required(row,phase,arm);r=index(rows)
    A.need(bool(keys) and set(r)==set(keys),'DECISION_READOUT_COVERAGE')
    p=case['mathProbabilityX'];enabled=S.active(row,phase)
    weights={c:float(row[phase if c=='phase' else c]) for c in enabled}
    gain=row.get('phaseGains',{}).get(phase,row['gain'])
    def margin(c,w,a):
        f=r[c,w,a,False];b=r[c,w,a,True]
        return statistics.mean((f['logits'][0]-f['logits'][1],b['logits'][1]-b['logits'][0]))
    samples=[]
    for w in S.D.W:
        base=margin('phase',w,'neutral');raw={'neutral':base}
        if arm!='neutral':
            for c in enabled:
                for rev in (False,True):
                    n,z=r[c,w,'neutral',rev],r[c,w,arm,rev]
                    A.need(all(n[k]==z[k] for k in ('inputSHA256','labelTokenIDs','promptSHA256')),'INTERVENTION_INPUT_DRIFT')
            if row.get('channelGains'):
                raw[arm]=base+statistics.mean(weights[c]*row['channelGains'].get(phase if c=='phase' else c,gain)*(margin(c,w,arm)-margin(c,w,'neutral')) for c in enabled)
                effective_gain=1
            else:
                raw[arm]=base+statistics.mean(weights[c]*(margin(c,w,arm)-margin(c,w,'neutral')) for c in enabled)
                effective_gain=gain
        else:effective_gain=1
        samples.append(S.D.readout(p,raw,effective_gain)[arm])
    value=S.D.bounded_signal(p,statistics.mean(s['signal'] for s in samples))
    return dict(case,aggregate=dict(arms={arm:value}))


def choose(case_results, anchor, arm):
    """Use actual SC26A tie-breaking, not an alternative ranking law."""
    if not case_results:return anchor
    A.need(arm!='off' and all(p['xIndex']==anchor for p in case_results),'ANCHOR_DRIFT')
    scores=[0.]*(1+max([anchor,*[p['yIndex'] for p in case_results]]))
    for p in case_results:scores[p['yIndex']]=p['yScore']
    return A.choose(scores,anchor,case_results,arm)


def stage_arms(config, role, phase, row):
    mode=P.role_mode(config,role) if P.needs_neural(config) else 'math'
    arms=E.stage_config(mode,role,config['institutionArms'])
    return ('off','off') if not config['targetsPP'][phase] or not S.active(row,phase) else arms


def plan_pair(case, row, phase, arm, rows, reference=None, prompts=None):
    """Prune retained evidence; never treat removed readouts as fresh work."""
    keys=required(row,phase,arm);all_rows=index(rows)
    A.need(bool(keys) and set(keys)<=set(all_rows),'MISSING_REQUIRED_READOUT')
    subset=[all_rows[k] for k in keys]; result=selected(case,row,phase,arm,subset)
    if reference is not None:
        got=result['aggregate']['arms'][arm]
        A.need(all(abs(got[k]-reference[k])<=1e-12 for k in got),'SELECTED_DECISION_MATH_DRIFT')
    reads=[]
    for k,r in zip(keys,subset):
        c,w,a,rev=k
        v=dict(channel=c,W=w,arm=a,level=S.D.ARMS[a],reverse=rev,inputSHA256=r['inputSHA256'],promptSHA256=r['promptSHA256'],labelTokenIDs=r['labelTokenIDs'],sequence_tokens=r.get('sequence_tokens'),reference_logits=r['logits'])
        if prompts is not None:
            q=prompts[c][w,rev];A.need(H.digest(q)==r['promptSHA256'],'PROMPT_DRIFT');v['prompt']=q
        reads.append(v)
    # Share only identical full input identity with different intervention arms.
    # This is a graph dependency, not a claim that KV caching has been implemented.
    groups={}
    for i,v in enumerate(reads):
        k=(v['inputSHA256'],v['promptSHA256'],tuple(v['labelTokenIDs']))
        groups.setdefault(k,[]).append(i)
    return dict(case=case,phase=phase,arm=arm,configured_row=row,required_readouts=len(reads),historical_full_sampler_readouts=90,
        readouts=reads,shared_input_groups=list(groups.values()),selected=result,
        required_output='final-token A/B logits only',full_vocabulary_mass=False,
        branch_boundary='last token after decoder block 13; earlier causal token states invariant across arms')
