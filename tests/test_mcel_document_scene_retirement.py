"""Scene reference extraction is deliberately not a new editor feature."""
from pathlib import Path
import pytest
from test_mcel_document_candidate import browser, page, open_sample, execute
from main_computer.mcel_document_candidate_host import render_document_candidate

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/'main_computer/web/applications/scripts'
HELPER = SCRIPTS/'mcel-document-scene-reference.js'


def test_scene_controller_retired_and_helper_not_mounted():
    assert not (SCRIPTS/'document-scenes.js').exists()
    shell = (SCRIPTS.parents[1]/'applications.html').read_text(encoding='utf-8')
    canonical = render_document_candidate(ROOT)
    for source in (shell, canonical):
        assert 'document-scenes.js' not in source
        assert 'mcel-document-scene-reference.js' not in source
        assert 'promptAndInsertDocumentGameScenePlugin' not in source
        assert 'refreshDocumentGameScenePluginMounts' not in source


def test_reference_roundtrip_is_inert_and_exact(browser):
    p = browser.new_page()
    try:
        p.set_content('<main></main>')
        p.add_script_tag(path=str(HELPER))
        result = p.evaluate('''() => {
          const lib = McelDocumentSceneReference;
          const refs = [
            {kind:'scene-embed', objectId:'scene-embed-1', sceneId:'s1', mode:'snapshot'},
            {kind:'game-scene-plugin', objectId:'plugin-1', projectId:'project-1', sceneId:'s2', mode:'live'}
          ];
          const output = refs.map(ref => {
            const legacy = lib.serializeReference(document, ref);
            const expected = legacy.outerHTML;
            legacy.innerHTML = '<div>viewer-generated content</div>';
            const before = legacy.outerHTML;
            const actual = lib.readReference(legacy);
            const saved = lib.serializeReference(document, actual);
            return {ref:actual, inert:saved.outerHTML===expected && saved.childNodes.length===0,
              unchanged:legacy.outerHTML===before, connected:saved.isConnected};
          });
          let refused = false;
          try {lib.readReference(document.createElement('p'));} catch(e) {refused=true;}
          return {output, refused, legacyGlobal:typeof window.insertDocumentGameScenePlugin};
        }''')
        assert result['output'] == [
            {'ref': {'kind':'scene-embed','objectId':'scene-embed-1','sceneId':'s1','mode':'snapshot'}, 'inert':True,'unchanged':True,'connected':False},
            {'ref': {'kind':'game-scene-plugin','objectId':'plugin-1','projectId':'project-1','sceneId':'s2','mode':'live'}, 'inert':True,'unchanged':True,'connected':False},
        ]
        assert result['refused'] and result['legacyGlobal']=='undefined'
    finally:
        p.close()


def test_explicit_viewer_and_exact_scene_lookup(browser):
    p = browser.new_page()
    try:
        p.set_content('<div id="host"></div>')
        p.add_script_tag(path=str(HELPER))
        result = p.evaluate('''() => {
          const lib=McelDocumentSceneReference, host=document.querySelector('#host');
          const project={scenes:[{id:'a',objects:[{x:1}]}],archivedScenes:[{id:'b',objects:[{x:2}]}]};
          const scene=lib.resolveProjectScene(project,'b'); scene.objects[0].x=8;
          const calls=[]; const viewer={renderSceneSurface(h,s,o){calls.push({host:h===host,id:s.id,options:o});return {dispose(){}};}};
          const ref={kind:'game-scene-plugin',projectId:'p',sceneId:'b',mode:'live'};
          const errors=[]; for(const operation of [
            ()=>lib.resolveProjectScene(project,'missing'),
            ()=>lib.resolveProjectScene({...project,archivedScenes:[{id:'a'}]},'a'),
            ()=>lib.resolveProjectScene(project,'a',()=>({id:'wrong'})),
            ()=>lib.mountViewer(host,ref,{id:'a'},viewer),
            ()=>lib.mountViewer(host,{...ref,mode:'snapshot'},scene,viewer)
          ]) {try{operation();}catch(e){errors.push(e.message);}}
          const before=calls.length;
          const runtime=lib.mountViewer(host,ref,scene,viewer);
          return {errors,before,calls,original:project.archivedScenes[0].objects[0].x,dispose:typeof runtime.dispose};
        }''')
        assert len(result['errors'])==5
        assert result['before']==0 and result['original']==2
        assert result['dispose']=='function'
        assert result['calls']==[{'host':True,'id':'b','options':{'embedded':True,'mode':'document-game-scene-plugin','label':'Embedded scene b','showLabels':False,'enableClickMovement':False,'projectId':'p'}}]
    finally:
        p.close()


@pytest.mark.parametrize('kind,extra', [('scene-embed','data-scene-embed="true"'), ('game-scene-plugin','data-project-id="p" data-game-scene-plugin="true"')])
def test_native_editor_refuses_unsupported_scene_import_without_mutation(page,kind,extra):
    open_sample(page)
    before=page.evaluate('s.getState()')
    html=f'<figure data-doc-object="{kind}" data-doc-object-id="obj-1" data-scene-id="scene-1" {extra}></figure>'
    page.evaluate('html=>storage["other.md"]={token:"other",html}', html)
    page.locator('[data-record-key="other.md"] button').click()
    receipt=execute(page,'open-document',success=False)
    assert 'IMPORT_UNSUPPORTED' in receipt['reason']
    assert page.evaluate('s.getState()')==before
    assert not page.evaluate('calls.some(([url])=>url.includes("game-editor") || url.endsWith("/candidate-draft/write"))')
    assert page.evaluate('typeof window.McelDocumentSceneReference')=='undefined'
