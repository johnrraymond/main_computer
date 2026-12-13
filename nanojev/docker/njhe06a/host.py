"""SC26A full paired selected-logit battery, two independent confirmations."""
import argparse,sys,subprocess,statistics
from pathlib import Path
HERE=Path(__file__).resolve().parent
# Resolve sibling modules from the script location, independent of cwd/PYTHONPATH.
required=(HERE.parent/'njhe06/head_math.py',HERE.parent/'njhe06/probe_head.py',HERE.parent/'njhe06/capture.py',HERE.parent/'njhe06/source_manifest.json',HERE.parent/'njhe07a/runner.py')
missing=[str(p) for p in required if not p.is_file()]
if missing:
    raise SystemExit('NJHE06A INSTALL_INCOMPLETE: '+', '.join(missing)+'; apply the complete NJHE06A/NJHE07A recovery archive')
sys.path[:0]=[str(HERE),str(HERE.parent/'njhe07a'),str(HERE.parent/'njhe06'),str(HERE.parents[1])]
from runner import root_for,qualify,trial,arguments,limits,save,load,require
from head_math import digest_file,source_digest
from battery import compare

def admitted(r,rows,mhash):
    try:
        groups=r['groups'];expected={x['fixture']:x['sha256'] for x in rows}
        return (r['status']=='PASS_BATTERY_HEAD' and r['container_exit']==0 and not r.get('cleanup_warning') and r['manifest_sha256']==mhash and r['completed_nodes']==r['total_nodes']==len(groups)==len(expected)==15 and r['bootstrap_calls']==r['intermediate_decryptions']==0 and len({g['fixture'] for g in groups})==15 and len({g['ciphertext_sha256'] for g in groups})==15 and all(expected[g['fixture']]==g['fixture_sha256'] and g['accuracy']['accepted'] is True for g in groups))
    except (KeyError,TypeError):return False

def main():
    p=argparse.ArgumentParser(description=__doc__);arguments(p);p.add_argument('--context',action='append',default=[]);p.add_argument('--native-only',action='store_true');p.add_argument('--fixture-dir');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--native-seconds',type=int,default=7200);a=p.parse_args();root=root_for('NJHE06A');r=dict(schema='nanojev.he06a.sc26a_battery.v1',status='RUNNING',trials=[],decisions=[],scope='full paired selected-logit battery, two contexts, native backbone, fixed gain decision differential; not encrypted full vocabulary or backbone',production_modified=False,security_audit='NOT_PERFORMED');fixture=Path(a.fixture_dir).resolve() if a.fixture_dir else root/'fixtures'
    def persist():save(root/'report.json',r)
    persist()
    try:
        limits(a);NANO=HERE.parents[1];expected=load(HERE.parent/'njhe06/source_manifest.json');require({k:source_digest(NANO/k) for k in expected}==expected,'SC26A_OR_HE_SOURCE_DRIFT')
        if not a.fixture_dir:
            fixture.mkdir();cmd=[sys.executable,'-u',str(HERE.parent/'njhe06/capture.py'),'--out',str(fixture),'--full-battery','--device',a.device]
            for c in a.context:cmd+=['--context',str(Path(c).resolve())]
            require(subprocess.run(cmd,cwd=NANO,timeout=a.native_seconds,check=False).returncode==0,'NATIVE_BATTERY_CAPTURE_FAILED')
        m=load(fixture/'manifest.json');require(m['source_sha256']==expected and m['native_model_calls']==182 and len(m['rows'])==30,'NATIVE_BATTERY_IDENTITY');require(digest_file(fixture/'selected-contexts.json')==m['context_sha256'],'CONTEXT_DIGEST');require(all(digest_file(fixture/x['fixture'])==x['sha256'] for x in m['rows']),'FIXTURE_DIGEST');r.update(native=m,fixture_dir=str(fixture),manifest_sha256=digest_file(fixture/'manifest.json'));persist()
        if a.native_only:r['status']='PASS_NATIVE_SC26A_BATTERY';return 0
        qp,q=qualify(a,root);r.update(qualification=str(qp),cerium_commit=q['source_commit'],image=q['image']);persist()
        for rep in (1,2):
            for stage in ('strategic','execution'):
                rows=[x for x in m['rows'] if x['stage']==stage];case=f'{stage}-r{rep}';data=trial(a,q,root,'NJHE06A',case,'/repo/docker/njhe06a/battery_probe.py',['--stage',stage,'--repeat',str(rep)],fixture);r['trials'].append(data);persist()
                if not admitted(data,rows,r['manifest_sha256']):r['status']='FRONTIER_SC26A_BATTERY';return 1
                gs={g['fixture']:g for g in data['groups']};d=compare(rows,[gs[x['fixture']]['accuracy']['logits'] for x in rows]);d.update(stage=stage,repeat=rep,encrypted_readouts=90,compiled_programs=len(data['programs']),native_selected_projection_seconds=sum(x['native_projection_wall_seconds'] for x in rows),encrypted_worker_seconds=sum(g['worker_seconds'] for g in data['groups']));d['worker_latency_percent']=100*d['encrypted_worker_seconds']/d['native_selected_projection_seconds'];r['decisions'].append(d);persist()
        r['status']='PASS_SC26A_SELECTED_LOGIT_BATTERY' if all(d['accepted'] for d in r['decisions']) else 'FRONTIER_SC26A_DECISION_PARITY';return int(not r['status'].startswith('PASS'))
    except Exception as exc:r.update(status='BLOCKED_SC26A_BATTERY',error=repr(exc));return 1
    finally:persist();print('NJHE06A REPORT',root/'report.json',r['status'],flush=True)

if __name__=='__main__':raise SystemExit(main())
