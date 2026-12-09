"""WS08A: real project authority and generated-editor adapter; model seam labelled."""
import os
import json
from uuid import uuid4
from datetime import datetime, timezone
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from main_computer import web_studio_ai as ai
from main_computer import website_builder_generated_editor_pipeline as pipeline
from main_computer.website_project_manifest import read_website_project_files, save_website_project_files
from main_computer.web_studio_project_routes import handle_web_studio_projects, BASE
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import seed, call, ROOT

SITE = 'alpha-site'
URL = BASE + '/ai/propose'
CONFIG = SimpleNamespace(model='test-model', ollama_base_url='http://127.0.0.1:11434', ollama_timeout_s=30)


def request(root, body, config=CONFIG):
    out = []
    h = SimpleNamespace(path=URL, server=SimpleNamespace(debug_root=root, config=config, signal=lambda *a, **kw: None),
                        _read_json=lambda: body, _send_json=lambda value, status=200: out.append((int(status), value)))
    handle_web_studio_projects(h, 'POST')
    assert len(out) == 1
    return out[0]


def payload(root, **kw):
    return {'site_id': SITE, 'revision': read_website_project_files(root, SITE)['revision'], 'prompt': 'Change heading', **kw}


def stub(**kw):
    """A controlled result seam, not a claim of model or pipeline execution."""
    assert {p.name for p in kw['site_root'].iterdir()} <= {'index.html', 'style.css', 'script.js'}
    assert kw['model'] == 'test-model'
    old = (kw['site_root'] / 'index.html').read_bytes()
    new = b'<!doctype html><html><body><h1>AI proposed</h1></body></html>' if 'again' not in kw['user_prompt'] else b'<!doctype html><html><body><h1>AI proposed again</h1></body></html>'
    p = kw['output_dir'] / 'replacement.html'
    p.parent.mkdir(parents=True)
    p.write_bytes(new)
    return {'ok': True, 'terminal_state': 'promotable_edit_artifact', 'live_write': False,
            'changed_files': ['index.html'], 'dry_run': {'ok': True},
            'promotion': {'target_file': 'index.html', 'replacement_file': str(p),
                          'before_sha256': ai.digest(old), 'after_sha256': ai.digest(new)}}


@pytest.fixture
def repo(tmp_path):
    seed(tmp_path)
    (tmp_path/'runtime/websites/alpha-site/private.txt').write_text('NOT IN AI CONTEXT')
    return tmp_path


def test_proposal_never_writes_and_shared_save_is_revision_checked(repo, monkeypatch):
    before = read_website_project_files(repo, SITE)
    beta = read_website_project_files(repo, 'beta-site')
    monkeypatch.setattr(ai, 'run_generated_editor_pipeline', stub)
    status, v = request(repo, payload(repo))
    assert status == 200 and v['field'] == 'html' and v['before'].replace('\r\n','\n') == before['html']
    assert v['live_write'] is False and v['dry_run'] is True and 'AI proposed' in v['after']
    assert read_website_project_files(repo, SITE) == before
    assert read_website_project_files(repo, 'beta-site') == beta
    save_website_project_files(repo, SITE, css='/* newer */')
    assert call(repo, BASE+'/save', {'site_id':SITE,'revision':v['revision'],'files':{'html':v['after']}})[0] == 409
    assert read_website_project_files(repo, SITE)['html'] == before['html']


@pytest.mark.parametrize('fault', ['outside', 'bad_hash', 'no_dry_run', 'auto_write', 'stale', 'failed'])
def test_refuses_invalid_or_stale_results(repo, monkeypatch, fault):
    before = read_website_project_files(repo, SITE)
    def altered(**kw):
        v = stub(**kw)
        if fault == 'outside': v['promotion']['target_file'] = '../beta-site/index.html'
        if fault == 'bad_hash': v['promotion']['after_sha256'] = '0'*64
        if fault == 'no_dry_run': v['dry_run']['ok'] = False
        if fault == 'auto_write': v['live_write'] = True
        if fault == 'stale': save_website_project_files(repo, SITE, css='/* concurrent */')
        if fault == 'failed': v['ok'] = False
        return v
    monkeypatch.setattr(ai, 'run_generated_editor_pipeline', altered)
    assert request(repo, payload(repo))[0] == (409 if fault == 'stale' else 400)
    assert read_website_project_files(repo, SITE)['html'] == before['html']


