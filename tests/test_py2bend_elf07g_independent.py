import shutil, subprocess
import pytest
from tools.python3_to_bend2 import elf07g_independent as g
from test_py2bend_elf07e_campaign import source, groups
from test_py2bend_elf07f_correlated import repeated


def fixture(count,repeat=False):
    data=source()
    # Every distinct column varies; high bit in the fourth packed slot is
    # deliberately exercised. All constants are observable via XOR.
    values=[[1,8,11],[65535,10,32768],[21,22,23],[32768,65535,65000],[110,120,130]]
    for i,v in enumerate(values[0]):
        original=f'((u64)({v}) << 40) | (u64)(_nd_0));'.encode()
        extra=b'';expected=(3<<56)|(v<<40)|7
        for col in values[1:count]+([values[0]] if repeat else []):
            x=col[i];extra+=f' r0 ^= (((u64)(3ull) << 56) | ((u64)({x}) << 40) | (u64)(r1));'.encode();expected^=(3<<56)|(x<<40)|12
        data=data.replace(original,original+extra,1)
        data=data.replace(f'((3ull<<56)|({v}ull<<40)|7)'.encode(),f'({expected}ull)'.encode())
    return data


@pytest.mark.parametrize('count',[2,3,4])
@pytest.mark.parametrize('repeat',[False,True])
def test_native_multiple_parameters(tmp_path,count,repeat):
    data=fixture(count,repeat);plans,diag=g.plan(data,groups(data),require_preserve_none=False)
    assert len(plans)==1 and plans[0]['independent_parameters']==count and len(plans[0]['members'])==3,diag
    assert len(plans[0]['varying_body_tokens'])==count+int(repeat)
    for row in plans[0]['members']:
        assert g.unpack(int(row['packed_word_hex'],16),count)==row['values']
    out=g.e.render(data,plans)
    assert out.count(b'const int elf07g_parameter_')==count
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    for name,code in [('reference',data),('candidate',out)]:
        c=tmp_path/(name+'.c');c.write_bytes(code);exe=tmp_path/name
        subprocess.run([cc,'-std=c11','-Oz',str(c),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)


def test_pack_boundaries():
    assert g.pack([65535]*4)==2**64-1
    assert g.unpack(g.pack([1,65535,32768,65535]),4)==[1,65535,32768,65535]
    for vals in ([0,1],[1,65536],[-1,2],[1],[1]*5,[True,2]):
        with pytest.raises(ValueError):g.pack(vals)
    for word,n in [(2**64,4),(2**32+1,2),(1,2),(-1,2)]:
        with pytest.raises(ValueError):g.unpack(word,n)


def test_refuse_correlated_and_overwidth():
    for data in (repeated(),fixture(5)):
        plans,diag=g.plan(data,groups(data),require_preserve_none=False)
        assert not plans and diag['excluded']['INDEPENDENT_COLUMN_COUNT']>=1


def test_reject_outside_context_range_and_pad():
    data=fixture(2).replace(b'(65535) << 40',b'(65536) << 40');plans,diag=g.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['UNSUPPORTED_VALUE']>=1
    data=fixture(2).replace(b'r0 ^= (((u64)(3ull) << 56)',b'r0 ^= (((u64)(2ull) << 56)');plans,diag=g.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['UNPROVED_RUNTIME_CONTEXT']>=1
    data=fixture(2).replace(b'return r0;',b'return rp;');plans,diag=g.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['padding']['unclassified']==1


def test_columns_use_all_members():
    assert g.columns([[b'1',b'1'],[b'2',b'2'],[b'3',b'4']],[0,1])==[((b'1',b'2',b'3'),[0]),((b'1',b'2',b'4'),[1])]


def test_rejected_checkpoint(tmp_path):
    r=dict(identity={'p':1},partition=1,status='RETAIN_ELF07F_NO_ECONOMY',added_families=0,added_functions=0,incremental_local_saved_bytes=0);g.q.save(tmp_path/'report.json',r);assert g.checkpoint(tmp_path,{'p':1},1,{})==r
    r['added_functions']=1;g.q.save(tmp_path/'report.json',r)
    with pytest.raises(ValueError,match='claims gains'):g.checkpoint(tmp_path,{'p':1},1,{})


def test_sample_then_resume_no_loss(tmp_path,monkeypatch):
    root=tmp_path;out=root/'g';identity={'prior':{'run':'f'}};src=root/'source';byid={i:root/f'base{i}' for i in range(61)};old={i:{'status':'ADMITTED_OBJECT' if i else 'RETAIN_ELF07E_NO_COMPATIBLE_FAMILIES'} for i in byid};prior=g.prior_objects(root,byid,'f',old)
    for p in prior.values():p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'baseline')
    def measure(size):return dict(bytes=size,sha256='a'*64,security={'pie':True},relocations={'relative_total':2,'rela_types':{},'relative_target_layout_sha256':'b'*64},unwind={'gnu_eh_frame_segment':True,'index_entries':2,'fde_count':2},category_bytes={'text':size})
    b={'candidate':measure(g.PRIOR_SIZE)};cr={'partitions':[{'partition':i} for i in byid]};calls=[];links=[]
    monkeypatch.setattr(g.p,'packed_authority',lambda r:(src,{}));monkeypatch.setattr(g.m,'verified_link',lambda *a:(None,None,byid));monkeypatch.setattr(g,'identity_for',lambda *a:(identity,b,old,cr,root/'inventory'));monkeypatch.setattr(g.e,'inventory',lambda *a:{i:{} for i in byid});monkeypatch.setattr(g.m,'measure',lambda p:measure(g.PRIOR_SIZE))
    def process(root,folder,i,*args):
        calls.append(i);folder.mkdir(parents=True);g.q.save(folder/'report.json',dict(identity=identity,partition=i,status='RETAIN_ELF07F_NO_COMPATIBLE_FAMILIES',added_families=0,added_functions=0,incremental_local_saved_bytes=0))
    monkeypatch.setattr(g,'process',process)
    def link(root,src,dest,ctx):
        assert ctx[2]==prior;links.append(dest);dest.write_bytes(b'linked');return [],measure(g.PRIOR_SIZE)
    monkeypatch.setattr(g.d,'link_packed',link)
    assert g.build(root,out,'f',60,7)==0 and calls==list(g.SAMPLE)
    r=g.q.read(out/'report.json');assert r['status']=='ELF07G_CHECKPOINTED' and r['sample']['linked_saved_bytes']==0 and r['sample']['illustrative_linked_projection_bytes']==0
    assert g.build(root,out,'f',60,61)==0 and len(calls)==len(set(calls))==61 and len(links)==2
    r=g.q.read(out/'report.json');assert r['status']=='ELF07G_NO_NET_SAVINGS' and r['saved_bytes']==0
    with pytest.raises(ValueError,match='immutable'):g.build(root,out,'f',60,61)
