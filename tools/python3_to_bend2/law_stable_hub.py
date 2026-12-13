"""Consolidated Stable Hub governing laws and current-source native build.
All financial witnesses use isolated ledgers. No live deployment or real funds.
"""
from __future__ import annotations
import argparse
import ast
import json
import os
from pathlib import Path
import re
import sys
import traceback
from types import SimpleNamespace
import uuid
from . import proof_effects_lean as e, proof_adversarial_lean as adv
from .docker_guest import atomic_json

ROOT=e.ROOT
LEDGER=e.LEDGER
MODEL=Path(__file__).with_name('StableHubGoverningLaws.lean')
# Previous completed source is an emitter reference only. The new target is
# generated from the checked current source, never from this retained input.
HISTORICAL='runtime/reports/python3_to_bend2_b03d/1796367500673411743-3a5980ca'
OBLIGATIONS={
 'value':{'law':'Exact nonnegative value per account, obligation and denomination; immutable source and beneficiary provenance','evidence':'Existing source arithmetic, abstract history and new per-obligation/account laws','open':'Complete record-level global refinement including deposits, transfers, bridge and reconciliation'},
 'intention':{'law':'One key names one immutable authorization and selection; conflicting retries cause no effects','evidence':'New hold, charge and claim guards, finite implementation observations and mutants','open':'Legacy claim selector history, empty claims, other receipts and complete end-to-end authorization'},
 'settlement':{'law':'Only backed earnings can be claimed, batched and paid, at most once by the rightful beneficiary','evidence':'Existing economic/settlement laws, per-obligation lifecycle model','open':'Cross-ledger external finality and all batch/payment refinement'},
 'identity':{'law':'Only authenticated principal and current generation may change owned state','evidence':'Existing authority and fencing laws','open':'All request/worker/wallet identity acquisitions and concurrent generation histories'},
 'atomicity':{'law':'Rejection or aborted transaction produces no committed effects; retries cannot duplicate effects','evidence':'Existing optimistic fake FDB, crash/commit replay controls','open':'Live FDB, external effects, arbitrary concurrent schedules'},
 'privacy':{'law':'Private information only flows to authorized recipients','evidence':'Existing financial privacy regressions','open':'Formal noninterference of all externally observable responses and side channels'},
 'progress':{'law':'Every admitted obligation reaches an authorized terminal state given durable service availability and fair scheduling','evidence':'Lifecycle safety only','open':'Liveness, fair retry/recovery and availability assumptions'},
 'native':{'law':'Executable corresponds to current source and preserves law-relevant effects','evidence':'Current-source partition/ELF gates and existing native probes','open':'Universal compiler/partition/runtime refinement and live service endpoint acceptance'},
}

def reserve(l, **kw):
    args=dict(account_id='effect-account',wallet_address=e.WALLET,request_id='effect-one',session_id='effect-session',worker_id='effect-worker',run_id='effect-run',partition='effect-partition',selected_price={'amount':'2','unit':'credit'},requester_max_price={'amount':'2','unit':'credit'})
    args.update(kw);return l.create_hold(**args)

