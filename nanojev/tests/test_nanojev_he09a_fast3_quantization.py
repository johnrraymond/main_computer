import json
import math
import random
from pathlib import Path
from types import SimpleNamespace
import pytest
from docker.njhe09a import host as H
from docker.njhe09a import quant as Q

@pytest.mark.parametrize('active',[(1,1,1),(0,1,1),(1,0,0),(0,0,1)])
@pytest.mark.parametrize('channel_gains',[False,True])
def test_reduced_three_scale_math(active,channel_gains):
    rng=random.Random(123);case=dict(mathProbabilityX=.47,xIndex=0,yIndex=1);row=dict(beginning=active[0],short=active[1],long=active[2],gain=20.,phaseGains={'beginning':35.})
    if channel_gains:row['channelGains']={'beginning':15.,'short':22.,'long':11.}
    m={ch:{w:{a:rng.uniform(-2,2) for a in H.S.ARMS} for w in H.SCALES} for ch in H.S.CHANNELS}
    rs={(ch,w,a,rev):dict(logits=[0,v] if rev else [v,0]) for ch,ws in m.items() for w,arms in ws.items() for a,v in arms.items() for rev in (False,True) if H.required_item(dict(channel=ch,arm=a),row,'beginning')}
    assert len(rs)<=36 and all(k[2]!='minus' for k in rs)
    got=H.selected_plus(case,row,'beginning',rs);old=H.J.evaluate(case,m,row,'beginning',H.SCALES)['aggregate']['arms']['plus']
    assert got==old

@pytest.mark.parametrize('bits',[4,8])
def test_accumulator_bound(bits):
    b=Q.accumulator_bound(3072,bits);assert b['absolute_bound']==3072*((1<<(bits-1))-1)*127
    assert b['int32_safe'] and b['minimum_centered_plaintext_modulus']==2*b['absolute_bound']+1
    assert b['signed_bits']==b['absolute_bound'].bit_length()+1

@pytest.mark.parametrize('fixed',[True,False])
def test_real_integer_matmul(fixed):
    t=pytest.importorskip('torch');t.manual_seed(4);x=t.randn(2,3,32);q=t.randint(-7,8,(32,16),dtype=t.int8);ws=t.full((16,),.01);scale=.025 if fixed else None
    flat=x.reshape(-1,32);s=scale if fixed else flat.abs().amax(1,keepdim=True).clamp_min(1e-12)/127;ints=(flat/s).round().clamp(-127,127).to(t.int32)
    expected=((ints@q.to(t.int32)).float()*s*ws).reshape(2,3,16).half()
    assert t.equal(Q.integer_linear(x,q,ws,scale),expected)

@pytest.mark.parametrize('kind',['w8a8-fixed','w4a8-fixed','w8a8-dynamic'])
def test_install_restore_and_real_calls(kind):
    t=pytest.importorskip('torch');m=t.nn.Linear(32,16,bias=False).eval().requires_grad_(False);sites=[('one',None,'linear',m)];original=m.weight;f=m.forward;x=t.randn(2,32)
    with Q.calibration(sites) as r:m(x)
    scales=Q.fixed_scales(r,sites)
    with pytest.raises(RuntimeError,match='stop'):
        with Q.install(sites,kind,scales) as q:
            q['checking'][0]=True;v=m(x);assert v.dtype==t.float16 and v.shape==(2,16) and t.isfinite(v).all();assert q['sites']['one']['int32_safe']
            if kind.endswith('fixed'):assert q['seen']['one']==x.numel()
            raise RuntimeError('stop')
    assert m.weight is original and m.forward==f and m(x).dtype==t.float32

def test_selected_head_never_calls_full_vocab(monkeypatch):
    from test_sc27h_inference_bakeoff import tensor_fixture
    r,items,enc=tensor_fixture(monkeypatch);keep=[i for i in items if i['request'][1]!=-1]
    with H.N.I.execution(r,'fp16','default'):
        reference=H.K.optimized(r,keep,enc,'gather')[0]
    def fail(*a,**k):raise AssertionError('full vocabulary')
    monkeypatch.setattr(r.model.lm_head,'forward',fail)
    before=r.calls;values,seconds=H.evaluate(r,dict(items=keep),enc);assert r.calls-before==len(keep) and seconds>0
    for a,b in zip(values,reference):assert max(abs(x-y) for x,y in zip(a['logits'],b['logits']))<.005

def test_stage_selection_is_disjoint_complete():
    a,b,c,d=[dict(decision={'stage':k},items=list(range(n))) for k,n in [('strategic',36),('execution',72),('strategic',108),('execution',36)]]
    cal,held=H.select_stages([a,b,c,d],2);assert cal is a and held==[c,b] and all(x is not cal for x in held)

