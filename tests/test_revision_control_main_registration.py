"""Main checkout enrollment is explicit lifecycle provisioning, not navigation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import subprocess
import pytest
from main_computer.viewport_routes_revision_service import scope_config, register_main_for_viewport
from main_computer.revision_service import RevisionService

@pytest.fixture
def checkout(tmp_path, monkeypatch):
    for name in ('MAIN_COMPUTER_REVISION_READ_ROOTS','MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS'):
        monkeypatch.delenv(name,raising=False)
    # Reproduce the Windows failure on any host: a valid unrelated home
    # checkout must never override an explicitly isolated server context.
    home=tmp_path/'home';home.mkdir()
    user_checkout=home/'main_computer';user_checkout.mkdir()
    subprocess.run(['git','init','--template=','--initial-branch=main',str(user_checkout)],check=True,capture_output=True)
    subprocess.run(['git','-C',str(user_checkout),'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','--allow-empty','-m','Unrelated home HEAD'],check=True,capture_output=True)
    monkeypatch.setattr(Path,'home',classmethod(lambda cls: home))
    root=tmp_path/'checkout';root.mkdir()
    subprocess.run(['git','init','--template=','--initial-branch=main',str(root)],check=True,capture_output=True)
    events=[]
    server=SimpleNamespace(debug_root=root,signal=lambda event,**kw:events.append((event,kw)))
    return root,server,events

def test_startup_registration_preserves_git_and_permissions(checkout):
    root,server,events=checkout
    config=(root/'.git/config').read_bytes()
    s=scope_config(server)
    assert s.list()['projects']==[]
    assert s.checkout_root==root and Path.home()/'main_computer' not in s.roots
    assert not s.writable(Path.home()/'main_computer')
    result=register_main_for_viewport(server);p=result['project']
    assert result['state']=='registered' and p['name']=='Main Computer' and p['is_main_computer']
    assert p['locked'] and not p['archived'] and not s.writable(root)
    assert s.observe(p['id'],'status')['head_state']=='unborn'
    assert register_main_for_viewport(server)=={'state':'existing','project':p}
    assert s.list()['main_project']==p and s.list()['projects']==[p]
    assert (root/'.git/config').read_bytes()==config
    assert events[-1][1]['state']=='existing'

def test_existing_registration_is_not_renamed_or_unlocked(checkout):
    root,server,_=checkout;s=scope_config(server)
    p,_=s.register(str(root),'Existing name');p=s.transition(p['id'],'archive',1)
    assert register_main_for_viewport(server)=={'state':'existing','project':p}
    assert s.list()['projects']==[p]

def test_no_repository_is_not_initialized(checkout,tmp_path):
    _,server,_=checkout;root=tmp_path/'installed';root.mkdir();server.debug_root=root
    assert register_main_for_viewport(server)=={'state':'skipped','reason':'not_repository'}
    assert not (root/'.git').exists() and scope_config(server).list()['projects']==[]

def test_concurrent_enrollment_and_pagination(checkout,tmp_path):
    root,server,_=checkout;s=scope_config(server)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:scope_config(server).ensure_main_project(),range(8)))
    assert sum(r['state']=='registered' for r in results)==1
    assert len({r['project']['id'] for r in results})==1
    other=root/'other';other.mkdir();s.register(str(other),'Other')
    first=s.list(limit=1);second=s.list(limit=1,after=first['next_cursor'])
    assert first['main_project']==results[0]['project'] and 'main_project' not in second
    assert len({p['id'] for p in first['projects']+second['projects']})==2


def test_main_project_pinned_without_changing_cursor_or_replaying_operations():
    script = r'''
const assert=require('node:assert/strict');require(process.argv[1]);
const p='a'.repeat(32),q='b'.repeat(32),m='c'.repeat(32),calls=[];
const project=(id,isMain=false)=>({id,name:isMain?'Main Computer':id,path:'/fixtures/'+id,is_main_computer:isMain,locked:isMain});
const main=project(m,true);
const port=McelRevisionControlPorts.create({fetcher:async(path,opt)=>{
 calls.push([path,opt.method]);const more=path.includes('after=');
 return {ok:true,status:200,json:async()=>more?{ok:true,projects:[main,project(q)],next_cursor:null}:{ok:true,projects:[project(p)],main_project:main,next_cursor:p}};
}});
const req=name=>({appId:'revision-control',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:revision-observer',operation:name,runtimeMethod:name==='load-projects'?'loadProjects':'moreProjects',risk:'external-read',arguments:{}});
(async()=>{const first=await port.invoke(req('load-projects'));assert.deepEqual(first.map(r=>r.id),[m,p]);const second=await port.invoke(req('more-projects'));assert.deepEqual(second.map(r=>r.id),[m,p,q]);assert(calls.every(x=>x[1]==='GET'));assert(calls[1][0].includes('after='+p));port.dispose();})().catch(e=>{console.error(e);process.exitCode=1});
'''
    js=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts/mcel-revision-control-ports.js'
    r=subprocess.run(['node','-e',script,str(js)],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,{'exit_status':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
