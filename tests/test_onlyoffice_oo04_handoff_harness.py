"""Exercise the live harness's navigation steps against the actual MCEL UI.

HTTP is simulated in this isolated test; no Document Server certification is
claimed. The fixture tree is generated on demand, never packaged as binaries.
"""
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from tools.mcel_file_manager_functional_parity_frob import fixture_payloads
from tools.mcel_file_manager_signal_acceptance import _mount_html, _install_transport
from tools.mcel_onlyoffice_oo04_oo05_acceptance import select_file
from tools.mcel_phase2b_browser import launch_semantic_browser, BrowserUnavailable

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('suggested', ['onlyoffice','spreadsheet'])
def test_exact_handoff_selection(tmp_path, suggested):
    from playwright.sync_api import sync_playwright
    fixture=fixture_payloads(tmp_path)
    rel='docs/nested/OO04.xlsx'
    fixture['listing']['docs/nested'].append({'relative_path':rel,'name':'OO04.xlsx','kind':'file','category':'spreadsheet','suggested_app':suggested})
    with sync_playwright() as pw:
        try:browser,_=launch_semantic_browser(pw)
        except BrowserUnavailable as exc:pytest.skip(str(exc))
        try:
            page=browser.new_page(viewport={'width':1440,'height':900})
            _install_transport(page,fixture)
            page.set_content(_mount_html(ROOT,False))
            diag={}
            if suggested!='onlyoffice':
                with pytest.raises(AssertionError,match='did not classify fixture as ONLYOFFICE'):
                    select_file(page,'workspace',rel,diag)
                assert diag['checkpoint']=='observe-file'
                assert diag['file_classification']['legacy_spreadsheet']
                assert page.evaluate('window.__fmNavigated||null') is None
                return
            select_file(page,'workspace',rel,diag)
            assert diag['checkpoint']=='choose-file'
            assert diag['file_classification']=={'is_file':True,'onlyoffice':True,'legacy_spreadsheet':False}
            page.get_by_role('button',name='Open With',exact=True).click()
            page.wait_for_function('()=>!!window.__fmNavigated?.route')
            route=page.evaluate('window.__fmNavigated.route')
            assert urlsplit(route).path=='/applications/onlyoffice'
            assert parse_qs(urlsplit(route).query)=={'file_root':['workspace'],'file_path':[rel]}
            assert [r['disposition'] for r in diag['receipts']]==['completed','completed','completed','selected']
        finally:browser.close()
