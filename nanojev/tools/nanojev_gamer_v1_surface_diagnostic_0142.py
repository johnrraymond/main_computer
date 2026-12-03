"""Unified G12-0142 surface diagnostic. Run from nanojev: python -m tools.nanojev_gamer_v1_surface_diagnostic_0142 run --device cuda.
All new writes are under runtime/reports/gamer-v1/g1-g2-surface-diagnostic-0142.
"""
from __future__ import annotations
import argparse, importlib.util, os, sys, time, traceback
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from . import nanojev_surface_diagnostic_math_0142 as N
from . import nanojev_surface_diagnostic_live_0142 as L

BASE=Path(__file__).resolve().parents[2]/'runtime'/'reports'/'gamer-v1'
NAME='g1-g2-surface-diagnostic-0142'
SCHEMA='nanojev.g12.surface-diagnostic.0142.v1'


def parse(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','run','selftest'));p.add_argument('--root',type=Path,default=BASE);p.add_argument('--source-report',type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--parents',nargs='+',choices=N.PARENTS,default=list(N.PARENTS));p.add_argument('--parent-checkpoint',action='append',default=[],metavar='STEP=PATH');p.add_argument('--require-historical',action='store_true');p.add_argument('--thinking-report',type=Path);p.add_argument('--seed',type=int,default=1422026);p.add_argument('--batch',type=int,default=2);p.add_argument('--threads',type=int,default=2);p.add_argument('--max-probes',type=int,default=10);p.add_argument('--transport-probes',type=int,default=6);p.add_argument('--probe-tolerance',type=float,default=.12);p.add_argument('--radius',type=float,default=.0005);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--generation-budget',type=int,default=24);p.add_argument('--thinking-budget',type=int,default=128);p.add_argument('--thinking-cases-per-family',type=int,default=2);p.add_argument('--head-width',type=int,default=64);p.add_argument('--min-free-mib',type=int,default=5300);p.add_argument('--fit-per-family',type=int,default=4);p.add_argument('--dev-per-family',type=int,default=2);p.add_argument('--test-per-family',type=int,default=4);p.add_argument('--retry-failed',action='store_true',help='Retry an infrastructure-failed parent in the same run; verified completed product journals are reused.');a=p.parse_args(argv)
    if not(9<=a.max_probes<=24 and 4<=a.transport_probes<=a.max_probes and 0<a.probe_tolerance<1 and 0<a.radius<=.005 and 0<a.max_kl<=.1 and 1<=a.threads<=8 and 1<=a.batch<=4 and a.min_free_mib>=5000 and 16<=a.head_width<=256 and 8<=a.generation_budget<=128 and 64<=a.thinking_budget<=768 and 2<=a.fit_per_family<=16 and 2<=a.dev_per_family<=8 and 2<=a.test_per_family<=16 and 1<=a.thinking_cases_per_family<=a.test_per_family and len(set(a.parents))==len(a.parents) and a.seed>=0):p.error('invalid diagnostic limits')
    a.root=a.root.resolve();a.source_report=(a.source_report or a.root/'g1-g2-wobble-causality-0141'/'result.json').resolve();a.thinking_report=(a.thinking_report or a.root.parent/'nanojev_thinking_substrate_bakeoff'/'801a0badacf1400497d2b8efec5b686c'/'report.json').resolve();return a


def source_inventory():
    out={}
    names=['nanojev_gamer_v1_live_inverse_rewrite_0129','nanojev_gamer_v1_controlled_rewrite_0132','nanojev_gamer_v1_recovery_continuation_0134','nanojev_gamer_v1_compensatory_rewrite_0124','nanojev_gamer_v1_correction_atlas_0126','nanojev_gamer_v1_wobble_causality_0141','nanojev_thinking_campaign','nanojev_thinking_substrate_bakeoff','nanojev_thinking_block_smoke']
    for name in names:
        p=Path(__file__).with_name(name+'.py');out[name]={'path':str(p),'sha256':N.sha(p) if p.is_file() else None}
    return out


