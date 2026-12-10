"""Live large Hub Site acceptance, isolated source/receipts and real Coolify.

No production source edits, existing resource adoption, SSH, or credential copies.
Use the D7A/D7B fixture and the same MCEL handlers, without mocking delivery.
"""
import json
import os
import re
import shutil
import time
import uuid
from urllib.parse import quote

import pytest

from main_computer import web_studio_coolify as api
from main_computer import web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote
from main_computer import website_project_manifest as w
from main_computer.website_coolify_harness import wait, safe_status
from deploy.coolify import remote_site_release as protocol
from test_mcel_web_studio_ws02 import ROOT, BASE, call
from test_mcel_web_studio_ws09d7a import SITE, PRIVATE, hub_fixture, ok
from tools.web_studio_ws09d2a import public_request


def scoped_context(real_context, isolated_root, registry_root, config, expected_binding):
    """Only the project/receipts are isolated; controller admission remains real."""
    def resolve(root, supplied):
        assert root == isolated_root and supplied == config, 'Disposable target scope changed'
        client, binding = real_context(registry_root, supplied)
        assert binding == expected_binding, 'Controller placement or registration changed'
        return client, binding
    return resolve


def test_scope_refuses_escape(tmp_path):
    cfg = {'domain': 'https://ws09d7c.example.test/'}
    binding = {'environment_name': 'website-harness', 'generation': '33'}
    calls = []
    def actual(root, config):
        calls.append((root, config))
        return 'client', binding.copy()
    isolated = tmp_path/'fixture'
    registry = tmp_path/'real-repo'
    scoped = scoped_context(actual, isolated, registry, cfg, binding)
    assert scoped(isolated, cfg) == ('client', binding)
    assert calls == [(registry, cfg)]
    for root, target in ((registry, cfg), (isolated, {'domain':'https://hub.greatlibrary.io/'})):
        with pytest.raises(AssertionError, match='scope changed'):
            scoped(root, target)
    assert len(calls) == 1
    changed = scoped_context(lambda *a: ('client', binding | {'generation':'34'}),
                             isolated, registry, cfg, binding)
    with pytest.raises(AssertionError, match='registration changed'):
        changed(isolated, cfg)


def expected_second_public(original, marker, newline):
    # The shared editor reads with universal newlines and writes native linesep.
    # Predict saved bytes from the first release, never from the second capture.
    def text(name):
        return original[name].decode('utf-8').replace('\r\n','\n').replace('\r','\n')
    return original | {
        'style.css': (text('style.css') + marker).replace('\n', newline).encode('utf-8'),
        'script.js': text('script.js').replace('\n', newline).encode('utf-8'),
    }


@pytest.mark.parametrize('newline', ['\n','\r\n'], ids=['lf','crlf'])
def test_second_revision_preserves_hub_artifacts(hub_fixture, monkeypatch, newline):
    monkeypatch.setattr(w.os, 'linesep', newline)
    root, original, _ = hub_fixture
    before = w.read_website_project_files(root, SITE)
    marker = '\n/* WS09D7C second release offline */\n'
    expected = {n:b for n,b in original.items() if protocol.public_path(n)}
    assert before['css'].encode('utf-8') == expected['style.css'].replace(b'\r\n',b'\n')
    assert before['js'].encode('utf-8') == expected['script.js'].replace(b'\r\n',b'\n')
    code, saved = call(root, BASE+'/save', {'site_id':SITE,'revision':before['revision'],
                                           'files':{'css':before['css']+marker}})
    assert code == 200 and saved['revision'] != before['revision']
    files, _ = remote.capture(root, w.load_website_project(root,SITE))
    expected = expected_second_public(expected, marker, newline)
    assert {n:b for n,b in files.items() if protocol.public_path(n)} == expected


def verify_bytes(root, receipt, original_public=None):
    target = receipt['target']
    assert remote.verify_public(target, receipt['receipt_id']) is True
    files, _ = remote.capture(root, w.load_website_project(root, SITE))
    public = {n:b for n,b in files.items() if protocol.public_path(n)}
    if original_public is not None:
        assert public == original_public, 'Real Hub Site public artifact changed'
    witness = {'domain':target['url'], 'server_ip':target['server_ip']}
    for name, data in public.items():
        observed = remote.https_read(target['url'], '/' + quote(name, safe='/'), len(data),
                                     expected_ip=target['server_ip'])
        assert observed == data, 'Public artifact mismatch: ' + name
    for name in PRIVATE:
        assert public_request(witness, '/' + quote(name, safe='/'))[0] == 404, 'Private path reachable: ' + name
    return {'public_file_count':len(public), 'public_bytes':sum(map(len,public.values())),
            'public_sha256':protocol.hashes(public), 'private_paths':len(PRIVATE)}


