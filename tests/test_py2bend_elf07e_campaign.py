import json, shutil, subprocess
from pathlib import Path
import pytest
from tools.python3_to_bend2 import elf07e_campaign as e


def source():
    regs=[f'r{i}' for i in range(14)];regs.insert(6,'rp');args='Env e, Term* sp, u32 seq, u32 rn, '+', '.join('Term '+r for r in regs);allargs='e, sp, seq, rn, '+', '.join(regs)
    prefix='static __attribute__((noinline)) Term ';names=[f'WL_FID_SOG_f{i}' for i in range(1,7)]
    code='typedef unsigned long long Term,u64; typedef unsigned u32; typedef struct {Term* mem;Term* alc;} Env;\n'+ '\n'.join(prefix+n+'('+args+');' for n in names)+'\n'
    code+='typedef Term (*WlFn)('+args+');\nstatic WlFn const wl_tab[]={'+', '.join(names)+'};\n'
    for i,n in enumerate(names):
        if i==5:body='return r0;'
        else:
            value=[1,8,11,23,9][i]; offset='r0' if i<3 else 'r1';tag='3ull' if i<4 else '2ull'
            body=f'u64 _nd_0 = {offset}; r0 = (((u64)({tag}) << 56) | ((u64)({value}) << 40) | (u64)(_nd_0)); __attribute__((musttail)) return wl_tab[5]({allargs});'
        code+=prefix+n+'('+args+'){ '+body+' }\n'
    code+='int main(void){ Env e={0}; Term stack[2]={0}; Term* sp=stack; u32 seq=0,rn=1; static Term '+', '.join(regs)+'; r0=7; r1=12; Term a=wl_tab[0]('+allargs+'); r0=7; Term b=wl_tab[1]('+allargs+'); r0=7; Term c=wl_tab[2]('+allargs+'); return a!=((3ull<<56)|(1ull<<40)|7) || b!=((3ull<<56)|(8ull<<40)|7) || c!=((3ull<<56)|(11ull<<40)|7); }\n'
    return code.encode()

def groups(data):
    r={}
    for kind,name,st,en,parts in e.s.functions(data):
        if kind!='definition':continue
        a,b,c,*_=e.s.normalize(*parts);row=dict(name=name.decode(),preprocessed_offset=st,preprocessed_end=en,exact=a.hex(),integer=b.hex(),combined=c.hex(),native_bytes=62)
        r.setdefault(b.hex(),[]).append(row)
    return {k:v for k,v in r.items() if len(v)>1 and len({x['exact'] for x in v})>1}


