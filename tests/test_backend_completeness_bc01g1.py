"""Regression tests for the actual COMP06 deployment and acceptance sequence."""
import json
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01g as g


def fixture(mode, monkeypatch, **env):
    monkeypatch.setattr(sys, 'argv', ['telemetry', mode, 'fixture'])
    return runpy.run_path(str(g.FIX/'telemetry.py'), init_globals={'sys':sys,'json':json, **env})


def deployment(monkeypatch):
    nodes=[]
    fixture('deploy',monkeypatch,js=lambda *a:[],http=lambda *a:nodes.extend(a[4]))
    return nodes


def test_broker_config_has_no_self_reference(monkeypatch):
    nodes=deployment(monkeypatch)
    configs={n['id']:n for n in nodes if n['type']=='mqtt-broker'}
    broker=next(iter(configs.values()))
    # Node-RED 4.0.9 Flow.start resolves matching property values as config IDs,
    # excluding id, wires and _users. The old broker='mqtt', id='mqtt' failed.
    for n in configs.values():
        assert not any(isinstance(v,str) and v in configs for k,v in n.items() if k not in ('id','wires','_users'))
    mqtt_in=next(n for n in nodes if n['type']=='mqtt in')
    assert mqtt_in['broker']==broker['id'] and broker['broker']=='mqtt'
    assert mqtt_in['topic']=='bc/measurement/fixture' and mqtt_in['datatype']=='json'


@pytest.mark.skipif(not shutil.which('node'),reason='Node unavailable')
def test_ready_marker_cannot_satisfy_measurement_or_duplicate_gates(monkeypatch):
    nodes=deployment(monkeypatch)
    functions={n['id']:n['func'] for n in nodes if n['type']=='function'}
    script='''const state={}; const flow={get:k=>state[k],set:(k,v)=>state[k]=v};
const f=Object.fromEntries(Object.entries(FUNCTIONS).map(([k,v])=>[k,new Function('msg','flow',v)]));
const ready=()=>f.ready_fn({},flow).payload.ready;
const metric=()=>f.metrics({},flow).payload.split(/\\s+/).filter(Boolean).filter((_,i)=>i%2===1).map(Number);
const results=[];const push=p=>{f.transform({payload:p},flow);results.push([ready(),metric()]);};
push({nonce:'wrong',kind:'ready'});push({nonce:'fixture',kind:'ready'});push({nonce:'fixture',kind:'ready'});
push({nonce:'fixture',seq:1,value:7});push({nonce:'fixture',seq:1,value:7});push({nonce:'fixture',seq:2,value:8});console.log(JSON.stringify(results));'''.replace('FUNCTIONS',json.dumps(functions))
    results=json.loads(subprocess.check_output(['node','-e',script],text=True))
    assert results==[[False,[0,0,0,0]],[True,[0,0,0,0]],[True,[0,0,0,0]],[True,[1,0,14,14]],[True,[1,1,14,14]],[True,[2,1,30,16]]]


@pytest.mark.parametrize('mode,values,code',[
    ('first_flow',(0,0,0,0),'COMP06_MEASUREMENT_NOT_RECEIVED'),
    ('first_flow',(1,1,14,14),'COMP06_DUPLICATE_MISMATCH'),
    ('first_flow',(1,0,7,7),'COMP06_SUM_MISMATCH'),
    ('first_flow',(1,0,14,7),'COMP06_LAST_MISMATCH'),
    ('duplicate_flow',(1,0,14,14),'COMP06_DUPLICATE_MISMATCH'),
    ('final_flow',(1,1,14,14),'COMP06_COUNT_MISMATCH'),
])
def test_exact_metric_mismatch_is_rejected(monkeypatch,mode,values,code):
    names=('bc_measurements_total','bc_duplicates_total','bc_transformed_sum','bc_transformed_last')
    data=''.join(f'{k} {v}\n' for k,v in zip(names,values)).encode()
    with pytest.raises(AssertionError,match=code): fixture(mode,monkeypatch,http=lambda *a:data)
    assert bc.probe_failure_details('',f'AssertionError: {code}',1)['assertion_codes']==[code]


def test_missing_handshake_rejected(monkeypatch):
    with pytest.raises(AssertionError,match='COMP06_MQTT_HANDSHAKE_MISSING'):
        fixture('ready_flow',monkeypatch,js=lambda *a:{'ready':False})
    fixture('ready_flow',monkeypatch,js=lambda *a:{'ready':True})


def test_comp06_waits_for_subscription_and_observes_duplicate_separately(monkeypatch):
    calls=[]
    class Lab:
        r={}; nonce='fixture'
        def image(self,k):return k
        def volume(self,k):return k
        def service(self,*a,**kw):pass
        def config(self,*a):pass
        def wait(self,fn):fn()
        def check(self,code,args=()):calls.append(args[0] if args else 'http_ready')
    monkeypatch.setattr(g,'start_c',lambda *a,**kw:None)
    steps=[]
    def step(k,fn):steps.append(k);fn()
    g.comp06(Lab(),step)
    assert steps==list(g.COMPOSITIONS['comp06'][1])
    assert calls==['http_ready','deploy','zero','ready','ready_flow','zero','first','first_flow','first_metrics','duplicate','duplicate_flow','second','final_flow','final_metrics']
