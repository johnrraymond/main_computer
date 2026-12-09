"""Explicit session admission and isolated Chrome boundaries (disposable fixtures)."""
import json
import pytest
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
from test_mcel_code_editor_repository import isolated, state
from test_mcel_chrome_unapply_contract import page

WS='mcel.code-editor.workspace.v1:'
FS='mcel.code-editor.file.v1:'


def saved_session():
    return {
        WS+'a'*64:json.dumps({'schema':'mcel.code-editor.workspace.v1','repo':'one','openFiles':['src/a.js','src/b.js'],'activeFile':'src/b.js','terminal':'/applications/terminal?session=old','expandedDirectories':['src']}),
        WS+'c'*64:json.dumps({'schema':'mcel.code-editor.workspace.v1','repo':'.','openFiles':['src/a.js'],'activeFile':'src/a.js','terminal':None,'expandedDirectories':None}),
        FS+'a'*64+':draft:src%2Fa.js':json.dumps({'schema':'mcel.code-editor.draft.v1','path':'src/a.js','baseline':'one A\n','draft':'recovery'}),
        FS+'a'*64+':view:src%2Fa.js':json.dumps({'lineNumber':1,'column':1,'scrollTop':10,'scrollLeft':0}),
        FS+'b'*64+':draft:src%2Fa.js':'other repository draft',
    }


@pytest.mark.parametrize('repo,choice,active',[(None,None,''),('one','Restore session','src/b.js'),('one','Reset session','src/a.js')])
def test_session_admission(repo,choice,active):
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            saved=saved_session()
            p=isolated(browser,repo,'src/a.js' if choice=='Reset session' else None,saved,session_choice=None,wait_ready=not choice)
            if choice:
                p.locator('dialog[data-mcel-session-restore][open]').wait_for()
                assert not any(c['p'].endswith(('/editor/files','/editor/read')) for c in p.evaluate('__repoRequests'))
                assert p.evaluate('__repoSaved')==saved
                p.get_by_role('button',name=choice,exact=True).click()
                p.wait_for_function('()=>!!window.__mcelWorkbench?.app&&!document.querySelector("#mcel-workbench").inert',polling=250)
                p.evaluate('()=>__mcelAppMountReady')
            observed=state(p);storage=p.evaluate('__repoSaved')
            assert observed['activeFile']==active,observed
            assert p.evaluate('__editorEffects')==[]
            if not repo:
                assert observed['openFiles']==[] and storage==saved,observed
                assert p.locator('dialog').count()==0
                assert not any(c['p'].endswith(('/editor/files','/editor/read')) for c in p.evaluate('__repoRequests'))
            elif choice=='Restore session':
                assert observed['openFiles']==['src/a.js','src/b.js'] and observed['dirty'],observed
                assert storage[FS+'a'*64+':draft:src%2Fa.js']==saved[FS+'a'*64+':draft:src%2Fa.js']
            else:
                assert observed['openFiles']==['src/a.js'] and not observed['dirty'],observed
                assert p.evaluate('__editorModel.value')=='one A\n'
                current=json.loads(storage[WS+'a'*64]);assert current['openFiles']==['src/a.js'] and current['terminal'] is None and current['expandedDirectories'] is None,current
                assert FS+'a'*64+':draft:src%2Fa.js' not in storage
                assert storage[FS+'b'*64+':draft:src%2Fa.js']==saved[FS+'b'*64+':draft:src%2Fa.js']
                assert storage[WS+'c'*64]==saved[WS+'c'*64]
            assert p.locator('[data-mcel-document-surface]').get_attribute('data-mcel-unchromable')=='true'
        finally:browser.close()


@pytest.mark.parametrize('profile',['chrome-vulcan','chrome-tng-side-rails'])
def test_unchromable_skips_css_material_and_mutation_reconciliation(page,profile):
    observed=page.evaluate('''async profile=>{
      const section=a.querySelector('section'),outer=section.querySelector('button');
      const boundary=document.createElement('div');boundary.innerHTML='<button style="background-color:rgb(19,23,31);color:rgb(100,200,120)">Inside</button><textarea>source</textarea>';
      section.append(boundary);const inside=boundary.querySelector('button');const native=()=>getComputedStyle(inside).backgroundColor;
      const before=native();let passes=0;const original=bridge.observeRuntimePresentationTargets;bridge.observeRuntimePresentationTargets=input=>{passes++;return original(input);};
      const tick=()=>new Promise(r=>setTimeout(r,40));
      const applied=apply(a,profile);await tick();const wasAssigned=inside.hasAttribute('data-mcel-chrome-material');
      boundary.setAttribute('data-mcel-unchromable','true');await tick();const removed=!inside.hasAttribute('data-mcel-chrome-material');const after=native(),outside=outer.hasAttribute('data-mcel-chrome-material');
      const start=passes;for(let i=0;i<30;i++){const el=document.createElement('button');boundary.append(el);el.className='x';el.setAttribute('aria-selected','true');el.remove();}
      await tick();const insidePasses=passes-start;const child=document.createElement('button');boundary.append(child);await tick();const newInside=!child.hasAttribute('data-mcel-chrome-material');
      const outsideBefore=passes;const external=document.createElement('button');section.append(external);await tick();const outsidePasses=passes-outsideBefore;
      boundary.removeAttribute('data-mcel-unchromable');await tick();const reenrolled=inside.hasAttribute('data-mcel-chrome-material');
      law.unapply(a);return {applied:applied.status,before,after,wasAssigned,removed,outside,insidePasses,newInside,outsidePasses,reenrolled,clean:!inside.hasAttribute('data-mcel-chrome-material')};
    }''',profile)
    assert observed['applied']=='applied',observed
    assert observed['before']==observed['after'],observed
    assert observed['wasAssigned'] and observed['removed'] and observed['outside'],observed
    assert observed['insidePasses']==0 and observed['newInside'],observed
    assert observed['outsidePasses']>=1 and observed['reenrolled'] and observed['clean'],observed
