import copy,importlib.util,sys,json
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'docker/njhe07b2')]
from decision_graph import build,execute
from tools import nanojev_he_qwen_compiler as ir
from test_nanojev_he_qwen_compiler import fixture
spec=importlib.util.spec_from_file_location('njhe07b2_host',ROOT/'docker/njhe07b2/host.py');host=importlib.util.module_from_spec(spec);spec.loader.exec_module(host)

def plan(n):
    m=fixture();m.model.layers.append(copy.deepcopy(m.model.layers[0]));m.config.num_hidden_layers=3
    return ir.compile_backbone(m,sequence_tokens=n,strict=False)

@pytest.mark.parametrize('n',[1,2,4,9])
@pytest.mark.parametrize('arms',[[0],[1],[-1,0],[0,1],[-1,0,1]])
def test_pruned_graph_exact_parity(n,arms):
    p,w=plan(n);rng=np.random.default_rng(21);x=rng.normal(size=(n,p['hidden']));delta=rng.normal(size=p['hidden'])*.1;head=rng.normal(size=(5,p['hidden']));labels=[1,4]
    g=build(p,n,arms,labels,intervention=0);B=ir.PlainBackend(p)
    y=execute(g,p,w,x,delta,B,lambda v,l:head[l]@v)
    for a in arms:
        def observe(site,out):
            if site=='layers.0.residual2':out[-1]=out[-1]+a*delta
        z=ir.execute(p,w,list(x),ir.PlainBackend(p),observe=observe)
        np.testing.assert_allclose(y[str(a)],head[labels]@z[-1],rtol=1e-11,atol=1e-11)
    assert g['work']['selected_head_tokens']==len(arms)
    # Every graph node is in the reverse dependency closure of a terminal.
    live=set(g['outputs'].values());todo=list(live)
    while todo:
        for i in g['nodes'][todo.pop()]['inputs']:
            if i not in live:live.add(i);todo.append(i)
    assert live==set(range(len(g['nodes'])))
    assert all(all(i<node['id'] for i in node['inputs']) for node in g['nodes'])


def test_final_prefix_only_kv():
    p,w=plan(8);g=build(p,8,[0,1],[1,2],intervention=0)
    final=[x for x in g['nodes'] if (x['site'] or '').startswith('layers.2.')]
    assert {x['site'] for x in final if x['stop']==7}=={'layers.2.pre_attn','layers.2.k','layers.2.v','layers.2.attn'}
    assert all(x['op'] not in ('attention','silu_mul','add') for x in final if x['stop']==7)
    assert g['work']['gate_projection_tokens']==8+9+2
    assert g['work']['q_projection_tokens']==7+8+2
    assert g['work']['causal_score_pairs_per_query_head']==35+(27+16)+16
    assert sum(x['op']=='embedding' for x in g['nodes'])==1


def test_depth_interpreter_matches_fixed_arithmetic():
    # A small fixed polynomial lowering, NOT the operational long-context HE plan.
    p,w=plan(3);rng=np.random.default_rng(2);x=rng.normal(size=(3,p['hidden']));delta=rng.normal(size=p['hidden'])*.02
    b=ir.PlainBackend(p,collect=True)
    for a in (0,1):
        def observe(site,out):
            if site=='layers.0.residual2':out[-1]+=a*delta
        ir.execute(p,w,list(x.copy()),b,observe=observe)
    ir.finalize_ranges(p,b.observed)
    # The same polynomial policy executes in both graphs; no hidden use of
    # exact transcendental arithmetic by the shared graph.
    head=rng.normal(size=(3,p['hidden']));g=build(p,3,[0,1],[0,2],intervention=0)
    y=execute(g,p,w,x,delta,ir.PlainBackend(p,approximate=True),lambda v,l:head[l]@v)
    for a in (0,1):
        def observe(site,out):
            if site=='layers.0.residual2':out[-1]+=a*delta
        z=ir.execute(p,w,list(x.copy()),ir.PlainBackend(p,approximate=True),observe=observe)
        np.testing.assert_allclose(y[str(a)],head[[0,2]]@z[-1],rtol=1e-10,atol=1e-10)


def test_invalid_topology_and_shapes():
    p,w=plan(3);bad=copy.deepcopy(p);bad['nodes'][3]['inputs']=['embedding']
    with pytest.raises(ValueError,match='TOPOLOGY'):build(bad,3,[0],[0,1],intervention=0)
    with pytest.raises(ValueError,match='ARM'):build(p,3,[1,1],[0,1],intervention=0)
    with pytest.raises(ValueError,match='LABELS'):build(p,3,[0],[0,0],intervention=0)
    g=build(p,3,[1],[0,1],intervention=0)
    with pytest.raises(ValueError,match='DONOR'):execute(g,p,w,np.zeros((3,8)),None,ir.PlainBackend(p),None)


