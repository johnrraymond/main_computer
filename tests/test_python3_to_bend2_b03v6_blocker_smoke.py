from pathlib import Path
import shutil, subprocess, sys
import pytest
from tools.python3_to_bend2 import b03v6_blocker_smoke as smoke, b03v6_partition as part
from tools.python3_to_bend2 import b03v_native_bakeoff as bake

@pytest.mark.parametrize('maker',[smoke.financial_source,smoke.async_source])
def test_real_probe_partition(tmp_path,maker):
    code,forced,expected=maker(tmp_path)
    p=tmp_path/'plan';m=smoke.plan_files(p,code,forced=forced)
    assert len(m['parts'])>=2 and expected
    assert smoke.verify_plan(p,code,m)
    assert set(forced)<=set(m['specs'])
    for n,i in forced.items():assert m['specs'][n]['owner']==i
    assert len({n for p in m['parts'] for n in p['owned']})==m['functions']
    x=next(x for x in m['parts'] if x['imports']);d=p/f'part{x["id"]:03}'/'program.bend';s=d.read_text();n=x['imports'][0];target=m['specs'][n]['id'];d.write_text(s.replace(f'Link.req{target}(',f'Link.req{target+100000}(',1))
    with pytest.raises(ValueError):smoke.verify_plan(p,code,m)