def test_request_scope_no_provider_override(repo, monkeypatch):
    monkeypatch.setattr(ai, 'run_generated_editor_pipeline', lambda **kw: pytest.fail('Invalid request reached inference'))
    for update in ({'site_id':'../beta-site'}, {'site_id':'Alpha-site'}, {'revision':''}, {'prompt':''},
                   {'prompt':'a'*8001}, {'model':'untrusted'}, {'ollama_url':'http://other'}, {'auto_apply':True}, {'path':'../other'}):
        assert request(repo, payload(repo, **update))[0] == 400
    assert request(repo, payload(repo), config=None)[0] == 400


def test_real_pipeline_grounded_info_model_double(repo, monkeypatch):
    """Actual generated-editor staging, discovery and validation; only model response is substituted."""
    before = read_website_project_files(repo, SITE)
    anchor = before['html'].splitlines()[0]
    assert anchor
    def model(**kw):
        assert kw['stage_name'] == 'terminal_decision'
        assert 'NOT IN AI CONTEXT' not in kw['prompt']
        assert 'beta-site' not in kw['prompt']
        card = {'mode':pipeline.TERMINAL_CARD_MODE,'terminal_class':'info','answer':'The first line is '+anchor,
                'evidence':[{'path':'index.html','exact_text':anchor,'role':'answer_support'}]}
        return card, {'ok':True}, ''
    monkeypatch.setattr(pipeline, 'call_model_json', model)
    code, v = request(repo, payload(repo,prompt='What is the first line?'))
    assert code == 200, v
    assert v['terminal_state'] == 'grounded_info_answer' and anchor in v['answer'] and 'field' not in v
    assert read_website_project_files(repo,SITE) == before


def test_browser_propose_review_stage_save(repo, monkeypatch):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    monkeypatch.setattr(ai, 'run_generated_editor_pipeline', stub)
    before = read_website_project_files(repo, SITE)
    calls = []
    def bridge(path, body):
        calls.append(path)
        return request(repo,body) if path == URL else call(repo,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1400,'height':900});page.on('dialog',lambda d:d.accept())
            page.on('framenavigated',lambda frame:print('WS08 BROWSER NAVIGATION',frame.url,flush=True) if frame==page.main_frame else None)
            page.on('pageerror',lambda error:print('WS08 BROWSER ERROR',error,flush=True))
            page.expose_function('ws08Request',bridge)
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.ws08Request(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,args={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,args])
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            t=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');original=t.input_value();t.fill('unsaved')
            assert run('propose-ai',{'prompt':'Change heading'})['disposition']=='failed' and URL not in calls
            t.fill(original)
            tab=page.get_by_role('tab',name='AI authoring',exact=True)
            expect(tab).to_be_visible();tab.click();expect(tab).to_have_attribute('aria-selected','true')
            form=page.locator('form[data-intent="intent:propose-ai"]');form.locator('[name="prompt"]').fill('Change heading');form.get_by_role('button',name='Generate proposal or answer').click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:ai-report")?.includes("AI proposed")')
            expect(page.get_by_text('AI proposed',exact=False).first).to_be_visible()
            assert read_website_project_files(repo,SITE)==before
            button=page.get_by_role('button',name='Stage reviewed AI proposal into source draft',exact=True)
            expect(button).to_be_visible();button.click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.includes("AI proposal staged")')
            assert 'AI proposed' in t.input_value() and read_website_project_files(repo,SITE)==before
            assert run('stage-ai')['disposition']=='failed'
            save=page.locator('form[data-intent="intent:save-file"]').get_by_role('button',name='Save project draft',exact=True)
            expect(save).to_be_visible();save.click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.startsWith("Saved alpha-site")')
            assert 'AI proposed' in read_website_project_files(repo,SITE)['html']
            r=run('propose-ai',{'prompt':'Change heading again'});assert r['disposition']=='completed',r
            save_website_project_files(repo,SITE,css='/* external change */')
            assert run('stage-ai')['disposition']=='failed'
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:browser.close()


