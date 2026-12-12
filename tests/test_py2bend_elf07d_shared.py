import shutil,subprocess
import pytest
from tools.python3_to_bend2 import elf07d_shared as d

def fixture(width=12):
    regs=[f'r{i}' for i in range(width)];regs.insert(6,'rp');args='Env e, Term* sp, u32 seq, u32 rn, '+', '.join('Term '+r for r in regs);allargs='e, sp, seq, rn, '+', '.join(regs);prefix='static __attribute__((noinline)) Term '
    names=['WL_FID_SOG_f1','WL_FID_SOG_f2','WL_FID_SOG_f3']
    decls='\n'.join(prefix+n+'('+args+');' for n in names)
    src='typedef unsigned long long Term; typedef unsigned u32; typedef struct {Term* mem;} Env;\n'+decls+'\n'
    src+='typedef Term (*WlFn)('+args+');\nstatic WlFn const wl_tab[]={'+', '.join(names)+'};\n'
    for i,n in enumerate(names[:2]):
        src+=prefix+n+'('+args+'){ r0 = r0 + ('+str(i+7)+'); if(rn==0) return r0; rn--; __attribute__((musttail)) return wl_tab[seq]('+allargs+'); }\n'
    src+=prefix+names[2]+'('+args+'){return r0;}\n'
    src+='int main(void){ Env e={0}; Term stack[2]={0}; Term* sp=stack; u32 seq=0,rn=100000; Term '+', '.join(r+'=0' for r in regs)+'; if(wl_tab[0]==wl_tab[1])return 1; Term a=wl_tab[0]('+allargs+'); seq=1; Term b=wl_tab[1]('+allargs+'); return a!=700007 || b!=800008; }\n'
    # Main uses the same bank declaration shape as real code (initialization is
    # separate so the padding auditor can classify it).
    src=src.replace('Term '+', '.join(r+'=0' for r in regs)+';', 'static Term '+', '.join(regs)+'; ')
    return src.encode(),names[:2]

