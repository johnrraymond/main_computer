"""Real local Git, preparation receipt validation and receiver. Fake GitHub only.
No real publisher credentials, network writes, native compilation or service start.
"""
from contextlib import contextmanager
from pathlib import Path
import json
import shutil
import pytest
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.revision_service import binary_publication as b, official_binaries as o
from main_computer.revision_service.binaries import sha,raw_manifest
from main_computer.viewport_routes_revision_service import dispatch
from test_native_distribution_bin03a import env, git, write, manual, commit


class Remote:
    def __init__(self):
        self.refs=[];self.rows=[];self.objects={};self.effects=[];self.preflight_error=None;self.fail_after=None;self.on_upload=None;self.plan=None
    @contextmanager
    def session(self):yield self
    def preflight(self,plan):
        if self.preflight_error:raise RevisionError(self.preflight_error,'fixture preflight',409)
        self.plan=plan
    def releases(self):return [dict(r) for r in self.rows]
    def tags(self):return list(self.refs)
    def claim(self,tag,commit):
        self.refs.append({'ref':'refs/tags/'+tag,'object':{'type':'commit','sha':commit}});self.effects.append(('claim',tag))
        self.interrupt('claim')
    def create(self,tag,commit,body):
        self.rows.append({'id':len(self.rows)+1,'tag_name':tag,'draft':True,'prerelease':False,'body':body,'target_commitish':commit});self.effects.append(('create',tag));self.interrupt('create');return dict(self.rows[-1])
    def release(self,id):return dict(next(r for r in self.rows if r['id']==id))
    def assets(self,id):
        return [{'name':name,'size':len(blob),'digest':'sha256:'+sha(blob),'state':'uploaded'} for (rid,name),blob in self.objects.items() if rid==id]
    def upload(self,release_id,path):
        release=next(r for r in self.rows if r['id']==release_id);assert release['draft'];name=Path(path).name;key=(release['id'],name);assert key not in self.objects
        self.objects[key]=Path(path).read_bytes();self.effects.append(('upload',name))
        if self.on_upload:self.on_upload(name)
        self.interrupt('upload:'+name)
    def finish(self,id):
        release=next(r for r in self.rows if r['id']==id);assert release['draft'];release['draft']=False;self.effects.append(('finish',id));self.interrupt('finish')
    def latest(self):return next(r for r in reversed(self.rows) if not r['draft'])
    def interrupt(self,step):
        if self.fail_after==step:
            self.fail_after=None;raise RevisionError('FIXTURE_INTERRUPTED','uncertain remote outcome',503)
    # Actual BIN02 public receiver contract; no publisher credential supplied.
    def receiver(self):
        outer=self
        class Receiver:
            def latest(self):return outer.latest()['tag_name']
            def get(self,tag,name,path,maximum):
                release=next(r for r in outer.rows if r['tag_name']==tag and not r['draft']);blob=outer.objects[release['id'],name];assert len(blob)<=maximum;Path(path).write_bytes(blob)
        return Receiver()


@pytest.fixture
def publisher(env,tmp_path,monkeypatch):
    root,prep,calls=env;manual(prep);keyfile=None
    git(root,'remote','add','origin',o.SOURCE_REMOTE+'.git')
    first=prep.prepare();assert calls==['seh','stable-hub'];calls.clear()
    git(prep.repo,'config','user.name','Fixture');git(prep.repo,'config','user.email','fixture@example.invalid')
    remote=Remote();pub=b.Publication(root,policy=prep.policy,remote=remote)
    return pub,remote,keyfile,calls,first


def stage_commit(pub,keyfile,sequence=1):
    staged=pub.stage(sequence)
    assert 'git commit --only' in staged['commit_push_command'] and 'git push origin HEAD' in staged['commit_push_command']
    assert all('linux-x86_64' not in path for path in staged['metadata_paths'])
    git(pub.repo,'add','--',*staged['metadata_paths']);git(pub.repo,'commit','-m','staged metadata','--',*staged['metadata_paths'])
    return pub.review()