def capture_pipeline_evidence(monkeypatch, destination):
    """Acceptance-only observer of the real pipeline, before temp cleanup."""
    original = ai.run_generated_editor_pipeline
    def observed(**kw):
        destination.mkdir(parents=True, exist_ok=False)
        print('WS08A2 DIAGNOSTICS', destination, flush=True)
        try:
            report = original(**kw)
            print('WS08A2 PIPELINE', json.dumps({
                'ok': report.get('ok'), 'failed_stage': report.get('failed_stage'),
                'reason': report.get('reason'),
                'terminal_issues': (report.get('terminal_decision') or {}).get('issues'),
                'terminal_parsed_keys': ((report.get('terminal_decision') or {}).get('model_call') or {}).get('parsed_keys'),
                'grounding_issues': (report.get('grounding') or {}).get('issues'),
                'grounding_blocks': (report.get('grounding') or {}).get('blocking_reasons'),
                'patch_issues': (report.get('patch_proposal') or {}).get('issues'),
                'patch_blocks': (report.get('patch_proposal') or {}).get('blocking_reasons'),
                'parse_error': ((report.get('terminal_decision') or {}).get('model_call') or {}).get('parse_error'),
                'call_error': ((report.get('terminal_decision') or {}).get('model_call') or {}).get('call_error'),
            }, ensure_ascii=True), flush=True)
            return report
        finally:
            # Never copy the entire workspace, model thinking or source tree.
            names = ['generated_editor_report.json', 'terminal_decision_validation.json',
                     'grounding_validation.json', 'patch_proposal_validation.json',
                     'promotion_report.json', 'replacement_payload_integrity.json',
                     'artifact_contract.json', 'new_patch_dry_run.json']
            for stage in ('terminal_decision', 'grounding', 'patch_proposal'):
                names.extend(stage+suffix for suffix in ('_raw.txt','_parsed.json','_model_call.json'))
            for name in names:
                path = kw['output_dir'] / name
                if path.is_file():
                    shutil.copy2(path, destination / name)
    monkeypatch.setattr(ai, 'run_generated_editor_pipeline', observed)


@pytest.mark.skipif(os.environ.get('MCEL_WS08_LIVE_AI')!='1',reason='Opt-in actual configured Ollama inference')
def test_live_generated_editor(repo, monkeypatch):
    model=os.environ.get('MCEL_WS08_MODEL','').strip()
    assert model, 'Set MCEL_WS08_MODEL to an installed model; no model is pulled by this test'
    config=SimpleNamespace(model=model,ollama_base_url=os.environ.get('MCEL_WS08_OLLAMA','http://127.0.0.1:11434'),ollama_timeout_s=600)
    shutil.copy2(ROOT/'new_patch.py',repo/'new_patch.py')
    save_website_project_files(repo,SITE,html='<!doctype html>\n<html><head><title>Alpha</title></head><body><h1>Original heading</h1></body></html>\n')
    before=read_website_project_files(repo,SITE)
    # Capture only the explicit disposable acceptance run, before its private
    # workspace is removed. Never retain ordinary user authoring content.
    diagnostic_dir = ROOT / 'runtime/reports/web-studio/WS08A2-ai' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8])
    capture_pipeline_evidence(monkeypatch, diagnostic_dir)
    code,v=request(repo,payload(repo,prompt='Change only the h1 text from Original heading to Verified heading in index.html. Preserve all other content.'),config)
    print('WS08 LIVE',code,v.get('terminal_state'),v.get('error'),flush=True)
    assert read_website_project_files(repo,SITE)==before, 'Inference modified the live source'
    assert code==200 and v['terminal_state']=='promotable_edit_artifact' and v['field']=='html',v
    assert v['after'].replace('\r\n','\n') == before['html'].replace('<h1>Original heading</h1>', '<h1>Verified heading</h1>'), 'Model changed content beyond the requested heading'
    assert call(repo,BASE+'/save',{'site_id':SITE,'revision':v['revision'],'files':{'html':v['after']}})[0]==200
    assert '<h1>Verified heading</h1>' in read_website_project_files(repo,SITE)['html']


