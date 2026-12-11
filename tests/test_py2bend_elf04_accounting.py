import json
from pathlib import Path
import shutil
import struct
import subprocess
import pytest
from tools.python3_to_bend2 import elf04_accounting as q

@pytest.fixture
def native(tmp_path):
    cc=shutil.which('clang') or shutil.which('gcc');strip=shutil.which('strip')
    if not cc or not strip:pytest.skip('Linux compiler and GNU strip required')
    src=tmp_path/'test.c';src.write_text('static __attribute__((noinline,used)) int a(void){return 4;} static __attribute__((noinline,used)) int b(void){return 4;} int main(void){return a()+b()!=8;}')
    elf=tmp_path/'reference';subprocess.run([cc,'-g','-O0',str(src),'-o',str(elf)],check=True);return elf,strip

def test_account_and_strip_native(native,tmp_path):
    src,strip=native;before=q.digest(src)
    with q.ELF(src) as a:
        r=a.accounting();d=a.functions();assert r['reconciled_bytes']==src.stat().st_size==sum(r['category_bytes'].values());assert r['category_bytes']['text']>0 and r['category_bytes']['static_symbols_and_strings']>0;assert r['category_bytes']['debug']>0;assert d['disjoint_function_bytes']<=r['category_bytes']['text'];assert d['additional_raw_copy_bytes']>0
    for mode in q.MODES:
        dest=tmp_path/mode;r=q.probe(src,dest,mode,strip);assert r['saved_bytes']>0 and r['load_image_identical'];subprocess.run([str(dest)],check=True);assert q.digest(src)==before
    assert 'static_symbols_and_strings' not in r['category_bytes']

def test_runtime_tampering_detected(native,tmp_path):
    src,_=native;dest=tmp_path/'changed';shutil.copyfile(src,dest)
    with q.ELF(src) as a:off=next(s['offset'] for s in a.sections if s['name']=='.text');w=a.load_witness()
    with dest.open('r+b') as f:f.seek(off);v=f.read(1);f.seek(off);f.write(bytes([v[0]^1]))
    with q.ELF(dest) as b:assert b.load_witness()!=w

def test_headers_and_padding_reconciled(native,tmp_path):
    src,_=native;dest=tmp_path/'trailer';shutil.copyfile(src,dest)
    with dest.open('ab') as f:f.write(b'\x00\x99\x00')
    with q.ELF(dest) as a:r=a.accounting();assert r['reconciled_bytes']==dest.stat().st_size;assert r['category_bytes']['unassigned_nonzero']>=3

def test_reject_invalid_offsets(native,tmp_path):
    src,_=native;dest=tmp_path/'bad';shutil.copyfile(src,dest)
    with dest.open('r+b') as f:f.seek(40);f.write(struct.pack('<Q',2**63))
    with pytest.raises(ValueError,match='outside file'):
        with q.ELF(dest):pass

def test_authority_validates_all_nine_receipts(tmp_path,monkeypatch):
    base=tmp_path/'runtime/reports/elf03b'/q.CAMPAIGN;cp=base/'comparisons'/q.COMPARISON;cp.mkdir(parents=True);(base/'Oz').mkdir();elf=base/'Oz/slh-linux-x86_64';elf.write_bytes(b'fixture');h=q.digest(elf);monkeypatch.setattr(q,'SHA',h)
    # Original production size is a hard admission anchor. Use a sparse exact-size fixture.
    with elf.open('r+b') as f:f.truncate(146575888)
    h=q.digest(elf);monkeypatch.setattr(q,'SHA',h)
    q.save(base/'Oz/build.json',dict(schema='py2bend.elf03b.build.v1',status='DERIVATIVE_LINKED_NOT_QUALIFIED',sha256=h,bytes=146575888,level='Oz',baseline_sha256=q.BASE_SHA,objects=[dict(partition=i) for i in range(61)]))
    variants={l:dict(sha256=s,bytes=146575888) for l,s in [('baseline',q.BASE_SHA),('O2','a'*64),('Oz',h)]};samples=[]
    for i in (1,2,3):
        for l,v in variants.items():
            p=cp/f'round{i:02}-{l}';p.mkdir();r=dict(status='PASS',level=l,sha256=v['sha256'],baseline_sha256=q.BASE_SHA,gates={'combined':{'guest':{'gates':{k:dict(status='PASS') for k in q.GATES}}}});q.save(p/'report.json',r);samples.append(dict(round=i,level=l,status='PASS',sha256=q.digest(p/'report.json')))
    q.save(cp/'report.json',dict(schema='py2bend.elf03b.comparison.v1',status='ELF03B_COMPARISON_REQUESTED_GATES_PASS',rounds=3,baseline_sha256=q.BASE_SHA,production_promotion=False,publication=False,variants=variants,samples=samples));assert q.authority(tmp_path,q.CAMPAIGN,q.COMPARISON)[0]==elf
    (cp/'round02-O2/report.json').write_text('{}')
    with pytest.raises(ValueError,match='identity mismatch'):q.authority(tmp_path,q.CAMPAIGN,q.COMPARISON)
