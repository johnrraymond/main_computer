"""SC16D: evidence-governed typed faculty dispatch. Shadow only; no game authority."""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, zipfile
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
from tools import nanojev_sc08b_replay as RP

ROOT=Path(__file__).resolve().parents[2]
POLICY=Path(__file__).with_name('sc16d_faculty_policy.json')

def need(ok,message):
    if not ok: raise ValueError(message)

def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v):
    p=Path(p);t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2,allow_nan=False),encoding='utf-8');t.replace(p)

def route(family, *, shadow=False, policy=None):
    """Do not turn a faculty's benchmark score into permission to choose actions."""
    policy=policy or read(POLICY);r=policy['families'].get(family)
    if r is None or r['status']!='SHADOW_ONLY':
        return {'family':family,'status':'ABSTAIN','authority':'existing deterministic authority','reason':r['reason'] if r else 'no empirical faculty evidence'}
    return {'family':family,'status':'SHADOW_ONLY' if shadow else 'DETERMINISTIC_ONLY','head':r['head'],'method':r['method'],'authority':'existing deterministic authority','reason':r['reason']}

class Evidence:
    def __init__(self,directory=None):
        self.policy=read(POLICY);self.directory=Path(directory or ROOT/self.policy['source_dir'])
        for name,digest in self.policy['files'].items():
            need(sha(self.directory/name)==digest,'SC16D_EVIDENCE_DRIFT:'+name)
        self.plan=read(self.directory/'plan.json');self.report=read(self.directory/'report.json')
        self.probe=read(self.directory/'wide-prefunk-model.json');self.bank=self.plan['bank']
        choices=read(self.directory/'wide-holdout-choices.json');self.nearest_holdout=dict(zip(choices['cases'],choices['choices']['nearest']))
        need(self.report['plan_sha256']==RP.digest(self.plan)==self.probe['key']['plan'],'SC16D_PLAN_DRIFT')
        need(self.probe['sha256']==RP.digest(self.probe['value']),'SC16D_PROBE_DRIFT')
        need(self.probe['key']['head_identity']==self.report['head_identities']['wide'],'SC16D_HEAD_DRIFT')
        need(all(e['index']==i and e['address']==RP.digest({'ids':e['ids'],'side':e['side'] if e['ids'] else 0}) for i,e in enumerate(self.bank)) and not self.bank[0]['ids'],'SC16D_BANK_DRIFT')
        need(len(self.probe['value']['global_utility'])==len(self.bank),'SC16D_BANK_WIDTH')
        for c in self.plan['survey']+self.plan['confirmation']:
            need(hashlib.sha256(c['prompt'].encode()).hexdigest()==c['prompt_sha256'],'SC16D_PROMPT_DRIFT')