def test_rewrite_preserves_identities_and_musttail(tmp_path):
    cc=shutil.which('clang');
    if not cc:pytest.skip('clang unavailable')
    src,names=fixture();assert d.pad_audit(src)['status']=='PAD_FORWARD_ONLY';rewritten,plan=d.rewrite(src,names,require_preserve_none=False);assert plan['parameter_values']=={names[0]:7,names[1]:8};assert plan['functions']==2
    for label,data in [('reference',src),('shared',rewritten)]:
        c=tmp_path/(label+'.c');c.write_bytes(data);exe=tmp_path/label;subprocess.run([cc,'-std=c11','-Oz',str(c),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True,timeout=15)

def test_padding_observation_rejected():
    src,names=fixture();src=src.replace(b'return r0;',b'return r0+rp;',1);assert d.pad_audit(src)['unclassified']==1
    with pytest.raises(ValueError,match='Unproved padding'):d.rewrite(src,names,require_preserve_none=False)

def test_multiple_varying_tokens_rejected():
    src,names=fixture();src=src.replace(b'r0 + (8)',b'r0 - (8)');
    with pytest.raises(ValueError,match='exactly one'):d.rewrite(src,names,require_preserve_none=False)

def test_sensitive_constant_context_rejected():
    src,names=fixture();src=src.replace(b'r0 + (7)',b'r0 + sizeof(7)').replace(b'r0 + (8)',b'r0 + sizeof(8)')
    with pytest.raises(ValueError,match='Constant-expression'):d.rewrite(src,names,require_preserve_none=False)

def test_signature_guard():
    with pytest.raises(ValueError,match='Unexpected evaluator ABI'):d.arg_names(b'(Env e, Term* sp, u32 seq, u32 rn, Term r0, Term rp)')

def test_pad_string_and_comments_not_observations():
    src,_=fixture();assert d.pad_audit(src+b'\n/* rp */ const char *s="rp";')['unclassified']==0


def test_native_wide_fixture(tmp_path):
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    r=d.native_fixture(cc,tmp_path/'fixture',177,120,preserve=False)
    assert r['status']=='FIXTURE_DIFFERENTIAL_PASS' and r['argument_count']==182


def test_unsupported_values_retained():
    src,names=fixture();src=src.replace(b'r0 + (7)',b'r0 + (0)')
    with pytest.raises(ValueError,match='No supported varying'):d.rewrite(src,names,require_preserve_none=False)


def test_table_slots_actual_object(tmp_path):
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    c=tmp_path/'table.c';o=tmp_path/'table.o'
    c.write_text('static __attribute__((noinline)) int WL_FID_a(int x){return x+1;} static __attribute__((noinline)) int WL_FID_b(int x){return x+2;} static int (*volatile wl_tab[])(int)={WL_FID_a,WL_FID_b}; int dispatch(int n,int x){return wl_tab[n](x);}')
    subprocess.run([cc,'-Oz','-c',str(c),'-o',str(o)],check=True)
    assert d.table_slots(o)==['WL_FID_a','WL_FID_b']


def test_native_partition1_width_and_two_word_environment(tmp_path):
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang unavailable')
    r=d.native_fixture(cc,tmp_path/'fixture',14,120,preserve=False)
    assert r['status']=='FIXTURE_DIFFERENTIAL_PASS' and r['argument_count']==19
    assert r['environment_words']==2 and r['tail_steps_per_arm']==100000
    for arm in ('reference','shared'):
        data=(tmp_path/'fixture'/f'{arm}.c').read_text()
        assert 'Term* mem; Term* alc;' in data
        assert 'e.mem[0] + e.alc[0]' in data
        assert 'WlFn volatile address0' in data


def test_compile_failure_surfaces_actual_diagnostic(tmp_path):
    import sys
    log=tmp_path/'error.log'
    with pytest.raises(RuntimeError,match='actual compiler diagnostic'):
        d.execute([sys.executable,'-c','import sys; print("actual compiler diagnostic",file=sys.stderr); sys.exit(1)'],tmp_path,log,10)
    assert 'actual compiler diagnostic' in d.diagnostic_tail(log)


@pytest.mark.parametrize('fail',[False,True])
def test_fixture_recheck_retains_prior_failure_without_rebuilding(tmp_path,monkeypatch,fail):
    import json,sys
    from pathlib import Path
    cc=Path(sys.executable);auth={'packed':'reference'};prior='a'*32
    previous=tmp_path/d.BASE/prior;previous.mkdir(parents=True);(previous/'fixture').mkdir()
    old={'schema':'py2bend.elf07d.v1','authority':auth,'status':'FAIL','diagnostic':'CalledProcessError: fixture/reference.c','partition':1,'transformation':{'argument_count':19}}
    d.q.save(previous/'report.json',old);log=previous/'fixture/reference.compile.log';log.write_text('original compiler error\n');old_hash=d.q.digest(previous/'report.json')
    monkeypatch.setattr(d.p,'packed_authority',lambda root:(root/'baseline',auth))
    ctx=({'stages':{'ELF_LINK':{'command':[str(cc)]}}},None,None,None,[{'partition':1,'compiler_sha256':d.q.digest(cc)}])
    monkeypatch.setattr(d.m,'verified_link',lambda root,src:(None,ctx,{}))
    def fixture(compiler,out,width,timeout):
        assert compiler==cc and width==14
        if fail:raise RuntimeError('new compiler error')
        return {'status':'FIXTURE_DIFFERENTIAL_PASS','environment_words':2}
    monkeypatch.setattr(d,'native_fixture',fixture)
    out=tmp_path/'new';assert d.fixture_recheck(tmp_path,out,prior,60)==int(fail)
    report=json.loads((out/'report.json').read_text());assert report['prior_reference_diagnostic']=='original compiler error\n'
    assert report['prior_report_sha256']==old_hash and d.q.digest(previous/'report.json')==old_hash
    assert report['status']==('FAIL' if fail else 'ELF07D1_FIXTURE_PASS')
    if fail:assert 'new compiler error' in report['diagnostic']

# D2: verify the retained-object witness and control admission separately from
# the historical synthetic fixture. Live preserve_none execution is not mocked
# into a claim of qualification.
def test_d2_real_objdump_witness(tmp_path):
    cc=shutil.which('clang')
    if not cc or not shutil.which('objdump'):pytest.skip('native tools unavailable')
    src,names=fixture();variant,manifest=d.rewrite(src,names,require_preserve_none=False)
    for label,data,expected in [('reference',src,set(names)),('candidate',variant,set(names)|{d.HELPER.decode()})]:
        c=tmp_path/(label+'.c');o=tmp_path/(label+'.o');c.write_bytes(data)
        subprocess.run([cc,'-std=c11','-Oz','-c',str(c),'-o',str(o)],check=True)
        asm=tmp_path/(label+'-functions.asm');r=d.native_evidence(o,expected,asm,60)
        assert r['functions']==len(expected) and set(r['per_function'])==expected
        assert r['object_sha256']==d.q.digest(o) and r['disassembly_sha256']==d.q.digest(asm)
        assert r['totals']['instructions']>0 and 'not' in r['scope'].lower()
    evidence=d.source_evidence(manifest)
    assert evidence['reference']['musttail_tokens']==evidence['shared']['musttail_tokens']==1
    assert 'Not a dataflow' in evidence['scope']


def test_d2_disassembly_counters_and_missing_symbols():
    import io
    listing='''0000000000000000 <other>:
   0: ret
0000000000000001 <WL_FID_a>:
   1: push %rbp
   2: mov 0x8(%rsp),%rax
   3: call 10 <external>
   8: jmp *%rax
000000000000000a <other2>:
   a: ret
'''
    out=io.StringIO();r=d.disassembly_summary(io.StringIO(listing),['WL_FID_a'],out)
    assert r['totals']=={'instructions':4,'stack_relative_operands':2,'push_pop':1,'call':1,'jump':1}
    assert '<other>' not in out.getvalue()
    with pytest.raises(ValueError,match='Incomplete'):d.disassembly_summary(io.StringIO(listing),['missing'],io.StringIO())


def d2_receipt():
    ref='a'*64;candidate='b'*64
    return dict(schema='py2bend.elf07d.v2',control_status='BYTE_IDENTICAL_PACKED_EXECUTABLE',actual_source_control=dict(status='ACTUAL_RETAINED_PARTITION_COMPILED',control_sha256=d.p.PACK_SHA,reference_dispatch_slots=3),dispatch_slots_preserved=3,control_elf=dict(sha256=d.p.PACK_SHA,bytes=118331472),control_object=dict(sha256=ref),candidate_object=dict(sha256=candidate),native_comparison=dict(status='MEASURED',reference=dict(object_sha256=ref),candidate=dict(object_sha256=candidate)))


def test_d2_control_admission_requires_real_receipt():
    r=d2_receipt();assert d.real_control_admitted(r)
    r['schema']='py2bend.elf07d.v1';r['native_fixture']={'status':'FIXTURE_DIFFERENTIAL_PASS'}
    assert not d.real_control_admitted(r)


@pytest.mark.parametrize('key',['control_status','actual_source_control','dispatch_slots_preserved','control_elf','control_object','candidate_object','native_comparison'])
def test_d2_missing_control_evidence_blocks_admission(key):
    r=d2_receipt();r.pop(key);assert not d.real_control_admitted(r)


@pytest.mark.parametrize('failure',[None,'reference','candidate','peer_drift'])
def test_d2_operational_comparison(tmp_path,monkeypatch,failure):
    import sys,types,json
    root=tmp_path;out=root/'experiment';out.mkdir();auth={'packed':'reference'}
    ref=root/'runtime/reports/elf05'/d.p.PACK_RUN/'A/slh-linux-x86_64';ref.parent.mkdir(parents=True);ref.write_bytes(b'qualified baseline')
    dest=out/'slh-linux-x86_64';dest.write_bytes(b'transformed')
    seh=root/'seh-linux-x86_64';seh.write_bytes(b'pinned SEH')
    baseline=dict(bytes=118331472,sha256=d.p.PACK_SHA,security={'pie':True});candidate=dict(bytes=118331464,sha256=d.q.digest(dest),security={'pie':True})
    r=d2_receipt();r.update(status='ELF07D_EXPERIMENT_LINKED_NOT_QUALIFIED',authority=auth,saved_bytes=8,baseline=baseline,candidate=candidate)
    for key,filename in [('control_object','control.o'),('candidate_object','part.o')]:
        p=out/filename;p.write_bytes(filename.encode());r[key]['sha256']=d.q.digest(p)
    for label,key in [('reference','control_object'),('candidate','candidate_object')]:
        asm=out/(label+'-functions.asm');asm.write_text('actual disassembly witness');r['native_comparison'][label].update(object_sha256=r[key]['sha256'],disassembly=asm.name,disassembly_sha256=d.q.digest(asm))
    detail=out/'native-comparison.json';detail.write_text('{}');r['native_comparison']['detail_sha256']=d.q.digest(detail)
    transform=out/'transformation.json';transform.write_text('{}');r['transformation_sha256']=d.q.digest(transform);d.q.save(out/'report.json',r)
    # Stub only the external lab and large-file verification; exercise actual
    # sequencing, independent manifests, report persistence and fail-closed logic.
    oldverify=d.q.verify
    def verify(path,sha,size=None):
        if path==ref:assert sha==d.p.PACK_SHA and size==118331472;return path
        if path==dest:assert sha==candidate['sha256'] and size==candidate['bytes'];return path
        return oldverify(path,sha,size)
    monkeypatch.setattr(d.q,'verify',verify);monkeypatch.setattr(d.p,'packed_authority',lambda root:(ref,auth));monkeypatch.setattr(d.m,'measure',lambda p:baseline if p==ref else candidate)
    calls=[]
    def stage_pair(stage,exe,seh,candidate_name):
        stage.mkdir();return {candidate_name:(baseline['bytes'],baseline['sha256']) if exe==ref else (candidate['bytes'],candidate['sha256']),seh.name:(seh.stat().st_size,d.q.digest(seh))}
    def stage_inputs(root,staged,lane):
        staged.mkdir();data={'source_revision':'pinned','source_and_peer_sha256':{'peer':'different' if failure=='peer_drift' and staged.parent.name=='candidate' else 'same'}};d.q.save(staged/'input-manifest.json',data);return {}
    def run_guest(arm,image,staged,stage,lane):
        calls.append((arm.name,image));status='FAIL' if failure==arm.name else 'PASS';return {'status':status,'cleanup_exit':0,'guest':{'gates':{k:{'status':status} for k in d.q.GATES}}}
    native=types.ModuleType('tools.native_managed');native.candidate=types.SimpleNamespace(pinned_seh=lambda r:seh,stage_pair=stage_pair,admit_guest=lambda lane,g,*a,**kw:g['status']=='PASS');native.run=types.SimpleNamespace(command=lambda *a,**kw:b'linux',build_image=lambda r:'same-image',stage_inputs=stage_inputs,save=d.q.save,run_guest=run_guest,TAG='pinned-seh',SOURCE='pinned')
    monkeypatch.setitem(sys.modules,'tools.native_managed',native)
    assert d.accept(root,out)==int(failure is not None)
    report=json.loads(next((out/'acceptance').glob('*/report.json')).read_text())
    assert calls[0]==('reference','same-image')
    if failure in ('reference','peer_drift'):assert len(calls)==1
    else:assert calls==[('reference','same-image'),('candidate','same-image')]
    assert report['status']==('FAIL' if failure else 'ELF07D_EXPERIMENT_REQUESTED_GATES_PASS')
    if failure is None:assert set(report['gate_comparison'])==d.q.GATES
    if failure=='peer_drift':assert 'peer inputs differ' in report['diagnostic']


@pytest.mark.parametrize('bad_control',[False,True])
def test_d2_pilot_uses_real_source_before_candidate(tmp_path,monkeypatch,bad_control):
    import sys,types,json
    from pathlib import Path
    if not shutil.which('objcopy') or not shutil.which('nm'):pytest.skip('binutils unavailable')
    # Use a small real-source-shaped input to exercise actual preprocessing
    # receipt/fingerprint checking, rewriting, and control/candidate ordering.
    # Compiler/link operations are stubbed here; no certified-compiler claim.
    src,names=fixture();src=src.replace(b'__attribute__((noinline)) Term',b'__attribute__((noinline)) __attribute__((preserve_none)) Term')
    folder=tmp_path/'full'/'part001';folder.mkdir(parents=True);program=folder/'program.c';program.write_bytes(src)
    cfile=tmp_path/'baseline.o';cfile.write_bytes(b'baseline object');source=tmp_path/'full'/'linked.bin';cc=Path(sys.executable);loc=Path(shutil.which('objcopy'));auth={'packed':'baseline'}
    crpath=tmp_path/'census'/'report.json';crpath.parent.mkdir();inv=crpath.parent/'specializations.jsonl';rows=[]
    for kind,name,start,end,parts in d.s.functions(src):
        if kind=='definition' and name.decode() in names:
            fingerprint=d.s.normalize(*parts)[2].hex();rows.append(dict(partition=1,combined=fingerprint,name=name.decode(),preprocessed_offset=start,preprocessed_end=end,native_bytes=20))
    assert len(rows)==2 and rows[0]['combined']==rows[1]['combined'];monkeypatch.setattr(d,'FAMILY',rows[0]['combined']);inv.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    cr={'partitions':[dict(partition=1,object_sha256=d.q.digest(cfile),source_sha256=d.q.digest(program),preprocessed_sha256=d.q.digest(program))]};d.q.save(crpath,cr)
    spec={'partition':1,'compiler_sha256':d.q.digest(cc),'localizer_sha256':d.q.digest(loc),'inputs':{'program.c':d.q.digest(program)}};ctx=({'stages':{'ELF_LINK':{'command':[str(cc)]}}},source,None,None,[spec])
    monkeypatch.setattr(d.p,'packed_authority',lambda r:(source,auth));monkeypatch.setattr(d.m,'verified_link',lambda r,s:(types.SimpleNamespace(exports=lambda *a:[]),ctx,{1:cfile}));monkeypatch.setattr(d,'census',lambda *a:(crpath,cr,inv));monkeypatch.setattr(d,'table_slots',lambda p:names);monkeypatch.setattr(d.m,'object_sections',lambda p:{})
    monkeypatch.setattr(d,'execute',lambda cmd,cwd,log,timeout:Path(cmd[-1]).write_bytes(src))
    def forbidden(*a,**kw):raise AssertionError('Synthetic fixture reached live admission path')
    monkeypatch.setattr(d,'native_fixture',forbidden);events=[]
    def compile_object(c,cc,loc,nm,part,work,out,exports,timeout):
        events.append(out.name)
        if out.name=='control.o':assert (work/'program.c').read_bytes()==src;out.write_bytes(b'control');return {'sha256':d.q.digest(out)}
        assert d.HELPER in (work/'program.c').read_bytes();raise RuntimeError('candidate compiler diagnostic')
    monkeypatch.setattr(d,'compile_object',compile_object)
    def link_packed(root,src,out,ctx):
        events.append(out.name);out.write_bytes(b'control elf');return [],dict(sha256=d.p.PACK_SHA,bytes=118331472)
    monkeypatch.setattr(d,'link_packed',link_packed)
    verify=d.q.verify
    def check(path,sha,size=None):
        if path.name=='control-elf':
            if bad_control:raise ValueError('Control hash mismatch')
            assert sha==d.p.PACK_SHA and size==118331472;return path
        return verify(path,sha,size)
    monkeypatch.setattr(d.q,'verify',check)
    monkeypatch.setattr(d,'native_evidence',lambda *a,**kw:dict(object_sha256=d.q.digest(a[0]),totals={},per_function={}))
    out=tmp_path/'experiment';assert d.pilot(tmp_path,out,1,None,60)==1;r=d.q.read(out/'report.json')
    assert r['schema']=='py2bend.elf07d.v2' and 'native_fixture' not in r
    if bad_control:
        assert events==['control.o','control-elf'] and r['phase']=='ACTUAL_CONTROL_LINK' and 'Control hash mismatch' in r['diagnostic']
    else:
        assert events==['control.o','control-elf','part.o'] and r['control_status']=='BYTE_IDENTICAL_PACKED_EXECUTABLE' and r['phase']=='CANDIDATE_COMPILE' and 'candidate compiler diagnostic' in r['diagnostic']
    assert program.read_bytes()==src