# Oracles independently require rejection and zero document mutation for a
# conflicting intent. Successful history observations check actual IDs/amounts.
def witnesses_for(m,root):
    rows=[]; U=e.UNIT
    changes={'wallet':{'wallet_address':adv.W},'run':{'run_id':'other-run'},'partition':{'partition':'other-partition'},'maximum':{'requester_max_price':{'amount':'3','unit':'credit'}}}
    for name,change in {'identical':{},**changes}.items():
        store,l=adv.fresh(m,root);h=reserve(l);before=store.load()
        try:r=reserve(l,**change);accepted=1;same=int(r==h)
        except m.StableHubWorkerSessionError:accepted=0;same=0
        e.observation(rows,'hold_'+name,[accepted,same,int(store.load()==before)],[int(name=='identical'),int(name=='identical'),1])
    for name,change in {'identical':{},**{k:v for k,v in changes.items() if k!='wallet'}}.items():
        store,l=adv.fresh(m,root);h=reserve(l);before=store.load()
        try:r=adv.spend(l,hold_id=h['hold_id'],**change);accepted=1
        except m.StableHubWorkerSessionError:accepted=0;r={}
        if name=='identical':
            c=r.get('charge',{});earn=r.get('worker_earning',{})
            e.observation(rows,'charge_identical',[accepted,int(c.get('hold_id')==h['hold_id']),int(c.get('run_id')==h['run_id']),int(c.get('partition')==h['partition']),int(c.get('requester_max_price')==h['requester_max_price']),int(c.get('worker_earning_id')==earn.get('earning_id')),int(c.get('charged_credit_wei','0')),int(earn.get('earned_credit_wei','0'))],[1,1,1,1,1,1,2*U,2*U])
        else:e.observation(rows,'charge_'+name,[accepted,int(store.load()==before)],[0,1])
    for name in ('run','partition','maximum'):
        store,l=adv.fresh(m,root);h=reserve(l);adv.spend(l,hold_id=h['hold_id'])
        d=store.load();field={'run':'run_id','partition':'partition','maximum':'requester_max_price'}[name];d['payout_holds'][h['hold_id']][field]=changes[name][field];store.save(d);before=store.load()
        e.observation(rows,'committed_hold_'+name,[adv.refused(m,lambda:adv.spend(l,hold_id=h['hold_id'])),int(store.load()==before)],[1,1])
    for mode in ('identical','different','subset','superset','order','implicit','implicit_to_explicit','explicit_to_implicit','duplicate','legacy_conflict','legacy_identical'):
        store,l=adv.fresh(m,root,amount=10)
        first=adv.spend(l)['worker_earning']['earning_id'];second=adv.spend(l,request_id='effect-two')['worker_earning']['earning_id'];third=adv.spend(l,request_id='effect-three')['worker_earning']['earning_id']
        selected=[first,second] if mode in ('subset','order','duplicate') else [first]
        if mode in ('implicit','implicit_to_explicit'):selected=[]
        claim=l.record_worker_claim(worker_id=adv.W,earning_ids=selected,idempotency_key='claim-intention')
        if mode.startswith('legacy'):
            d=store.load();record=d['worker_claims'][claim['claim_id']];record.pop('claim_intent_version');record.pop('requested_earning_ids');store.save(d);claim=record
        attempt={'identical':[first],'different':[second],'subset':[first],'superset':[first,second],'order':[second,first],'implicit':[],'implicit_to_explicit':[first,second,third],'explicit_to_implicit':[],'duplicate':[first,second,first],'legacy_conflict':[second],'legacy_identical':[first]}[mode]
        before=store.load()
        try:r=l.record_worker_claim(worker_id=adv.W,earning_ids=attempt,idempotency_key='claim-intention');accepted=1;same=int(r==claim)
        except m.StableHubWorkerSessionError:accepted=0;same=0
        ok=mode in ('identical','order','implicit','duplicate','legacy_identical')
        e.observation(rows,'claim_'+mode,[accepted,same,int(store.load()==before)],[int(ok),int(ok),1])
    # Record-level backing: two equal-valued charges must remain distinct by
    # request and beneficiary, even though an aggregate sum cannot detect swaps.
    store,l=adv.fresh(m,root,amount=10)
    a=adv.spend(l);b=adv.spend(l,request_id='effect-two',worker_id='other-worker',worker_account_id=e.WALLET)
    c=l.record_worker_claim(worker_id=adv.W,earning_ids=[a['worker_earning']['earning_id']],idempotency_key='claim-one')
    d=store.load();rows_by_id=d['worker_earnings'];ea=rows_by_id[a['worker_earning']['earning_id']];eb=rows_by_id[b['worker_earning']['earning_id']]
    e.observation(rows,'record_provenance',[int(ea['worker_id']==adv.W),int(eb['worker_id']==e.WALLET),int(ea['charge_id']==a['charge']['charge_id']),int(eb['charge_id']==b['charge']['charge_id']),int(ea['claim_status']=='claimed'),int(eb['claim_status']=='unclaimed'),int(c['claimed_credit_wei']),len(d['worker_claims'])],[1,1,1,1,1,1,2*U,1])
    return rows

MUTANTS={
 'hold_wallet':('existing.get("wallet_address") != normalize_address(wallet_address)','False'),
 'hold_run':('existing.get("run_id") != str(run_id)','False'),
 'hold_partition':('existing.get("partition") != str(partition)','False'),
 'hold_maximum':('existing.get("requester_max_price") != dict(maximum or {})','False'),
 'charge_run':('reservation.get("run_id") != str(run_id)','False'),
 'charge_partition':('reservation.get("partition") != str(partition)','False'),
 'charge_maximum':('reservation.get("requester_max_price") != dict(max_price or {})','False'),
 'committed_run':('committed_hold.get("run_id") != str(run_id)','False'),
 'committed_partition':('committed_hold.get("partition") != str(partition)','False'),
 'committed_maximum':('committed_hold.get("requester_max_price") != dict(max_price or {})','False'),
 'claim_selector':('claim.get("requested_earning_ids") != requested_ids','False'),
 'claim_legacy_selector':('elif requested_ids and requested_ids != sorted(set(claim.get("earning_ids") or [])):','elif False:'),
}