def make_case(family, operands, provenance, *, policy=None):
    """A native question is created only from explicit typed, real operands.
    No inference of an enemy prior, payoff matrix, or mission value from a scalar.
    """
    decision=route(family,shadow=True,policy=policy)
    need(decision['status']=='SHADOW_ONLY','SC16D_UNADMITTED_FACULTY:'+family)
    p=dict(operands)
    if family=='object_reconstruction':
        # The input must actually be natural-language text. The optional gold
        # graph is an independent annotation, never extracted from head output.
        need(set(p)=={'prompt','expected'} and isinstance(p['prompt'],str) and bool(p['prompt'].strip()) and isinstance(p['expected'],dict),'SC16D_ANNOTATED_SEMANTIC_INPUT_REQUIRED')
        graph=p['expected'];nodes=graph.get('nodes');edges=graph.get('edges')
        need(isinstance(nodes,list) and isinstance(edges,list) and bool(nodes),'SC16D_SEMANTIC_GRAPH_REQUIRED')
        ids={n['id'] for n in nodes}
        need(len(ids)==len(nodes) and all(n.get('kind') and ('span' not in n or (len(n['span'])==2 and 0<=n['span'][0]<n['span'][1]<=len(p['prompt']))) for n in nodes) and all(e['src'] in ids and e['dst'] in ids and e.get('type') for e in edges),'SC16D_SEMANTIC_GRAPH_INVALID')
        h=hashlib.sha256(p['prompt'].encode()).hexdigest()
        return {'id':'transfer:'+h,'population':'semantic','family':family,'complexity':0,'prompt':p['prompt'],'prompt_sha256':h,'expected':graph,'kind':'graph','provenance':provenance,'route':decision}
    from tools import nanojev_ai15 as A
    P=A.pairs
    if family=='bayes_posterior':
        need(set(p)=={'prior','l_true','l_false'} and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in p.values()),'SC16D_EXPLICIT_PROBABILITIES_REQUIRED')
        need(p['prior']*p['l_true']+(1-p['prior'])*p['l_false']>0,'SC16D_IMPOSSIBLE_SIGNAL')
        prompt=P.render_original_scalar(family,p);expected=P.src.scalar_oracle(family,p)
    elif family=='arms_race':
        need(set(p)=={'U','row_actions','column_actions','rival_index'} and p['row_actions']==p['column_actions']==['Arm','Disarm'] and type(p['rival_index']) is int and p['rival_index'] in (0,1),'SC16D_EXPLICIT_ARMS_RACE_REQUIRED')
        U=p['U'];need(len(U)==2 and all(len(row)==2 and all(len(cell)==2 and all(type(v) in (int,float) and math.isfinite(v) for v in cell) for cell in row) for row in U),'SC16D_PAYOFF_MATRIX')
        prompt=P.render_original_matrix(family,p);j=p['rival_index'];expected=int(U[1][j][0]>U[0][j][0])
    elif family in ('captain_resource_assignment','captain_mission_commitment','captain_tactical_time_step'):
        spec=P.ext.EXTRA_SCALARS[family]
        need(set(p)==set(spec['base']) and all(type(v) in (int,float) and math.isfinite(v) for v in p.values()) and P.ext.domain_ok(family,p),'SC16D_OPERAND_DOMAIN')
        prompt=spec['prompt'].format(**{k:P.number(v) for k,v in p.items()});expected=P.extension_oracle(family,p)
    else: raise ValueError('SC16D_TYPED_MAPPING_UNAVAILABLE:'+family)
    h=hashlib.sha256(prompt.encode()).hexdigest()
    return {'id':'transfer:'+h,'population':'game','family':family,'complexity':0,'prompt':prompt,'prompt_sha256':h,'expected':str(float(expected)),'kind':'scalar','provenance':provenance,'operands':p,'route':decision}

def dispatch(family, operands, provenance, *, shadow=False, policy=None):
    """Application-facing dispatch. Unsupported work remains with its caller's
    deterministic authority. Native operands and source provenance are required.
    Shadow requests return the native case for capture; they cannot change value.
    """
    r=route(family,shadow=shadow,policy=policy)
    if r['status']=='ABSTAIN':return r
    if family=='object_reconstruction':
        # Structured game state must not be converted to text just to call a head.
        if not shadow or not isinstance(operands,dict) or set(operands)!={'prompt','expected'}:
            return dict(r,status='ABSTAIN',reason='requires an annotated native semantic transfer; no structured-game substitution')
        return dict(r,deterministic_value=None,shadow_case=make_case(family,operands,provenance,policy=policy))
    c=make_case(family,operands,provenance,policy=policy)
    return dict(r,deterministic_value=float(c['expected']),shadow_case=c if shadow else None)