def make_plan(a):
    report=N.validate_report(N.read(a.source_report));rows=L.deck(a.seed,(a.fit_per_family,a.dev_per_family,a.test_per_family));paths=L.parent_paths(a.root,a.source_report.parent,report)
    for item in a.parent_checkpoint:
        step,sep,path=item.partition('=');N.require(sep and step in N.PARENTS and path,'INVALID_PARENT_OVERRIDE');paths[step]['path']=str(Path(path).resolve());N.require(Path(path).is_file(),'EXPLICIT_PARENT_CHECKPOINT_MISSING')
    sources=source_inventory();known_source=report['parents']['112']['parent_receipt']['source'];sources['nanojev_gamer_v1_wobble_causality_0141']['historical_receipt_sha256']=known_source;sources['nanojev_gamer_v1_wobble_causality_0141']['matches_historical_receipt']=sources['nanojev_gamer_v1_wobble_causality_0141']['sha256']==known_source
    # Input identity includes the files that affect the actual live coordinate and head construction.
    target=a.root/'g1-g2-perturbation-recovery-0133'/'target-measurements.json';receipts={}
    for f in [a.root/'g1-g2-backbone-competence-0120'/'model-receipt.json',a.root/'g1-g2-compensatory-rewrite-0124'/'identity.json',target,a.thinking_report]:receipts[str(f)]=N.sha(f) if f.is_file() else None
    cfg={k:(str(v) if isinstance(v,Path) else v) for k,v in vars(a).items() if k not in ('command','retry_failed')};ident={'schema':SCHEMA,'source_report_digest':N.digest(report),'source_identity':report['identity'],'source_file_sha256':N.sha(a.source_report),'config':cfg,'sources':sources,'input_receipts':receipts,'parent_checkpoints':paths,'deck_digest':N.digest(rows),'code_sha256':{Path(x).name:N.sha(x) for x in (__file__,L.__file__,N.__file__)},'research_only':True,'confirmation_unused':True}
    run_id=N.digest(ident)[:24];out=a.root/NAME/run_id;return report,rows,paths,ident,out


def ensure_lock(out,ident,rows):
    out.mkdir(parents=True,exist_ok=True);p=out/'identity.json';d=out/'deck.json'
    if p.exists():N.require(N.read(p)==ident,'RUN_IDENTITY_DRIFT')
    else:N.atomic(p,ident)
    if d.exists():N.require(N.read(d)==rows,'DECK_LOCK_DRIFT')
    else:N.atomic(d,rows)


def selftest():
    import numpy as np
    rng=np.random.default_rng(142);J=rng.normal(size=(12,5));K=J@J.T;U,_=np.linalg.qr(rng.normal(size=(12,8)));Y=K@U;r=rng.normal(size=12)
    W,A,geo=N.basis(U,Y);N.require(geo['rank']==5,'SELFTEST_RANK');N.require(N.rel(A@A.T,K)<1e-8,'SELFTEST_KERNEL');u,p,meta=N.solve(U,Y,r,.05);N.require(N.rel(K@u,p)<1e-9 and np.linalg.norm(J.T@u)<=.05000001,'SELFTEST_TRUST');Z=N.secant_response(Y,U,u,p);N.require(N.rel(Z,Y)<1e-8,'SELFTEST_SECANT');N.require(N.response_features(U,Y,[f'case:{i}' for i in range(12)])['geometry']['rank']==5,'SELFTEST_GROUP')
    row=N.streamed_analysis('x',U.shape[1],U,Y);N.require(row['column_sha256']==N.digest([U.tolist(),Y.tolist()]),'SELFTEST_STREAM')
    x=rng.normal(size=(30,2));y=3*x[:,0]-2*x[:,1];q=N.ridge_head(x[:18],y[:18],x[18:24],y[18:24],x[24:],y[24:]);N.require(q['test_rmse']<.15,'SELFTEST_HEAD')
    rows=L.deck(142);N.require(len(set(r['id'] for r in rows))==len(rows),'SELFTEST_DECK');L.emit('SELFTEST',{'status':'PASS','scope':'numerical kernel, rank, trust, secant, stream, held-out head and deck; not Qwen/CUDA acceptance'});return 0