def test_native_bridge_nested_calls(tmp_path):
    cc=shutil.which('cc')
    if not cc or sys.platform!='linux':pytest.skip('Linux C compiler required')
    specs={'a':{'id':2,'owner':1,'arity':1},'b':{'id':3,'owner':2,'arity':1},'root':{'id':4,'owner':0,'arity':1}}
    (tmp_path/'b03v6_parts.h').write_text(part.header(specs,[{}, {}, {}]))
    shutil.copy2(smoke.DRIVER.with_name("b03v6_driver.c"),tmp_path/'driver.c')
    # A -> B -> root -> B -> A is a reentrant cycle with a shared logical
    # call stack; each callback dispatches incoming calls while waiting.
    (tmp_path/'fixture.c').write_text(r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <stddef.h>
unsigned b03v6_call(unsigned,unsigned,const char **,const size_t *);
unsigned b03v6_wait(void);const char *b03v6_arg(unsigned,size_t *);
unsigned b03v6_reply(const char *,size_t);char *b03v6_take(size_t *);
static unsigned active_depth;
static unsigned dispatch(unsigned ev);
static char *call(unsigned id,const char *s){size_t n=strlen(s);unsigned ev=b03v6_call(id,1,&s,&n);while(ev!=1){assert(ev>=2);ev=dispatch(ev);}char *p=b03v6_take(&n);assert(n==strlen(p));return p;}
static unsigned dispatch(unsigned ev){size_t n;const char *a=b03v6_arg(0,&n);assert(n==1);char ch=a[0];assert(ch>='0'&&ch<='4');char buf[2]={ch-1,0};active_depth++;char *r=NULL;
 if(ch=='0')r=strdup("answer");else r=call(ev==2?3:ev==3?4:2,buf);
 assert(!strcmp(r,"answer"));active_depth--;unsigned next=b03v6_reply(r,strlen(r));free(r);return next;}
int b03v6_part0(int argc,char **argv){(void)argc;(void)argv;char *p=call(2,"4");assert(!strcmp(p,"answer"));free(p);assert(!active_depth);puts("OK");return 0;}
static int worker(void){unsigned ev=b03v6_wait();while(ev){assert(ev>=2);ev=dispatch(ev);}return 0;}
int b03v6_part1(int a,char **b){(void)a;(void)b;return worker();}
int b03v6_part2(int a,char **b){(void)a;(void)b;return worker();}
''')
    subprocess.run([cc,'-std=gnu11','-O0','-pthread','driver.c','fixture.c','-o','linked'],cwd=tmp_path,check=True)
    r=subprocess.run([str(tmp_path/'linked')],cwd=tmp_path,capture_output=True,text=True,timeout=10)
    assert r.returncode==0 and r.stdout.strip()=='OK',r.stderr
    assert (tmp_path/'bridge-receipt.txt').read_text().splitlines()[0]=='depth 5'
    import os
    r=subprocess.run([str(tmp_path/'linked')],cwd=tmp_path,capture_output=True,text=True,env={**os.environ,'B03V6_REFUSE_REPLY':'1'},timeout=10)
    assert r.returncode==97 and 'injected reply failure' in r.stderr


def test_fdb_safety_boundary_source(tmp_path):
    src,_,_=smoke.fdb.transaction_source(smoke.ROOT);code=smoke.Compiler(src,'probe.py').compile(service_entry=True)
    target=smoke.link.name('probe','_configure_fdb_transaction_safety');m=smoke.plan_files(tmp_path/'fdb',code,forced={target:1})
    assert m['specs'][target]['owner']==1
    assert smoke.verify_plan(tmp_path/'fdb',code,m)


def test_flow_decoder_matches_tags_without_duplicate_consumption():
    code,wires=smoke.flow_codec_source()
    _,blocks=bake.parse(code)
    decoder=blocks['Link.unpack']
    assert 'U32.is_eq' not in decoder
    assert 'Link.unpack_n' not in part.COMMON
    for pattern,constructor in [('Chr{110},SNil{}','SFNormal{}'),('Chr{114},rest','SFReturn{rest}'),('Chr{101},rest','SFError{rest}'),('Chr{98},SNil{}','SFBreak{}'),('Chr{99},SNil{}','SFContinue{}')]:
        assert f'case SCon{{{pattern}}}:\n      IO.pure(ServiceFlow,{constructor})' in decoder
    assert 'case _:\n      IO.die(ServiceFlow,1,"invalid flow reply")' in decoder
    assert wires==['n','rH123','eH456','b','c','r','e']
    for wire in wires:
        assert f'Link.unpack("{wire}")' in blocks['main']


def test_build_failure_retains_and_prints_compiler_diagnostic(tmp_path,monkeypatch,capsys):
    folder=tmp_path/'plan';folder.mkdir();d=folder/'part000';d.mkdir();src=d/'program.bend';src.write_text('input')
    compiler=tmp_path/'compiler';compiler.write_text('fixture')
    monkeypatch.setattr(smoke.shutil,'which',lambda _:str(compiler))
    def fail(dest,row,label,cmd,**kwargs):
        (dest/(label+'.stderr.log')).write_text('ownership failure sentinel')
        return {'status':'FAILED'}
    monkeypatch.setattr(smoke.bake,'budget_stage',fail)
    result=smoke.build_object(folder,{'id':0,'source_sha256':smoke.split.digest(src),'asset_sha256':{}},str(compiler),str(compiler),{},2**30,None)
    assert result['status']=='BEND_TO_C_FAILED'
    assert result['diagnostic']=='ownership failure sentinel'
    assert 'ownership failure sentinel' in capsys.readouterr().out


def test_failed_codec_defers_proofs_and_full_build(tmp_path,monkeypatch):
    monkeypatch.setenv('CC','/usr/bin/clang-19')
    monkeypatch.setattr(smoke.shutil,'which',lambda _: '/fixture/bend')
    monkeypatch.setattr(smoke.subprocess,'check_output',lambda *a,**kw:'bend 2.0.40\n')
    monkeypatch.setattr(smoke.split,'retained',lambda *a:(b'fixture',{'bend_sha256':'fixture','source_sha256':{}},lambda:None))
    monkeypatch.setattr(smoke,'run_flow_codec',lambda *a:{'status':'BEND_TO_C_FAILED'})
    r=smoke.run(tmp_path/'run',tmp_path/'prior',2**30,None,2400)
    assert r['status']=='BLOCKERS_RECORDED'
    assert r['stages']['SOURCE_LAWS']['status']=='DEFERRED_NATIVE_BLOCKERS'
    assert r['stages']['LEAN_PARTITION_MANIFEST']['status']=='DEFERRED_NATIVE_BLOCKERS'
    assert r['stages']['SCHEDULER_NATIVE']['status']=='BLOCKED_BY_FLOW_CODEC'
    assert r['stages']['FULL_BINARY']['status']=='BLOCKED_BY_PRECONDITIONS'
    assert not r['production_promotion']


def test_concurrent_probe_partition(tmp_path):
    code,forced,expected=smoke.concurrent_source(tmp_path)
    m=smoke.plan_files(tmp_path/'plan',code,forced=forced)
    assert expected==['OK:B1;'] and smoke.verify_plan(tmp_path/'plan',code,m)
    assert len(m['parts'])==2
    for p in m['parts']:
        source=(tmp_path/'plan'/f'part{p["id"]:03}'/'program.bend').read_text()
        assert 'IO.sleep(1)' in source and 'IO.spawn(Unit,Link.serve(ticket))' in source
        assert 'Link.original_main()' in source if p['id']==0 else 'Link.original_main()' not in source


def test_mailbox_independent_progress_reply_identity_and_controls(tmp_path):
    cc=shutil.which('cc')
    if not cc or sys.platform!='linux':pytest.skip('Linux C compiler required')
    specs={'a':{'id':2,'owner':1,'arity':1},'b':{'id':3,'owner':0,'arity':1}}
    (tmp_path/'b03v6_parts.h').write_text(part.header(specs,[{},{}]))
    shutil.copy2(smoke.DRIVER,tmp_path/'driver.c')
    (tmp_path/'fixture.c').write_text(r'''
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <stddef.h>
#include <time.h>
unsigned b03v6_submit(unsigned,unsigned,unsigned,const char **,const size_t *);
unsigned b03v6_next(unsigned);unsigned b03v6_target(unsigned,unsigned);
char *b03v6_argument(unsigned,unsigned,unsigned,size_t *);
void b03v6_complete(unsigned,unsigned,const char *,size_t);
unsigned b03v6_ready(unsigned,unsigned);char *b03v6_collect(unsigned,unsigned,size_t *);void b03v6_stop(unsigned);
static void tick(void){struct timespec t={0,1000000};nanosleep(&t,NULL);}
static unsigned submit(unsigned p,unsigned id,const char *s){size_t n=strlen(s);return b03v6_submit(p,id,1,&s,&n);}
static unsigned next(unsigned p){unsigned t;while(!(t=b03v6_next(p)))tick();return t;}
static void equal(unsigned p,unsigned t,const char *s){size_t n;char *r=b03v6_collect(p,t,&n);assert(n==strlen(s)&&!strcmp(r,s));free(r);}
int b03v6_part0(int argc,char **argv){(void)argc;(void)argv;
 unsigned a=submit(0,2,"first"),b=submit(0,2,"second");assert(a!=b);
 unsigned cb=next(0);assert(b03v6_target(0,cb)==3);size_t n;char *v=b03v6_argument(0,cb,0,&n);assert(!strcmp(v,"callback"));free(v);
 b03v6_complete(0,cb,"ack",3);
 while(!b03v6_ready(0,a)||!b03v6_ready(0,b))tick();
 if(getenv("BAD_OWNER"))b03v6_collect(1,a,&n);
 equal(0,b,"second");equal(0,a,"first");
 if(getenv("BAD_REPLAY"))b03v6_collect(0,a,&n);
 b03v6_stop(0);puts("OK");return 0;}
int b03v6_part1(int argc,char **argv){(void)argc;(void)argv;unsigned a=next(1),b=next(1);assert(a!=b&&b03v6_target(1,a)==2&&b03v6_target(1,b)==2);
 unsigned cb=submit(1,3,"callback");while(!b03v6_ready(1,cb))tick();equal(1,cb,"ack");
 size_t n;char *v=b03v6_argument(1,b,0,&n);b03v6_complete(1,b,v,n);free(v);
 if(getenv("BAD_DUPLICATE"))b03v6_complete(1,b,"bad",3);
 v=b03v6_argument(1,a,0,&n);b03v6_complete(1,a,v,n);free(v);assert(next(1)==1);return 0;}
''')
    subprocess.run([cc,'-std=c11','-O0','-pthread','driver.c','fixture.c','-o','linked'],cwd=tmp_path,check=True)
    r=subprocess.run([str(tmp_path/'linked')],cwd=tmp_path,capture_output=True,text=True,timeout=10)
    assert r.returncode==0 and r.stdout.strip()=='OK',r.stderr
    assert (tmp_path/'bridge-receipt.txt').read_text().splitlines()[0]=='peak_pending 3'
    import json,os
    trace=[json.loads(x) for x in (tmp_path/'bridge-trace.jsonl').read_text().splitlines()]
    assert len(trace)==12 and {x['event'] for x in trace}=={'submit','claim','reply','collect'}
    for flag,error in [('B03V6_REFUSE_REPLY','injected reply failure'),('BAD_OWNER','foreign or premature reply collection'),('BAD_REPLAY','unknown or consumed ticket'),('BAD_DUPLICATE','foreign or duplicate completion')]:
        r=subprocess.run([str(tmp_path/'linked')],cwd=tmp_path,capture_output=True,text=True,env={**os.environ,flag:'1'},timeout=10)
        assert r.returncode==97 and error in r.stderr,(flag,r.stderr)


def test_differential_diagnostic_includes_expected_actual_and_paths(tmp_path,monkeypatch,capsys):
    def stage(d,row,label,cmd,**kwargs):
        (d/'EXECUTE.stdout.log').write_text('OK:B0;\n')
        (d/'EXECUTE.stderr.log').write_text('')
        (d/'bridge-receipt.txt').write_text('peak_pending 1\n4 1\n')
        (d/'bridge-trace.jsonl').write_text('{"event":"submit","ticket":2}\n')
        return {'status':'PASS','exit_code':0}
    monkeypatch.setattr(smoke.bake,'budget_stage',stage)
    r=smoke.execute(tmp_path,{},2**30,['OK:B1;'],minimum_pending=1)
    assert r['status']=='FAIL' and r['actual']==['OK:B0;'] and r['expected']==['OK:B1;']
    assert r['actual_exit']==0 and r['bridge_trace_tail'] and r['stdout_path']
    out=capsys.readouterr().out
    assert 'DIFFERENTIAL_FAILURE' in out and 'OK:B0;' in out and 'OK:B1;' in out and 'bridge_trace_path' in out