def witnesses(root):
    source=(root/LEDGER).read_text(encoding='utf-8-sig')
    with e.loaded(LEDGER,source,root) as m:rows=witnesses_for(m,root)
    controls={}
    for name,(old,new) in MUTANTS.items():
        if source.count(old)!=1:raise ValueError(f'{name}: source anchor drift ({source.count(old)})')
        altered=source.replace(old,new,1)
        with e.loaded(LEDGER,altered,root) as m:trial=witnesses_for(m,root)
        if [(x['name'],x['expected']) for x in rows]!=[(x['name'],x['expected']) for x in trial]:raise ValueError('oracle drift: '+name)
        bad=[x for x,base in zip(trial,rows) if base['matches'] and not x['matches']]
        controls[name]={'status':'COUNTEREXAMPLE_OBSERVED' if bad else 'SURVIVED','counterexamples':bad,'mutation_sha256':e.sha(altered.encode())}
    return rows,controls

def new_laws(root,folder,source_only,timeout):
    folder.mkdir(parents=True,exist_ok=False)
    rows,controls=witnesses(root)
    model=folder/MODEL.name;model.write_bytes(MODEL.read_bytes())
    names=['StableHubGoverningLaws.'+n for n in re.findall(r'^theorem (\w+)',model.read_text(),re.M)]
    text,wn=e.witness_book({'financial_intention':rows},controls);w=folder/'Witnesses.lean';w.write_text(text,encoding='utf8')
    ok=all(x['matches'] for x in rows) and all(x['status']=='COUNTEREXAMPLE_OBSERVED' for x in controls.values())
    r={'status':'FAILED','observations':rows,'mutations':controls,'source_sha256':e.sha((root/LEDGER).read_bytes()),'theorems':names,'obligations':OBLIGATIONS,'production_promotion':False}
    for x in rows:
        if not x['matches']:print('LAW_STABLE_HUB VIOLATION',json.dumps(x),flush=True)
    for k,c in controls.items():
        if c['status']!='COUNTEREXAMPLE_OBSERVED':print('LAW_STABLE_HUB MUTANT_SURVIVED',k,flush=True)
    if not source_only:
        for k,p,ns in [('model_kernel',model,names),('witness_kernel',w,wn)]:
            r[k]=e.kernel(p,ns,timeout);ok &= r[k]['status']=='KERNEL_OK'
            if r[k]['status']!='KERNEL_OK':print('LAW_STABLE_HUB KERNEL_FAILURE',k,p.with_suffix('.stdout.txt').read_text(),p.with_suffix('.stderr.txt').read_text(),flush=True)
    r['status']=('SOURCE_ONLY_PREPARED' if source_only else 'SCOPED_LAWS_PASS') if ok else 'FAILED'
    atomic_json(folder/'report.json',r);print('LAW_STABLE_HUB NEW_LAWS',json.dumps({'status':r['status'],'observations':len(rows),'detected_mutants':sum(c['status']=='COUNTEREXAMPLE_OBSERVED' for c in controls.values()),'theorems':len(names),'report':str(folder/'report.json')}),flush=True);return r

