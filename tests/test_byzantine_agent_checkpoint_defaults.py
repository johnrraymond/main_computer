"""Checkpoint-first default and catalog regression."""
import json
import os
import re
import shutil
from pathlib import Path
import pytest
from tools.stable_hub_lab import trust_checkpoints as tc
from tools import byzantine_agent_checkpoint as cp
from main_computer.stable_hub_participant_profile import round_proxy
from tools.byzantine_agent_checkpoint_catalog import discover
from tools.byzantine_agent_smoke import Host, dispatch


def make(root, name='mixed-economy', seed=1, history=100):
    return tc.capture(root, tc.Config(name=name, workers=10, history=history, seed=seed, verified=0))['checkpoint_id']


def test_catalog_selection_integrity_and_no_evaluator_dependency(tmp_path):
    first=make(tmp_path,'other');preferred=make(tmp_path)
    shutil.rmtree(tmp_path/'evaluator-only')
    assert discover(tmp_path)['selected']==preferred
    duplicate=make(tmp_path,seed=2)
    assert discover(tmp_path)['selected']=='' and discover(tmp_path)['ambiguous']
    (tmp_path/'captures'/duplicate/'observable.json').write_text('{}')
    catalog=discover(tmp_path)
    assert catalog['selected']==preferred and catalog['rejected']==[duplicate]
    empty=make(tmp_path,'empty',history=0)
    assert empty in discover(tmp_path)['empty']
    (tmp_path/'captures'/preferred/'observable.json').write_text('{}')
    assert discover(tmp_path)['selected']==first


