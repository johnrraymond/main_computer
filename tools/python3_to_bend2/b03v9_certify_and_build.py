"""Paired native emitter certification on retained Stable Hub components, then
resume the B03V6 full ELF build with the verified experimental Bend emitter.
No production promotion; scoped differential evidence, not compiler proof.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from . import b03v7_bend_perf_smoke as v7
from . import b03v8_selective_emission as v8
from . import b03v9b_compact_dependencies as compact

ACTIVE=None
GOOD='PAIRED_BYTE_IDENTICAL_SCOPE_PASS'
FULL_GOOD='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'

def require(ok,why):
    if not ok:raise ValueError(why)

def receipt_hash(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def stock_recipe(p,stock,cc,objcopy,image):
    return {'source_sha256':p['source_sha256'],'asset_sha256':p['asset_sha256'],'bend':stock,'cc':cc,'localizer':objcopy,'part_id':p['id'],'image_id':image,'flags':['-std=c11','-O0','-fno-lto','-c']}

def matching_stock_c(old_manifest,new_manifest,expected):
    """Transfer a C oracle only for the identical component and asset recipe."""
    prior={p['id']:p for p in old_manifest['parts']}
    return {str(p['id']):expected[str(p['id'])] for p in new_manifest['parts']
            if str(p['id']) in expected and p['id'] in prior
            and p['source_sha256']==prior[p['id']]['source_sha256']
            and p['asset_sha256']==prior[p['id']]['asset_sha256']}


def stock_entries(run,manifest,stock,cc,objcopy,image):
    rows=[]
    for p in manifest['parts']:
        d=run/'full'/f'part{p["id"]:03}';b=d/'build.json'
        if not b.is_file():continue
        r=v7.read(b)
        if r.get('status')!='PASS' or r.get('recipe')!=stock_recipe(p,stock,cc,objcopy,image):continue
        for name,sha in {'program.bend':p['source_sha256'],**p['asset_sha256'],'program.c':r['c_sha256'],'part.o':r['object']['sha256']}.items():
            f=d/name
            require(f.resolve().is_relative_to(d.resolve()) and f.is_file() and v7.digest(f)==sha,'stock artifact integrity failure: '+str(f))
        st=r.get('stages',{}).get('BEND_TO_C',{})
        rows.append({'id':p['id'],'dir':d,'part':p,'seconds':st.get('elapsed_seconds',0),'rss_kib':st.get('max_rss_kib',0),'size':(d/'program.bend').stat().st_size,'c_sha256':r['c_sha256']})
    return rows

def choose(rows,anchor,anchor_seconds,anchor_size,count=3):
    # Larger by measured stock cost or input size, not just definition count.
    eligible=sorted((x for x in rows if x['id']!=anchor and (x['seconds']>anchor_seconds or x['size']>anchor_size)),key=lambda x:(x['seconds'],x['size'],x['id']))
    require(len(eligible)>=count,f'need {count} completed larger/more expensive stock components, found {len(eligible)}; retain more stock outputs before proceeding')
    # Span the observed cost distribution rather than choosing three near copies.
    return [eligible[round(i*(len(eligible)-1)/(count-1))] for i in range(count)]

def verify_v8(r,baseline_report,comp_sha,main_sha):
    require(r.get('schema')=='py2bend.b03v8.selective-emission.v1' and r.get('status') in ('BYTE_IDENTICAL_SCOPED_REDUCTION','BYTE_IDENTICAL_NO_WALL_TIME_SPEEDUP'),'completed V8 report required')
    require(v8.report_path(r['baseline'])==baseline_report,'V8 baseline mismatch')
    require(r.get('candidate_comp_sha256')==comp_sha and r.get('candidate_main_sha256')==main_sha,'candidate compiler source does not reproduce V8')
    require(r.get('probe_comparison',{}).get('byte_identical') is True and r.get('production_comparison',{}).get('byte_identical') is True and r.get('native',{}).get('status')=='PASS' and r.get('negative_pass') is True,'V8 control evidence incomplete')

def find_v8():
    candidates=sorted((v7.REPORTS/'python3_to_bend2_b03v8').glob('run-*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    return next((p for p in candidates if v7.read(p).get('status') in ('BYTE_IDENTICAL_SCOPED_REDUCTION','BYTE_IDENTICAL_NO_WALL_TIME_SPEEDUP')),None)

def last_pass(row):
    return next((x for x in reversed(row.get('profile',[])) if x['event']=='PASS_END'),{})

def stage_component(folder,cmd,entry,seconds,budget):
    folder.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='b03v9-pair-') as t:
        scratch=Path(t);p=entry['part'];src=entry['dir']
        assets={'program.bend':p['source_sha256'],**p['asset_sha256']}
        for name,sha in assets.items():
            require(Path(name).name==name,'unsupported companion path: '+name)
            shutil.copy2(src/name,scratch/name);require(v7.digest(scratch/name)==sha,'staged input drift: '+name)
        # Exactly the same relative input/output names as B03V6 build_object.
        row=v7.stage(folder,'BEND_TO_C',[*cmd,'program.bend','-o','program.c'],scratch,seconds,budget)
        if row['status']=='PASS' and (scratch/'program.c').is_file():
            shutil.copy2(scratch/'program.c',folder/'program.c');row['c_sha256']=v7.digest(folder/'program.c')
        else:row['status']='NO_C_OUTPUT' if row['status']=='PASS' else row['status']
        for name,sha in assets.items():require(v7.digest(scratch/name)==sha,'compiler altered input: '+name)
        v7.save(folder/'BEND_TO_C.json',row);return row

def paired(folder,entry,stock,optimized,seconds,budget,reverse=False):
    row={'part':entry['id'],'retained_stock_seconds':entry['seconds'],'source_bytes':entry['size'],'retained_c_sha256':entry['c_sha256'],'order':['selective','stock'] if reverse else ['stock','selective'],'status':'INCOMPLETE'}
    folder.mkdir(parents=True,exist_ok=False)
    def save():v7.save(folder/'pair.json',row)
    save()
    try:
        for arm in row['order']:
            r=stage_component(folder/arm,optimized if arm=='selective' else stock,entry,seconds,budget);row[arm]=r;save();require(r['status']=='PASS',f'part {entry["id"]} {arm} emission {r["status"]}')
        a,b=row['stock'],row['selective'];s=last_pass(a);t=last_pass(b)
        row['retained_comparison']=v8.compare(entry['dir']/'program.c',folder/'stock/program.c')
        row['candidate_comparison']=v8.compare(folder/'stock/program.c',folder/'selective/program.c')
        row['summary']=v8.profile(b,a);save()
        require(row['retained_comparison']['byte_identical'] and row['candidate_comparison']['byte_identical'],'generated C differs from stock for part '+str(entry['id']))
        require(s and t and s.get('facts_after')==t.get('facts_after'),'ownership fixed-point fact count mismatch')
        require(t.get('units_emitted',0)<=s.get('units_emitted',-1),'selective unit emissions increased')
        row['status']='PASS';save();print('B03V9 PAIR',json.dumps({'part':entry['id'],**row['summary'],'byte_identical':True,'report':str(folder/'pair.json')}),flush=True);return row
    except Exception as e:
        row.update(status='FAIL',diagnostic=str(e));save();print('B03V9 PAIR_FAILED',json.dumps(row,default=str),flush=True);raise

def retained_comparison(folder,entry,optimized,seconds,budget):
    """The stock C has already been built and verified by stock_entries.
    No fresh stock emission is necessary for a byte-equivalence witness.
    Historical timing is descriptive, not the controlled timing gate.
    """
    folder.mkdir(parents=True,exist_ok=False)
    row={'part':entry['id'],'status':'INCOMPLETE','reference_kind':'RETAINED_CERTIFIED_STOCK_C',
         'retained_stock_seconds':entry['seconds'],'retained_c_sha256':entry['c_sha256'],
         'source_sha256':entry['part']['source_sha256'],'asset_sha256':entry['part']['asset_sha256']}
    def save():v7.save(folder/'pair.json',row)
    save()
    try:
        reference=entry['dir']/'program.c'
        require(v7.digest(reference)==entry['c_sha256'],'retained stock C changed')
        b=stage_component(folder/'selective',optimized,entry,seconds,budget);row['selective']=b;save()
        require(b['status']=='PASS',f'part {entry["id"]} selective emission {b["status"]}')
        row['candidate_comparison']=v8.compare(reference,folder/'selective/program.c');save()
        require(row['candidate_comparison']['byte_identical'],'generated C differs from retained stock for part '+str(entry['id']))
        last=last_pass(b);require(last and last.get('facts_before') is not None and last.get('facts_before')==last.get('facts_after'),'selective ownership fixed point not established')
        row.update(status='PASS',summary={'part':entry['id'],'candidate_seconds':b['seconds'],
          'historical_stock_seconds':entry['seconds'],'historical_speedup':round(entry['seconds']/b['seconds'],3) if entry['seconds'] and b['seconds'] else None,
          'candidate_peak_rss_bytes':b['peak_rss_bytes'],'candidate_unit_emissions':last['units_emitted'],
          'facts_final':last['facts_after'],'byte_identical':True,'reference_kind':row['reference_kind'],
          'controlled_timing':False,'stock_fact_count_comparison':'NOT_MEASURED'})
        save();print('B03V9A RETAINED_COMPARISON',json.dumps(row['summary']),flush=True);return row
    except Exception as e:
        row.update(status='FAIL',diagnostic=str(e));save();print('B03V9A RETAINED_FAILED',json.dumps(row,default=str),flush=True);raise


def timing_control(rows,anchor,budget,seconds):
    # Prefer the already measured V7/V8 anchor. Never demand a stock rerun
    # whose historical resource cost already exceeds the experimental bounds.
    affordable=[x for x in rows if 0<x['seconds']<=min(seconds,180) and 0<x['rss_kib']*1024<=min(budget//2,6*2**30)]
    require(affordable,'no previously completed affordable stock timing control; full build withheld')
    return next((x for x in affordable if x['id']==anchor),min(affordable,key=lambda x:(x['seconds'],x['rss_kib'],x['id'])))


def prior_retained(entry,prior,identity,bp,v8p,source_sha):
    """Reuse only a completed, provenance-matched comparison, never a partial
    or failed stock arm. Prior V9 fresh pairs also qualify: their parent
    identifies the same verified V7/V8 source, plan and retained C.
    """
    for parent in prior:
        old=v7.read(parent)
        if old.get('schema')!='py2bend.b03v9-certify-build.v1' or old.get('source_sha256')!=source_sha or old.get('v7_report')!=str(bp) or old.get('v8_report')!=str(v8p):continue
        if old.get('validation_identity') not in (None,identity):continue
        selected=next((x for x in old.get('selection',[]) if x['id']==entry['id']),None)
        if not selected or selected.get('c_sha256')!=entry['c_sha256']:continue
        recorded=next((x for x in old.get('retained_pairs',[])+old.get('pairs',[]) if x.get('part')==entry['id'] and x.get('byte_identical') is True),None)
        if not recorded:continue
        folder=parent.parent/f'part{entry["id"]:03}';pp=folder/'pair.json';c=folder/'selective/program.c'
        if not pp.is_file() or not c.is_file():continue
        row=v7.read(pp);stage=row.get('selective',{});last=last_pass(stage)
        if row.get('status')!='PASS' or row.get('retained_c_sha256')!=entry['c_sha256'] or stage.get('status')!='PASS' or stage.get('c_sha256')!=entry['c_sha256'] or v7.digest(c)!=entry['c_sha256'] or not last or last.get('facts_before')!=last.get('facts_after'):continue
        if 'source_sha256' in row and (row['source_sha256']!=entry['part']['source_sha256'] or row['asset_sha256']!=entry['part']['asset_sha256']):continue
        # Earlier V9 pairs had a fresh stock comparison. Retain its on-disk
        # equality witness as well, rather than relying on a PASS label.
        if old.get('validation_identity') is None:
            stock=folder/'stock/program.c'
            if not stock.is_file() or v7.digest(stock)!=entry['c_sha256'] or row.get('stock',{}).get('status')!='PASS':continue
        summary={'part':entry['id'],'candidate_seconds':stage['seconds'],'historical_stock_seconds':entry['seconds'],
            'historical_speedup':round(entry['seconds']/stage['seconds'],3) if entry['seconds'] and stage['seconds'] else None,
            'candidate_peak_rss_bytes':stage['peak_rss_bytes'],'candidate_unit_emissions':last['units_emitted'],'facts_final':last['facts_after'],
            'byte_identical':True,'reference_kind':'REUSED_VERIFIED_COMPARISON','controlled_timing':False,
            'stock_fact_count_comparison':'NOT_REMEASURED','reused_from':str(pp)}
        print('B03V9A COMPARISON_REUSED',json.dumps(summary),flush=True);return summary
    return None


def parent_certificate(prior, identity, manifest, manifest_sha, bp, v8p, rows, caches):
    """Reuse existing completed V9A certificate only with its actual C witnesses.
    The parent identity is reconstructed from the unchanged V8 transformation.
    """
    by_id={x['id']:x for x in rows}
    for path in prior:
        report=v7.read(path)
        if report.get('validation_identity')!=identity or report.get('source_sha256')!=manifest['source_sha256']:continue
        if report.get('v7_report')!=str(bp) or report.get('v8_report')!=str(v8p):continue
        if not report.get('certification') or not report.get('full_build_report'):continue
        if v8.report_path(report['full_build_report']).parent not in caches:continue
        cert=v8.report_path(report['certification'])
        if not cert.is_file():continue
        record=v7.read(cert)
        require(record.get('status')==GOOD and record.get('identity')==identity and record.get('source_sha256')==manifest['source_sha256'] and record.get('manifest_sha256')==manifest_sha and record.get('production_promotion') is False,'prior V9A certification does not match exact tool/source/plan')
        require(record.get('pairs')==report.get('pairs') and record.get('retained_pairs')==report.get('retained_pairs') and record.get('summary')==report.get('validation_summary'),'prior certification/report disagreement')
        retained=record['retained_pairs'];pairs=record['pairs'];require(len(retained)>=3 and len({x['part'] for x in retained})==len(retained) and len(pairs)==2,'incomplete prior validation evidence')
        for x in retained:
            entry=by_id.get(x['part']);require(entry is not None,'prior reference missing')
            require(prior_retained(entry,prior,identity,bp,v8p,manifest['source_sha256']) is not None,'prior retained C witness missing or corrupt: '+str(x['part']))
        for name,x in zip(('timing-control','timing-control-reverse'),pairs):
            entry=by_id.get(x['part']);require(entry is not None,'prior timing reference missing')
            d=path.parent/name;w=v7.read(d/'pair.json');require(w.get('status')=='PASS' and w.get('part')==x['part'] and w.get('retained_c_sha256')==entry['c_sha256'],'prior paired evidence mismatch')
            for arm in ('stock','selective'):
                stage=w[arm];c=d/arm/'program.c';require(stage.get('status')=='PASS' and stage.get('c_sha256')==entry['c_sha256'] and v7.digest(c)==entry['c_sha256'],'prior paired C witness corrupted')
            st,sel=last_pass(w['stock']),last_pass(w['selective']);require(st and sel and st.get('facts_after')==sel.get('facts_after')==x['facts_final'],'prior paired ownership mismatch')
            require(w.get('summary')=={k:v for k,v in x.items() if k not in ('part','byte_identical')},'prior timing summary mismatch')
        require(sum(x['candidate_seconds'] for x in pairs)<sum(x['baseline_seconds'] for x in pairs) and sum(x['candidate_unit_emissions'] for x in pairs)<sum(x['baseline_unit_emissions'] for x in pairs),'prior performance gate failed')
        return cert,record
    raise ValueError('no matching completed V9A certification with retained C witnesses; preserve previous reports')


def failure_details(result):
    full=result.get('stages',{}).get('FULL_BINARY',{});status=full.get('status');rows=[]
    for part,row in full.get('parts',{}).items():
        if row.get('status')=='PASS':continue
        stages=row.get('stages',{});failed=next(((n,x) for n,x in stages.items() if x.get('status')!='PASS'),(None,{}));name,detail=failed
        rows.append({'part':part,'status':row.get('status'),'stage':name,'exit':detail.get('exit_code',row.get('actual_exit')),'seconds':detail.get('elapsed_seconds'),'peak_sampled_combined_bytes':detail.get('peak_sampled_combined_bytes'),'budget_bytes':detail.get('budget_bytes'),'diagnostic':row.get('diagnostic'),'stderr_path':row.get('stderr_path'),'stdout_path':row.get('stdout_path')})
    return rows or ([{'stage':'FULL_BINARY','status':status,'diagnostic':full.get('diagnostic'),'logs':full.get('logs')}] if status and status!='COMPLETE_ELF_BUILT_NOT_CERTIFIED' else [])


class Emitter:
    def __init__(self,command,identity,files,scratch,manifest,validation_report,expected_c,*,parent=None,parent_identity=None):
        self.command=tuple(map(str,command));self.identity=identity;self.files=files;self.scratch=scratch;self.manifest=manifest;self.validation_report=validation_report;self.expected_c=expected_c
        self.validation_sha=v7.digest(validation_report)
        self.parent=parent;self.parent_identity=parent_identity;self.parent_sha=v7.digest(parent) if parent is not None else None
    def accepts_prior(self,prev,stock_recipe):
        if self.parent is None:return False
        if prev.get('recipe')!={**stock_recipe,'native_emitter':self.parent_identity}:return False
        if prev.get('emitter_validation_report')!=str(self.parent):return False
        require(v7.digest(self.parent)==self.parent_sha,'prior certification changed')
        require(v7.read(self.parent).get('status')==GOOD,'prior certification is not passing')
        expected=self.expected_c.get(str(stock_recipe['part_id']))
        require(expected is None or prev.get('c_sha256')==expected,'prior object C differs from retained stock')
        return True
    def check_ready(self):
        require(v7.digest(self.validation_report)==self.validation_sha,'validation receipt changed')
        receipt=v7.read(self.validation_report)
        require(receipt['status']==GOOD,'validation receipt is not passing')
        if 'historical_certification' in receipt:
            historical=Path(receipt['historical_certification'])
            require(v7.digest(historical)==receipt['historical_certification_sha256'],'historical emitter certificate changed')
            require(v7.read(historical).get('status')==GOOD,'historical emitter controls are not passing')
        if self.parent is not None:require(v7.digest(self.parent)==self.parent_sha,'prior certification changed')
        for name,sha in self.files.items():require(v7.digest(self.scratch/name)==sha,'candidate tool changed: '+name)
    def check_plan(self,manifest):
        self.check_ready();require(manifest==self.manifest,'regenerated Stable Hub plan differs from validated retained plan')
    def check_output(self,p,c):
        actual=v7.digest(c);expected=self.expected_c.get(str(p['id']))
        print('B03V9 FULL_PART_C',json.dumps({'part':p['id'],'sha256':actual,'retained_stock_sha256':expected,'comparison':'IDENTICAL' if expected==actual else 'NO_STOCK_REFERENCE' if expected is None else 'MISMATCH','path':str(c)}),flush=True)
        require(expected is None or actual==expected,'full component C differs from validated stock reference: '+str(p['id']))

def matching_caches(manifest,first):
    base=v7.REPORTS/'python3_to_bend2_b03v6';runs=[]
    for p in base.glob('*/full/manifest.json'):
        if v7.read(p)!=manifest:continue
        root=p.parent.parent
        n=sum(1 for r in p.parent.glob('part*/build.json') if v7.read(r).get('status')=='PASS')
        runs.append((n,root))
    ordered=[x[1] for x in sorted(runs,key=lambda x:(-x[0],str(x[1])))]
    if first is not None:
        require(first in ordered,'requested resume is not the validated full plan: '+str(first));ordered.remove(first);ordered.insert(0,first)
    require(ordered,'no retained matching full plan');return ordered

def guest(a):
    global ACTIVE
    from . import b03v6_blocker_smoke as v6
    # Same native compiler environment as the original full build.
    for key in ('BENDTT','B03V8_TRACE_PATH','PY3_SERVICE_SOURCE_ROOT','B03V6_REFUSE_REPLY','LD_LIBRARY_PATH'):os.environ.pop(key,None)
    os.environ['BENDRTS']='';os.environ['BEND_NO_TELEMETRY']='1'
    out=v7.REPORTS/'python3_to_bend2_b03v9'/('run-'+uuid.uuid4().hex[:16]);out.mkdir(parents=True);ACTIVE=out/'report.json'
    r={'schema':'py2bend.b03v9-certify-build.v1','status':'INCOMPLETE','production_promotion':False,'scope':'prior paired certification retained, compact emitter revalidated against stock C; full ELF scoped gates, not universal compiler or service refinement','pairs':[],'retained_pairs':[],'validation_method':'compact-dependency-revalidation-v1'}
    def save():v7.save(ACTIVE,r)
    save();print('B03V9 REPORT',ACTIVE,flush=True)
    v8p=find_v8();require(v8p is not None,'completed B03V8 report unavailable');old=v7.read(v8p)
    bp,base,arm,anchor_src,probe,bad,base_c,probe_c,_=v8.baseline(old['baseline'])
    source_run=v8.report_path(base['input_run']);manifest=v7.read(source_run/'full/manifest.json')
    require(manifest.get('schema')=='py2bend.b03v6-partitions.v2' and manifest.get('abi')=='scheduler-mailbox-v1','unsupported retained plan')
    previous=v8.report_path(a.run)
    target_run=getattr(a,'target_run',None)
    # Historical-only V9 replay must reproduce its sealed baseline manifest.
    # Fresh targets use the normal planner, with the same policy passed to both
    # the emitter preflight and the actual V6 build.
    strategy=getattr(a,'partition_strategy',None) or (v6.affinity.DEFAULT_BUILD_STRATEGY if target_run is not None else 'baseline')
    profile=getattr(a,'partition_profile',None)
    require(strategy in v6.affinity.BUILD_STRATEGIES and (strategy=='profile')==(profile is not None),'invalid partition strategy/profile combination')
    require(target_run is not None or strategy=='baseline','historical-only V9 replay requires baseline partitioning')
    weights=None
    r['partition_strategy']=strategy;save()
    if target_run is None:
        raw,entry,verify=v6.split.retained(v6.ROOT,previous);verify()
    else:
        # Historical inputs authorize only the emitter comparison, not the
        # new application's source. Current source is checked separately below.
        historical=v7.read(previous/'report.json');entry=historical['actual_entry']
        require(historical.get('schema')=='py3-bend2.b03d-compile.v1' and historical.get('source_integrity')=='PASS' and entry.get('profile')=='STABLE_HUB_WITHOUT_TEMPORAL' and entry.get('entry_abi')=='service-none-return-v1','invalid historical source receipt')
        raw=(previous/'actual_hub/program.bend').read_bytes()
        require(hashlib.sha256(raw).hexdigest()==entry['bend_sha256'],'historical Bend artifact hash mismatch')
        target_run=v8.report_path(target_run)
        target_raw,target_entry,target_verify=v6.split.retained(v6.ROOT,target_run)
        target_verify()
        if profile is not None:weights=v6.affinity.load_weights(profile,target_raw.decode())
    require(v6.part.sha(raw.decode())==manifest['source_sha256'],'B03D source does not match V8 retained full plan')
    if target_run is None:
        v6.verify_plan(source_run/'full',raw.decode(),manifest)
    else:
        # The retained plan is only an emitter reference. The parent certificate
        # below binds its exact manifest hash; stock_entries and stage_component
        # independently check every retained input. Current target admission
        # still uses strict verify_plan and exact per-part cache recipes.
        v6.verify_historical_emitter_plan(source_run/'full',raw.decode(),manifest)
        r['historical_plan_scope']='REFERENCE_ONLY_ROOT_RUNTIME_AND_PINNED_V1_DRIVER_MAY_DIFFER'
        r['historical_manifest_sha256']=v7.digest(source_run/'full/manifest.json')
        save()
    receipt=v7.verify_effects(v7.CACHE,v7.enrolled(v7.CACHE));require(receipt['commit']==v8.COMMIT and receipt['files']==base['tool_source']['files'],'source enrollment changed since V7')
    stock=shutil.which('bend');cc='/usr/bin/clang-19';objcopy=shutil.which('objcopy');image=os.environ.get('PY2BEND_IMAGE_ID')
    require(stock and objcopy and image and v7.digest(Path(stock).resolve())==base['stock_sha256'],'stock compiler/image not established')
    caches=matching_caches(manifest,v8.report_path(a.resume) if a.resume else None)
    unique={}
    for cache in caches:
        for item in stock_entries(cache,manifest,base['stock_sha256'],v7.digest(cc),v7.digest(objcopy),image):
            old_item=unique.get(item['id'])
            require(old_item is None or old_item['c_sha256']==item['c_sha256'],'same stock recipe emitted different C: part '+str(item['id']))
            if old_item is None:unique[item['id']]=item
    rows=list(unique.values())
    chosen=choose(rows,int(base['selection']['part'][4:]),base['selection']['prior_seconds'],base['selection']['source_bytes'],a.components)
    r.update(v8_report=str(v8p),v7_report=str(bp),source_run=str(source_run),source_sha256=manifest['source_sha256'],full_parts=len(manifest['parts']),retained_stock_parts=len(rows),cache_runs=list(map(str,caches)),selection=[{k:x[k] for k in ('id','seconds','rss_kib','size','c_sha256')} for x in chosen]);save();print('B03V9 SELECTION',json.dumps(r['selection']),flush=True)
    budget=int(a.budget_gib*2**30);v7.DEADLINE=time.monotonic()+a.validation_seconds
    with tempfile.TemporaryDirectory(prefix='b03v9-tools-') as td:
        scratch=Path(td);bun=scratch/'bun';shutil.copyfile(v7.CACHE/'bun',bun);bun.chmod(0o700)
        require(subprocess.check_output([str(bun),'--version'],text=True).strip()=='1.3.14','Bun version mismatch')
        require(v7.digest(v7.CACHE/'bend2/comp.ts')==v8.COMP_SHA and v7.digest(v7.CACHE/'bend2/main.ts')==v8.MAIN_SHA,'pinned source mismatch')
        comp,main=v7.instrument((v7.CACHE/'bend2/comp.ts').read_text(encoding='utf8'),(v7.CACHE/'bend2/main.ts').read_text(encoding='utf8'),8192)
        sha=lambda s:hashlib.sha256(s.encode()).hexdigest()
        require(sha(comp)==arm['comp_sha256'] and sha(main)==arm['main_sha256'],'V7 stock instrumentation drift')
        warmup=old['warmup_passes'];legacy=v8.selective(comp,warmup);verify_v8(old,bp,sha(legacy),sha(main))
        # Reconstruct the exact prior compiler inventory without running it.
        original=scratch/'legacy';shutil.copytree(v7.CACHE/'bend2',original)
        (original/'comp.ts').write_text(legacy,encoding='utf8');(original/'main.ts').write_text(main,encoding='utf8')
        legacy_files={'bun':v7.digest(bun),**{'selective/'+p.relative_to(original).as_posix():v7.digest(p) for p in original.rglob('*') if p.is_file()}}
        legacy_identity={'schema':'py2bend.b03v9-emitter.v1','commit':receipt['commit'],'tool_inventory_sha256':receipt_hash(legacy_files),'comp_sha256':sha(legacy),'main_sha256':sha(main),'bun_sha256':legacy_files['bun'],'warmup_passes':warmup}
        prior=sorted((out.parent).glob('run-*/report.json'),key=lambda x:x.stat().st_mtime,reverse=True)
        prior=[x for x in prior if x!=ACTIVE]
        manifest_sha=v7.digest(source_run/'full/manifest.json')
        if target_run is not None:
            require(manifest_sha==r['historical_manifest_sha256'],'historical manifest changed during validation')
        parent,parent_record=parent_certificate(prior,legacy_identity,manifest,manifest_sha,bp,v8p,rows,caches)
        r['parent_certification']=str(parent);r['parent_certification_sha256']=v7.digest(parent);r['parent_identity']=legacy_identity;save()
        print('B03V9B PARENT_CERTIFICATION_REUSED',str(parent),flush=True)
        candidate=compact.compact(comp,warmup)
        for name,code in [('selective',candidate)]:
            dest=scratch/name;shutil.copytree(v7.CACHE/'bend2',dest)
            (dest/'comp.ts').write_text(code,encoding='utf8');(dest/'main.ts').write_text(main,encoding='utf8')
            for key,val in receipt['files'].items():
                if key in ('bun','bend2/comp.ts','bend2/main.ts'):continue
                require(v7.digest(dest/Path(key).relative_to('bend2'))==val,'checker/Base/Lean/effect drift: '+key)
        optimized=[bun,scratch/'selective/main.ts']
        # Keep the already certified scheduler and rejection controls fresh.
        e=v7.emit(out/'probe',optimized,probe,60,budget);r['probe']=e;save();require(e['status']=='PASS' and v8.compare(probe_c,out/'probe/program.c')['byte_identical'],'scheduler C differs from installed stock')
        n=v7.native(out/'probe',probe,60,budget,base['expected_probe']);r['native']=n;save();require(n['status']=='PASS','native scheduler differential failed')
        neg=v7.emit(out/'negative',optimized,bad,20,budget);r['negative']=neg;save();require(neg['status']=='FAILED' and neg['exit_code'] not in (None,0) and 'consumed more than once' in neg['stderr_tail'] and not (out/'negative/program.c').exists(),'invalid ownership rejection failed')
        files={'bun':v7.digest(bun),**{'selective/'+p.relative_to(scratch/'selective').as_posix():v7.digest(p) for p in (scratch/'selective').rglob('*') if p.is_file()}}
        identity={'schema':'py2bend.b03v9b-emitter.v1','commit':receipt['commit'],'tool_inventory_sha256':receipt_hash(files),'comp_sha256':sha(candidate),'main_sha256':sha(main),'bun_sha256':files['bun'],'warmup_passes':warmup,'dependency_storage':'interned-negative-u32-v1'}
        r['validation_identity']=identity;save()
        # Two fresh comparisons: the already affordable paired control and
        # the least costly of the previously certified larger components.
        # The expensive stock reference is never regenerated. All prior
        # comparisons and paired speedup remain explicitly historical.
        refs={x['id']:x for x in rows}
        control=parent_record['pairs'][0]
        larger=min(parent_record['retained_pairs'],key=lambda x:x['historical_stock_seconds'])
        for expected in (control,larger):
            x=refs[expected['part']]
            row=retained_comparison(out/f'part{x["id"]:03}',x,optimized,a.part_seconds,budget)
            summary=row['summary'];last=last_pass(row['selective'])
            require(summary['facts_final']==expected['facts_final'],'compact emitter ownership fixed-point count differs from previous selective emitter')
            require(last['units_emitted']==expected['candidate_unit_emissions'],'compact emitter unit decisions differ from previous selective emitter')
            memory=[p for p in row['selective']['profile'] if p['event']=='COMPACT_DEPENDENCIES']
            require(memory,'compact dependency measurements absent')
            summary['compact_dependencies']=memory;r['retained_pairs'].append(summary);save()
        r['validation_summary']={'prior_validation':parent_record['summary'],'compact_comparisons':r['retained_pairs'],'fresh_stock_reruns':0,'timing_scope':'historical parent paired timing; no new controlled speedup claim'};save()
        cert=out/'certification.json';v7.save(cert,{'status':GOOD,'identity':identity,'source_sha256':manifest['source_sha256'],'manifest_sha256':v7.digest(source_run/'full/manifest.json'),'parent_certification':str(parent),'parent_certification_sha256':v7.digest(parent),'parent_identity':legacy_identity,'retained_pairs':r['retained_pairs'],'summary':r['validation_summary'],'production_promotion':False});r['certification']=str(cert);r['status']=GOOD;save();print('B03V9B CERTIFIED_SCOPE',json.dumps(r['validation_summary']),flush=True)
        if a.validate_only:return 0
        # Use ordinary B03V6 proof/native preconditions and linker. Only full
        # missing objects receive the candidate. No stock fallback on failure.
        expected={str(x['id']):x['c_sha256'] for x in rows}
        if target_run is not None:
            # No historical source certificate is relabeled. Only identical
            # part recipes have stock C comparisons or reusable objects.
            target_verify()
            target_manifest=v6.plan_files(out/'target_plan',target_raw.decode(),max_decls=a.max_declarations,strategy=strategy,weights=weights)
            v6.verify_plan(out/'target_plan',target_raw.decode(),target_manifest)
            expected=matching_stock_c(manifest,target_manifest,expected)
            target_cert=out/'target-certification.json'
            v7.save(target_cert,{'status':GOOD,'identity':identity,'scope':'HISTORICAL_EMITTER_CONTROLS_ONLY; NEW_SOURCE_REQUIRES_FRESH_PROOFS_AND_FULL_BUILD','historical_certification':str(cert),'historical_certification_sha256':v7.digest(cert),'source_sha256':target_manifest['source_sha256'],'manifest_sha256':v7.digest(out/'target_plan/manifest.json'),'stock_comparison_parts':sorted(expected),'production_promotion':False})
            r['target_run']=str(target_run);r['target_source_sha256']=target_manifest['source_sha256'];r['target_certification']=str(target_cert);r['target_parts']=len(target_manifest['parts']);save()
            # Include prior current-target runs as well; build_object independently
            # checks exact recipe, input and ELF hashes. Never rewrite old receipts.
            other=sorted((v7.REPORTS/'python3_to_bend2_b03v6').glob('*/full/manifest.json'),key=lambda x:x.stat().st_mtime,reverse=True)
            caches=list(dict.fromkeys([*caches,*[x.parent.parent for x in other]]))
            previous=target_run;manifest=target_manifest;cert=target_cert
        emitter=Emitter(optimized,identity,files,scratch,manifest,cert,expected,parent=parent,parent_identity=legacy_identity)
        folder=v7.REPORTS/'python3_to_bend2_b03v6'/('v9-'+uuid.uuid4().hex[:16]);r['full_build_report']=str(folder/'report.json');r['status']='FULL_BUILD_RUNNING';save();v7.DEADLINE=None
        print('B03V9 FULL_BUILD_BEGIN',str(folder),flush=True)
        result=v6.run(folder,previous,budget,caches[0],a.max_declarations,native_emitter=emitter,full_caches=caches,partition_strategy=strategy,partition_weights=weights)
        parts=result.get('stages',{}).get('FULL_BINARY',{}).get('parts',{})
        completed=[x for x in parts.values() if x.get('status')=='PASS']
        r['full_object_summary']={'total':len(manifest['parts']),'completed':len(completed),'stock':sum('native_emitter' not in x.get('recipe',{}) for x in completed),'selective':sum('native_emitter' in x.get('recipe',{}) for x in completed),'reused':sum('reused_from' in x for x in completed),'new':sum('reused_from' not in x for x in completed)}
        r['full_status']=result['status'];r['full_binary_status']=result.get('full_binary_status');r['blockers']=result.get('blockers',[]);r['failure_details']=failure_details(result);r['diagnostic']=result.get('diagnostic') or (r['failure_details'][0] if r['failure_details'] else None);r['status']=result['status'];save();print('B03V9 FULL_RESULT',json.dumps({'status':r['status'],'blockers':r['blockers'],'diagnostic':r['diagnostic'],'failure_details':r['failure_details'],'report':r['full_build_report'],'certification':str(cert),'objects':r['full_object_summary']}),flush=True)
        return 0 if result['status']==FULL_GOOD else 2

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True);p.add_argument('--resume');p.add_argument('--components',type=int,default=3);p.add_argument('--part-seconds',type=int,default=600);p.add_argument('--validation-seconds',type=int,default=3600);p.add_argument('--budget-gib',type=float,default=16);p.add_argument('--max-declarations',type=int,default=2400);p.add_argument('--validate-only',action='store_true');a=p.parse_args(argv)
    if not 3<=a.components<=5 or not 60<=a.part_seconds<=1200 or not 300<=a.validation_seconds<=7200 or not 4<=a.budget_gib<=18 or not 500<=a.max_declarations<=8000:p.error('invalid campaign bounds')
    try:
        if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1' and sys.platform=='linux':return guest(a)
        docker=shutil.which('docker');require(docker,'Docker CLI unavailable');active=subprocess.check_output([docker,'ps','--filter','name=py2bend-','--format','{{.Names}}'],text=True).strip();require(not active,'existing Py2Bend campaign active: '+active)
        v7.verify_effects(v7.CACHE,v7.enrolled(v7.CACHE))
        from . import docker_toolchain
        return docker_toolchain.main(['--memory','20g','--cpus','2','run','module','b03v9_certify_and_build',*(sys.argv[1:] if argv is None else argv)])
    except Exception as exc:
        if ACTIVE and ACTIVE.is_file():
            row=v7.read(ACTIVE);row.update(status='BLOCKERS_RECORDED',diagnostic=str(exc),error_type=type(exc).__name__);v7.save(ACTIVE,row)
        print('B03V9 BLOCKED',type(exc).__name__,str(exc),'report',str(ACTIVE),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
