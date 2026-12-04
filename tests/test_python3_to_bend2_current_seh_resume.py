from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from tools.python3_to_bend2 import proof_current_seh as c, proof_gate as g
from tools.python3_to_bend2.proof_system import ProofError

ROOT=Path(__file__).resolve().parents[1]

def positive(source, name, folder):
    _,samples,laws,files=g.make_bundle(source,folder)
    output='\n'.join(str(v) for _,_,v,_ in samples)+'\n'
    return dict(name=name,expectation='valid',status='VERIFIED_SUBSET',kernel='KERNEL_VERIFIED',
                native_execution='VERIFIED',checker={'exit':0,'stdout':'ALL PROOFS CHECK\n','stderr':''},
                files=files,python_samples=len(samples),laws=laws,native_result={'exit':0,'stdout':output,'stderr':''},
                native_executable_sha256='a'*64,actual_output_sha256=g.digest(output),expected_output_sha256=g.digest(output))

def test_reuse_exact_positive_and_reject_tampered_evidence(tmp_path):
    n,s,e=c.inventory(ROOT)[0][0]
    old=tmp_path/'old'; old.mkdir(); new=tmp_path/'new';new.mkdir()
    r=positive(s,n,old/n)
    q=c.replay_row(n,s,e,r,old,new/n,wsl=True)
    assert q['execution_this_run']=='REUSED_RECORDED_VERDICT'
    assert q['evidence_origin']==str(old)
    bad=dict(r,actual_output_sha256='b'*64)
    with pytest.raises(ProofError,match='Invalid retained positive'):
        c.replay_row(n,s,e,bad,old,tmp_path/'bad',wsl=True)
    (old/n/'PROOF.bend').write_text('tampered')
    with pytest.raises(ProofError,match='bundle mismatch'):
        c.replay_row(n,s,e,r,old,tmp_path/'bad',wsl=True)

def test_reuse_only_actual_negative_verdict(tmp_path):
    n,s,e=c.inventory(ROOT)[0][1]
    old=tmp_path/'old';old.mkdir()
    _,samples,laws,files=g.make_bundle(s,old/n)
    law=next(l for l in laws if l['counterexamples'])['name']
    r=dict(name=n,expectation=e,status='VERIFIED_REJECTION',kernel='PROOF_REJECTED',
           files=files,python_samples=len(samples),laws=laws,
           checker={'exit':1,'stdout':'','stderr':f'SOME PROOFS FAIL\n- expected : True{{}}\n- observed : False{{}}\nLocation: pyproof_{law}\n'})
    assert c.replay_row(n,s,e,r,old,tmp_path/'new',wsl=True)['status']=='VERIFIED_REJECTION'
    broken=dict(r,checker={'exit':1,'stdout':'Catastrophic failure\nError code: Wsl/Service/E_UNEXPECTED','stderr':''})
    with pytest.raises(ProofError,match='Invalid retained negative'):
        c.replay_row(n,s,e,broken,old,tmp_path/'bad',wsl=True)
    broken.update(status='NEGATIVE_CONTROL_FAILED',kernel='CHECK_FAILED_OR_UNAVAILABLE')
    assert c.replay_row(n,s,e,broken,old,tmp_path/'retry',wsl=True) is None
    assert c.infrastructure_failure(broken)

def test_resume_provenance_and_scope(tmp_path):
    work,meta=c.inventory(ROOT);a=SimpleNamespace(systematic=False,wsl=True)
    r=dict(schema='py3-bend2.current-seh-proof.v1',source_only=False,systematic_requested=False,
           source_integrity='PASS',toolchain_ready=True,toolchain=g.VERSION,provenance=meta,cases=[])
    p=tmp_path/'report.json';p.write_text(json.dumps(r))
    assert c.resume_rows(p,meta,a,work)==(p,{})
    r['toolchain']='bend 0.0.0';p.write_text(json.dumps(r))
    with pytest.raises(ProofError,match='mismatch'):c.resume_rows(p,meta,a,work)

def test_fail_fast_on_unavailable_checker(tmp_path,monkeypatch):
    a=SimpleNamespace(source_only=False,systematic=False,wsl=True,bend='bend',timeout=30,resume=None)
    monkeypatch.setattr(c.native_execution,'preflight',lambda *a,**k: SimpleNamespace(ready=True,detail=g.VERSION))
    monkeypatch.setattr(c.lifetime,'check_allocator',lambda *a: {'status':'KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL'})
    calls=[]
    def unavailable(name,source,folder,**kwargs):
        calls.append(name)
        _,samples,laws,files=g.make_bundle(source,folder)
        return dict(name=name,expectation=kwargs['expected'],status='PROOF_NOT_VERIFIED',kernel='CHECK_FAILED_OR_UNAVAILABLE',native_execution='NOT_RUN',files=files,laws=laws,checker={'exit':4294967295,'stdout':'Wsl/Service/E_UNEXPECTED','stderr':''})
    monkeypatch.setattr(g,'run_case',unavailable)
    r=c.run(ROOT,tmp_path/'run',a)
    assert calls==['current_policy']
    assert r['status']=='PAUSED_INFRASTRUCTURE' and r['interruption']['remaining']==75
    assert r['source_integrity']=='PASS' and r['coverage']['gate']=='NOT_VERIFIED'
    assert len(json.loads((tmp_path/'run'/'report.json').read_text())['cases'])==1
