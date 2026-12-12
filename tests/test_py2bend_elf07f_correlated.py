import shutil,subprocess
import pytest
from tools.python3_to_bend2 import elf07f_correlated as f
from test_py2bend_elf07e_campaign import source, groups


def repeated():
    data=source()
    for v in (1,8,11):
        original=f'((u64)({v}) << 40) | (u64)(_nd_0));'.encode()
        data=data.replace(original,original+f' r0 ^= (((u64)(3ull) << 56) | ((u64)({v}) << 40) | (u64)(r1));'.encode(),1)
    # The two identical tags cancel, leaving r0 ^ r1 == 7 ^ 12.
    for v in (1,8,11):data=data.replace(f'((3ull<<56)|({v}ull<<40)|7)'.encode(),b'(7^12)')
    return data


def test_native_repeated_parameter(tmp_path):
    data=repeated();plans,diag=f.plan(data,groups(data),require_preserve_none=False)
    assert len(plans)==1 and len(plans[0]['varying_body_tokens'])==2 and len(plans[0]['members'])==3,diag
    assert [x['value'] for x in plans[0]['members']]==[1,8,11]
    new=f.e.render(data,plans);assert new.count(b'const int elf07f_parameter_value')==1
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    for name,code in [('reference',data),('candidate',new)]:
        c=tmp_path/(name+'.c');c.write_bytes(code);exe=tmp_path/name
        subprocess.run([cc,'-std=c11','-Oz',str(c),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)


def test_correlation_across_all_rows():
    data=repeated().replace(b'r0 ^= (((u64)(3ull) << 56) | ((u64)(11)',b'r0 ^= (((u64)(3ull) << 56) | ((u64)(12)')
    plans,diag=f.plan(data,groups(data),require_preserve_none=False)
    assert not plans and diag['excluded']['INDEPENDENT_PARAMETERS']==1


def test_single_slot_not_reprocessed():
    data=source();plans,diag=f.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['NOT_REPEATED_PARAMETER']==1


def test_unsupported_context_and_pad():
    data=repeated().replace(b'r0 ^= (((u64)(3ull) << 56)',b'r0 ^= (((u64)(2ull) << 56)');plans,diag=f.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['UNPROVED_RUNTIME_CONTEXT']>=1
    data=repeated().replace(b'return r0;',b'return rp;');plans,diag=f.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['padding']['unclassified']==1


def test_runtime_contexts():
    for tokens,idx in [(b'term_tsk(9, x)',2),(b'task_node(e, 9, x)',4),(b'FID_T[9]',2),(b'wl_tab[9]',2)]:
        assert f.permitted(f.e.token_values(tokens),idx)
    assert not f.permitted(f.e.token_values(b'array[9]'),2)


def test_source_drift():
    data=repeated();g=groups(data);next(iter(g.values()))[0]['preprocessed_end']+=1
    with pytest.raises(ValueError,match='offset/identity drift'):f.plan(data,g,require_preserve_none=False)


def test_rejected_checkpoint_has_no_gains(tmp_path):
    r=dict(identity={'x':1},partition=1,status='RETAIN_ELF07E_NO_ECONOMY',added_families=0,added_functions=0,incremental_local_saved_bytes=0)
    f.q.save(tmp_path/'report.json',r);assert f.checkpoint(tmp_path,{'x':1},1,{})==r
    r['added_functions']=1;f.q.save(tmp_path/'report.json',r)
    with pytest.raises(ValueError,match='claims gains'):f.checkpoint(tmp_path,{'x':1},1,{})


def test_prior_objects_no_loss(tmp_path):
    byid={0:tmp_path/'original0',1:tmp_path/'original1'};old={0:{'status':'NO_COMPATIBLE_FAMILIES'},1:{'status':'ADMITTED_OBJECT'}}
    assert f.prior_objects(tmp_path,byid,'r',old)=={0:byid[0],1:tmp_path/f.e.BASE/'r/part001/part.o'}


def test_checkpointed_no_gain_retains_e_objects(tmp_path,monkeypatch):
    root=tmp_path;out=root/'f';identity={'prior':{'run':'e'}};src=root/'source';byid={i:root/f'original{i}' for i in range(61)};old={i:{'status':'NO_COMPATIBLE_FAMILIES'} for i in byid};old[1]={'status':'ADMITTED_OBJECT'};prior_obj=root/f.e.BASE/'e/part001/part.o';prior_obj.parent.mkdir(parents=True);prior_obj.write_bytes(b'e-object')
    for obj in byid.values():obj.write_bytes(b'original')
    def measure(size):return dict(bytes=size,security={'pie':True},relocations={'relative_total':2,'rela_types':{}},unwind={'gnu_eh_frame_segment':True},category_bytes={'text':size})
    b={'candidate':measure(f.PRIOR_SIZE)};cr={'partitions':[{'partition':i} for i in byid]};calls=[]
    monkeypatch.setattr(f.p,'packed_authority',lambda r:(src,{}));monkeypatch.setattr(f.m,'verified_link',lambda *a:(None,None,byid));monkeypatch.setattr(f,'identity_for',lambda *a:(identity,b,old,cr,root/'inventory'));monkeypatch.setattr(f.e,'inventory',lambda *a:{i:{} for i in byid});monkeypatch.setattr(f.m,'measure',lambda p:measure(f.PRIOR_SIZE))
    def process(root,folder,i,*args):
        calls.append(i);folder.mkdir(parents=True);f.q.save(folder/'report.json',dict(identity=identity,partition=i,status='RETAIN_ELF07E_NO_COMPATIBLE_FAMILIES',added_families=0,added_functions=0,incremental_local_saved_bytes=0))
    monkeypatch.setattr(f,'process',process)
    def link(root,src,dest,ctx):
        assert ctx[2][1]==prior_obj and all(ctx[2][i]==byid[i] for i in byid if i!=1);dest.write_bytes(b'linked');return [],measure(f.PRIOR_SIZE)
    monkeypatch.setattr(f.d,'link_packed',link)
    assert f.build(root,out,'e',60,2)==0 and calls==[0,1]
    assert f.q.read(out/'report.json')['status']=='ELF07F_CHECKPOINTED'
    assert f.build(root,out,'e',60,61)==0 and calls==list(range(61))
    r=f.q.read(out/'report.json');assert r['status']=='ELF07F_NO_NET_SAVINGS' and r['saved_bytes']==0
    with pytest.raises(ValueError,match='immutable'):f.build(root,out,'e',60,61)
