from pathlib import Path
import copy
import json
import shutil
import subprocess
import sys

import pytest

from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
from tools.python3_to_bend2 import service_idle_scheduler_gate as gate


def test_fixture_uses_four_evaluators_and_root_callback(tmp_path):
    code, manifest = gate.prepare(tmp_path/'parts')
    assert len(manifest['parts']) == 4
    assert v6.verify_plan(tmp_path/'parts', code, manifest)
    specs = manifest['specs']
    assert all(specs[name]['owner']==owner for name,owner in gate.FORCED.items())
    root = v6.link.name('idle_scheduler_fixture','root_echo')
    assert specs[root]['owner']==0
    assert root in manifest['parts'][3]['imports']
    assert v6.split.digest(v6.LEGACY_DRIVER)==v6.LEGACY_DRIVER_SHA256
    assert manifest['driver_sha256']==v6.split.digest(v6.DRIVER)
    assert manifest['driver_sha256']!=v6.LEGACY_DRIVER_SHA256


def test_legacy_driver_only_for_historical_emitter_reference(tmp_path,monkeypatch):
    folder=tmp_path/'old'
    with monkeypatch.context() as m:
        m.setattr(v6,'DRIVER',v6.LEGACY_DRIVER)
        code, old=gate.prepare(folder)
    assert v6.verify_historical_emitter_plan(folder,code,old)
    with pytest.raises(ValueError,match='driver drift'):
        v6.verify_plan(folder,code,old)
    damaged=copy.deepcopy(old);damaged['driver_sha256']='a'*64
    with pytest.raises(ValueError,match='driver drift'):
        v6.verify_historical_emitter_plan(folder,code,damaged)
    frozen=tmp_path/'corrupt.c';frozen.write_bytes(v6.LEGACY_DRIVER.read_bytes()+b'\n')
    monkeypatch.setattr(v6,'LEGACY_DRIVER',frozen)
    with pytest.raises(ValueError,match='driver drift'):
        v6.verify_historical_emitter_plan(folder,code,old)


def test_performance_gate_not_passed_by_nonreproduction_or_regression():
    old={'idle_cpu_cores':1.,'latency_p95_seconds':.05}
    good={'idle_cpu_cores':.25,'wake_seconds':[.02,.02], 'latency_p95_seconds':.08,
          'latency_max_seconds':.2, 'requests':60, 'concurrent_wall_seconds':1.}
    assert all(gate.compare(old,good).values())
    assert not gate.compare(old,{**good,'idle_cpu_cores':.8})['idle_cpu_reduction_40_percent']
    assert not gate.compare({**old,'idle_cpu_cores':.01},good)['baseline_reproduced']
    assert not gate.compare(old,{**good,'latency_p95_seconds':.3})['concurrent_p95_no_material_regression']
    assert not gate.compare(old,{**good,'requests':59})['concurrent_60_under_ten_seconds']


# Native driver control, without a Bend evaluator: the two arms use the exact
# same simulated idle pump. This proves the driver's wait and signal behavior,
# not the full service scheduler CPU reduction. The Docker gate measures that.
FIXTURE=r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
unsigned b03v6_submit(unsigned,unsigned,unsigned,const char **,const size_t *);
unsigned b03v6_next(unsigned);
unsigned b03v6_target(unsigned,unsigned);
char *b03v6_argument(unsigned,unsigned,unsigned,size_t *);
void b03v6_complete(unsigned,unsigned,const char *,size_t);
unsigned b03v6_ready(unsigned,unsigned);
char *b03v6_collect(unsigned,unsigned,size_t *);
void b03v6_stop(unsigned);
static double now(clockid_t clk){struct timespec t;assert(!clock_gettime(clk,&t));return t.tv_sec+t.tv_nsec/1e9;}
static unsigned submit(unsigned p,unsigned id,const char *s){size_t n=strlen(s);return b03v6_submit(p,id,1,&s,&n);}
static void tick(void){struct timespec t={0,1000000};nanosleep(&t,NULL);}
static void echo(unsigned p,unsigned t){size_t n;char *s=b03v6_argument(p,t,0,&n);b03v6_complete(p,t,s,n);free(s);}
static void collect(unsigned p,unsigned t,const char *s){size_t n;char *r=b03v6_collect(p,t,&n);assert(n==strlen(s)&&!strcmp(r,s));free(r);}
static void roundtrip(void){
 unsigned t=submit(0,2,"hello");
 while(!b03v6_ready(0,t)){unsigned k=b03v6_next(0);if(k){assert(b03v6_target(0,k)==3);echo(0,k);}else tick();}
 collect(0,t,"hello");
}
int b03v6_part0(int argc,char **argv){(void)argc;(void)argv;
 roundtrip();double a=now(CLOCK_MONOTONIC),c=now(CLOCK_PROCESS_CPUTIME_ID);unsigned polls=0;
 while(now(CLOCK_MONOTONIC)-a<.35){assert(b03v6_next(0)==0);polls++;}
 double cpu=now(CLOCK_PROCESS_CPUTIME_ID)-c, wall=now(CLOCK_MONOTONIC)-a;
 a=now(CLOCK_MONOTONIC);for(int i=0;i<30;i++)roundtrip();double work=now(CLOCK_MONOTONIC)-a;
 b03v6_stop(0);printf("%.9f %.9f %u %.9f\n",cpu,wall,polls,work);return 0;}
int b03v6_part1(int argc,char **argv){(void)argc;(void)argv;
 for(;;){unsigned t=b03v6_next(1);if(t==1)return 0;if(!t)continue;
  assert(b03v6_target(1,t)==2);unsigned cb=submit(1,3,"callback");
  while(!b03v6_ready(1,cb))tick();collect(1,cb,"callback");echo(1,t);}
}
'''


def test_native_idle_driver_wake_nested_callback_and_cpu(tmp_path):
    cc=shutil.which('cc')
    if not cc or sys.platform!='linux':pytest.skip('Linux C compiler required')
    specs={'worker':{'id':2,'owner':1,'arity':1},'callback':{'id':3,'owner':0,'arity':1}}
    rows={}
    for name,driver in [('legacy',v6.LEGACY_DRIVER),('candidate',v6.DRIVER)]:
        folder=tmp_path/name;folder.mkdir()
        (folder/'b03v6_parts.h').write_text(v6.part.header(specs,[{},{}]))
        (folder/'fixture.c').write_text(FIXTURE)
        shutil.copy2(driver,folder/'driver.c')
        subprocess.run([cc,'-std=c11','-O0','-pthread','driver.c','fixture.c','-o','probe'],cwd=folder,check=True)
        run=subprocess.run([str(folder/'probe')],cwd=folder,capture_output=True,text=True,timeout=10)
        assert run.returncode==0 and not run.stderr,run.stderr
        cpu,wall,polls,work=map(float,run.stdout.split());rows[name]=(cpu/wall,polls,work)
        receipt=dict(line.split() for line in (folder/'bridge-receipt.txt').read_text().splitlines())
        assert receipt['2']==receipt['3']=='31'
        trace=[json.loads(line) for line in (folder/'bridge-trace.jsonl').read_text().splitlines()]
        assert len(trace)==31*2*4
    old,new=rows['legacy'],rows['candidate']
    print('native C mailbox-only idle cores/polls/work:',rows)
    assert new[1]<old[1]/20
    assert new[0]<.25
    assert new[2]<2