def campaign_cases(archive,policy):
    """Recover real, observed accounting tasks; other faculty transfers abstain
    until native observations supply their required operands. Never infer a
    hidden probability or invent payoffs from an archived strategic score.
    """
    with zipfile.ZipFile(archive) as z:
        names=[n for n in z.namelist() if re.search(r'checkpoints[/\\]step-\d+\.json$',n)]
        names.sort();initial=[n for n in z.namelist() if re.search(r'worlds[/\\][^/\\]+[/\\]initial\.json$',n)]
        need(len(initial)==1 and names,'SC16D_ARCHIVE_LAYOUT')
        def payload(n):
            e=json.loads(z.read(n));need(RP.digest(e['payload'])==e['hash'],'SC16D_CHECKPOINT_HASH:'+n);return e['payload']
        prev=payload(initial[0])['state'];out=[];audit=Counter();seen=set();byrole=Counter()
        for n in names:
            p=payload(n);state=p['state'];d=p.get('decision')
            if d:
                actor=d['actor'];role=prev['actors'][actor]['role'];a=prev['actors'][actor]['credits'];b=state['actors'][actor]['credits']
                audit['institutional_decisions']+=1
                # Only observed positive net debits are valid assignment tasks.
                if type(a) is int and type(b) is int and a>b>=0:
                    audit['observed_positive_debits']+=1
                    r=dispatch('captain_resource_assignment',{'remaining_resources':a,'assigned_resources':a-b},{'step':p['step'],'actor':actor,'role':role,'action':d['selected'],'scope':'observed net debit, not counterfactual strategic preference'},policy=policy,shadow=True)
                    c=r['shadow_case']
                    if c['prompt_sha256'] not in seen and byrole[role]<2:
                        need(float(c['expected'])==b,'SC16D_LEDGER_PARITY');out.append(c);seen.add(c['prompt_sha256']);byrole[role]+=1
                audit['enemy_intent_abstain_no_calibrated_likelihoods']+=int(role=='intelligence')
                audit['arms_race_abstain_no_explicit_payoffs_and_rival_action']+=int(role=='military')
            prev=state
        return out,dict(audit)

def prepare(e,archive=None,include_semantic=False,requests=None):
    held=[]
    for c in e.plan['confirmation']:
        r=route(c['family'],shadow=True,policy=e.policy)
        if r['status']!='SHADOW_ONLY' or c['population']=='math' or (r['head']=='semantic' and not include_semantic):continue
        held.append(dict(c,route=r,provenance={'scope':'original AI16 holdout; parity, not new validation'}))
    transfer,audit=campaign_cases(archive,e.policy) if archive else ([],{})
    if requests is not None:
        need(isinstance(requests,list) and len(requests)<=32,'SC16D_REQUEST_LIMIT')
        for request in requests:
            need(set(request)=={'family','operands','provenance'} and isinstance(request['provenance'],dict) and bool(request['provenance'].get('scope')),'SC16D_REQUEST_PROVENANCE_REQUIRED')
            r=dispatch(request['family'],request['operands'],request['provenance'],shadow=True,policy=e.policy)
            if r['status']=='ABSTAIN':audit['typed_request_abstentions']=audit.get('typed_request_abstentions',0)+1;continue
            c=r['shadow_case']
            if c['population']=='semantic' and not include_semantic:raise ValueError('SC16D_SEMANTIC_OPT_IN_REQUIRED')
            transfer.append(c)
    historical={c['prompt_sha256'] for c in e.plan['survey']+e.plan['confirmation']}
    # Training/survey overlaps are not transfer evidence.
    transfer=list({c['prompt_sha256']:c for c in reversed(transfer) if c['prompt_sha256'] not in historical}.values())[::-1]
    return {'schema':'sc16d.faculty-dispatch.v1','authority':'mathematics only; all neural output shadow','policy_sha256':sha(POLICY),'archive_sha256':sha(archive) if archive else None,'audit':audit,'holdout':held,'transfer':transfer,'max_requested_wide_predictions':sum(c['route']['head']=='wide' for c in held+transfer),'max_requested_semantic_predictions':sum(c['route']['head']=='semantic' for c in held+transfer),'max_requested_feature_reads':sum(c['route']['method']=='nearest' for c in held+transfer)}

def lineage(actual,expected):
    # Preserve exact source identity; execution device/torch are recorded, not
    # treated as a different trained checkpoint. Path may not be relocated silently.
    need({k:v for k,v in actual.items() if k not in ('device','torch')}=={k:v for k,v in expected.items() if k not in ('device','torch')},'SC16D_NATIVE_LINEAGE_DRIFT')

