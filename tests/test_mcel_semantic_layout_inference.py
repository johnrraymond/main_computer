"""Semantic layout proofs against canonical paired-source applications."""
from copy import deepcopy
from pathlib import Path

from main_computer.mcel_knowledge.workspace_plan import plan_workspace, verify_workspace_plan
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app
from main_computer.mcel_calculator_expanded_host import render_expanded_page
from test_mcel_calculator_expanded import browser, select
from test_mcel_calculator_semantic_color_migration import _storage

ROOT = Path(__file__).resolve().parents[1]



def opened(browser, width=1100):
    page = browser.new_page(viewport={'width': width, 'height': 900})
    _storage(page)
    page.set_content(render_expanded_page(ROOT, promoted=True))
    assert page.locator('#mcel-expanded-diagnostic').inner_text() == 'Semantic Calculator ready'
    return page


def test_reusable_layout_derives_placement_from_semantics_not_app_id(browser):
    # Exercise the current generic natural-layout expert, not retired host IR.
    page = opened(browser)
    try:
        result = page.evaluate('''() => {
          const ir = JSON.parse(document.getElementById('mcel-expanded-ir').textContent);
          function inspect(source) {
            const host = document.createElement('div'); document.body.append(host);
            const app = McelSemanticOperationalRuntime.mount(host, source, {
              presentation:'expert', capabilities:{mountEmbeddedChat:()=>({dispose(){}})}
            });
            try {
              return Object.fromEntries(['mode','arithmetic','answer','graph-input','output-details']
                .map(id => [id, host.querySelector(`[data-mcel-region$=".${id}"]`)
                  .closest('[data-mcel-natural-scroller]').dataset.mcelNaturalScroller]));
            } finally {app.unmount(); host.remove();}
          }
          const original = inspect(ir);
          const changed = structuredClone(ir);
          changed.application.appId = 'unrelated-domain';
          const renamed = inspect(changed);
          changed.surfaces[0].interfaceIntent.regions.find(r=>r.id.endsWith('.output-details')).purpose = 'workspace';
          return {original, renamed, rearranged:inspect(changed)};
        }''')
        assert result['original'] == {
            'mode': 'navigation', 'arithmetic': 'workspace', 'answer': 'workspace',
            'graph-input': 'workspace', 'output-details': 'inspection',
        }
        assert result['renamed'] == result['original']
        assert result['rearranged'] == {**result['original'], 'output-details': 'workspace'}
    finally:
        page.close()


def test_live_calculator_mount_uses_canonical_workspace_authority(browser):
    page = opened(browser, 1500)
    try:
        for width in (1500, 480):
            page.set_viewport_size({'width': width, 'height': 900})
            for mode, active, inactive in (
                ('basic', 'evaluate', 'draw-graph'), ('graphing', 'draw-graph', 'evaluate'),
            ):
                select(page, mode)
                form = page.locator(f'form[data-intent="intent:{active}"]')
                assert form.is_visible()
                assert page.locator(f'form[data-intent="intent:{inactive}"]').is_hidden()
                form.locator('input[name="expression"]').fill('2+3' if mode == 'basic' else 'sin(x)')
                form.locator('button[type="submit"]').click()
                output = (page.locator('[data-state="state:arithmetic-result"]').get_by_text('5')
                          if mode == 'basic' else page.locator('[data-mcel-plot] svg path').first)
                output.wait_for(state='visible')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                record = page.evaluate('''(intent) => {
                  const root = document.getElementById('mcel-expanded-root');
                  const form = root.querySelector(`form[data-intent="intent:${intent}"]`);
                  const workspace = form.closest('[data-mcel-natural-scroller="workspace"]');
                  const nav = root.querySelector('[data-mcel-natural-scroller="navigation"]');
                  const a = form.getBoundingClientRect(), b = nav.getBoundingClientRect();
                  return {natural:!!workspace?.closest('[data-mcel-natural-layout]'),
                    competing:workspace.matches('[data-mcel-layout-authority],[data-mcel-canonical-layout-authority]') ||
                      !!workspace.closest('[data-mcel-layout-authority],[data-mcel-canonical-layout-authority]'),
                    contained:a.width>0 && a.left>=-1 && a.right<=innerWidth+1,
                    overlaps:a.left<b.right-1 && a.right>b.left+1 && a.top<b.bottom-1 && a.bottom>b.top+1};
                }''', active)
                assert record == {'natural': True, 'competing': False, 'contained': True, 'overlaps': False}, record
    finally:
        page.close()


def test_same_planner_infers_code_editor_workbench_without_application_rules():
    ir = compile_semantic_app('code-editor', ROOT)
    plan = plan_workspace(ir)
    verify_workspace_plan(ir, plan)
    assert plan_workspace(ir) == plan
    regions = {r['id'].rsplit('.', 1)[-1]: r['id'] for r in ir['surfaces'][0]['interfaceIntent']['regions']}
    zones = {z['id']: z for z in plan['zones']}
    assert zones['workspace']['members'] == [regions['document']]
    assert zones['workspace']['ladder'] == dict(wide='anchor', medium='anchor', narrow='anchor')
    assert zones['navigator']['members'] == [regions['navigation']]
    assert zones['navigator']['ladder']['narrow'] == 'disclosure-before-anchor'
    assert plan['documentWorkbench']['companion'] == [regions['aider'], regions['documentation']]
    assert plan['documentWorkbench']['bottom'] == [regions['review'], regions['studio']]
    renamed = deepcopy(ir)
    renamed['application']['appId'] = 'unrelated-domain'
    # Synthetic policy probe, not newly authenticated source evidence.
    assert plan_workspace(renamed) == plan
