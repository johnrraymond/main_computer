from pathlib import Path
import subprocess
import pytest
from tools.nanojev_sc14c_action_diagnostic import interactions,pair_for
HERE=Path(__file__).resolve().parents[1]/'tools'

def test_slot_matched_interaction():
    assert interactions(dict(WW=10,AW=11,WB=12,AB=16,BW=13,WA=14,BA=15))==dict(AB=3,BA=-2,orderABminusBA=1)

def test_additive_no_interaction():
    assert interactions(dict(WW=10,AW=12,WB=15,AB=17,BW=14,WA=13,BA=17))==dict(AB=0,BA=0,orderABminusBA=0)

def ref(chain,installed):return {'chain':chain,'physical':[{'frames':[{'routes':installed}]}]}
def test_serial_pair():
    assert pair_for(ref(['route:0:1:energy:','route:1:2:energy:','route:0:3:energy:'],[]))==('route:0:1:energy:','route:1:2:energy:','serial')
def test_parallel_pair():
    assert pair_for(ref(['route:0:1:energy:','route:1:2:energy:','route:0:3:energy:'],[{'i':0,'j':1,'g':'energy'}]))==('route:1:2:energy:','route:0:3:energy:','parallel')
def test_insufficient_pair_refused():
    with pytest.raises(ValueError,match='NOT_ENOUGH_MISSING_ROUTES'):pair_for(ref(['route:0:1:energy:'],[]))
def test_javascript_instrumentation():
    script=r'''const assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm');const P=require(process.argv[1]);const source=fs.readFileSync(process.argv[2],'utf8'),s=P.instrument(source);new vm.Script(s);assert(s.includes("policy='diagnostic-reserved-second'"));assert.deepEqual(P.schedules('a','b','w'),{WW:['w','w'],AW:['a','w'],WB:['w','b'],AB:['a','b'],BW:['b','w'],WA:['w','a'],BA:['b','a']});assert.throws(()=>P.instrument('bad'),/TRACE_SIGNATURE_DRIFT/);assert.throws(()=>P.schedules('a','a','w'));'''
    p=subprocess.run(['node','-e',script,str(HERE/'sc14c_action_probe.js'),str(HERE/'sc14b_network_trade.js')],capture_output=True,text=True);assert p.returncode==0,p.stderr
