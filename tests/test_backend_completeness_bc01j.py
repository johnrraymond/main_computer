"""Targeted BC01J corrections; these tests do not claim live qualification."""
import ast
from types import SimpleNamespace
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01h as h
from tools import backend_completeness_bc01d as d

class Lab:
    pw='fixture-password'; nonce='fixture-nonce'
    def __init__(self,output='BC01D_PASS'):
        self.events=[]; self.r={}; self.output=output; self.probe_failure=None
    def image(self,k): return k
    def sdk(self,k): return k
    def volume(self,k): return 'fixture-'+k
    def service(self,k,*a,**kw): self.events.append(('service',k))
    def run(self,img,args,**kw): self.events.append(('run',img,args,kw)); return self.output
    def wait(self,fn,*a): return fn()
    def check(self,code,args,**kw): self.events.append(('check',args[0]))
    def restart(self,k): self.events.append(('restart',k))
    def config(self,*args): self.events.append(('config',args))
    def py(self,code,**kw): self.events.append(('py',code,kw))
    def remove(self,k): self.events.append(('remove',k))

def step(k,fn): fn()

# BC01K supersedes the BC01J PostgreSQL topology with the incumbent SQLite
# profile. Preserve the historical startup-order invariant for its own volumes.
def test_directus_volume_preparation_before_start():
    lab=Lab(); h.directus(lab,step)
    prep,service=lab.events[:2]
    assert prep[0]=='py' and service==('service','directus')
    assert prep[2]['mounts']==['fixture-db:/database','fixture-uploads:/uploads']
    assert [v[1] for v in lab.events if v[0]=='check']==['ready','collection_create','api_write_read','role_field_permissions','unauthorized_write','ready','restart_read']

def test_directus_volume_failure_prevents_launch():
    lab=Lab()
    def fail(*args,**kw): raise bc.Failed('docker run exit 1')
    lab.py=fail
    with pytest.raises(bc.Failed): h.directus(lab,step)
    assert lab.events==[]

@pytest.mark.parametrize('output',['native info\nBC01D_PASS\nlate native info','BC01D_PASS\nlate native info','BC01D_PASS'])
def test_blender_native_output_does_not_hide_exact_marker(output):
    lab=Lab(output); h.blender(lab,step)
    assert [x[2][3] for x in lab.events]==list(h.CASES['blender'][1])
    assert all(x[2][:2]==['-u','-c'] and x[3]['entry']=='python' for x in lab.events)

@pytest.mark.parametrize('output',['native info','prefix BC01D_PASS','BC01D_PASS\nBC01D_PASS',''])
def test_blender_missing_or_ambiguous_marker_rejected(output):
    lab=Lab(output)
    with pytest.raises(bc.Failed,match='PROBE_ASSERTION_FAILED'): h.blender(lab,step)
    assert lab.probe_failure['operation']=='blender_completion'
    assert len(lab.events)==1

def test_blender_nonzero_exit_cannot_pass():
    lab=Lab()
    def fail(*args,**kw): raise bc.Failed('docker run exit 1')
    lab.run=fail
    with pytest.raises(bc.Failed): h.blender(lab,step)

def test_searxng_http_only_in_fixture_and_readiness_first():
    cfg=h.fixture('searxng.yml'); assert cfg.count('enable_http: true')==2
    assert cfg.count('http://source:8000/')==2
    lab=Lab(); h.searxng(lab,step)
    assert [x[1] for x in lab.events if x[0]=='check']==['ready','fixture_query','independent_query','upstream_failure','network_isolation']

def verify_function(calls):
    tree=ast.parse(h.fixture('searxng.py'))
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='verify')
    ns={'calls':lambda:calls,'nonce':'abc'}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'searxng','exec'),ns)
    return ns['verify']

@pytest.mark.parametrize('calls,results,code',[
    ([],[{'title':'fixture abc','url':'http://source:8000/document','content':'query abc'}],'SEARXNG_UPSTREAM_NOT_CALLED'),
    ([['search','query abc']],[],'SEARXNG_EMPTY_RESULTS'),
    ([['search','query abc']],[{'title':'fixture abc','url':'http://source:8000/document','content':'old query'}],'SEARXNG_RESULT_MISMATCH')])
def test_searxng_rejects_unobserved_empty_or_stale_results(calls,results,code):
    with pytest.raises(AssertionError,match=code): verify_function(calls)('query abc',{'results':results})
    assert code in bc.probe_failure_details('',f'AssertionError: {code}',1)['assertion_codes']

def test_searxng_positive_control():
    verify_function([['search','query abc']])('query abc',{'results':[{'title':'fixture abc','url':'http://source:8000/document','content':'query abc'}]})

def test_target_scope_and_revision():
    assert h.TARGETED_CASES=={'searxng','blender','directus'}
    assert all(d.FUNCTIONS[x] is h.FUNCTIONS[x] for x in h.TARGETED_CASES)
    assert len(d.COMPOSITIONS)==7 and len(h.CASES)==31
