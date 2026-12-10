from pathlib import Path
import json, os, subprocess
import pytest
from tools import nanojev_sc14a_industrial_diagnostic as D


def test_recorded_summary_counts():
    rows=[dict(key='route:1:2:energy:',shortDelta=.1,runwayDelta=.2,coverageDelta=0,nominated=True,eligible=True,selected=False,mathDeltaWait=None),dict(key='ship:1:2:energy:',shortDelta=-.1,runwayDelta=.1,coverageDelta=0,nominated=True,eligible=True,selected=True,mathDeltaWait=.01)]
    s=D.summarize(rows)
    assert s['route']['aboveWait']==1 and s['route']['coverageImproves']==0
    assert s['route']['eligibleMathAboveWait']==0 and s['ship']['selected']==1


def test_exact_source_flow_proxy_cannot_relay():
    # Synthetic topology for the actual unmodified flow function only; not a game-law execution.
    script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(process.argv[1],'utf8');
const body=src.slice(src.indexOf('const sum='),src.indexOf('function potential('));
const L={goods:['energy'],recipes:{reactor:{out:{energy:10}},relay:{out:{}},factory:{out:{}}},own:(s,p)=>s.systems.filter(n=>n.owner===p),pair:(a,b)=>[Math.min(a,b),Math.max(a,b)].join(':')};
const T={demand:n=>n.d};
const flow=vm.compileFunction(body+'\nreturn flow;',['L','T'])(L,T);
const s={t:0,systems:['reactor','relay','factory'].map((kind,id)=>({id,kind,owner:0,capacity:1,damage:0,blockadedUntil:0,stock:{energy:0},d:id===2?2:1})),actors:[{p:0}],links:[{a:0,b:1,capacity:8},{a:1,b:2,capacity:8},{a:0,b:2,capacity:8}],routes:[{actor:0,i:0,j:1,g:'energy'},{actor:0,i:1,j:2,g:'energy'}]};
const first=flow(s,0,'current');assert.equal(first.systems.find(n=>n.id===1).incoming,1);assert.equal(first.systems.find(n=>n.id===2).incoming,0);
s.routes.push({actor:0,i:0,j:2,g:'energy'});const direct=flow(s,0,'current');assert.equal(direct.systems.find(n=>n.id===2).incoming,2);
'''
    p=subprocess.run(['node','-e',script,str(D.HERE/'sc13a_expanded_trade.js')],capture_output=True,text=True)
    assert p.returncode==0,p.stderr


def test_probe_syntax():
    p=subprocess.run(['node','--check',str(D.HERE/'sc14a_industrial_probe.js')],capture_output=True,text=True)
    assert p.returncode==0,p.stderr


@pytest.mark.parametrize('label,env,total',[('math','SC14A_MATH_ARCHIVE',287),('hybrid','SC14A_HYBRID_ARCHIVE',291)])
def test_recorded_archive(label,env,total):
    if not os.environ.get(env):pytest.skip('Supply sealed SC13 archive path')
    p,s,r=D.read_campaign(Path(os.environ[env]));rows=D.rows_for(r);assert len(rows)==total
    stats=D.summarize(rows);assert stats['route']['legal']==180 and stats['route']['selected']==0
    for step,key in D.CASES[label]:
        assert key in r[step][1]['decision']['legalKeys']
        assert key.replace('route:','ship:',1) in r[step][1]['decision']['legalKeys']