def capture(e,plan,a):
    from tools import nanojev_ai15 as A, nanojev_ai15_native as N, nanojev_ai16 as F
    cases=plan['holdout']+plan['transfer'];addresses={};features={};rows=[]
    nearest=[c for c in cases if c['route']['method']=='nearest']
    if nearest:
        with N.open_vocab(a) as vocab:
            lineage(vocab.identity,e.probe['key']['feature_identity']['model'])
            for c in nearest:features[c['id']]=F.feature(vocab,c['prompt'])
        del vocab;N.release()
        picks,_=F.resolve_features(e.probe['value'],[features[c['id']] for c in nearest])
        addresses=dict(zip((c['id'] for c in nearest),picks['nearest']))
        for c in nearest:
            if c['provenance']['scope']=='original AI16 holdout; parity, not new validation':
                need(addresses[c['id']]==e.nearest_holdout[c['id']],'SC16D_HOLDOUT_ADDRESS_PARITY:'+c['id'])
    for head in ('wide','semantic'):
        selected=[c for c in cases if c['route']['head']==head]
        if not selected:continue
        with getattr(N,'open_'+head)(a,e.plan) as adapter:
            lineage(adapter.identity,e.report['head_identities'][head])
            tok=adapter.tok if hasattr(adapter,'tok') else adapter.models[4]
            need(all(not set(tok.all_special_ids).intersection(x['ids']) and all(0<=i<len(tok) for i in x['ids']) for x in e.bank),'SC16D_TOKEN_BANK_DRIFT')
            for c in selected:
                entry=e.bank[addresses.get(c['id'],0)]
                prediction=adapter.predict(A.public(c),entry['ids'],entry['side'])[head]
                score=A.score(c,prediction,head)
                rows.append({'id':c['id'],'family':c['family'],'head':head,'provenance':c['provenance'],'method':c['route']['method'],'address':entry['address'],'address_index':entry['index'],'prediction':prediction,'expected':c['expected'],'score':score,'authority':'SHADOW_ONLY'})
                print('SC16D',c['family'],c['id'],entry['index'],flush=True)
        del adapter;N.release()
    # No aggregate can promote a faculty to operational authority.
    groups={}
    for r in rows:
        k=(r['family'],r['provenance']['scope']);groups.setdefault(k,[]).append(r)
    summary=[{'family':k[0],'scope':k[1],'n':len(v),'correct':sum(bool(r['score']['correct']) for r in v),'within_5pct':sum(bool(r['score'].get('within_5pct')) for r in v),'mean_utility':sum(F.utility(r['score'],r['head']) for r in v)/len(v)} for k,v in groups.items()]
    return {'schema':'sc16d.shadow-report.v1','authority':'SHADOW_ONLY','records':rows,'summary':summary,'feature_reads':len(features),'requested_predictions':len(rows),'note':'native loader parity calls additional; no strategic authorization'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--archive',type=Path);p.add_argument('--evidence-dir',type=Path);p.add_argument('--requests',type=Path,help='Optional <=32 typed, independently sourced transfer requests');p.add_argument('--run',action='store_true');p.add_argument('--include-semantic',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--gamer-run',type=Path);p.add_argument('--semantic-root',type=Path);a=p.parse_args(argv)
    need(not a.root.exists() or not any(a.root.iterdir()),'OUTPUT_NOT_EMPTY');e=Evidence(a.evidence_dir);plan=prepare(e,a.archive,a.include_semantic,read(a.requests) if a.requests else None);a.root.mkdir(parents=True,exist_ok=True);save(a.root/'plan.json',plan)
    print('SC16D',json.dumps({k:v for k,v in plan.items() if k not in ('holdout','transfer')}),flush=True)
    if not a.run:return 0
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    a.gamer_run=a.gamer_run or Path(e.report['head_identities']['wide']['run']);a.semantic_root=a.semantic_root or Path(e.report['head_identities']['semantic']['root'])
    report=capture(e,plan,a);save(a.root/'report.json',report);print('SC16D',json.dumps({k:v for k,v in report.items() if k!='records'}),flush=True);return 0

if __name__=='__main__':raise SystemExit(main())