def test_real_pipeline_edit_model_double(repo, monkeypatch):
    """Exercise actual terminal, grounding, promotion, ZIP and new_patch dry-run."""
    import json
    shutil.copy2(ROOT/'new_patch.py',repo/'new_patch.py')
    save_website_project_files(repo,SITE,html='<!doctype html>\n<html><head><title>Alpha</title></head>\n<body><h1>Original heading</h1></body>\n</html>\n')
    before=read_website_project_files(repo,SITE)
    stages=[];temp_dirs=[]
    old='<h1>Original heading</h1>';new='<h1>Verified heading</h1>';preserve='<title>Alpha</title>'
    def model(**kw):
        stage=kw['stage_name'];stages.append(stage);temp_dirs.append(kw['output_dir'].parent)
        assert isinstance(kw['format_mode'],dict) and 'mode' in kw['format_mode']['required']
        if stage!='terminal_decision':assert kw['format_mode']['properties']['target_file']['enum']==['index.html']
        if stage=='terminal_decision':
            card={'mode':pipeline.TERMINAL_CARD_MODE,'terminal_class':'edit','answer':'','evidence':[],
                  'edit':{'target_file':'index.html','requested_change':'Change only the heading',
                          'anchors':[{'id':'A1','role':'edit_target','exact_text':old,'occurrence_index':1}]}}
        elif stage=='grounding':
            card={'mode':'claim_grounding_card','target_file':'index.html','evidence_exact_text':old,'intended_change':'Replace heading text',
                  'preserve':[{'id':'P1','description':'Keep title','evidence_exact_text':preserve,'critical':True}],
                  'claims':[{'id':'C1','claim':'Heading is present','kind':'source_observation','used_by_edit':True,'verification_status':'anchored_in_evidence','if_unverified':'block_generation'}],
                  'uncertainties':[], 'checks':[{'id':'I1','intent':'new_behavior','kind':'literal_must_contain','value':new,'critical':True},
                                                {'id':'I2','intent':'preservation','kind':'literal_must_contain','value':preserve,'critical':True}],
                  'generation_recommendation':{'allowed':True,'reason':'Exact literal verified'}}
        else:
            assert stage=='patch_proposal'
            e=json.loads((kw['output_dir']/'verified_edit_evidence.json').read_text())
            card={'mode':'claim_grounded_patch_proposal','target_file':'index.html','patched_source':e['files']['index.html']['content'].replace(old,new),'grounding_ids_used':['C1','P1']}
        return card,{'ok':True},''
    monkeypatch.setattr(pipeline,'call_model_json',model)
    code,v=request(repo,payload(repo))
    assert code==200,v
    assert stages==['terminal_decision','grounding','patch_proposal']
    assert v['dry_run'] and v['field']=='html' and new in v['after'] and preserve in v['after']
    assert read_website_project_files(repo,SITE)==before
    assert all(not path.exists() for path in temp_dirs)


def test_terminal_evidence_disambiguation_is_verified(tmp_path):
    source = 'first: repeated\nsecond: repeated\n'
    (tmp_path/'index.html').write_bytes(source.encode())
    index = {'candidate_files':[{'path':'index.html','content':source}]}
    evidence = {'path':'index.html','exact_text':'repeated','role':'answer_support'}
    def validate(**extra):
        return pipeline.validate_terminal_card(card={'mode':pipeline.TERMINAL_CARD_MODE,
            'terminal_class':'info','answer':'The second occurrence','evidence':[{**evidence,**extra}]},
            workspace=tmp_path,site_index=index)
    assert not validate().ok
    assert not validate(occurrence_index=3).ok
    assert not validate(context_exact_text='invented: repeated').ok
    for result in (validate(occurrence_index=2),validate(context_exact_text='second: repeated')):
        assert result.ok and result.verified_evidence[0]['line']==2