def test_zero_work_without_model():
    c=dict(required_readouts=0,pairs=[],origin='math')
    g=host.compile_contract(c,{})
    assert g['required_readouts']==g['terminal_values']==g['unique_input_groups']==0
    assert g['lowering_status']=='NO_NEURAL_WORK_REQUIRED'


def test_contract_digest(tmp_path):
    p=tmp_path/'report.json';q=tmp_path/'decision-contract.json'
    q.write_text(json.dumps(dict(schema='nanojev.he07b1.operational_decision_contract.v1',required_readouts=0,current_game_qualified=False,original_decision_receipts_verified=True)))
    p.write_text(json.dumps(dict(schema='nanojev.he07b1.decision_scope.v1',status='PASS_DECISION_SCOPE_REFERENCE',contract_sha256=host.sha(q),required_readouts=0)))
    assert host.contract_from_receipt(p)[0]['required_readouts']==0
    q.write_text('{}')
    with pytest.raises(ValueError,match='DIGEST'):host.contract_from_receipt(p)


def test_fixed_depth_ledger_uses_same_pruned_arithmetic():
    from decision_graph import audit_fixed_lowering
    from docker.njhe07b.depth import Legacy,Value,ShapeWeights
    p,w=plan(4);rng=np.random.default_rng(12);x=rng.normal(size=(4,p['hidden']));delta=np.ones(p['hidden'])*.01
    b=ir.PlainBackend(p,collect=True)
    for a in (0,1):
        def observe(site,out):
            if site=='layers.0.residual2':out[-1]=out[-1]+a*delta
        ir.execute(p,w,list(x.copy()),b,observe=observe)
    ir.finalize_ranges(p,b.observed)
    g=build(p,4,[0,1],[0,2],intervention=0);a=Legacy(p)
    r=audit_fixed_lowering(g,p,a,ShapeWeights(),delta,lambda x,l:[a.scale(x,None) for _ in l])
    ref=Legacy(p);z=ir.execute(p,ShapeWeights(),[Value(0)]*4,ref);head=ref.scale(z[-1],None)
    ref.record('selected_logits',[head,head]);old=ref.result([head,head])
    assert r['minimum_initial_level']<=old['minimum_initial_level']
    assert r['output_depths']==[old['output_depths'][0]]*4
    assert r['bootstrap_calls']==0
    with pytest.raises(ValueError,match='SEQUENCE_MISMATCH'):
        audit_fixed_lowering(g,dict(p,sequence_tokens=5),Legacy(p),ShapeWeights(),delta,None)


def test_full_contract_group_validation():
    m=fixture();m.model.layers=[copy.deepcopy(m.model.layers[0]) for _ in range(28)];m.config.num_hidden_layers=28
    p,w=ir.compile_backbone(m,sequence_tokens=3,strict=False)
    read=dict(sequence_tokens=399,inputSHA256='input',promptSHA256='prompt',labelTokenIDs=[0,1],level=0,arm='neutral')
    pair=dict(readouts=[read,dict(read,level=1,arm='plus')],required_readouts=2,full_vocabulary_mass=False,shared_input_groups=[[0,1]])
    c=dict(required_readouts=2,pairs=[pair],origin='reference',identity=dict(model='Qwen/Qwen3-0.6B',revision=host.PIN,tokenizer=host.TOK))
    g=host.compile_contract(c,p)
    assert g['unique_input_groups']==1 and g['terminal_values']==4 and g['full_prompt_chain'] is None
    assert g['comparisons']['gate_projection_tokens']['reduction']>0.5
    bad=copy.deepcopy(c);bad['pairs'][0]['readouts'][1]['inputSHA256']='different'
    with pytest.raises(ValueError,match='SHARED_INPUT_DRIFT'):host.compile_contract(bad,p)
    bad=copy.deepcopy(c);bad['pairs'][0]['shared_input_groups']=[[0,0]]
    with pytest.raises(ValueError,match='GROUP_COVERAGE'):host.compile_contract(bad,p)
    bad=copy.deepcopy(c);bad['pairs'][0]['readouts'][0]['sequence_tokens']=None
    with pytest.raises(ValueError,match='TOKEN_COUNT'):host.compile_contract(bad,p)