def main(argv=None):
    a=parse(argv)
    if a.command=='selftest':return selftest()
    report,rows,paths,ident,out=make_plan(a);ensure_lock(out,ident,rows)
    # Exclusive lock for live process. Audit only writes its own atomic receipt.
    off=N.offline(report,a.source_report.parent);N.atomic(out/'offline.json',off);L.emit('OFFLINE',{'report':str(out/'offline.json'),**off['summary']})
    plan={'schema':SCHEMA,'identity':N.digest(ident),'status':'AUDIT_COMPLETE' if a.command=='audit' else 'RUNNING','historical_report':str(a.source_report),'offline_report':str(out/'offline.json'),'parent_inventory':paths,'stage_plan':N.STAGES,'parent_results':{},'production_modified':False,'confirmation_accessed':False,'certification':False,'limits':{'max_parent_products':a.max_probes,'max_transport_products':a.transport_probes,'additional_vjps_for_guarded_trials':True,'no_checkpoint_writes':True,'no_active_training_control':True},'sources':ident['sources']}
    if a.command=='audit':
        plan['stage_status']={k:'OFFLINE_EVIDENCE_AVAILABLE_LIVE_NOT_RUN' if k in 'ABCDEFG' else 'LIVE_NOT_RUN' for k in N.STAGES};N.atomic(out/'audit.json',plan);L.emit('AUDIT_COMPLETE',{'report':str(out/'audit.json'),'next':'run --device cuda','parents_available':[p for p in a.parents if paths[p]['path']]});return 0
    lock=out/'run.lock';fd=None
    try:
        fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.write(fd,str(os.getpid()).encode());os.close(fd);fd=None
    except FileExistsError:
        raise RuntimeError('RUN_LOCK_EXISTS: inspect process ID in '+str(lock)+'; remove only if that process has exited')
    started=time.perf_counter()
    def save():N.atomic(out/'report.json',plan)
    save()
    try:
        remaining=[]
        for p in a.parents:
            folder=out/'parents'/p;rec=folder/'result.json';receipt=folder/'result.receipt.json'
            if rec.exists() and receipt.exists():
                rr=N.read(receipt);N.require(rr['run_identity']==plan['identity'] and rr['sha256']==N.sha(rec),'PARENT_RESULT_DRIFT');r=N.read(rec);N.require(r['parent_state_sha256']==paths[p]['expected_state_sha256'] and r.get('parent_restored'),'PARENT_RESULT_SCOPE_DRIFT');plan['parent_results'][p]=r;L.emit('REUSED_PARENT',{'parent':p,'status':r['status']});continue
            if not paths[p]['path']:
                plan['parent_results'][p]={'status':'BLOCKED_PARENT_CHECKPOINT_MISSING','expected_sha256':paths[p]['expected_sha256'],'stages':{k:{'status':'BLOCKED','reason':'retained checkpoint missing'} for k in N.STAGES}};continue
            if (folder/'failure.json').exists() and not a.retry_failed:
                plan['parent_results'][p]=N.read(folder/'failure.json');continue
            remaining.append(p)
        save()
        if remaining:
            try:model,tok,mr=L.load_model(a,a.root);plan['model_receipt']=mr
            except Exception as e:
                for p in remaining:plan['parent_results'][p]={'status':'BLOCKED_MODEL_SETUP','reason':str(e),'stages':{k:{'status':'BLOCKED','reason':str(e)} for k in N.STAGES}}
                remaining=[];plan['model_setup_error']=traceback.format_exc(limit=8);save()
        if remaining:
            hist=None
            try:hist=L.historical_surface(a,a.root,model,tok);plan['historical_surface']=hist['metadata']
            except Exception as e:
                plan['historical_surface']={'status':'BLOCKED_ORIGINAL_COORDINATES','reason':str(e),'scope':'fresh fit surface used only if historical reconstruction not required'};L.emit('HISTORICAL_BLOCKER',plan['historical_surface']);L.release(a.device)
            thinking=L.load_thinking(a,a.root);plan['thinking_reference']=thinking[1];save()
            # Windows safe: only the parent owns GPU/model; child receives numerical arrays.
            import multiprocessing as mp
            with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context('spawn')) as pool:
                for p in remaining:
                    folder=out/'parents'/p;folder.mkdir(parents=True,exist_ok=True);L.emit('PARENT_BEGIN',{'parent':p,'path':paths[p]['path']})
                    try:
                        r=L.parent_campaign(a,model,tok,rows,report,p,paths[p],hist,thinking,folder,pool);N.atomic(folder/'result.json',r);N.atomic(folder/'result.receipt.json',{'run_identity':plan['identity'],'sha256':N.sha(folder/'result.json')});plan['parent_results'][p]=r
                        if (folder/'failure.json').exists():(folder/'failure.json').unlink()
                    except Exception as e:
                        partial=N.read(folder/'partial.json') if (folder/'partial.json').exists() else {};stages=partial.get('stages',{});stages={k:stages.get(k,{'status':'BLOCKED','reason':'earlier live stage failed'}) for k in N.STAGES};r={**partial,'parent':p,'status':'BLOCKED_LIVE_STAGE','reason':str(e),'traceback':traceback.format_exc(limit=12),'stages':stages,'production_modified':False};N.atomic(folder/'failure.json',r);plan['parent_results'][p]=r;L.emit('PARENT_BLOCKED',{'parent':p,'reason':str(e)})
                        # Do not repeatedly OOM a shared GPU. Keep evidence and exit gracefully.
                        L.release(a.device)
                        if 'out of memory' in str(e).lower() or 'PARENT_RESTORE_FAILED' in str(e):
                            for q in remaining[remaining.index(p)+1:]:plan['parent_results'][q]={'status':'BLOCKED_PRIOR_RESOURCE_OR_RESTORE_FAILURE','stages':{k:{'status':'BLOCKED','reason':'prior resource or restore failure'} for k in N.STAGES}}
                            save();break
                    save()
        # Per-stage measured counts distinguish historical absence from scientific negative findings.
        plan['coverage']={k:{'measured_parents':[p for p,r in plan['parent_results'].items() if r.get('stages',{}).get(k,{}).get('status','').startswith('MEASURED')],'other_parents':{p:r.get('stages',{}).get(k,{}).get('status','NOT_RUN') for p,r in plan['parent_results'].items() if not r.get('stages',{}).get(k,{}).get('status','').startswith('MEASURED')}} for k in N.STAGES}
        all_measured=all(len(v['measured_parents'])==len(a.parents) for v in plan['coverage'].values());any_measured=any(v['measured_parents'] for v in plan['coverage'].values());plan['status']='ALL_REQUESTED_DIAGNOSTICS_MEASURED' if all_measured else 'DIAGNOSTICS_MEASURED_WITH_BLOCKERS' if any_measured else 'BLOCKED_NO_LIVE_DIAGNOSTICS';plan['elapsed_seconds']=time.perf_counter()-started;save();L.emit('RESULT',{'status':plan['status'],'report':str(out/'report.json'),'coverage':{k:len(v['measured_parents']) for k,v in plan['coverage'].items()}});return 0 if any_measured else 2
    finally:
        if fd is not None:os.close(fd)
        if lock.exists():lock.unlink()

if __name__=='__main__':raise SystemExit(main())