def test_failed_terminal_evidence_survives_only_disposable_observer(repo, monkeypatch, tmp_path):
    from main_computer.rag_generated_editor_claim_grounding_smoke import OllamaGenerateResult
    import json
    seen = []
    def invalid_model(**kw):
        seen.append(kw['format_mode'])
        # Valid JSON, invalid semantic card. No fallback or edit is allowed.
        return OllamaGenerateResult(text=json.dumps({'mode':'invalid','terminal_class':'edit'}),
            thinking_text='', diagnostics={'done_seen':True,'done_reason':'stop'}, stream_lines=[])
    monkeypatch.setattr(pipeline,'call_ollama_generate_detailed',invalid_model)
    destination=tmp_path/'disposable-diagnostics'
    capture_pipeline_evidence(monkeypatch,destination)
    before=read_website_project_files(repo,SITE)
    status,value=request(repo,payload(repo))
    assert status==400 and 'terminal_decision_validation' in value['error']
    assert len(seen)==1 and isinstance(seen[0],dict)
    assert seen[0]['properties']['mode']['enum']==[pipeline.TERMINAL_CARD_MODE]
    assert set(seen[0]['properties']['terminal_class']['enum'])=={'edit','info','clarify','plan'}
    assert read_website_project_files(repo,SITE)==before
    report=json.loads((destination/'generated_editor_report.json').read_text())
    assert report['ok'] is False and report['failed_stage']=='terminal_decision_validation'
    assert any('terminal card mode' in issue for issue in report['terminal_decision']['issues'])
    assert (destination/'terminal_decision_raw.txt').exists()
    assert not Path(report['site_index_path']).exists(), 'Private temporary workspace was retained'
    assert not list(destination.glob('*thinking*'))


@pytest.mark.parametrize('stage,mode', [('terminal_decision',pipeline.TERMINAL_CARD_MODE),
    ('grounding','claim_grounding_card'),('patch_proposal','claim_grounded_patch_proposal')])
def test_structured_schema_reaches_actual_ollama_request(tmp_path, monkeypatch, stage, mode):
    # Intercept only HTTP at the existing transport seam, not inference.
    import urllib.request
    schema=pipeline.generated_editor_response_schema(stage,paths=['index.html'])
    assert schema['type']=='object' and schema['additionalProperties'] is False
    assert schema['properties']['mode']['enum']==[mode]
    assert 'mode' in schema['required']
    if stage=='terminal_decision':
        assert 'terminal_class' in schema['required'] and 'edit' not in schema['required']
        assert set(schema['properties']['terminal_class']['enum'])=={'edit','info','clarify','plan'}
        assert schema['properties']['edit']['properties']['target_file']['enum']==['index.html']
    else:
        assert schema['properties']['target_file']['enum']==['index.html']
    class Response:
        status=200;reason='OK';headers={'Content-Type':'application/x-ndjson'}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def __iter__(self):return iter([json.dumps({'response':json.dumps({'mode':mode}),'done':True,'done_reason':'stop'}).encode()])
    def urlopen(req,timeout):
        body=json.loads(req.data)
        assert body['format']==schema and body['model']=='test-model'
        assert json.dumps(schema,separators=(',',':')) in body['prompt']
        assert 'obsolete-placeholder' not in body['prompt'] and 'fixture-source' in body['prompt']
        assert body['think'] is False and body['options']['temperature']==0
        return Response()
    monkeypatch.setattr(urllib.request,'urlopen',urlopen)
    card,report,_=pipeline.call_model_json(stage_name=stage,prompt='fixture\nJSON shape:\n{"target_file":"obsolete-placeholder"}\nSOURCE:\nfixture-source',output_dir=tmp_path,
        model='test-model',ollama_url='http://127.0.0.1:11434/api/generate',timeout_seconds=5,
        num_predict=500,format_mode=schema,think_mode='false')
    assert report['ok'] and card=={'mode':mode}
    assert report['model_call']['request']['format_mode']==schema