@pytest.mark.skipif(os.environ.get('MCEL_WS09D7C_LIVE') != '1',
                    reason='Explicit opt-in disposable live Hub Site publication')
def test_live_hub_site_publication(hub_fixture, monkeypatch):
    isolated, original, _ = hub_fixture
    run_id = uuid.uuid4().hex[:16]
    slug = 'ws09d7c-' + run_id
    report_dir = ROOT/'runtime/reports/web-studio/WS09D7C'/run_id
    report_dir.mkdir(parents=True, exist_ok=False)
    # Keep the isolated, sanitized source and its original durable receipt
    # authority across interruptions. Do not copy Mother private state.
    root = report_dir/'fixture'
    shutil.copytree(isolated, root)
    assert not (root/'runtime/state').exists()
    report_path = report_dir/'report.json'
    report = {'schema':'web-studio.ws09d7c.v1', 'run_id':run_id, 'site':SITE,
              'transport':'REAL_COOLIFY_API_ONLY', 'status':'INCOMPLETE', 'checks':{},
              'releases':[], 'receipt_directory':'fixture/runtime/reports/web-studio/publishing'}
    def journal():
        from main_computer.website_mutation_authority import atomic_bytes
        atomic_bytes(report_path, (json.dumps(report,indent=2)+'\n').encode('utf-8'))
    journal()
    print('WS09D7C REPORT',report_path,flush=True)
    try:
        config = {k:os.environ['MCEL_WS09D3_'+k.upper()] for k in
                  ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
        assert config['network']=='testnet', 'Only testnet admitted for disposable acceptance'
        url,token,_,_,_=api.registered_controller(ROOT/'runtime/state', config['network'],config['controller_id'],slug)
        client=api.Coolify(url,token,registered_controller=True)
        server=client.request('GET','/servers/'+config['server_uuid'])
        host=server.get('ip')
        if host in ('localhost','127.0.0.1','::1','host.docker.internal'):
            host=api.urlsplit(client.url).hostname
        ips=api.addresses(host)
        assert len(ips)==1 and ':' not in next(iter(ips)), 'Exact public IPv4 placement required'
        ip=next(iter(ips))
        config.update(domain='https://'+slug+'.'+ip+'.sslip.io/',cms_url='')
        _,binding=api.context(ROOT,config)
        assert binding['environment_name']=='website-harness', 'Only dedicated website-harness environment admitted'
        assert binding['server_ip']==ip
        # Never copy the incumbent's target or use its resource UUID. Normal
        # production create admission also prohibits force_domain_override.
        assert not pub._remote_receipts(root,SITE)
        assert api.KEY not in w.load_website_project(root,SITE).manifest
        real_context=api.context
        monkeypatch.setattr(api,'context',scoped_context(real_context,root,ROOT,config,binding))
        report.update(target=config['domain'], placement={k:config[k] for k in
                      ('controller_id','network','server_uuid','project_uuid','environment_uuid')},
                      binding=binding)
        print('WS09D7C DISPOSABLE',config['domain'],flush=True)
        journal()
        ok(root,'configure-target',config=json.dumps(config),confirm=True)
        original_public={n:b for n,b in original.items() if protocol.public_path(n)}
        def publish_and_verify(expected):
            plan=ok(root,'plan',lane='remote-prod')
            assert plan['target']['url']==config['domain'] and not plan['target']['blog_enabled']
            r=ok(root,'publish',lane='remote-prod',plan_id=plan['plan_id'],confirm=True)['receipt']
            entry={'receipt_id':r['receipt_id'],'resource_uuid':r.get('resource_uuid'),
                   'artifact_digest':r['target']['artifact_digest'],'verified':False}
            report['releases'].append(entry);journal()
            print('WS09D7C RECEIPT',r['receipt_id'],r.get('resource_uuid'),flush=True)
            if not r['verified']:
                assert r['state']=='reconciliation_required', 'Release refused before deployment'
                last_state=None;last_print=0
                def observe():
                    nonlocal last_state,last_print
                    v=ok(root,'reconcile',receipt_id=r['receipt_id'])['receipt']
                    state=(v.get('remote_state'),v.get('verification_error',{}).get('code'))
                    now=time.monotonic()
                    if state!=last_state or now-last_print>=15:
                        print('WS09D7C OBSERVE',*state,flush=True);last_state=state;last_print=now
                    return v if v['verified'] else None
                r=wait(observe,360,'HUB_RELEASE_NOT_VERIFIED')
            assert r['verified'] and r['target']['url']==config['domain']
            stored=next(row for row in pub._remote_receipts(root,SITE) if row['receipt_id']==r['receipt_id'])
            controller,_=api.context(root,config)
            item=api.owned(controller,r['target'],stored['remote_owner'],r['resource_uuid'])
            assert item and api.observed_spec(item)==stored['compose_digest']
            assert safe_status(item['applications'][0].get('status')).split(':')[0]=='running'
            spec=api.saved_spec(item)
            assert set(spec)=={'services'} and set(spec['services'])=={'web'}
            cmd=spec['services']['web']['command']
            command_bytes=sum(len(arg.encode())+1 for arg in cmd)
            wire_bytes=len(api.compose_wire(spec))
            assert 96*1024<command_bytes<=api.MAX_INLINE and wire_bytes<=api.MAX_COMPOSE_WIRE
            entry.update(resource_uuid=r['resource_uuid'],command_bytes=command_bytes,
                         compose_wire_bytes=wire_bytes,largest_argument_bytes=max(len(a.encode())+1 for a in cmd))
            entry.update(verify_bytes(root,r,expected));entry['verified']=True;journal()
            print('WS09D7C RELEASE VERIFIED',r['receipt_id'],r['resource_uuid'],command_bytes,'command bytes',wire_bytes,'wire bytes',flush=True)
            return r
        first=publish_and_verify(original_public)
        report['checks']['first_release_all_public_bytes_and_confidentiality']='PASS';journal()
        before=w.read_website_project_files(root,SITE)
        marker='\n/* WS09D7C second release '+run_id+' */\n'
        code,saved=call(root,BASE+'/save',{'site_id':SITE,'revision':before['revision'],
                                          'files':{'css':before['css']+marker}})
        assert code==200 and saved['revision']!=before['revision'],saved
        # The shared save handler writes native line endings. Check only
        # those changes and the explicit marker, not a relaxed byte comparison.
        assert before['css'].encode('utf-8')==original_public['style.css'].replace(b'\r\n',b'\n')
        assert before['js'].encode('utf-8')==original_public['script.js'].replace(b'\r\n',b'\n')
        expected_second=expected_second_public(original_public,marker,os.linesep)
        second=publish_and_verify(expected_second)
        assert first['resource_uuid']==second['resource_uuid'] and first['receipt_id']!=second['receipt_id']
        assert first['target']['artifact_digest']!=second['target']['artifact_digest']
        report['checks']['same_resource_second_revision_and_confidentiality']='PASS';journal()
        # Only stop the exact, verified disposable resource. On any earlier
        # failure preserve it and its receipts for inspection, never auto-retry.
        last=pub._remote_receipts(root,SITE)[-1]
        assert last['receipt_id']==second['receipt_id'] and last['verified']
        controller,_=api.context(root,config)
        item=api.owned(controller,last['target'],last['remote_owner'],last['resource_uuid'])
        assert item and api.observed_spec(item)==last['compose_digest']
        report['stop_intent']=item['uuid'];journal()
        controller.request('POST','/services/'+item['uuid']+'/stop?docker_cleanup=false')
        wait(lambda:safe_status(controller.request('GET','/services/'+item['uuid']).get('status')).split(':')[0]
             in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
        report['checks']['disposable_stop']='PASS'
        report['status']='PASS_LIVE_HUB_PUBLICATION';journal()
    except BaseException:
        report['status']='FAIL';journal();raise
    finally:
        print('WS09D7C',report['status'],'REPORT',report_path,flush=True)


@pytest.mark.skipif(not os.environ.get('MCEL_WS09D7C_RESUME_RUN'),
                    reason='Explicit retained live run ID required')
def test_resume_verified_hub_publication(hub_fixture):
    """Finish byte acceptance of an existing verified release; never publish."""
    _, original, _ = hub_fixture
    run_id = os.environ['MCEL_WS09D7C_RESUME_RUN']
    assert re.fullmatch(r'[a-f0-9]{16}', run_id), 'Invalid retained run ID'
    report_dir = ROOT/'runtime/reports/web-studio/WS09D7C'/run_id
    report_path = report_dir/'report.json'
    root = report_dir/'fixture'
    assert root.is_dir() and root.resolve() == root.absolute()
    assert report_path.is_file() and not report_path.is_symlink()
    report = json.loads(report_path.read_text(encoding='utf-8'))
    assert report['schema']=='web-studio.ws09d7c.v1' and report['run_id']==run_id
    assert report['site']==SITE and report['transport']=='REAL_COOLIFY_API_ONLY'
    assert report['status']=='FAIL' and not report.get('stop_intent'), 'Review non-failed or previously stopped run'
    assert report['checks']['first_release_all_public_bytes_and_confidentiality']=='PASS'
    first_entry, second_entry = report['releases']
    first, second = pub._remote_receipts(root,SITE)
    for entry, receipt in ((first_entry,first),(second_entry,second)):
        assert entry['receipt_id']==receipt['receipt_id'] and entry['resource_uuid']==receipt['resource_uuid']
        assert entry['artifact_digest']==receipt['target']['artifact_digest'] and receipt['verified'] is True
        assert receipt['target']['url']==report['target'] and not receipt['target']['blog_enabled']
        assert all(receipt['target'].get(k)==v for k,v in report['binding'].items())
    assert first_entry['verified'] is True and second_entry['verified'] is False
    assert first['resource_uuid']==second['resource_uuid'] and first['remote_owner']==second['remote_owner']
    assert first['receipt_id']!=second['receipt_id'] and first['target']['artifact_digest']!=second['target']['artifact_digest']
    config = pub._target(root,w.load_website_project(root,SITE))
    assert config['network']=='testnet' and not config['cms_url'] and 'cms_mode' not in config
    assert all(config[k]==v for k,v in report['placement'].items())
    assert config['domain']==report['target']=='https://ws09d7c-'+run_id+'.'+report['binding']['server_ip']+'.sslip.io/'
    client,binding=api.context(ROOT,config)
    assert binding==report['binding'] and binding['environment_name']=='website-harness'
    original_public={n:b for n,b in original.items() if protocol.public_path(n)}
    assert protocol.hashes(original_public)==first_entry['public_sha256'], 'Original source differs from first release witness'
    marker='\n/* WS09D7C second release '+run_id+' */\n'
    expected=expected_second_public(original_public,marker,os.linesep)
    _, evidence=remote.capture(root,w.load_website_project(root,SITE))
    assert evidence['artifact_digest']==second['target']['artifact_digest'], 'Retained second artifact differs from receipt'
    assert api.verify(client,second['target'],second)==second['resource_uuid']
    item=api.owned(client,second['target'],second['remote_owner'],second['resource_uuid'])
    assert item and api.observed_spec(item)==second['compose_digest']
    assert safe_status(item['applications'][0].get('status')).split(':')[0]=='running'
    spec=api.saved_spec(item)
    assert set(spec)=={'services'} and set(spec['services'])=={'web'}
    cmd=spec['services']['web']['command']
    command_bytes=sum(len(arg.encode())+1 for arg in cmd)
    wire_bytes=len(api.compose_wire(spec))
    assert 96*1024<command_bytes<=api.MAX_INLINE and wire_bytes<=api.MAX_COMPOSE_WIRE
    assert max(len(arg.encode())+1 for arg in cmd)<=api.ARG_CHUNK+1
    witness=verify_bytes(root,second,expected)
    second_entry.update(witness,verified=True,command_bytes=command_bytes,compose_wire_bytes=wire_bytes,
                        largest_argument_bytes=max(len(a.encode())+1 for a in cmd))
    report['checks']['same_resource_second_revision_and_confidentiality']='PASS'
    print('WS09D7C RESUMED RELEASE VERIFIED',second['receipt_id'],second['resource_uuid'],flush=True)
    # No create, update or start calls. Finish only the original test's scoped
    # shutdown, after rechecking the owned declaration immediately before stop.
    from main_computer.website_mutation_authority import atomic_bytes
    def journal():
        atomic_bytes(report_path,(json.dumps(report,indent=2)+'\n').encode('utf-8'))
    journal()
    item=api.owned(client,second['target'],second['remote_owner'],second['resource_uuid'])
    assert item and api.observed_spec(item)==second['compose_digest']
    report['stop_intent']=item['uuid'];journal()
    client.request('POST','/services/'+item['uuid']+'/stop?docker_cleanup=false')
    wait(lambda:safe_status(client.request('GET','/services/'+item['uuid']).get('status')).split(':')[0]
         in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
    report['checks']['disposable_stop']='PASS'
    report['status']='PASS_LIVE_HUB_PUBLICATION';journal()
    print('WS09D7C',report['status'],'REPORT',report_path,flush=True)