def test_source_bound_smoke_receipt_and_wire_contract(tmp_path,monkeypatch):
    from test_sc27_bounded_bakeoff import fixture_precheck
    _,_,f,row=fixture_precheck(tmp_path,monkeypatch);_,contexts=H.K.B.precheck_workload(f,row);p=H.profile();root=tmp_path/'matched';folder=root/'seed-123'/'fast-3';(folder/'contexts').mkdir(parents=True);pred=[];dec=[];encs=[]
    for j,ctx in enumerate(contexts.values()):
        c=dict(ctx['case'],id=f'T{j:02}-'+ctx['case']['id']);phase=ctx['phase'];m={};by={}
        for q,e in H.N.requests(c,ctx['context'],phase,p):
            ids=[ord(q[0]),len(q)%10000+1];v=(1 if e['arm']=='plus' else -1 if e['arm']=='minus' else .1);a,b=(0,v) if e['reverse'] else (v,0);by[q]=(ids,[1,2]);pred.append(dict(e,logits=[a,b],labelTokenIDs=[1,2],inputSHA256=H.H.digest(ids),promptSHA256=H.H.digest(q)));m.setdefault(e['channel'],{}).setdefault(e['W'],{})[e['arm']]=v
        old=dict(c,**H.J.evaluate(c,m,row,phase,H.SCALES));selected=H.A.choose({c['yIndex']:c['yScore']},c['xIndex'],[old],'plus');dec.append(dict(stage='execution' if j==1 else 'strategic',phase=phase,turn=j,actor=c['actor'],anchor=c['xIndex'],selected=selected,pairs=[old]));H.H.save(folder/'contexts'/f'{c["id"]}.json',dict(case=c,context=ctx['context'],phase=phase,channels=m,profile=H.N.asdict(p)));encs.append(by)
    for name,rs in [('predictions.jsonl',pred),('decisions.jsonl',dec)]: (folder/name).write_text(''.join(json.dumps(r)+'\n' for r in rs),encoding='utf-8')
    w=dict(level='fast-3',scales=list(H.SCALES),requestsPerPair=54,requestedBatchWidth=16,executorSpec=H.N.asdict(H.M.configurations()[2][1]),modelCalls=len(pred),sampledPairs=len(dec));H.H.save(folder/'report.json',w)
    path=root/'report.json';r=dict(schema='nanojev.sc27m.matched-games.v1',status='MATCHED_COMPLETE',engine='fp16',runs=[dict(seed=123,worlds=[w])],sources={Path(mod.__file__).name:H.sha(mod.__file__) for mod in (H.M,H.N,H.J,H.M.L,H.N.I)});H.H.save(path,r)
    _,_,_,stages,_=H.workload(path);stages=[H.prune(x,row) for x in stages];encoded=[{i['index']:encs[j][i['request'][0]] for i in s['items']} for j,s in enumerate(stages)]
    contract=H.decision_contract(stages,encoded,row,{});assert contract['required_readouts']<=len(pred)*2/3 and len(contract['pairs'])==3 and not contract['full_vocabulary_mass']
    for st in stages:assert H.parity(st,[i['expected'] for i in st['items']],row)['stage_agreement']
    wire=H.wire_screen(stages,encoded);assert wire['groups']==contract['unique_input_groups'] and not wire['private_ingress_qualified']
    # Historical screen accepts recorded wrapper drift only with explicit audit.
    name=Path(H.J.__file__).name;original=r['sources'][name];r['sources'][name]='0'*64;H.H.save(path,r)
    with pytest.raises(ValueError,match='MATCHED_GAME_SOURCE_DRIFT'):H.workload(path)
    audit=H.matched_source_audit(r);assert audit[name]==dict(recorded='0'*64,current=original,status='CHANGED')
    _,_,_,replay,_=H.workload(path,historical_source_audit=audit)
    replay=[H.prune(x,row) for x in replay]
    assert H.decision_contract(replay,encoded,row,{})==contract
    with pytest.raises(ValueError,match='MATCHED_GAME_SOURCE_AUDIT_CHANGED'):H.workload(path,historical_source_audit={})
    pp=folder/'predictions.jsonl';orig=pp.read_text();bad=H.rows(pp);bad[0]['promptSHA256']='0'*64;pp.write_text(''.join(json.dumps(z)+'\n' for z in bad))
    with pytest.raises(ValueError,match='PROMPT_DRIFT'):H.workload(path,historical_source_audit=audit)
    pp.write_text(orig)
    r['sources'][Path(H.M.__file__).name]='bad';H.H.save(path,r)
    with pytest.raises(ValueError,match='MISSING_OR_INVALID_RECORDED_HASH'):H.matched_source_audit(r)
    with pytest.raises(ValueError,match='MATCHED_GAME_SOURCE_DRIFT'):H.workload(path)
