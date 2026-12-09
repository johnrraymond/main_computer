"""Actual laboratory-law tests and synthetic numerical capture; no GPU dependency."""
import copy,json,subprocess
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b1 as M
from tools import nanojev_sc08b_gs04b as B
from test_sc08b_gs04b import records,Capture

def fixture():
    n=4;keys=['wait:-1:-1::','x','y','z'];a=1
    c={'id':'x','stateHash':'s','anchor':a,'keys':keys,'view':{'candidates':[{'key':k} for k in keys]},'rows':[[i,m,'original'] for m in M.MODES for i in range(n) if m!='pairwise' or i!=a]}
    x=np.array([[[[10+i,30-i],[20+2*i,40+i]],[[30+i,50-i],[20-i,10+2*i]]] for i in range(n)],dtype=float)
    return c,x

def test_complete_domain_prompts_and_exact_controls():
    c,x=fixture();p=M.make_prompts(c,x);assert p['BAdapter'] and p['anchorIndex']==1
    for j,d in enumerate(M.DOMAINS):
        for m,rows in p['prompts'][d]['wide'].items():assert [r[0] for r in rows]==list(range(4)) and all(r[1]=='matched_scalar' for r in rows)
        assert [(i,m) for i,m,_ in p['prompts'][d]['combined']]==[(i,m) for i,m,_ in c['rows']]
        for k in ('forecast-pairwise','forecast-probability','forecast-trajectory'):assert p['forecastControls'][d][k][1]==.5
        assert np.allclose(p['forecastControls'][d]['forecast-scalar'],x[:,:,1,j].mean(1))
    assert len(M.prompt_set([p]))==32

def test_unknown_template_does_not_fabricate_lora():
    c,x=fixture();c['rows'].append([0,'unknown','x']);p=M.make_prompts(c,x);assert not p['BAdapter'];assert all(p['prompts'][d]['combined'] is None for d in M.DOMAINS);assert len(M.all_rows(p))==32

class StubCapture(Capture):
    def score(self,v,policy,rows,anchor):
        calls=self.cost(rows);self.calls+=calls;self.cache.update(r[2] for r in rows);n=len(v['candidates']);w=np.arange(n,dtype=float);b=w[::-1];return M.R.blend(w,b) if policy=='AB' else M.R.stable(w),{'wide':w,'B':b},calls,['hash']*len(rows)

def test_capture_all_modes_and_deduplication():
    c,x=fixture();p=M.make_prompts(c,x);cap=StubCapture();r=M.capture_case(c,p,cap,32);assert r['modelCalls']==32 and cap.calls==32
    assert all('LoRA-combined' in r['scores'][d] and 'Wide+LoRA' in r['scores'][d] for d in M.DOMAINS)
    assert len(r['scores']['military']['Wide-pairwise'])==4
    with pytest.raises(ValueError,match='WHOLE_POSITION_BUDGET'):M.capture_case(c,p,StubCapture(),31)

def samples():
    z=records()
    for r in z:
        r['probes']={}
        for d in M.DOMAINS:
            t=r['truth'][d];r['probes'][d]={k:list(reversed(t)) for k in M.NEURAL};r['probes'][d]['Wide-scalar']=t[:]
            r['probes'][d].update({'AB':r['AB'],'constant':[0]*4,**{k:t[:] for k in ('forecast-scalar','forecast-pairwise','forecast-probability','forecast-trajectory')}})
    return z

def test_fit_selection_and_positive_residual():
    a=M.assess(samples());assert a['selectedOnFitOnly']=={d:'Wide-scalar' for d in M.DOMAINS};assert min(a['residualWeights'])>=0;assert a['crossFitAudit']['1']['fitSeeds']==[2];assert a['decisionResults']['AB']['positions']==4

def test_exam_labels_do_not_change_neural_predictions_or_weights():
    z=samples();a=M.assess(z)
    for r in z:
        if r['split']=='exam':
            for k in ('military','economic','utility'):r['truth'][k]=list(reversed(r['truth'][k]))
    b=M.assess(z);assert a['selectedOnFitOnly']==b['selectedOnFitOnly'];assert a['residualWeights']==b['residualWeights']
    for r,s in zip(a['decisions'],b['decisions']):
        for k in r['arms']:
            if k!='exact-domain-fixed':assert r['arms'][k]['scores']==s['arms'][k]['scores']

def test_actual_law_and_public_topology_forecasts():
    src='''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');const B=require('./sc08b_gs04b.js'),F=require('./sc08b_gs04b1.js');let s=L.start(62027003);s.systems.length=12;s.actors.length=18;s.polities.length=3;s.links=s.links.filter(x=>x.a<12&&x.b<12);s.systems.forEach((x,i)=>{x.owner=Math.floor(i/4);x.kind=['mine','reactor','farm','capital'][i%4]});L.seal(s);let q=B.dispatch({op:'prefix',state:s,actor:1}),z=L.copy(q);z.systems[7].stock.energy+=10000;z.systems[7].fleet+=99;z.ledger.source.energy+=10000;let f=F.forecasts(q,1),g=F.forecasts(z,1);console.log(JSON.stringify({same:JSON.stringify(f)===JSON.stringify(g),keys:L.actions(q,1).map(L.key),f,acted:q.acted}));'''
    r=json.loads(subprocess.check_output(['node','-e',src],cwd=M.JS.parent,text=True));assert r['same'] and r['acted']==[0] and [x['key'] for x in r['f']]==r['keys'];assert np.asarray([x['hypotheses'] for x in r['f']]).shape==(len(r['keys']),2,2,2)