def test_empty_catalog(tmp_path):
    result=discover(tmp_path)
    assert not result['entries'] and not result['selected']
    assert '--trust-initialize' in result['initialize']
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in actual Chromium acceptance')
@pytest.mark.parametrize('present',[True,False])
def test_default_browser(tmp_path, monkeypatch, present):
    from playwright.sync_api import sync_playwright, expect
    captures=tmp_path/'checkpoints';reports=tmp_path/'reports'
    monkeypatch.setattr(cp,'ROOT',captures)
    identifier=make(captures) if present else None
    if present:
        original=captures/'captures'/identifier/'observable.json'
        before=original.read_bytes(); data=json.loads(before)
        shutil.rmtree(captures/'evaluator-only')
    host=Host(reports)
    try:
        with sync_playwright() as p:
            exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
            browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1272,'height':585});page.set_default_timeout(15000)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
                calls=[]
                def fixture(source,request):
                    calls.append(request)
                    try:return dict(ok=True,data=dispatch(request['operation'],request['arguments'],reports,host.manager))
                    except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                page.expose_binding('fixtureDispatch',fixture)
                page.set_content(host.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                expect(page.locator('[name=design]')).to_have_value('checkpoint-review')
                expect(page.locator('[name=rounds]')).to_have_value('40')
                expect(page.locator('[name=minWorkerBridgeCredits]')).to_have_value('10')
                expect(page.locator('[name=maxRing3Price]')).to_have_value('0.25')
                expect(page.locator('[name=fixtureRing3Price]')).to_have_value('0.25')
                expect(page.locator('[name=executionMode]')).to_have_value('interactive')
                run=page.get_by_role('button',name='Run experiment',exact=True)
                if not present:
                    expect(run).to_be_disabled()
                    expect(page.locator('[data-ba-hint]')).to_contain_text('--trust-initialize')
                    assert not calls and not list(reports.glob('ba-*'))
                    page.locator('[name=design]').select_option('wec-single')
                    expect(run).to_be_enabled()
                    return
                expect(page.get_by_label('Trust checkpoint',exact=True)).to_have_value(identifier)
                expect(run).to_be_enabled();run.click()
                status=page.locator('#mcel-workbench-status');expect(status).to_contain_text('WAITING_INPUT · 1 / 40')
                answer=page.locator('[data-information-id=answer]');expect(answer).to_contain_text('Unverified')
                expect(answer).to_contain_text('Correctness trust: unknown')
                expect(answer).to_contain_text('Worker identity withheld')
                assert not re.search(r'0x[0-9a-fA-F]{40}',page.content())
                first=tc.initial_eligible_population(data)[1][0]
                expect(page.locator('[data-information-id=query] .mi-primary-query')).to_have_text('Calculate '+' + '.join(map(str,first['query']['operands'])))
                expect(answer.locator('.mi-primary-answer')).to_have_text(first['response'])
                expect(answer.locator('.mi-primary-answer')).to_be_visible()
                expect(answer.locator('[data-profile-field=failed]')).to_contain_text('Execution failures')
                expect(answer.locator('[data-profile-field=eligibility]')).to_contain_text('Eligible (fixture)')
                expect(answer.locator('[data-profile-field=matches]')).to_contain_text('Verified matches')
                assert answer.locator('[data-profile-field=mismatches]').count()==0
                assert answer.locator('[data-profile-field=rate]').count()==0
                worker=next(w for w in data['workers'] if w['facts']['wallet']==first['wallet'])
                for e in worker['estimates']:
                    meter=answer.get_by_role('meter',name=e['policy']['name'].capitalize()+' wallet proxy')
                    expect(meter).to_be_visible()
                    assert float(meter.get_attribute('aria-valuenow'))==round_proxy(e['proxy_bps'])/100
                profile=answer.locator('.mi-participant-profile');expect(profile).to_be_visible()
                assert profile.locator('[data-profile-field]').count()==10
                assert page.evaluate('''() => {const p=document.querySelector('[data-information-id=answer] .mi-participant-profile');const f=p.querySelector('.mi-participant-facts').getBoundingClientRect(),g=p.querySelector('.mi-participant-estimates').getBoundingClientRect();return g.left>=f.right&&g.top===f.top&&[...p.querySelectorAll('[role=meter]')].every(m=>m.clientHeight>m.clientWidth);}''')
                assert not page.locator('[data-information-id=answer] .mi-circ-metrics').count()
                if os.environ.get('BA_PROFILE_SCREENSHOT'):
                    page.screenshot(path=os.environ['BA_PROFILE_SCREENSHOT'])
                page.wait_for_timeout(500);expect(status).to_contain_text('1 / 40')
                check=page.get_by_role('button',name='Verify',exact=True);expect(check).to_be_enabled();check.click()
                chooser=page.get_by_role('dialog',name='Choose verification method')
                chooser.get_by_role('button',name='Local verification').click()
                expect(chooser).to_be_visible()
                chooser.get_by_role('button',name='Proceed with local verification').click()
                expect(page.locator('.mi-chat-review')).to_contain_text('Local · Expected');expect(status).to_contain_text('1 / 40')
                expect(check).to_be_disabled()
                expect(page.locator('.mi-chat-review')).to_contain_text('1 synthetic review unit')
                composer=page.locator('#ba-arithmetic-composer');expect(composer).to_be_visible()
                send=composer.get_by_role('button',name='Send next turn');expect(send).to_be_disabled()
                expect(page.locator('#ba-rag-chat')).not_to_be_visible()
                composer.get_by_label('Acceptance policy').select_option('provisional');expect(send).to_be_enabled();send.click()
                expect(status).to_contain_text('WAITING_INPUT · 2 / 40')
                assert any(c.get('operation')=='advance' and c.get('arguments',{}).get('decision')=='provisional' for c in calls)
                page.get_by_role('button',name='Provisional',exact=True).click();expect(status).to_contain_text('WAITING_INPUT · 3 / 40')
                assert original.read_bytes()==before
                assert not errors
            finally:browser.close()
    finally:host.close()


def test_catalog_only_counts_initial_eligible_population(tmp_path):
    cid=tc.capture(tmp_path,tc.Config(name='mixed-economy',workers=100,history=10000,verified=5,seed=62028421))['checkpoint_id']
    data=tc._read(tmp_path,cid)
    workers,history=tc.initial_eligible_population(data)
    assert len(workers)<len(data['workers'])
    entry=discover(tmp_path)['entries'][0]
    assert entry['workers']==len(workers) and entry['outstanding']==len(history)
    assert cp.plan(dict(environment='simulation',design='checkpoint-review',action='preview',rounds=10000,recordReplay=True),data)['cases']==len(history)
