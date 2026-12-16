"""Harness unit tests only; never substitute artificial data for a live game pilot."""
import json, struct
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
from docker.njhe08a1 import host as H


def meta(): return {'budget_bytes':80000,'plaintext_utf8_bytes':8000}

def test_aes_frame_uses_real_ctr_and_block_padding():
    p=b'\x00\xffabc'*9;k=bytes(range(16));iv=bytes(range(16,32));f,pad=H.aes_frame(p,k,iv)
    assert f[:16]==iv and len(f)==64 and pad.startswith(p) and len(pad)==48
    d=Cipher(algorithms.AES(k),modes.CTR(iv)).decryptor();assert d.update(f[16:])+d.finalize()==pad


def test_no_worker_after_aes_ingress_size_rejection(tmp_path,monkeypatch):
    monkeypatch.setattr(H,'docker_run',lambda *a: (_ for _ in ()).throw(AssertionError('worker called')))
    r=H.trial('aes',b'x'*45,{'budget_bytes':30,'plaintext_utf8_bytes':3},tmp_path,120)
    assert r['status']=='REJECT_INGRESS_SIZE' and not r['private_ingress_qualified']


def test_aes_exact_byte_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(H.shutil,'disk_usage',lambda p:type('D',(),{'free':20*H.GIB})())
    def run(kind,stage,log,*args):
        k=bytes.fromhex((stage/'aes_key.hex').read_text());frame=(stage/'request.bin').read_bytes();d=Cipher(algorithms.AES(k),modes.CTR(frame[:16])).decryptor();p=d.update(frame[16:])+d.finalize()
        (stage/'recovered-u16.txt').write_text('\n'.join(str(x[0]) for x in struct.iter_unpack('>H',p)))
        (stage/'timing-ns.txt').write_text('worker 1000000000\n');(stage/'setup-bytes.txt').write_text('42');(stage/'internal-bytes.txt').write_text('100');return {'exit_code':0,'container_status':'EXITED'}
    monkeypatch.setattr(H,'docker_run',run);r=H.trial('aes',b'\x00\xffa',meta(),tmp_path,120)
    assert r['status']=='PASS_PAYLOAD_RECOVERY_ONLY' and r['incorrect_bytes']==0 and r['worker_seconds']==1 and r['setup_bytes']==42
    assert r['response_bytes'] is None and not r['private_ingress_qualified'] and not list((tmp_path/'aes').glob('stage-*'))


def test_rtf_recovery_rejects_false_pass(tmp_path,monkeypatch):
    monkeypatch.setattr(H.shutil,'disk_usage',lambda p:type('D',(),{'free':20*H.GIB})())
    def run(kind,stage,log,*args):
        (stage/'request.bin').write_bytes(b'wire');(stage/'recovered.bin').write_bytes(b'bad')
        log.write_text('NJHE_RESULT '+json.dumps({'kind':kind,'payload_bytes':3,'budget_bytes':80000,'request_bytes':4,'status':'PASS_PAYLOAD_RECOVERY_ONLY','max_abs_error':0,'half_bootstraps':1,'worker_seconds':1})+'\n');return {'exit_code':0,'container_status':'EXITED'}
    monkeypatch.setattr(H,'docker_run',run);r=H.trial('hera',b'abc',meta(),tmp_path,120)
    assert r['status']=='FAIL_BYTE_RECOVERY' and r['incorrect_bytes']==3


def test_rtf_recovery_never_admits_private_ingress(tmp_path,monkeypatch):
    monkeypatch.setattr(H.shutil,'disk_usage',lambda p:type('D',(),{'free':20*H.GIB})())
    def run(kind,stage,log,*args):
        (stage/'request.bin').write_bytes(b'wire');(stage/'recovered.bin').write_bytes((stage/'payload.bin').read_bytes())
        log.write_text('NJHE_RESULT '+json.dumps({'kind':kind,'payload_bytes':3,'budget_bytes':80000,'request_bytes':4,'status':'PASS_PAYLOAD_RECOVERY_ONLY','max_abs_error':0.001,'half_bootstraps':1,'worker_seconds':2})+'\n');return {'exit_code':0,'container_status':'EXITED'}
    monkeypatch.setattr(H,'docker_run',run);r=H.trial('rubato',b'abc',meta(),tmp_path,120)
    assert r['status']=='PASS_PAYLOAD_RECOVERY_ONLY' and not r['private_ingress_qualified'] and r['recurring_total_bytes'] is None


def test_upstream_failure_is_not_crypto_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(H.shutil,'disk_usage',lambda p:type('D',(),{'free':20*H.GIB})())
    def run(kind,stage,log,*args):log.write_text('compile error');return {'exit_code':1,'container_status':'EXITED'}
    monkeypatch.setattr(H,'docker_run',run);r=H.trial('rubato',b'abc',meta(),tmp_path,120);assert r['status']=='BLOCKED_UPSTREAM_EXECUTION'


def test_exact_fixture_requires_prior_wire_hash(tmp_path):
    p=tmp_path/'report.json';p.write_text(json.dumps({'schema':'nanojev.he08a.game_smoke_wire.v1','status':'PASS_SMOKE_WIRE_SCREEN','measurements_sha256':'wrong'}));(tmp_path/'wire-measurements.json').write_text('{}')
    import pytest
    with pytest.raises(ValueError,match='WIRE_RECEIPT_HASH'):H.fixture(p)
