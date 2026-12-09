"""Four-arm partition-affinity bakeoff, using the real signing source.

Full SLH analysis is planning-only against the retained measured candidate.
Native arms are a bounded computational fixture, not production certification.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import tempfile
import time
import uuid

from . import b03v6_blocker_smoke as v6
from . import partition_affinity as affinity
from . import service_computational_gc_gate as gc
from .docker_guest import atomic_json
from tools.native_managed.msk_profile_summary import names

ROOT=v6.ROOT
PROFILE=Path(__file__).with_name('partition_affinity_profile.json')


def symbol(label):
    module,fn=label.rsplit('.',1)
    return v6.link.name(module,fn)


def read_profile():
    raw=PROFILE.read_bytes(); profile=json.loads(raw)
    if profile['schema']!='py2bend.affinity-profile.v1':raise ValueError('profile schema')
    weights={(symbol(r['caller']),symbol(r['callee'])):sum(r['counts'].values()) for r in profile['edges']}
    if len(weights)!=len(profile['edges']):raise ValueError('duplicate profile edge')
    return profile,weights,hashlib.sha256(raw).hexdigest()


def modules_for(root):
    # Existing symbol resolver includes class and property labels. Determine
    # module by longest matching real module path, not by class-name splitting.
    modules=set()
    for path in (root/'main_computer').rglob('*.py'):
        rel=path.relative_to(root).with_suffix('')
        modules.add('.'.join(rel.parts[:-1] if rel.name=='__init__' else rel.parts))
    result={}
    for sym,label in names(root).items():
        prefix=label.rsplit('.',1)[0]
        while prefix and prefix not in modules:prefix=prefix.rpartition('.')[0]
        if prefix:result[sym]=prefix
    return result


def compare_plans(source,cap,modules,weights,*,retained_oversize=None):
    inv=affinity.inventory(source)
    return {arm:affinity.assignment(source,arm,max_decls=cap,modules=modules,weights=weights,prepared=inv,retained_oversize=retained_oversize) for arm in affinity.STRATEGIES}


def retained_singletons(prior_parts,current_parts,cap):
    # The authenticated manifest and reproduced baseline must agree exactly
    # about declaration counts and ownership, including exceptional partitions.
    def signature(parts):
        return [(p['id'],p['declarations'],sorted(p['owned']),sorted(p['bodies']),sorted(p['imports'])) for p in parts]
    if signature(prior_parts)!=signature(current_parts):
        raise ValueError('retained partition inventory not reproduced')
    allowed={}
    for p in current_parts:
        if p['id'] and p['declarations']>cap:
            if len(p['owned'])!=1:raise ValueError('retained oversized partition is not singleton')
            allowed[p['owned'][0]]=p['declarations']
    return allowed


def full_analysis(report_path,profile,weights):
    receipt=json.loads(report_path.read_bytes())
    if receipt['artifact_provenance']['slh_sha256']!=profile['candidate_sha256']:
        raise ValueError('full receipt candidate does not match measured profile')
    def verified(key,expected):
        rec=receipt['full_build_evidence'][key];p=(ROOT/rec['path']).resolve()
        if not p.is_relative_to(ROOT.resolve()) or rec['sha256']!=expected or v6.split.digest(p)!=expected:
            raise ValueError(key+' identity mismatch')
        return p
    source=verified('bend_source',profile['retained_bend_sha256']).read_text(encoding='utf8')
    prior=json.loads(verified('partition_manifest',profile['retained_manifest_sha256']).read_bytes())
    if prior['source_sha256']!=v6.part.sha(source):raise ValueError('manifest source drift')
    for row in profile['edges']:
        if [prior['specs'][symbol(row[k])]['owner'] for k in ('caller','callee')]!=row['observed_partitions']:
            raise ValueError('inferred source caller does not match measured owner')
    old={n:s['owner'] for n,s in prior['specs'].items()}
    _,_,specs,parts=v6.part.plan(source,max_decls=2400)
    if old!={n:s['owner'] for n,s in specs.items()}:
        raise ValueError('retained baseline assignment not reproduced')
    allowed=retained_singletons(prior['parts'],parts,2400)
    plans=compare_plans(source,2400,modules_for(ROOT),weights,retained_oversize=allowed)
    return {'status':'RETAINED_IR_PLAN_COMPARISON_ONLY','source_sha256':prior['source_sha256'],
            'capacity':2400,'strategies':{a:{**r,'assignment':f} for a,(f,r) in plans.items()}}


def trace_summary(path,manifest):
    specs={s['id']:s for s in manifest['specs'].values()};states={};counts=Counter()
    for line in path.read_text().splitlines():
        r=json.loads(line);ticket=r['ticket'];event=r['event'];target=r['target'];a,b=r['from'],r['to']
        if target not in specs or specs[target]['owner']!=b or a==b or not 0<=a<len(manifest['parts']):raise ValueError('invalid mailbox route')
        route=(a,b,target);state=states.setdefault(ticket,(route,[]))
        if state[0]!=route:raise ValueError('mailbox ticket identity drift')
        state[1].append(event)
        if event=='submit':counts[specs[target]['symbol']]+=1
    if any(events!=['submit','claim','reply','collect'] for _,events in states.values()):raise ValueError('unfinished mailbox ticket')
    return {'tickets':len(states),'target_calls':dict(sorted(counts.items()))}


def trial(binary,manifest,expected,folder,env,budget):
    folder.mkdir(parents=True);row={'stages':{}}
    # Use local Linux storage for all traces, not the Windows bind mount.
    with tempfile.TemporaryDirectory(prefix='py2bend-affinity-') as td:
        work=Path(td)
        try:
            stage=v6.bake.budget_stage(work,row,'EXECUTE',['timeout','--kill-after=5','180',str(binary),*v6.RTS],cwd=work,env=env,budget=budget)
            actual=(work/'EXECUTE.stdout.log').read_text().splitlines()
            err=(work/'EXECUTE.stderr.log').read_text().splitlines()
            unexpected=[l for l in err if not l.startswith(('SEH_ACTIVE_GC ','SEH_IDLE_GC '))]
            row.update(actual=actual,unexpected_stderr=unexpected,seconds=stage['elapsed_seconds'],cpu_seconds=stage['cpu_seconds'],max_rss_kib=stage['max_rss_kib'])
            if stage['status']!='PASS' or actual!=expected or unexpected:raise ValueError('native differential mismatch')
            row.update(trace_summary(work/'bridge-trace.jsonl',manifest))
            receipt=dict(line.split() for line in (work/'bridge-receipt.txt').read_text().splitlines())
            expected_counts={str(s['id']):str(row['target_calls'][n]) for n,s in manifest['specs'].items() if n in row['target_calls']}
            if {k:v for k,v in receipt.items() if k!='peak_pending'}!=expected_counts:raise ValueError('mailbox receipt disagrees with trace')
            row['status']='PASS'
        finally:
            for p in work.iterdir():
                if p.is_file():shutil.copy2(p,folder/p.name)
            atomic_json(folder/'trial.json',row)
    return row


def compile_arm(folder,source,forced,cap,env,budget):
    start=time.monotonic();manifest=v6.plan_files(folder,source,forced=forced,max_decls=cap)
    v6.verify_plan(folder,source,manifest)
    result=v6.build_all(folder,manifest,shutil.which('bend'),'/usr/bin/clang-19',env,budget)
    if result['status']!='COMPLETE_ELF_BUILT_NOT_CERTIFIED':raise RuntimeError('native build failed: '+result['status'])
    v6.verify_plan(folder,source,manifest)
    stages=[s for p in result['parts'].values() for s in p['stages'].values()]+list(result['stages'].values())
    binary=folder/'linked.bin'
    metrics={'compile_wall_seconds':time.monotonic()-start,'compile_cpu_seconds':sum(s['cpu_seconds'] for s in stages),
             'max_compiler_rss_kib':max(s['max_rss_kib'] for s in stages),
             'peak_sampled_memory_swap_bytes':max(s['peak_sampled_combined_bytes'] for s in stages),
             'binary_bytes':binary.stat().st_size,'binary_sha256':v6.split.digest(binary),
             'max_generated_declarations':max(p['generated_declarations'] for p in manifest['parts'])}
    return manifest,metrics


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--full-report',type=Path);p.add_argument('--trials',type=int,default=3);p.add_argument('--capacity',type=int,default=1200)
    a=p.parse_args(argv)
    if not 2<=a.trials<=5 or not 1000<=a.capacity<=2400:p.error('invalid trial count or capacity')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('service_partition_affinity_bakeoff',argv)
        if routed is not None:return routed
    folder=ROOT/'runtime/reports/service-partition-affinity'/uuid.uuid4().hex;folder.mkdir(parents=True)
    report={'status':'FAIL','scope':'REAL_SIGNING_SOURCE_BOUNDED_NATIVE_FIXTURE_NOT_SLH_CERTIFICATION','production_promotion':False,'publication':False,'strategies':{},'capacity':a.capacity}
    def save():atomic_json(folder/'report.json',report)
    save()
    try:
        profile,weights,ph=read_profile();code,expected,source_hash=gc.prepare(ROOT)
        (folder/'program.bend').write_bytes(code.encode());report.update(profile=profile,profile_sha256=ph,source_sha256=source_hash,bend_sha256=v6.part.sha(code),expected=expected,driver_sha256=v6.split.digest(v6.DRIVER))
        plans=compare_plans(code,a.capacity,modules_for(ROOT),weights)
        for arm,(forced,metrics) in plans.items():report['strategies'][arm]={'plan':metrics,'assignment':forced,'status':'PLANNED'}
        save()
        if a.full_report:
            report['full_plan']=full_analysis(a.full_report,profile,weights);save()
        if a.source_only:
            for arm,(forced,_) in plans.items():
                d=folder/arm;manifest=v6.plan_files(d,code,forced=forced,max_decls=a.capacity);v6.verify_plan(d,code,manifest)
            report['status']='SOURCE_PLANS_VERIFIED_NOT_NATIVE_CERTIFIED'
        else:
            if not shutil.which('bend') or not Path('/usr/bin/clang-19').is_file():raise RuntimeError('native toolchain missing')
            env=dict(os.environ)
            for k in ('B03V6_REFUSE_REPLY','PY3_SERVICE_SOURCE_ROOT','PY3_SERVICE_GC_TRACE','PY3_SERVICE_TRACE','PY3_SERVICE_FAILURE_TRACE','LD_LIBRARY_PATH'):env.pop(k,None)
            env.update(BENDRTS='',BEND_NO_TELEMETRY='1')
            builds={}; manifests={}; binaries={}; budget=16*2**30
            # Reuse only identical assignments within this run, explicitly
            # report the duplication. Each arm still executes its own trials.
            for arm,(forced,_) in plans.items():
                row=report['strategies'][arm];key=tuple(sorted(forced.items()));d=folder/arm
                if key in builds:
                    other=builds[key];manifests[arm]=manifests[other];binaries[arm]=binaries[other];row['build']={**report['strategies'][other]['build'],'reused_identical_assignment_from':other}
                else:
                    manifests[arm],row['build']=compile_arm(d,code,forced,a.capacity,env,budget);binaries[arm]=d/'linked.bin';builds[key]=arm
                row['trials']=[];row['status']='BUILT';save()
            # Rotate trial order to reduce systematic temperature/order bias.
            arms=list(affinity.STRATEGIES)
            for i in range(a.trials):
                for arm in arms[i%len(arms):]+arms[:i%len(arms)]:
                    row=report['strategies'][arm];binary=binaries[arm]
                    if v6.split.digest(binary)!=row['build']['binary_sha256']:raise ValueError('candidate ELF drift')
                    t=trial(binary,manifests[arm],expected,folder/'trials'/arm/str(i+1),env,budget);row['trials'].append(t);save()
                    print('AFFINITY TRIAL',arm,i+1,t['seconds'],t['tickets'],flush=True)
            for arm,row in report['strategies'].items():
                ts=row['trials'];row.update(status='PASS',median_seconds=statistics.median(t['seconds'] for t in ts),median_cpu_seconds=statistics.median(t['cpu_seconds'] for t in ts),median_tickets=statistics.median(t['tickets'] for t in ts))
            base=report['strategies']['baseline'];candidate=report['strategies']['profile']
            report['comparison']={'profile_cut_eliminated':candidate['plan']['profile_weight_cut']==0 and base['plan']['profile_weight_cut']>0,'profile_median_speedup':base['median_seconds']/candidate['median_seconds'] if candidate['median_seconds'] else None,'profile_ticket_reduction':1-candidate['median_tickets']/base['median_tickets'] if base['median_tickets'] else None,'fastest_measured_arm':min(arms,key=lambda arm:report['strategies'][arm]['median_seconds'])}
            report['status']='NATIVE_PARTITION_AFFINITY_BAKEOFF_PASS' # correctness, not an asserted speedup
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    save();print('PARTITION AFFINITY',report['status'],folder/'report.json',report.get('diagnostic',''),flush=True)
    return 0 if report['status'] in ('NATIVE_PARTITION_AFFINITY_BAKEOFF_PASS','SOURCE_PLANS_VERIFIED_NOT_NATIVE_CERTIFIED') else 1

if __name__=='__main__':raise SystemExit(main())