def run(root,folder,args):
    from . import b03d_compile, proof_stable_hub, b03_acceptance, b03v9_certify_and_build as v9
    root=Path(root).resolve();folder.mkdir(parents=True,exist_ok=False)
    r={'schema':'py2bend.law-stable-hub.v1','service':'stable-hub','entry':'main_computer/stable_hub.py','status':'INCOMPLETE','production_promotion':False,'law_sufficiency':'NOT_ESTABLISHED','whole_service_proof':'NOT_ESTABLISHED','obligations':OBLIGATIONS,'stages':{},'blockers':[]}
    def save():atomic_json(folder/'report.json',r)
    def stage(name,expected,fn):
        print('LAW_STABLE_HUB BEGIN',name,flush=True)
        try:row=fn()
        except Exception as exc:row={'status':'ERROR','diagnostic':str(exc),'traceback':traceback.format_exc()}
        r['stages'][name]=row
        if row.get('status')!=expected:
            r['blockers'].append(name);print('LAW_STABLE_HUB BLOCKER',json.dumps({'stage':name,'expected':expected,'observed':row.get('status'),'diagnostic':row.get('diagnostic'),'detail':row.get('traceback'),'report':str(folder/'report.json')}),flush=True)
        save();print('LAW_STABLE_HUB END',name,row.get('status'),flush=True);return row
    # Source proof inventory also validates the changed, reviewed context pins.
    def inventory():
        _,_,_,meta=proof_stable_hub.inventory(root);return {'status':'PASS','proof_provenance':meta,'adversarial_census':adv.inventory(root)}
    inv=stage('inventory','PASS',inventory)
    pins=set(inv.get('proof_provenance',{}).get('input_sha256',{}))|set(adv.sources(root))|set(e.FIXTURES)|{LEDGER}
    pins|={p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir() if p.is_file() and p.suffix in ('.py','.lean','.bend','.c','.h','.js')}
    before={rel:e.sha((root/rel).read_bytes()) for rel in sorted(pins)};r['input_sha256']=before;save()
    stage('new_laws','SOURCE_ONLY_PREPARED' if args.source_only else 'SCOPED_LAWS_PASS',lambda:new_laws(root,folder/'new_laws',args.source_only,args.timeout))
    if not args.new_laws_only and not r['blockers']:
        if args.proof_only or args.source_only:
            proof_args=SimpleNamespace(wsl=False,bend='bend',lean='auto',timeout=args.timeout,source_only=args.source_only,proof_only=True,skip_reference_tests=False,without_temporal=True)
            # Source-only B03 deliberately never reports verified proof success.
            stage('source_laws','B03_SCOPED_SOURCE_LAWS_VERIFIED' if not args.source_only else 'B03_INCOMPLETE',lambda:b03_acceptance.run(root,folder/'source_laws',proof_args))
            stage('adversarial','SOURCE_ONLY_PREPARED' if args.source_only else 'LEAN_ADVERSARIAL_LAWS_SCOPED_OK',lambda:adv.run(root,folder/'adversarial',args.source_only,args.timeout))
        else:
            target=root/'runtime/reports/python3_to_bend2_b03d'/('law-stable-hub-'+uuid.uuid4().hex[:16])
            stage('current_source','SERVICE_ENTRY_EMITTED_NOT_CERTIFIED',lambda:b03d_compile.run(root,target,source_only=True,without_temporal=True,timeout=args.timeout))
            if not r['blockers']:
                def native():
                    # Revalidate the known compact emitter on historical stock C,
                    # then build the newly emitted program with fresh B03V6
                    # proof/native gates. All reuse is per exact recipe.
                    code=v9.guest(SimpleNamespace(run=str(root/HISTORICAL),resume=None,target_run=str(target),components=3,part_seconds=600,validation_seconds=3600,budget_gib=16,max_declarations=2400,validate_only=False,partition_strategy=getattr(args,'partition_strategy','static'),partition_profile=getattr(args,'partition_profile',None)))
                    report=v9.v7.read(v9.ACTIVE);return {'status':report.get('status') if code==0 else 'FAILED','exit':code,'report_path':str(v9.ACTIVE),'details':report}
                stage('native',v9.FULL_GOOD,native)
    drift=[rel for rel,sha in before.items() if not (root/rel).is_file() or e.sha((root/rel).read_bytes())!=sha]
    r['source_integrity']='FAIL' if drift else 'PASS'
    if drift:r['blockers'].append('source_integrity');r['drift']=drift
    r['status']='BLOCKED' if r['blockers'] else ('SOURCE_ONLY_PREPARED' if args.source_only else 'LAW_STABLE_HUB_NEW_LAWS_PASS' if args.new_laws_only else 'LAW_STABLE_HUB_SCOPED_PROOFS_PASS' if args.proof_only else 'LAW_STABLE_HUB_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN')
    r['not_executed']=[x for x in ('source_laws','adversarial','current_source','native') if x not in r['stages']];save()
    print('LAW_STABLE_HUB SUMMARY',json.dumps({'status':r['status'],'blockers':r['blockers'],'not_executed':r['not_executed'],'report':str(folder/'report.json')}),flush=True);return r

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--timeout',type=int,default=600);p.add_argument('--new-laws-only',action='store_true');p.add_argument('--proof-only',action='store_true');p.add_argument('--source-only',action='store_true');p.add_argument('--partition-strategy',choices=('baseline','static','profile'),default='static');p.add_argument('--partition-profile',type=Path);a=p.parse_args(argv)
    if (a.partition_strategy=='profile')!=(a.partition_profile is not None):p.error('profile strategy requires --partition-profile, other strategies forbid it')
    if a.partition_profile is not None and (a.source_only or a.proof_only or a.new_laws_only):p.error('profile requires a full native build')
    if a.timeout<=0:p.error('positive timeout required')
    if not a.source_only and not (sys.platform=='linux' and os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1'):
        from . import docker_toolchain
        return docker_toolchain.main(['--memory','20g','--cpus','2','run','module','law_stable_hub',*(sys.argv[1:] if argv is None else argv)])
    folder=ROOT/'runtime/reports/law-stable-hub'/('run-'+uuid.uuid4().hex[:16]);r=run(ROOT,folder,a)
    return 0 if not r['blockers'] and not a.source_only else 2
if __name__=='__main__':raise SystemExit(main())
