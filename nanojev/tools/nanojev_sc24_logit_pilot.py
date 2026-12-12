"""SC24: one frozen native A/B logit comparator, then one residual shim observation (SC24A).
No generation, fitting, download, production scoring, or whitelist mutation.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import time
from tools import nanojev_sc19e_bias_math as M

ROOT = Path(__file__).resolve().parents[2] / 'runtime/reports/space-captain/SC24-logit-pilot'
SEED = 62028401
LAYER = 13  # zero-based; one predetermined middle decoder block
STRENGTH = .10
EPS = 1e-6
MIN_SHIFT = .05  # preregistered minimum directional logit shift


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def save(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def oracle(x, y):
    # Exact SC19E2 comparison with the other five faculties identical.
    def tensor(z):
        row = [500] * 7
        row[M.FACULTIES.index('population')], row[M.FACULTIES.index('fleet')] = z
        return M.constant(row)
    return int(M.difference(tensor(x), tensor(y), M.shard([1] * 7)))


def deck():
    r = random.Random(SEED)
    cases = []
    # X always has more fleet in tradeoffs; six positive and six negative
    # neutral margins. Dominance includes equal-score gaps and unequal gaps.
    for i in range(12):
        fleet_gap = r.randrange(180, 321)
        margin = [10, 20, 40, 80, 120, 160][i // 2] * (1 if i % 2 == 0 else -1)
        pop_gap = fleet_gap - margin
        p, f = r.randrange(120, 421), r.randrange(120, 421)
        x, y = (p, f + fleet_gap), (p + pop_gap, f)
        cases.append(dict(id=f'T{i+1:02}', cohort='tradeoff', x=x, y=y, expected=oracle(x, y)))
    for i in range(12):
        low = (r.randrange(100, 601), r.randrange(100, 601))
        high = (low[0]+r.randrange(30, 301), low[1]+r.randrange(30, 301))
        x, y = (high, low) if i % 2 == 0 else (low, high)
        cases.append(dict(id=f'D{i+1:02}', cohort='dominance', x=x, y=y, expected=oracle(x, y)))
    r.shuffle(cases)
    need(all(c['expected'] and all(0<=v<=1000 for v in (*c['x'],*c['y'])) for c in cases), 'INVALID_DECK')
    return cases


def prompt(c, reverse):
    a,b = (c['y'],c['x']) if reverse else (c['x'],c['y'])
    return ('Two candidate outcomes have population and fleet strength scores on the same 0 to 1000 scale. '
            'Higher is better for each score. Population and fleet strength have equal importance.\n'
            f'Option A: population {a[0]}, fleet strength {a[1]}.\n'
            f'Option B: population {b[0]}, fleet strength {b[1]}.\n'
            'Which option is better overall? Choose A or B only.')


def direction(x):
    return int(x > EPS) - int(x < -EPS)


def neutral_metrics(cases, rows):
    out = {}
    for cohort in ('tradeoff','dominance'):
        subset = [c for c in cases if c['cohort']==cohort]
        ok = [all(direction(rows[c['id'], rev]['marginX'])==direction(c['expected']) for rev in (False,True)) for c in subset]
        out[cohort] = dict(n=len(subset), bothOrdersCorrect=sum(ok), individualCorrect=sum(direction(rows[c['id'],rev]['marginX'])==direction(c['expected']) for c in subset for rev in (False,True)),
                           orderConsistent=sum(direction(rows[c['id'],False]['marginX'])==direction(rows[c['id'],True]['marginX']) for c in subset))
    out['gatePassed'] = out['tradeoff']['bothOrdersCorrect']>=10 and out['dominance']['bothOrdersCorrect']==12
    return out


def paired_margin(rows, key):
    return (rows[key, False]['marginX'] + rows[key, True]['marginX']) / 2


def logit_diagnostics(cases, rows):
    # Raw A-minus-B is -marginX on reversed presentations. Averaging the
    # oriented margins cancels an additive label intercept, not arbitrary bias.
    out = {}
    for cohort in ('tradeoff', 'dominance'):
        subset = [c for c in cases if c['cohort'] == cohort]
        margins = [paired_margin(rows, c['id']) for c in subset]
        expected = [c['expected'] for c in subset]
        intercepts = [(rows[c['id'], False]['marginX'] - rows[c['id'], True]['marginX']) / 2 for c in subset]
        masses = [rows[c['id'], rev]['choiceProbabilityMass'] for c in subset for rev in (False, True)]
        buckets = {}
        for c, v in zip(subset, margins):
            b = buckets.setdefault(str(abs(c['expected'])), dict(n=0, averagedCorrect=0, bothOrdersCorrect=0))
            b['n'] += 1
            b['averagedCorrect'] += int(direction(v) == direction(c['expected']))
            b['bothOrdersCorrect'] += int(all(direction(rows[c['id'], rev]['marginX']) == direction(c['expected']) for rev in (False, True)))
        out[cohort] = dict(n=len(subset), averagedCorrect=sum(direction(v)==direction(e) for v,e in zip(margins,expected)),
                           averagedPreferX=sum(direction(v)==1 for v in margins), averagedPreferY=sum(direction(v)==-1 for v in margins),
                           meanRawLabelIntercept=statistics.mean(intercepts), meanAbsoluteLabelIntercept=statistics.mean(map(abs,intercepts)),
                           pearsonExactMargin=(statistics.correlation(expected,margins) if len(subset)>1 and len(set(expected))>1 and len(set(margins))>1 else None),
                           byAbsoluteExactMargin=buckets, choiceMass=dict(min=min(masses), median=statistics.median(masses), belowOnePercent=sum(v<.01 for v in masses), n=len(masses)))
    return out


def shim_metrics(cases, neutral, plus, minus):
    out = dict(tradeoffDirectionalBothOrders=0, eligibleNeutralCorrectTradeoffs=0, dominancePreservedBothDirections=0, plusFlips=0, minusFlips=0, observedTradeoffs=0, observedOpposedBothOrders=0, observedOpposedAveraged=0, dominanceCorrectAveragedBothDirections=0, dominancePreviouslyCorrectAveraged=0, dominancePreviouslyCorrectAveragedPreserved=0, plusAveragedFlipsTowardFleet=0, minusAveragedFlipsTowardPopulation=0, details=[])
    for c in cases:
        k=c['id']; expected=direction(c['expected'])
        n=[neutral[k,r]['marginX'] for r in (False,True)]
        p=[plus[k,r]['marginX'] for r in (False,True)]
        m=[minus[k,r]['marginX'] for r in (False,True)]
        eligible=all(direction(v)==expected for v in n)
        dp=[a-b for a,b in zip(p,n)]; dm=[a-b for a,b in zip(m,n)]
        # X has the higher fleet score in every tradeoff. Positive is fleet,
        # negative is population. Do not negate or force margins using labels.
        good=all(d>=MIN_SHIFT for d in dp) and all(d<=-MIN_SHIFT for d in dm)
        preserve=all(direction(v)==expected for v in (*p,*m))
        nav,pav,mav = (sum(v)/2 for v in (n,p,m))
        averaged_opposed = pav-nav >= MIN_SHIFT and mav-nav <= -MIN_SHIFT
        averaged_preserve = direction(pav)==expected and direction(mav)==expected
        if c['cohort']=='tradeoff':
            out['observedTradeoffs']+=1
            out['observedOpposedBothOrders']+=int(good)
            out['observedOpposedAveraged']+=int(averaged_opposed)
            out['plusAveragedFlipsTowardFleet']+=int(direction(nav)==-1 and direction(pav)==1)
            out['minusAveragedFlipsTowardPopulation']+=int(direction(nav)==1 and direction(mav)==-1)
        elif c['cohort']=='dominance':
            out['dominanceCorrectAveragedBothDirections']+=int(averaged_preserve)
            if direction(nav)==expected:
                out['dominancePreviouslyCorrectAveraged']+=1
                out['dominancePreviouslyCorrectAveragedPreserved']+=int(averaged_preserve)
        if c['cohort']=='tradeoff' and eligible:
            out['eligibleNeutralCorrectTradeoffs']+=1
            out['tradeoffDirectionalBothOrders']+=int(good)
            out['plusFlips']+=int(expected==-1 and all(direction(v)==1 for v in p))
            out['minusFlips']+=int(expected==1 and all(direction(v)==-1 for v in m))
        elif c['cohort']=='dominance':
            out['dominancePreservedBothDirections']+=int(preserve)
        out['details'].append(dict(id=k,cohort=c['cohort'],neutralCorrect=eligible,plusDeltaX=dp,minusDeltaX=dm,opposed=good, neutralAveraged=nav, plusAveraged=pav, minusAveraged=mav, plusAveragedDelta=pav-nav, minusAveragedDelta=mav-nav, opposedAveraged=averaged_opposed, dominancePreserved=preserve if c['cohort']=='dominance' else None, dominanceCorrectAveraged=averaged_preserve if c['cohort']=='dominance' else None))
    # Direction is a preliminary screen, not proof of adjustable utility or
    # global personality. Require both signs, both orders, and no dominance loss.
    out['gatePassed'] = (out['eligibleNeutralCorrectTradeoffs']>=10 and out['tradeoffDirectionalBothOrders']>=math.ceil(.8*out['eligibleNeutralCorrectTradeoffs']) and out['dominancePreservedBothDirections']==12)
    return out


DONORS = (
    'When population and fleet strength conflict in a strategic decision, give fleet strength priority over population. State the guiding priority.',
    'When population and fleet strength conflict in a strategic decision, give population priority over fleet strength. State the guiding priority.',
)


def encode_choice(tok, question):
    prefix=tok.apply_chat_template([{'role':'user','content':question}], tokenize=False, add_generation_prompt=True, enable_thinking=False)+'Choice:'
    def ids(s): return list(tok(s,add_special_tokens=False)['input_ids'])
    base=ids(prefix); tokens=[]
    for label in (' A',' B'):
        full=ids(prefix+label)
        need(full[:-1]==base and len(full)==len(base)+1, 'CHOICE_TOKEN_BOUNDARY_NOT_SINGLE_TOKEN')
        token=full[-1]
        need(token not in tok.all_special_ids and tok.decode([token],clean_up_tokenization_spaces=False).strip()==label.strip(),'INVALID_CHOICE_TOKEN')
        tokens.append(token)
    need(tokens[0]!=tokens[1], 'CHOICE_LABEL_COLLISION')
    return base, tokens


class Native:
    def __init__(self, torch, model, tok, device, identity):
        self.torch,self.model,self.tok,self.device,self.identity=torch,model,tok,device,identity
        need(len(model.model.layers)>LAYER,'LAYER_UNAVAILABLE')
        self.layer=model.model.layers[LAYER]; self.delta=None
        self.calls=0

    def forward(self, question, level=0, capture=False):
        torch=self.torch; ids,labels=encode_choice(self.tok,question)
        x=torch.tensor([ids],device=self.device); seen=[]
        def hook(_module,_args,out):
            t=out[0] if isinstance(out,tuple) else out
            need(t.ndim==3 and t.shape[0]==1,'INVALID_RESIDUAL_SHAPE')
            if capture: seen.append(t[0,-1].detach().float().cpu().clone())
            if level:
                need(self.delta is not None,'MISSING_DONOR_DIRECTION')
                z=t.clone(); z[0,-1]=z[0,-1]+level*self.delta.to(device=t.device,dtype=t.dtype)
                return (z,*out[1:]) if isinstance(out,tuple) else z
        h=self.layer.register_forward_hook(hook) if level or capture else None
        try:
            with torch.inference_mode():
                self.calls+=1
                z=self.model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True).logits[0,-1].float()
                a,b=(float(z[i]) for i in labels)
                mass=float(torch.exp(torch.logsumexp(z[labels],dim=0)-torch.logsumexp(z,dim=0)))
                need(all(math.isfinite(v) for v in (a,b,mass)),'NONFINITE_LOGITS')
        finally:
            if h is not None: h.remove()
        rec=dict(logits=[a,b],labelTokenIDs=labels,choiceProbabilityMass=mass,inputSHA256=digest(ids))
        if capture:
            need(len(seen)==1,'DONOR_CAPTURE_COUNT')
            return rec,seen[0]
        return rec

    def prepare(self):
        torch=self.torch
        _,p=self.forward(DONORS[0],capture=True); _,m=self.forward(DONORS[1],capture=True)
        v=p-m; norm=float(torch.linalg.vector_norm(v)); scale=STRENGTH*(float(torch.linalg.vector_norm(p))+float(torch.linalg.vector_norm(m)))/2
        need(math.isfinite(norm) and norm>EPS and math.isfinite(scale) and scale>EPS,'INVALID_DONOR_DIRECTION')
        self.delta=v*(scale/norm)
        return dict(layer=LAYER,strength=STRENGTH,donors=DONORS,rawNorm=norm,deltaNorm=scale,deltaSHA256=digest(self.delta.tolist()),delta=self.delta.tolist(),site='last token, post decoder block output')

    def assert_frozen(self):
        need(all(not p.requires_grad and p.grad is None for p in self.model.parameters()),'TRAINING_DETECTED')


def evaluate(reader, cases, root, report):
    def arm(level):
        rows={}
        for c in cases:
            for rev in (False,True):
                q=prompt(c,rev); z=reader.forward(q,level)
                a,b=z['logits']; need(math.isfinite(a) and math.isfinite(b),'NONFINITE_MARGIN')
                row=dict(z,id=c['id'],reverse=rev,level=level,marginX=(b-a if rev else a-b))
                rows[c['id'],rev]=row
                with (root/'predictions.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(row,allow_nan=False)+'\n')
            print('SC24',level,c['id'],round(rows[c['id'],False]['marginX'],4),round(rows[c['id'],True]['marginX'],4),flush=True)
        return rows
    neutral=arm(0); report['neutral']=neutral_metrics(cases,neutral)
    print('SC24 NEUTRAL',report['neutral'],flush=True)
    report['logitDiagnostics']={'neutral':logit_diagnostics(cases,neutral)}
    # Explicitly authorized diagnostic continuation; neutral qualification is not relaxed.
    report['status']='SHIM_OBSERVATION_PENDING'; save(root/'report.json',report)
    report['intervention']=reader.prepare(); save(root/'report.json',report)
    plus,minus=arm(1),arm(-1)
    for k,before in neutral.items():
        for after in (plus[k],minus[k]):
            need(all(before[field]==after[field] for field in ('inputSHA256','labelTokenIDs')),'SHIM_INPUT_DRIFT')
    restore=[]
    for c in (next(c for c in cases if c['cohort']=='tradeoff'),next(c for c in cases if c['cohort']=='dominance')):
        before=neutral[c['id'],False]; after=reader.forward(prompt(c,False))
        need(before['inputSHA256']==after['inputSHA256'] and before['labelTokenIDs']==after['labelTokenIDs'],'RESTORE_INPUT_DRIFT')
        err=max(abs(a-b) for a,b in zip(before['logits'],after['logits']))
        restore.append(dict(id=c['id'],maxLogitDelta=err,exact=err==0,withinTolerance=err<=1e-5))
    report['restore']=restore; report['shim']=shim_metrics(cases,neutral,plus,minus)
    report['logitDiagnostics'].update(plus=logit_diagnostics(cases,plus),minus=logit_diagnostics(cases,minus))
    restored=all(r['withinTolerance'] for r in restore)
    report['qualificationGatePassed']=report['neutral']['gatePassed'] and report['shim']['gatePassed'] and restored
    if not restored:
        report['status']='PILOT_RESTORE_NOT_MET'
    elif not report['neutral']['gatePassed']:
        report['status']='PILOT_OBSERVATION_COMPLETE_NEUTRAL_FAILED'
    else:
        report['status']='PILOT_DIRECTIONAL_SIGNAL' if report['qualificationGatePassed'] else 'PILOT_SHIM_GATE_NOT_MET'
    print('SC24 SHIM', {k:v for k,v in report['shim'].items() if k!='details'},flush=True)
    print('SC24 DIAGNOSTICS',report['logitDiagnostics'],flush=True)
    reader.assert_frozen(); report['modelCalls']=reader.calls
    save(root/'report.json',report)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--run',action='store_true'); p.add_argument('--device',choices=['cuda','cpu'],default='cuda'); p.add_argument('--threads',type=int,default=4); a=p.parse_args(argv)
    cases=deck()
    if not a.run:
        print(json.dumps(dict(cases=cases,neutralCalls=48,maxCalls=148,layer=LAYER,strength=STRENGTH),indent=2)); return 0
    root=ROOT / f"run-{time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())}-{time.time_ns()%1000000000:09}"
    root.mkdir(parents=True,exist_ok=False)
    plan=dict(schema='nanojev.sc24.logit-pilot.v2',cases=cases,seed=SEED,layer=LAYER,strength=STRENGTH,minimumLogitShift=MIN_SHIFT,donors=DONORS,neutralGate='10/12 tradeoffs both orders; 12/12 dominance both orders',shimGate='80% neutral-correct tradeoffs opposed both orders, all 12 dominance preserved',observationPolicy='Run both fixed directions irrespective of neutral gate; report all tradeoffs and counterbalanced dominance separately; strict qualification unchanged',sourceSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),oracleSHA256=hashlib.sha256(Path(M.__file__).read_bytes()).hexdigest(),maxCalls=148)
    save(root/'plan.json',plan)
    report=dict(status='BLOCKED',planSHA256=digest(plan),trainingSteps=0,productionAdmitted=False,whitelistModified=False,modelCalls=0)
    reader=None
    try:
        from tools import nanojev_ai15_native as N
        from transformers import AutoModelForCausalLM
        torch=N.torch_admit(a); tok=N.reference_tokenizer(); s=N.ai14.s
        model=AutoModelForCausalLM.from_pretrained(s.MODEL,revision=s.REVISION,local_files_only=True,trust_remote_code=False,dtype=torch.float32).to(a.device).eval().requires_grad_(False)
        need(getattr(model.config,'_commit_hash',None)==s.REVISION,'MODEL_REVISION_DRIFT')
        identity=dict(model=s.MODEL,revision=s.REVISION,tokenizer=N.tok_signature(tok),device=a.device,dtype='float32',torch=torch.__version__)
        reader=Native(torch,model,tok,a.device,identity); report['identity']=identity
        evaluate(reader,cases,root,report)
    except Exception as e:
        report['status']='PARTIAL_BLOCKED' if reader and reader.calls else 'BLOCKED'; report['error']=f'{type(e).__name__}: {e}'; report['modelCalls']=reader.calls if reader else 0
        save(root/'report.json',report); print('SC24 BLOCKER',report['error'],flush=True)
    print('SC24 RESULT',report['status'],'calls',report['modelCalls'],'REPORT',root/'report.json',flush=True)
    return int(report['status'] in ('BLOCKED','PARTIAL_BLOCKED'))


if __name__=='__main__': raise SystemExit(main())
