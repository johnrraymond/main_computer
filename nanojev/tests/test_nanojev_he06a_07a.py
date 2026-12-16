import importlib.util,sys,os
from pathlib import Path
import pytest
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'docker/njhe06a'),str(ROOT/'docker/njhe07a'),str(ROOT/'docker/njhe06')]
import battery
from runtime_profile import Runtime,aggregate
from test_sc25a_single_round import first_round
import capture as C

def host(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def sample_rows():
    v,d,o=first_round()[1];stage,case,ctx=list(C.cases(v,d,o))[0];rows=[]
    for channel in battery.S.CHANNELS:
        for w in battery.S.D.W:
            reads=[]
            for arm in (0,1,-1):
                for rev in (False,True):
                    a,b=(1+arm*.1,0.) if not rev else (0.,1+arm*.1)
                    reads.append(dict(arm=arm,reverse=rev,channel=channel,W=w,logits=[a,b]))
            rows.append(dict(stage=stage,case=case,phase='beginning',channel=channel,W=w,reads=reads))
    return rows

def test_battery_uses_actual_scoring():
    rows=sample_rows();x=[[r['logits'] for r in row['reads']] for row in rows];ch=battery.channels(rows,x)
    assert ch['phase'][100]['plus']==pytest.approx(1.1)
    result=battery.compare(rows,x);assert result['accepted'] and len(result['fixed_gain_rows'])==4
    assert all(r['separation_error_pp']==0 for r in result['fixed_gain_rows'])

@pytest.mark.parametrize('defect',['missing','duplicate','order','nan'])
def test_battery_rejects_defects(defect):
    rows=sample_rows();x=[[r['logits'] for r in row['reads']] for row in rows]
    if defect=='missing':rows.pop();x.pop()
    elif defect=='duplicate':rows[1]['W']=rows[0]['W']
    elif defect=='order':rows[0]['reads'][0]['reverse']=True
    else:x[0][0]=[float('nan'),0]
    with pytest.raises(ValueError):battery.channels(rows,x)

def test_battery_decision_drift():
    rows=sample_rows();x=[[[-a,-b] for a,b in [r['logits'] for r in row['reads']]] for row in rows];assert not battery.compare(rows,x)['accepted']

def test_boundary_timing_proxy_preserves_api(monkeypatch):
    monkeypatch.delenv('NJHE07A_KERNEL_TRACE',raising=False);calls=[];events=[]
    class Entry:
        def copy_ciphertext_inputs_to_gpu(self,*a):calls.append(('input',a));return 'input'
        def get_program_outputs(self):calls.append(('output',));return {'y0':'cipher'}
    class Program:
        def make_program(self,*a):calls.append(('make',a));return {'main_1gpus':Entry(),'other':'unchanged'}
        def run(self):calls.append(('run',));return 'run'
    class Fake:
        def FusedKernelProgram(self,*a):calls.append(('constructor',a));return Program()
    r=Runtime(Fake(),events,lambda:'square0');p=r.FusedKernelProgram('ctx','root','main');f=p.make_program(1,{},'wrapper');assert f['other']=='unchanged';assert f['main_1gpus'].copy_ciphertext_inputs_to_gpu('x',1,{})=='input';assert p.run()=='run';assert f['main_1gpus'].get_program_outputs()=={'y0':'cipher'}
    assert [x[0] for x in calls]==['constructor','make','input','run','output'];assert all(x['node']=='square0' for x in events);assert len(aggregate(events))==5

def test_profile_summary_gate():
    h=host('he07a_host','docker/njhe07a/host.py');keys=('program_construct','make_program','input_copy_call','program_run_call','output_collection_call');rows=[]
    for kind in h.CASES:
        for rep in (1,2):rows.append(dict(kind=kind,case=f'{kind}-{rep}',status='PASS_NODE',container_exit=0,total_nodes=1,completed_nodes=1,bootstrap_calls=int(kind!='no_boot'),intermediate_decryptions=0,accuracy={'accepted':True},runtime_call_seconds=dict.fromkeys(keys,float(rep)),timing={'worker_seconds':float(rep)*3}))
    assert h.summary(rows)['raw_boot']['run_call_median_seconds']==1.5
    rows[0]['bootstrap_calls']=1
    with pytest.raises(ValueError):h.summary(rows)

def test_full_battery_admission_no_duplicates():
    h=host('he06a_host','docker/njhe06a/host.py');rows=[dict(fixture=str(i),sha256=f'f{i}') for i in range(15)];groups=[dict(fixture=x['fixture'],fixture_sha256=x['sha256'],ciphertext_sha256=f'c{i}',accuracy={'accepted':True}) for i,x in enumerate(rows)];r=dict(groups=groups,manifest_sha256='m',status='PASS_BATTERY_HEAD',container_exit=0,completed_nodes=15,total_nodes=15,bootstrap_calls=0,intermediate_decryptions=0)
    assert h.admitted(r,rows,'m');groups[1]['ciphertext_sha256']=groups[0]['ciphertext_sha256'];assert not h.admitted(r,rows,'m')


@pytest.mark.parametrize('script', ['docker/njhe06/host.py','docker/njhe06a/host.py','docker/njhe07a/host.py'])
def test_direct_host_startup_without_pythonpath(script,tmp_path):
    import subprocess
    env=dict(os.environ);env.pop('PYTHONPATH',None)
    r=subprocess.run([sys.executable,'-I',str(ROOT/script),'--help'],cwd=tmp_path,env=env,capture_output=True,text=True,timeout=60)
    assert r.returncode==0,r.stderr
    assert 'usage:' in r.stdout
