"""MCA12H: shared disposal authority and guarded in-place installation."""
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright
from main_computer.mcel_dsl_compiler import compile_dsl_application
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools import mcel_lifecycle_convergence_apply as patch

ROOT = Path(__file__).resolve().parents[1]


def test_patch_preserves_unrelated_edits_and_is_idempotent(tmp_path):
    for rel, edits in patch.EDITS.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(('UNRELATED\n' + '\n\n'.join(old for old, _ in edits) + '\nEND\n').replace('\n','\r\n').encode())
    assert patch.apply(tmp_path, check=True) == len(patch.EDITS)
    assert patch.apply(tmp_path) == len(patch.EDITS)
    assert patch.apply(tmp_path, check=True) == 0
    for rel in patch.EDITS:
        raw=(tmp_path/rel).read_bytes()
        assert raw.startswith(b'UNRELATED\r\n') and raw.endswith(b'END\r\n')


def test_patch_refuses_changed_anchor_before_writing(tmp_path):
    for rel, edits in patch.EDITS.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('\n\n'.join(old for old, _ in edits), encoding='utf-8')
    (tmp_path / next(reversed(patch.EDITS))).write_text('drift', encoding='utf-8')
    before={p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(RuntimeError): patch.apply(tmp_path)
    assert {p:p.read_bytes() for p in before} == before


def test_permanent_exit_and_explicit_unmount_share_disposal():
    ir=compile_dsl_application(ROOT/'tools/fixtures/mcel_phase2_reference_apps/calculator/application.js').normalized_ir
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page()
            page.set_content('<div id="a"></div><div id="b"></div>')
            page.add_script_tag(path=str(ROOT/'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js'))
            got=page.evaluate('''ir=>{
                const rt=McelSemanticOperationalRuntime,a=document.querySelector('#a'),b=document.querySelector('#b');
                const x=rt.mount(a,ir),y=rt.mount(b,ir),log=[];
                const release=x.onDispose(()=>log.push('cancelled'));release();
                x.onDispose(()=>log.push('a:'+rt.inspectMount(a).status));
                y.onDispose(()=>log.push('b:'+rt.inspectMount(b).status));
                const hide=persisted=>dispatchEvent(new PageTransitionEvent('pagehide',{persisted}));
                hide(true);hide(true);
                const preserved=log.length===0&&rt.inspectMount(a).status==='mounted'&&rt.inspectMount(b).status==='mounted';
                y.unmount();y.unmount();hide(false);hide(false);x.unmount();
                return {preserved,log,released:rt.inspectMount(a)===null&&rt.inspectMount(b)===null};
            }''',ir)
            assert got=={'preserved':True,'log':['b:disposing','a:disposing'],'released':True}
        finally:browser.close()