def test_actual_shape_and_execution(tmp_path):
    data=source();plans,diag=e.plan(data,groups(data),require_preserve_none=False)
    assert len(plans)==1 and len(plans[0]['members'])==3,diag
    out=e.render(data,plans);assert plans[0]['helper'].encode() in out
    assert b'__attribute__((musttail)) return '+plans[0]['helper'].encode() in out
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    for label,code in [('ref',data),('candidate',out)]:
        f=tmp_path/(label+'.c');f.write_bytes(code);exe=tmp_path/label;subprocess.run([cc,'-std=c11','-Oz',str(f),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)


def test_two_families_and_no_overlap(tmp_path):
    data=source().replace(b'(2ull) << 56',b'(3ull) << 56');plans,diag=e.plan(data,groups(data),require_preserve_none=False)
    assert len(plans)==2 and sum(len(g['members']) for g in plans)==5,diag
    out=e.render(data,plans);assert len({g['helper'] for g in plans})==2
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    f=tmp_path/'many.c';f.write_bytes(out);subprocess.run([cc,'-std=c11','-Oz',str(f),'-o',str(tmp_path/'many')],check=True);subprocess.run([str(tmp_path/'many')],check=True)


def test_reject_other_field_and_padding():
    data=source().replace(b'<< 40',b'<< 41');plans,diag=e.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['OUTSIDE_D2_TAGGED_FIELD']>=1
    data=source().replace(b'return r0;',b'return r0+rp;');plans,diag=e.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['padding']['unclassified']==1


def test_census_drift_is_fatal():
    data=source();g=groups(data);next(iter(g.values()))[0]['preprocessed_offset']+=1
    with pytest.raises(ValueError,match='offset/identity drift'):e.plan(data,g,require_preserve_none=False)


def test_reject_multi_token_variation():
    data=source().replace(b'(8) << 40',b'(8) << 41');plans,diag=e.plan(data,groups(data),require_preserve_none=False);assert not plans and diag['excluded']['NOT_ONE_VARYING_TOKEN']>=1


def test_render_overlap():
    with pytest.raises(ValueError,match='Overlapping'):e.render(b'abc',[{'edits':[(0,2,b'a'),(1,3,b'b')]}])


def test_checkpoint_hashes_and_policy(tmp_path):
    i={'policy':'one'};p=tmp_path/'report.json';control=tmp_path/'control.o';obj=tmp_path/'part.o';proof=tmp_path/'transformation.json'
    for f in (control,obj,proof):f.write_bytes(f.name.encode())
    def objrow(f):return dict(sha256=e.q.digest(f),bytes=f.stat().st_size,text_bytes=20 if f==control else 10,eh_frame_bytes=5)
    r=dict(identity=i,partition=1,status='ADMITTED_OBJECT',control_status='BYTE_IDENTICAL_OBJECT',local_saved_bytes=10,selected_functions=2,selected_families=1,control_object=objrow(control),candidate_object=objrow(obj),transformation_sha256=e.q.digest(proof),attempts=[dict(object=objrow(obj),family_economics=[{'saved_native_bytes':10,'functions':2}])]);e.q.save(p,r)
    assert e.checkpoint(tmp_path,i,1)==r
    with pytest.raises(ValueError,match='Invalid completed'):e.checkpoint(tmp_path,{'policy':'two'},1)
    obj.write_bytes(b'bad')
    with pytest.raises(ValueError,match='Artifact identity mismatch'):e.checkpoint(tmp_path,i,1)


def test_family_economics_checks_aliases(monkeypatch):
    plans=[dict(key='k',helper='h',members=[dict(name='a'),dict(name='b')],original_native_bytes=124)]
    rows=[dict(names=['a'],bytes=10),dict(names=['b'],bytes=10),dict(names=['h'],bytes=65)];monkeypatch.setattr(e.p,'scan',lambda *a:(rows,{}));assert e.economics(Path('x'),plans,1)[0]['saved_native_bytes']==39
    rows[0]['names']=['a','alias']
    with pytest.raises(ValueError,match='Missing or aliased'):e.economics(Path('x'),plans,1)


def test_checkpointed_campaign_resume_and_final_link(tmp_path,monkeypatch):
    root=tmp_path;out=root/'campaign';auth={'packed':'pinned'};identity={'authority':auth,'pilot':{'object_sha256':'mock'}};source=root/'source';byid={i:root/f'base{i}' for i in range(61)};cr={'partitions':[{'partition':i} for i in byid]};calls=[]
    pilot=root/e.d.BASE/e.PILOT/'part.o';pilot.parent.mkdir(parents=True);pilot.write_bytes(b'pilot')
    monkeypatch.setattr(e.p,'packed_authority',lambda r:(source,auth));monkeypatch.setattr(e.m,'verified_link',lambda *a:(None,None,byid));monkeypatch.setattr(e,'identity_for',lambda *a:(identity,cr,root/'inventory'));monkeypatch.setattr(e,'inventory',lambda *a:{i:{} for i in byid});monkeypatch.setattr(e.m,'object_sections',lambda p:{'text_bytes':100,'eh_frame_bytes':10})
    def process(root,folder,part,*args):
        calls.append(part);folder.mkdir(parents=True);r=dict(identity=identity,partition=part,status='NO_COMPATIBLE_FAMILIES');e.q.save(folder/'report.json',r);return r
    monkeypatch.setattr(e,'process',process)
    def measure(size):return dict(bytes=size,security={'pie':True},relocations={'relative_total':2,'rela_types':{}},unwind={'gnu_eh_frame_segment':True},category_bytes={'text':size})
    monkeypatch.setattr(e.m,'measure',lambda p:measure(118331472))
    def link(root,src,dest,ctx):
        assert ctx[2][1]==pilot;assert all(ctx[2][i]==byid[i] for i in byid if i!=1);dest.write_bytes(b'candidate');return [],measure(e.PILOT_SIZE)
    monkeypatch.setattr(e.d,'link_packed',link)
    assert e.build(root,out,e.CENSUS,60,2)==0;assert calls==[0,1];assert e.q.read(out/'report.json')['status']=='ELF07E_CHECKPOINTED'
    assert e.build(root,out,e.CENSUS,60,61)==0;assert calls==list(range(61));r=e.q.read(out/'report.json');assert r['status']=='ELF07E_NO_NET_SAVINGS' and r['pilot_object_retained'] and r['linked_functions']==274 and r['completed_partitions']==61
    with pytest.raises(ValueError,match='immutable'):e.build(root,out,e.CENSUS,60,61)


def test_native_objects_preserve_dispatch(tmp_path):
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    data=source();data=data[:data.index(b'int main(void)')]+b'\nTerm dispatch(unsigned n, Env e, Term* sp){ return wl_tab[n](e, sp, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0); }\n'
    plans,_=e.plan(data,groups(data),require_preserve_none=False);assert len(plans)==1
    objs=[]
    for label,code in [('ref',data),('shared',e.render(data,plans))]:
        f=tmp_path/(label+'.c');o=tmp_path/(label+'.o');f.write_bytes(code);subprocess.run([cc,'-std=c11','-Oz','-c',str(f),'-o',str(o)],check=True);objs.append(o)
    assert e.d.table_slots(objs[0])==e.d.table_slots(objs[1])==[f'WL_FID_SOG_f{i}' for i in range(1,7)]
    assert len(e.economics(objs[1],plans,1))==1