def test_verified_pair_publish_and_real_receiver(publisher,tmp_path):
    pub,remote,key,calls,first=publisher;review=stage_commit(pub,key);plan=review['plan']
    assert plan['preparation_digest']==first['digest'];assert not remote.effects and not calls
    result=pub.publish(review['approval']);assert result['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    assert [x[0] for x in remote.effects]==['claim','create']+['upload']*5+['finish']
    assert set(result['uploaded'])==set(o.FILES);assert not calls
    assert json.loads(Path(result['report']).read_bytes())['status']==result['status']
    receiver=o.OfficialBinaries(tmp_path/'receiver',remote.receiver());state=receiver.pull_latest(automatic=True)
    assert state['active']==plan['manifest_digest'] and state['autoUpdate'];assert state['native_service']=='NOT_SERVICE_CERTIFIED'
    before=list(remote.effects);pub.publish(review['approval']);assert remote.effects==before and not calls
    repeat=pub.prep.prepare(no_build=True);assert repeat['digest']==first['digest'] and repeat['work']['binaries_copied']==0 and not calls


@pytest.mark.parametrize('step',['claim','create','upload:manifest.json','upload:stable-hub-linux-x86_64','finish'])
def test_interruption_reconciles_without_overwrite(publisher,step):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key);remote.fail_after=step
    with pytest.raises(RevisionError,match='uncertain remote outcome'):pub.publish(review['approval'])
    journal=json.loads((pub.home/'latest.json').read_bytes());assert journal['status']=='RECONCILIATION_REQUIRED'
    result=pub.publish(review['approval']);assert result['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    assert len(remote.effects)==8 and len(set(remote.effects))==8 and not calls


def test_receiver_mode_blocks_every_local_and_remote_mutation(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key);pub.policy.set_auto(True)
    for action in (lambda:pub.stage(2),pub.review,lambda:pub.publish(review['approval'])):
        with pytest.raises(RevisionError,match='Disable Auto Update'):action()
    assert not remote.effects and not calls


def test_wrong_approval_uncommitted_metadata_and_stale_preparation(publisher):
    pub,remote,key,calls,_=publisher;staged=pub.stage(1)
    with pytest.raises(RevisionError,match='Commit exact staged metadata'):pub.review()
    review=stage_commit(pub,key)
    with pytest.raises(RevisionError,match='Approval no longer matches'):pub.publish('0'*64)
    path=Path(pub.prep.verify()['directory'])/'seh-linux-x86_64';path.write_bytes(b'corrupt')
    with pytest.raises(RevisionError):pub.publish(review['approval'])
    assert not remote.effects and not calls


def test_preflight_refusal_before_any_remote_mutation(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key);remote.preflight_error='BINARY_METADATA_NOT_PUSHED'
    with pytest.raises(RevisionError,match='fixture preflight'):pub.publish(review['approval'])
    assert not remote.effects and not calls


def test_conflicting_remote_tag_and_higher_sequence_refused(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    remote.refs=[{'ref':'refs/tags/safe-1','object':{'type':'commit','sha':'b'*40}}]
    with pytest.raises(RevisionError,match='different commit'):pub.publish(review['approval'])
    remote.refs=[{'ref':'refs/tags/safe-2','object':{'type':'commit','sha':'b'*40}}]
    with pytest.raises(RevisionError,match='higher Safe Mode'):pub.publish(review['approval'])
    assert not remote.effects and not calls


def test_conflicting_remote_asset_never_clobbered(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key);remote.fail_after='upload:manifest.json'
    with pytest.raises(RevisionError):pub.publish(review['approval'])
    remote.objects[1,'manifest.json']=b'foreign';before=list(remote.effects)
    with pytest.raises(RevisionError,match='different size'):pub.publish(review['approval'])
    assert before==remote.effects and remote.rows[0]['draft'] and not calls


def test_auto_update_switch_during_upload_prevents_finalization(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    remote.on_upload=lambda n:pub.policy.set_auto(True) if n=='stable-hub-linux-x86_64' else None
    with pytest.raises(RevisionError,match='Disable Auto Update'):pub.publish(review['approval'])
    assert remote.rows[0]['draft'] and not any(x[0]=='finish' for x in remote.effects) and not calls


def test_no_key_no_signature_and_no_remote_checksum_requirement(publisher):
    pub,remote,_,calls,_=publisher;review=stage_commit(pub,None)
    original=remote.assets
    def without_digest(release_id):
        return [{k:v for k,v in row.items() if k!='digest'} for row in original(release_id)]
    remote.assets=without_digest
    result=pub.publish(review['approval'])
    assert result['independent_checksum']['status']=='DEFERRED' and result['independent_checksum']['verified'] is False
    assert 'public_key' not in review['plan'] and 'manifest.sig' not in review['plan']['assets']
    assert result['independent_checksum']['manifest_sha256']==review['plan']['manifest_digest']
    assert not calls


def test_legacy_publish_cannot_bypass_exact_stage(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher
    with pytest.raises(RevisionError,match='BIN03B'):o.publish_staged(pub.policy)
    assert not remote.effects and not calls


def test_route_uses_trusted_checkout_and_explicit_approval(publisher,monkeypatch,tmp_path):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    monkeypatch.setattr(b,'GitHubPublisher',lambda root:remote)
    svc=RevisionService(pub.root/'runtime/revision-service',[pub.root],main_root=pub.root,checkout_root=pub.root,production_paths=[pub.root]);base='/api/revision/binaries'
    status=dispatch(svc,'GET',base,'')[1];assert status['publisher_available'] and status['preparation_available']
    with pytest.raises(RevisionError):dispatch(svc,'POST',base+'/publish','',{})
    with pytest.raises(RevisionError):dispatch(svc,'POST',base+'/publish','',{'approval':review['approval'],'repository':'evil'})
    assert not remote.effects
    assert dispatch(svc,'POST',base+'/publication-review','',{})[1]['approval']==review['approval']
    result=dispatch(svc,'POST',base+'/publish','',{'approval':review['approval']})[1]
    assert result['publication_operation']['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    other=RevisionService(tmp_path/'other',[pub.root]);assert not dispatch(other,'GET',base,'')[1]['publisher_available']
    with pytest.raises(RevisionError):dispatch(other,'POST',base+'/publication-review','',{})
    assert not calls


def test_incumbent_source_remote_provenance(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;plan=stage_commit(pub,key)['plan']
    from main_computer.revision_service import origin_publication as origin
    real=origin.OriginTransport
    head=git(pub.root,'rev-parse','HEAD')
    observed=[head]
    class FixtureTransport(real):
        def run(self,repo,*args,**kw):
            if args[0]=='ls-remote':
                assert args[-1]=='HEAD' and kw['target']['url']==o.SOURCE_REMOTE+'.git'
                return 0,('ref: refs/heads/main\tHEAD\n'+observed[0]+'\tHEAD\n').encode()
            return super().run(repo,*args,**kw)
    monkeypatch.setattr(origin,'OriginTransport',FixtureTransport)
    b.verify_source_origin(pub.root,plan)
    observed[0]='a'*40
    with pytest.raises(RevisionError,match='not available locally'):b.verify_source_origin(pub.root,plan)
    assert not remote.effects and not calls


def test_github_preflight_has_fixed_destination_and_no_source_api_token(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;plan=stage_commit(pub,key)['plan']
    api_calls=[];source_calls=[];client=b.GitHubPublisher(pub.root)
    monkeypatch.setattr(b,'verify_source_origin',lambda root,review:source_calls.append((root,review)))
    branch={'ref':'refs/heads/main','object':{'sha':plan['metadata_commit']}}
    def api(endpoint,*args,**kwargs):
        api_calls.append(endpoint)
        if endpoint==client.base:return {'full_name':o.REPOSITORY,'private':False,'default_branch':'main','permissions':{'push':True}}
        assert endpoint==client.base+'/git/ref/heads/main';return branch
    monkeypatch.setattr(client,'api',api)
    client.preflight(plan);assert source_calls==[(pub.root,plan)] and all(x.startswith('repos/'+o.REPOSITORY) for x in api_calls)
    branch['object']['sha']='b'*40
    with pytest.raises(RevisionError,match='Push the reviewed'):client.preflight(plan)
    assert not calls


def test_browser_exact_review_and_manual_policy(publisher,monkeypatch):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_revision_control_application import render_revision_control_page
    from urllib.parse import urlsplit
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    monkeypatch.setattr(b,'GitHubPublisher',lambda root:remote)
    svc=RevisionService(pub.root/'runtime/revision-service',[pub.root],main_root=pub.root,checkout_root=pub.root,production_paths=[pub.root]);requests=[]
    def bridge(method,path,body):
        u=urlsplit(path);requests.append((method,u.path,body))
        try:status,value=dispatch(svc,method,u.path,u.query,body)
        except RevisionError as exc:status,value=exc.status,exc.payload()
        return {'status':status,'value':value}
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1560,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_function('__revisionFixtureRequest',bridge)
            page.evaluate('''()=>{window.fetch=async(path,opts={})=>{const r=await window.__revisionFixtureRequest(opts.method||'GET',path,opts.body?JSON.parse(opts.body):null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.value}};window.confirm=()=>true;}''')
            page.set_content(render_revision_control_page(initial_view='binaries'),wait_until='domcontentloaded')
            page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:binary-state")?.publisherAvailable===true',timeout=15000)
            assert not page.locator('[data-intent="intent:binary-prepare"]').is_disabled()
            page.locator('[data-intent="intent:binary-publish"]').click()
            page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:binary-state")?.installed.includes("PUBLISHED_SCOPED_TESTING_ONLY")',timeout=20000)
            actions=[(u,d) for m,u,d in requests if m=='POST'];assert actions[-2:]==[('/api/revision/binaries/publication-review',{}),('/api/revision/binaries/publish',{'approval':review['approval']})]
            assert len(remote.effects)==8 and not errors and not calls
        finally:browser.close()


def test_stage_retry_only_pushes_existing_exact_metadata(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    head=git(pub.repo,'rev-parse','HEAD');repeat=pub.stage(1)
    assert repeat['metadata_paths']==[] and 'git commit' not in repeat['commit_push_command'] and 'git push origin HEAD' in repeat['commit_push_command']
    assert git(pub.repo,'rev-parse','HEAD')==head and pub.review()==review and not calls and not remote.effects


def test_existing_sibling_without_root_ignore_is_supported(publisher):
    pub,remote,key,calls,_=publisher;(pub.repo/'.gitignore').unlink()
    staged=pub.stage(1);assert 'prepared/.gitignore' in staged['metadata_paths'] and '.gitignore' not in staged['metadata_paths']
    git(pub.repo,'add','--',*staged['metadata_paths']);git(pub.repo,'commit','-m','staged metadata','--',*staged['metadata_paths']);assert pub.review()['status']=='REVIEWED'
    assert not remote.effects and not calls


def test_public_receiver_normal_pull_is_independent_of_publisher_selection(publisher,tmp_path):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    pub.publish(review['approval'])
    before=pub.policy.status();assert not before['autoUpdate'] and not before['active']
    receiver=o.OfficialBinaries(tmp_path/'isolated',remote.receiver())
    result=receiver.pull_latest(automatic=True)
    assert result['active']==review['plan']['manifest_digest'] and result['autoUpdate']
    assert result['independent_checksum']['verified'] is False
    assert pub.policy.status()==before and not calls


def test_incumbent_credential_and_direct_https(publisher,monkeypatch):
    from main_computer.revision_service import origin_publication as origin
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    observed=[];http=[];secret=b'fixture-incumbent-not-real'
    def helper(root,target):
        observed.append((root,target));return b'fixture',secret
    monkeypatch.setattr(origin,'github_credential',helper)
    monkeypatch.delenv('MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN',raising=False)
    class Response:
        status=201
        def read(self,n):return b'{}'
    class Connection:
        debuglevel=0
        def __init__(self,host,timeout):self.host=host
        def request(self,method,endpoint,body,headers):
            assert headers['Authorization']=='Bearer '+secret.decode()
            data=body.read() if hasattr(body,'read') else body
            http.append((self.host,method,endpoint,data,headers.get('Content-Length')))
        def getresponse(self):return Response()
        def close(self):pass
    monkeypatch.setattr(b,'HTTPSConnection',Connection)
    client=b.GitHubPublisher(pub.root)
    plan,paths,_=pub.local()
    with client.session():
        client.claim('safe-1',plan['metadata_commit'])
        client.upload(17,paths['stable-hub-linux-x86_64'])
        with pytest.raises(RevisionError,match='Unadmitted'):client.request('evil.invalid','/'+client.base)
    assert observed==[(pub.repo,{'alias':'origin','kind':'github-origin','url':o.REMOTE+'.git','destination':'github.com/'+o.REPOSITORY})]
    assert http[0][:3]==('api.github.com','POST','/repos/'+o.REPOSITORY+'/git/refs')
    assert http[1]==('uploads.github.com','POST','/repos/'+o.REPOSITORY+'/releases/17/assets?name=stable-hub-linux-x86_64',paths['stable-hub-linux-x86_64'].read_bytes(),str(paths['stable-hub-linux-x86_64'].stat().st_size))
    assert client._token is None and not calls


def test_publisher_check_read_only_and_same_approval(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    result=pub.publisher_check()
    assert result['status']=='PUBLISHER_PREFLIGHT_PASS' and result['approval']==review['approval']
    assert result['release_write_tested'] is False and not remote.effects and not calls


def test_remote_rejection_sanitized_and_no_redirect(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;client=b.GitHubPublisher(pub.root);client._token='secret-fixture'
    statuses=iter([401,403,302]);requests=[]
    class Response:
        def __init__(self):self.status=next(statuses)
        def read(self,n):raise AssertionError('error body must not be read')
    class Connection:
        def __init__(self,host,timeout):assert host=='api.github.com'
        def request(self,*args,**kw):requests.append(args)
        def getresponse(self):return Response()
        def close(self):pass
    monkeypatch.setattr(b,'HTTPSConnection',Connection)
    for code in ('BINARY_PUBLICATION_API_AUTH_REFUSED','BINARY_PUBLICATION_API_AUTH_REFUSED','BINARY_PUBLICATION_REMOTE_REFUSED'):
        with pytest.raises(RevisionError) as err:client.api(client.base)
        assert err.value.code==code and 'secret-fixture' not in str(err.value)
    assert len(requests)==3


def test_missing_incumbent_helper_fails_before_remote_mutation(publisher,monkeypatch):
    from main_computer.revision_service import origin_publication as origin
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key);pub.remote=None
    from main_computer.revision_remote import RemoteError
    def helper(root,target):raise RemoteError('CREDENTIAL_REQUIRED','Existing credential helper unavailable.',403)
    monkeypatch.setattr(origin,'github_credential',helper)
    with pytest.raises(RevisionError) as err:pub.publish(review['approval'])
    assert err.value.code=='CREDENTIAL_REQUIRED' and not calls and not remote.effects
    assert json.loads((pub.home/'latest.json').read_bytes())['status']=='RECONCILIATION_REQUIRED'
    assert pub.review()==review


def test_shared_helper_uses_actual_binary_checkout_and_refuses_wrong_origin(publisher,monkeypatch):
    from main_computer.revision_service import origin_publication as origin
    pub,remote,key,calls,_=publisher;stage_commit(pub,key)
    original=origin.CheckoutGit.run;requests=[]
    def run(self,root,*args,**kw):
        if args==('credential','fill'):
            requests.append((root,kw['stdin_data']))
            return 0,b'protocol=https\nhost=github.com\nusername=fixture\npassword=fixture-secret\n'
        return original(self,root,*args,**kw)
    monkeypatch.setattr(origin.CheckoutGit,'run',run)
    client=b.GitHubPublisher(pub.root)
    with client.session():assert client._token=='fixture-secret'
    assert requests==[(pub.repo,('url='+o.REMOTE+'.git\n\n').encode())]
    git(pub.repo,'remote','set-url','origin','https://github.com/example/other.git')
    with pytest.raises(RevisionError):
        with client.session():pytest.fail('wrong origin admitted')
    assert len(requests)==1 and client._token is None and not calls
