"""Structural generation and native admission tests; Docker gate remains authoritative."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess

import pytest

from tools.python3_to_bend2.experimental_baseline import GENERATED_SHA, lower_experimental_baseline, verify_experimental_runtime
from tools.python3_to_bend2.production_lowering import lower_production, limits
from tools.python3_to_bend2.bakeoff_lowering import block
from tools.python3_to_bend2.replacement_lowering import lower_replacement, source_policies, write_runtime
from tools.python3_to_bend2.seh_replacement_docker import SOURCE_FILES, REPLACEMENT_RECIPE, finalize_replacement, inventory

ROOT=Path(__file__).resolve().parents[1]
DIRECTORY=ROOT/'tools/python3_to_bend2'

@pytest.fixture(scope='module')
def sources():
    return tuple((ROOT/name).read_text(encoding='utf-8') for name in SOURCE_FILES)

@pytest.fixture(scope='module')
def generated(sources):
    return lower_replacement(*sources)


def test_frozen_baseline_still_exact(sources,tmp_path):
    from tools.python3_to_bend2.bakeoff_lowering import effect_files
    code=lower_experimental_baseline(lower_production(*sources,port=8080))
    assert hashlib.sha256(code.encode()).hexdigest()==GENERATED_SHA
    effect_files(tmp_path,code)
    (tmp_path/'native_crypto.c').write_bytes((DIRECTORY/'native_crypto.c').read_bytes())
    assert verify_experimental_runtime(tmp_path)


def test_source_linked_policy(sources):
    expr,unbound,cap=source_policies(sources[0])
    literal_parts=re.findall(r'"(?:\\.|[^"\\])*"',expr)
    decoded=[json.loads(p) for p in literal_parts]
    assert json.loads(decoded[0]+'a'*32+decoded[1]+'nonce'+decoded[2])=={'action':'seh.slh.connect','version':2,'lab_id':'a'*32,'nonce':'nonce'}
    assert json.loads(unbound)=={'bound':False,'live':True,'ready':False,'service':'main_computer.seh'}
    assert json.loads(cap)=={'isolated_lab_channels':True,'production_tunnel_untouched':True,'service':'main_computer.seh'}


def test_new_runtime_config_and_routing(generated):
    assert 'ParityConfig.start("")' in block(generated,'LabBound.config')
    assert 'IO.get_env("SEH_HOST")' in block(generated,'LabBound.start_state')
    assert 'TCP.listen(host,port)' in block(generated,'ParityConfig.listen')
    assert 'SEH_NOT_BOUND' in block(generated,'ParityHTTP.ws_bound')
    assert 'LabBound.ws_primary' in block(generated,'ParityLabs.primary')
    assert 'RelayClient.session(ParityLabs.find(items,id),False{},s)' in block(generated,'ParityLabs.client')
    assert 'ParityLabs.admit(s,labs,id)' in block(generated,'ParityLabAuth.verified')
    assert 'LabBound.statement(' not in block(generated,'ParityLabAuth.challenge_nonce')
    assert 'Nat.is_lt(List.length(&2,ParityLab,items),2n)' in block(generated,'ParityLabs.admit_rows')
    assert 'ParityLabs.retire_lab(old,labs,id)' in block(generated,'ParityLabs.finish')
    assert 'LabState.ready(primary)' in block(generated,'ParityHTTP.bound')


def test_admission_and_fragmentation_hooks(generated):
    assert 'ParityAdmission.reserve(items,id,admin,s,outbox,registry)' in block(generated,'RelayClient.register')
    assert 'ParityNative.release(id)' in block(generated,'ParityAdmission.capacity')
    assert 'ParityAdmission.note(op,id)' in block(generated,'RelayTunnel.dispatch')
    assert 'ParityWire.start(got,deadline)' in block(generated,'RelayIO.read_at')
    assert 'ParityWire.start(pair,deadline)' in block(generated,'LabWire.frame_at')
    assert 'ParityWire.data_opcode(op)' in block(generated,'LabWire.extended_size')
    assert 'ParityWire.data_opcode(op)' in block(generated,'LabWire.large_size')
    assert '2105344n' in block(generated,'ParityWire.append')
    assert 'LabWire.encode(138,bytes)' in block(generated,'ParityWire.part_packet')
    assert 'ParityWire.append(True{}' in block(generated,'ParityWire.part_packet')
    assert 'BakeBytes.read_masked' in block(generated,'BakeRead.start')
    assert 'BakeWake.wait_one' in block(generated,'RelayTunnel.poll')
    assert 'ParityNative.charge(id,size)' in block(generated,'ParityBudget.enqueue')
    assert 'ParityNative.uncharge(id,size)' in block(generated,'ParityBudget.queued')
    assert 'ParityNative.uncharge(id,size)' in block(generated,'RelayClient.incoming')
    assert 'Chan.new(RelayMessage,64)' in block(generated,'ParityAdmission.capacity')


def test_cid_registration_and_recipe(generated,sources,tmp_path):
    write_runtime(tmp_path,generated,limits(sources[0]),sources[2])
    c=(tmp_path/'parity_effects.c').read_text()
    names=set(re.findall(r'CID\((ParityNative\.\w+)\)',c))
    assert names==set(re.findall(r'(?m)^def (ParityNative\.\w+)\(',generated))
    assert '#define PARITY_MAX_CLIENTS 64' in c
    assert '#define PARITY_MAX_PENDING 16' in c
    assert '#define PARITY_MAX_ADMIN 8' in c
    assert '#define PARITY_MAX_STREAM_BYTES 2097152ull' in c
    assert '#define PARITY_MAX_AGGREGATE_BYTES 8388608ull' in c
    assert 'EXPOSE 8080' in REPLACEMENT_RECIPE
    assert 'HEALTHCHECK' in REPLACEMENT_RECIPE and 'wget' in REPLACEMENT_RECIPE
    assert '${SEH_PORT:-8080}' in REPLACEMENT_RECIPE
    assert 'ENTRYPOINT ["/usr/local/bin/seh-native"]' in REPLACEMENT_RECIPE
    assert 'USER 65534:65534' in REPLACEMENT_RECIPE


def test_milestone_not_production(sources):
    rows=inventory(sources[0]);report={'replacement_inventory':[n for n,_ in rows],
        'replacement_cases':[{'name':n,'status':'VERIFIED'} for n,_ in rows],
        'replacement_image_contract':{'status':'VERIFIED','checks':{str(i):True for i in range(6)}},
        'replacement_measurement_gate':'MEASURED','source_integrity':'PASS','cleanup_errors':[]}
    finalize_replacement(report)
    assert report['replacement_milestone_gate']=='VERIFIED' and report['replacement_functional_verified']==18 and report['replacement_image_verified']==6
    assert report['replacement_gate']=='NOT_REPLACEABLE' and not report['production_promotion']
    report['replacement_cases'][0]['status']='CANDIDATE_FAILED'
    finalize_replacement(report)
    assert report['replacement_milestone_gate']=='INCOMPLETE'


def test_native_admission_lifecycle(tmp_path):
    cc=shutil.which('cc') or shutil.which('gcc')
    if not cc:pytest.skip('C compiler unavailable')
    c=tmp_path/'admission.c'; exe=tmp_path/'admission'
    c.write_text('''#include <assert.h>
#include <stdio.h>
#define PARITY_MAX_CLIENTS 64
#define PARITY_MAX_PENDING 16
#define PARITY_MAX_ADMIN 8
#define PARITY_MAX_STREAM_BYTES 2097152ull
#define PARITY_MAX_AGGREGATE_BYTES 8388608ull
#include "parity_admission.h"
static void id(char *b,int i){sprintf(b,"stream-%d",i);}
int main(void){char b[81];
 for(int i=0;i<16;i++){id(b,i);assert(parity_reserve(b,strlen(b),0));}
 id(b,16);assert(!parity_reserve(b,strlen(b),0));
 id(b,0);assert(!parity_reserve(b,strlen(b),0));
 for(int i=0;i<16;i++){id(b,i);parity_auth(b,strlen(b));parity_auth(b,strlen(b));}
 for(int i=16;i<64;i++){id(b,i);assert(parity_reserve(b,strlen(b),0));parity_auth(b,strlen(b));}
 id(b,64);assert(!parity_reserve(b,strlen(b),0));
 id(b,5);parity_release(b,strlen(b));parity_release(b,strlen(b));assert(parity_reserve(b,strlen(b),0));
 for(int i=0;i<64;i++){id(b,i);parity_release(b,strlen(b));}
 for(int i=0;i<8;i++){id(b,i);assert(parity_reserve(b,strlen(b),1));parity_auth(b,strlen(b));}
 id(b,8);assert(!parity_reserve(b,strlen(b),1));assert(parity_reserve(b,strlen(b),0));
 for(int i=0;i<9;i++){id(b,i);parity_release(b,strlen(b));}
 for(int r=0;r<1000;r++){id(b,r);assert(parity_reserve(b,strlen(b),r%2));parity_auth(b,strlen(b));parity_release(b,strlen(b));}
 for(int i=0;i<5;i++){id(b,i);assert(parity_reserve(b,strlen(b),0));parity_auth(b,strlen(b));}
 for(int i=0;i<4;i++){id(b,i);assert(parity_charge(b,strlen(b),2097152));assert(!parity_charge(b,strlen(b),1));}
 id(b,4);assert(!parity_charge(b,strlen(b),1));
 id(b,0);parity_uncharge(b,strlen(b),1048576);id(b,4);assert(parity_charge(b,strlen(b),1048576));assert(!parity_charge(b,strlen(b),1));
 id(b,1);parity_release(b,strlen(b));id(b,4);assert(parity_charge(b,strlen(b),1048576));
 for(int i=0;i<5;i++){id(b,i);parity_release(b,strlen(b));}assert(parity_total_bytes==0);
 assert(!parity_reserve("",0,0));assert(!parity_reserve(b,81,0));return 0;}
''')
    subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-I',str(DIRECTORY),str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
