"""Regression of the source-bound native lifetime repair, not live certification."""
from pathlib import Path
import shutil
import subprocess
import pytest
from tools.python3_to_bend2 import service_ledger_repair as r
from tools.python3_to_bend2.production_policy import compile_candidate,check_context

@pytest.fixture(scope='module')
def historical(tmp_path_factory):
    p=tmp_path_factory.mktemp('historical')/'candidate';record=compile_candidate(r.ROOT,p)
    return p,record

@pytest.fixture(scope='module')
def repaired(tmp_path_factory):
    p=tmp_path_factory.mktemp('repaired')/'candidate';record=r.compile_repaired(r.ROOT,p)
    return p,record

def test_exact_historical_pins(historical):
    p,record=historical
    assert record['files']['service.bend']==r.SERVICE_SHA
    assert record['files']['parity_effects.c']==r.EFFECT_SHA
    check_context(p,record)

def test_changed_candidate_hashes_and_preserved_policy(historical,repaired):
    p,old=historical;q,new=repaired
    assert new['files']['service.bend']!=old['files']['service.bend']
    assert new['files']['parity_effects.c']!=old['files']['parity_effects.c']
    assert new['files']['PROOF.bend']==old['files']['PROOF.bend']
    assert new['historical_files']==old['files'] and new['production_promotion'] is False
    check_context(q,new)

@pytest.mark.parametrize('field',['service.bend','parity_effects.c'])
def test_unreviewed_source_refused(historical,field):
    p,_=historical;s=(p/'service.bend').read_text();c=(p/'parity_effects.c').read_text()
    with pytest.raises(r.ProofError,match='unreviewed'):
        r.repair_sources(s+'\n' if field=='service.bend' else s,c+'\n' if field=='parity_effects.c' else c)

def test_call_paths_use_minted_id(repaired):
    p,_=repaired;s=(p/'service.bend').read_text();c=(p/'parity_effects.c').read_text()
    assert r.NEW_ADMISSION in s and r.OLD_ADMISSION not in s
    assert 'def ParityNative.reserve(nonce: String,admin: U32) -> IO(String):' in s
    assert r.NEW_FFI in c and r.OLD_FFI not in c
    assert 'RelayStream{id,admin,inbox,stop} <> items' in r.block(s,'ParityAdmission.capacity')
    assert 'RelayFrame.open(id,RelayClient.purpose(admin))' in r.block(s,'ParityAdmission.capacity')
    for op in r.OPS:
        assert c.count('parity_'+op+'_locked(')==2
        wrapper=c.split('static size_t parity_reserve(',1)[1] if op=='reserve' else c.split('static '+('unsigned' if op=='charge' else 'void')+' parity_'+op+'(',1)[1]
        assert 'parity_lock();' in wrapper.split('}',1)[0] and 'parity_unlock();' in wrapper.split('}',1)[0]

def test_native_counterexample_inverted(repaired):
    if not shutil.which('cc') or not shutil.which('sh'):pytest.skip('native C compiler or shell missing')
    p,_=repaired;source=r.ledger_unit((p/'parity_effects.c').read_text())+r.WITNESS
    result=subprocess.run(['sh','-c',r.WITNESS_SCRIPT],input=source,text=True,capture_output=True,timeout=60)
    assert result.returncode==0,result.stderr
    assert result.stdout.splitlines()==r.MARKERS

def test_allocator_proof_exact_source(repaired):
    p,_=repaired;c=(p/'parity_effects.c').read_text();h=r.allocator_proof(c)
    assert r.HELPER.read_text() in h
    assert all('"'+term+'"' in h for term in r.REQUIRED)
    assert '--unwinding-assertions' in r.CHECKER_SCRIPT
    with pytest.raises(r.ProofError,match='source mismatch'):r.allocator_proof(c.replace('uint64_t next=*sequence+1','uint64_t next=*sequence+2'))

def test_probe_shape_not_relaxed():
    from tools.python3_to_bend2.seh_replacement_docker import DIRECTORY,PROBE_FILES
    s='\n'.join((DIRECTORY/p).read_text() for p in (*PROBE_FILES,'seh_replacement_probe.py'))
    c=r.candidate_probe(s);assert r.OLD_WIRE_CHECK in s and r.OLD_WIRE_CHECK not in c
    assert r.NEW_WIRE_CHECK in c and 'lifetime_repair' in c
    compile(c,'probe','exec')
