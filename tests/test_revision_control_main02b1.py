"""Exercise the automated live runner with a real dispatcher and disposable Git target."""
import subprocess
from pathlib import Path
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.publication_preflight import CheckoutGit
from main_computer.viewport_routes_revision_service import dispatch
from tools.revision_main02b_live_acceptance import exercise, Refused
from test_revision_control_main02a import checkout
from test_revision_control_main02b import bare, change
from test_revision_service_revctrl02b1 import git

@pytest.mark.parametrize('scenario', ['outgoing','already','unlocked'])
def test_runner(bare,monkeypatch,scenario):
    s,root,p,remote=bare
    if scenario=='unlocked':p=s.transition(p['id'],'unlock',p['version'])
    if scenario!='already':change(root,'publish witness\n')
    orig=CheckoutGit.run
    def run(self,root,*args,**kwargs):
        if args[0]=='push':
            assert '--dry-run' in args
            return 0,b''
        return orig(self,root,*args,**kwargs)
    monkeypatch.setattr(CheckoutGit,'run',run)
    requests=[]
    def call(method,path,body=None):
        requests.append((method,path,body))
        try:return dispatch(s,method,path,'',body)[1]
        except RevisionError as e:raise Refused(e.code,e.status)
    head=git(root,'rev-parse','HEAD');old=git(remote,'rev-parse','HEAD');config=(root/'.git/config').read_bytes();report={'checks':{}}
    assert exercise(call,report,root,confirm_lock_cycle=True)==('PASS_NO_OUTGOING' if scenario=='already' else 'PASS_PLAN_ONLY')
    assert report['checks']['revision_control_scanner']=='RETIRED'
    assert s.get(p['id'])['locked']==p['locked'] and report['checks']['original_lock_restored']=='PASS'
    assert report['checks']['locked_publication_refusal']=='PASS'
    assert git(root,'rev-parse','HEAD')==head and git(remote,'rev-parse','HEAD')==old and (root/'.git/config').read_bytes()==config
    assert all(body['confirm'] is False for method,path,body in requests if path.endswith('/execute'))

def test_native_origin_port():
    script=r'''
const assert=require('node:assert/strict');require(process.argv[1]);
const p='a'.repeat(32), rev='b'.repeat(40), dest='github.com/example/main_computer', planId='c'.repeat(32), digest='d'.repeat(64), requests=[];
let locked=true;
const project=()=>({id:p,version:1,locked,archived:false,name:'main_computer',path:'/home/main_computer'});
const head={head_oid:rev,branch:'main',head_state:'attached'};
const port=McelRevisionControlPorts.create({randomKey:()=> 'a'.repeat(32),confirm:()=>false,fetcher:async(path,opts)=>{
 const body=opts.body?JSON.parse(opts.body):null;requests.push([path,body]);let x={ok:true};
 if(path.endsWith('/workspace'))Object.assign(x,{project:project(),head,repository:{supported:true}});
 else if(path.endsWith('/remotes'))Object.assign(x,{project:project(),head,remotes:[{name:'origin',preflight_supported:true,push:[{destination:dest}]}]});
 else if(path.endsWith('/publication-preflight')){assert.deepEqual(body,{remote:'origin',destination:dest,branch:'main',revision:rev,expected_version:1});x.preflight={state:'PASS_ORIGIN_PUSH_DRY_RUN',passed:true};}
 else if(path.endsWith('/intents')){assert.deepEqual(body,{kind:'publish_revision',project_id:p,expected_version:1,remote:'origin',destination:dest,branch:'main',revision:rev});x.plan={...body,id:planId,digest,expires_at:Date.now()/1000+60,evidence:{publication_contract:'incumbent-security-v1',content_inspection:'not_performed_by_revision_control'}};}
 else throw Error(path);
 return {ok:true,status:200,json:async()=>x};
}});
const request=(name,risk='external-read')=>({appId:'revision-control',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:revision-'+(risk==='consequential'?'executor':'observer'),operation:name,runtimeMethod:name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),risk,arguments:{project:p}});
(async()=>{port.beforeCollectionSelection('intent:choose-project',p,'');await port.invoke(request('read-context'));assert.match(await port.invoke(request('discover-remotes')),/github.com/);assert.match(await port.invoke(request('origin-preflight')),/PASS_ORIGIN/);await assert.rejects(port.invoke(request('publish-origin')),/Unlock/);locked=false;await port.invoke(request('read-context'));assert.equal((await port.invoke(request('publish-origin'))).status,'REVIEWED');await assert.rejects(port.invoke(request('approve-plan','consequential')),/Approval declined/);assert(!requests.some(r=>r[0].endsWith('/execute')));console.log('PASS');})().catch(e=>{console.error(e);process.exitCode=1});
'''
    port=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts/mcel-revision-control-ports.js'
    r=subprocess.run(['node','-e',script,str(port)],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,(r.stdout,r.stderr)
