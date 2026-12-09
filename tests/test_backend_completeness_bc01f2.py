"""Corrected qualification contracts; tests do not require Docker or third-party SDKs."""
import ast
from types import SimpleNamespace as NS
import pytest
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01f as f


def pending_assertion():
    path=f.FIX/'langgraph_fixture.py'
    tree=ast.parse(path.read_text(encoding='utf-8'))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='assert_pending')
    scope={}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),scope)
    return scope['assert_pending']


def snapshot():
    return NS(next=('gate',),values={'value':6,'identity':'abc'},tasks=[NS(name='gate',error=None,interrupts=[NS(value='factor',resumable=True)])])


def test_version_appropriate_persisted_interrupt():
    pending_assertion()(snapshot(),'abc',6)


@pytest.mark.parametrize('mutation', ['missing','wrong_payload','not_resumable','wrong_node','wrong_identity','task_error','duplicate'])
def test_pending_contract_rejects_false_positive(mutation):
    s=snapshot(); task=s.tasks[0]
    if mutation=='missing': task.interrupts=[]
    elif mutation=='wrong_payload': task.interrupts[0].value='wrong'
    elif mutation=='not_resumable': task.interrupts[0].resumable=False
    elif mutation=='wrong_node': s.next=('effect',)
    elif mutation=='wrong_identity': s.values['identity']='other'
    elif mutation=='task_error': task.error=RuntimeError()
    elif mutation=='duplicate': task.interrupts*=2
    with pytest.raises(AssertionError): pending_assertion()(s,'abc',6)


def test_ray_bounded_resources_and_independent_actor_steps():
    class Lab:
        r={}; nonce='fixture'; calls=[]
        def image(self,key): return key
        def service(self,*a,**kw): self.service_kwargs=kw
        def script(self,name): return (d.FIX/name).read_text()
        def wait(self,fn,*a): fn()
        def check(self,*a): pass
        def run(self,img,args,**kw): self.calls.append((args,kw)); return 'BC01D_PASS'
    lab=Lab(); steps=[]
    def step(name,fn): steps.append(name); fn()
    d.ray(lab,step)
    assert steps==['remote_task','named_actor','independent_actor']
    assert lab.service_kwargs['pids']=='1024' and lab.service_kwargs['mem']=='2048m'
    assert lab.service_kwargs['env']['RAY_num_server_call_thread']=='2'
    assert [args[-2] for args,_ in lab.calls]==['task','create','read']
    for args,kw in lab.calls:
        assert kw['pids']=='512' and kw['mem']=='1024m' and kw['timeout']==150
        assert kw['env']['RAY_num_server_call_thread']=='2'
        assert 'timeout=60' in args[1] and "lifetime='detached'" in args[1]
