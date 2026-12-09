"""Actual promoted editor + Chrome, deterministic IO and mock Monaco.
A child-process watchdog bounds hangs independently of the renderer thread.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4
import traceback
from mcel_ce_tree_diagnostics import ProbeTelemetry, dump

import pytest
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
import test_mcel_code_editor_repository as fixture
from test_mcel_code_editor_repository import editor_server
from test_viewport_editor_project_transaction_routes import _post

ROOT=Path(__file__).resolve().parents[1]
STATUS='[data-mcel-file-tree-status]'
TREE='[data-mcel-native-file-tree] [data-mcel-folder-tree]'
WS='mcel.code-editor.workspace.v1:'+'a'*64
PROFILES=['chrome-vulcan','chrome-tng-side-rails']


def test_scoped_directory_listing_does_not_inspect_descendants(editor_server, monkeypatch):
    base,repo,project=editor_server
    for i in range(30):
        (project/f'dir-{i}'/'nested').mkdir(parents=True)
        (project/f'dir-{i}'/'nested'/'file.js').write_text('fixture')
    observed=[];original=Path.iterdir
    def spy(path):
        if path==project or project in path.parents:observed.append(path.relative_to(project).as_posix())
        return original(path)
    monkeypatch.setattr(Path,'iterdir',spy)
    response=_post(base,'/api/applications/editor/files',{'repo_scope':'apps/demo','path':'','probe_children':False})
    assert len(response['entries'])==32,response
    assert observed==['.'],observed
    assert not any('has_children' in row for row in response['entries'])
    observed.clear()
    response=_post(base,'/api/applications/editor/files',{'repo_scope':'apps/demo','path':'dir-0','probe_children':False})
    assert observed==['dir-0'],observed
    assert [row['path'] for row in response['entries']]==['dir-0/nested'],response
    response=_post(base,'/api/applications/editor/files',{'repo_scope':'apps/demo','path':'dir-0'})
    assert response['entries'][0]['has_children'] is True,response


def listing_paths(page):
    return page.evaluate("__repoRequests.filter(c=>c.p.endsWith('/editor/files')).map(c=>c.b.path)")


def scoped_large_fixture(original):
    def html(choice='Restore session'):
        h=original(choice)
        old="const dirs=prefix===''?['src','docs']:[];"
        assert h.count(old)==1
        h=h.replace(old,"const dirs=prefix===''?['src','docs',...Array.from({length:498},(_,i)=>'folder-'+String(i).padStart(3,'0'))]:[];")
        old="if(path.endsWith('/editor/files')){"
        assert h.count(old)==1
        return h.replace(old,old+"if(window.__holdNextListing){window.__holdNextListing=false;await new Promise(r=>window.__releaseListing=r);}",1)
    return html


def browser_probe(profile, report_dir, detailed=False):
    fixture.scoped_html=scoped_large_fixture(fixture.scoped_html)
    with sync_playwright() as pw:
        browser,browser_source=launch_semantic_browser(pw)
        telemetry=None;observed=None
        try:
            dump(report_dir/'run.json', {'profile':profile,'browser_source':browser_source,'browser_version':browser.version,'detailed':detailed,'headless':True})
            print('TREE DIAG browser_source='+browser_source+' version='+browser.version,flush=True)
            saved={'mcel.user.chrome.v1':profile,WS:json.dumps({'schema':'mcel.code-editor.workspace.v1','repo':'one','openFiles':[],'activeFile':'','terminal':None,'expandedDirectories':['docs','folder-010','folder-011']})}
            print('TREE PERF stage=mount profile='+profile,flush=True)
            page=fixture.isolated(browser,'one',saved=saved)
            page.set_default_timeout(10000)
            page.wait_for_function("document.querySelector('#mcel-workbench').getAttribute('data-mcel-semantic-chrome')!==null",timeout=30000)
            assert page.locator('#mcel-workbench').get_attribute('data-mcel-semantic-chrome')==profile
            assert listing_paths(page)==[''],listing_paths(page)
            assert page.locator(TREE+' [role=treeitem]').count()==500
            assert page.locator(TREE).evaluate("t=>!!t.closest('[data-mcel-unchromable=true]')&&!t.querySelector('[data-mcel-chrome-material]')")
            # A region may inherit its surrounding material rather than own
            # a marker. Check that the enclosing region and toolbar remain
            # eligible, and Chrome actually has material owners elsewhere.
            assert page.locator('[data-mcel-native-file-tree]').evaluate("e=>!e.closest('[data-mcel-unchromable=true]')&&!e.querySelector('[data-mcel-file-tree-header]').closest('[data-mcel-unchromable=true]')")
            assert page.locator('#mcel-workbench [data-mcel-chrome-material-owner]').count()>0
            assert all(c['b'].get('probe_children') is False for c in page.evaluate('__repoRequests') if c['p'].endswith('/editor/files'))
            assert page.locator(STATUS).inner_text()==''
            print('TREE PERF stage=expand profile='+profile,flush=True)
            page.evaluate('window.__holdNextListing=true')
            page.locator(TREE+' [data-mcel-tree-toggle="src"]').evaluate('e=>e.click()')
            page.wait_for_function('typeof __releaseListing==="function"',timeout=10000)
            assert page.locator(STATUS).inner_text()=='Loading project files…'
            assert page.evaluate('new Promise(r=>setTimeout(()=>r(true),20))') is True
            page.evaluate('__releaseListing()')
            page.locator(TREE+' [data-select-key="src/a.js"]').wait_for()
            page.wait_for_function("document.querySelector('[data-mcel-file-tree-status]').textContent===''",timeout=10000)
            assert listing_paths(page)==['','src'],listing_paths(page)
            page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
            print('TREE PERF stage=switch profile='+profile,flush=True)
            telemetry=ProbeTelemetry(page,report_dir,detailed);telemetry.start()
            observed=page.evaluate('''async () => {
              const root=document.querySelector('#mcel-workbench'),tree=root.querySelector('[data-mcel-folder-tree]');
              const rows=[...tree.querySelectorAll('[role=treeitem]')];let removed=0;
              const observer=new MutationObserver(rs=>{for(const r of rs)for(const node of r.removedNodes)if(node===tree||rows.some(row=>node===row||node.contains?.(row)))removed++;});
              observer.observe(tree.parentElement,{childList:true,subtree:true});
              let maxGap=0,last=performance.now(),currentSwitch=-1;const gaps=[];const timer=setInterval(()=>{const now=performance.now(),gap=now-last;maxGap=Math.max(maxGap,gap);if(gap>100)gaps.push({switch:currentSwitch,from:last,to:now,gap,visibility:document.visibilityState});last=now;},25);
              const wait=async path=>{const start=performance.now();while(window.__editorModel?.dataset.fakeMonacoPath!==path){if(performance.now()-start>5000)throw Error('source open deadline '+path);await new Promise(r=>setTimeout(r,10));}};
              const timings=[],phases=[];
              try{for(const path of ['src/a.js','src/b.js','src/a.js','src/b.js']){
                currentSwitch++;const tag='CE4-switch-'+currentSwitch;const start=performance.now();performance.mark(tag+'-begin');root.querySelector(`[data-select-key="${path}"]`).click();const clickReturned=performance.now();performance.mark(tag+'-click-return');await wait(path);const modelReady=performance.now();performance.mark(tag+'-model-ready');await new Promise(r=>setTimeout(r,50));const end=performance.now();timings.push(end-start);performance.mark(tag+'-end');phases.push({switch:currentSwitch,path,start,end,clickMs:clickReturned-start,modelWaitMs:modelReady-clickReturned,settleMs:end-modelReady});
              }
              return {timings,maxGap,phases,gaps,removed,same:tree===root.querySelector('[data-mcel-folder-tree]')&&rows.every(row=>row.isConnected),rows:rows.length,selected:tree.querySelector('[aria-selected=true] [data-select-key]')?.dataset.selectKey,paths:__repoRequests.filter(c=>c.p.endsWith('/editor/files')).map(c=>c.b.path),effects:__editorEffects,chrome:root.getAttribute('data-mcel-semantic-chrome')};
              }finally{clearInterval(timer);observer.disconnect();}
            }''')
            print('TREE PERF observed='+json.dumps(observed),flush=True)
            assert observed['same'] and observed['removed']==0,observed
            assert observed['rows']==502 and observed['selected']=='src/b.js',observed
            assert observed['paths']==['','src'] and observed['effects']==[],observed
            assert observed['chrome']==profile,observed
            expected={'maxFileOpenMsExclusive':2500,'maxEventLoopGapMsExclusive':1500}
            measured={'maxFileOpenMs':max(observed['timings']),'maxEventLoopGapMs':observed['maxGap']}
            print('TREE PERF limits='+json.dumps({'expected':expected,'observed':measured}),flush=True)
            assert measured['maxFileOpenMs']<2500 and measured['maxEventLoopGapMs']<1500,observed
        finally:
            failure=traceback.format_exc() if sys.exc_info()[0] else None
            if telemetry:
                try:telemetry.finish(observed,failure)
                except Exception as error:print('TREE DIAG collection failed='+repr(error),flush=True)
            elif failure:dump(report_dir/'summary.json',{'failure':failure,'stage':'before timed switch'})
            browser.close()


@pytest.mark.parametrize('profile',PROFILES)
def test_large_project_tree_file_open_responsive(profile):
    env=dict(os.environ);env['PYTHONPATH']=os.pathsep.join([str(ROOT),str(ROOT/'tests'),env.get('PYTHONPATH','')])
    report_root=ROOT/'runtime/reports/code-editor-tree-responsiveness/diagnostics'/(
        datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+profile+'-'+uuid4().hex[:8])
    report_root.mkdir(parents=True,exist_ok=True)
    print('TREE DIAG artifacts='+str(report_root),flush=True)
    def run(mode):
        directory=report_root/mode;directory.mkdir()
        cmd=[sys.executable,'-u',str(Path(__file__).resolve()),'--probe',profile,str(directory),mode]
        try:
            completed=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
            stdout,stderr=completed.stdout,completed.stderr
            code=completed.returncode;watchdog=False
        except subprocess.TimeoutExpired as error:
            def decode(value):return value.decode('utf-8',errors='replace') if isinstance(value,bytes) else value or ''
            stdout,stderr=decode(error.stdout),decode(error.stderr);code=None;watchdog=True
        (directory/'stdout.log').write_text(stdout,encoding='utf-8');(directory/'stderr.log').write_text(stderr,encoding='utf-8')
        result={'mode':mode,'exit':code,'watchdog':watchdog,'timeout_seconds':180,'directory':str(directory)}
        dump(directory/'process.json',result)
        print(stdout,end='',flush=True);print(stderr,end='',flush=True)
        print('TREE DIAG process='+json.dumps(result),flush=True)
        return result,stdout,stderr
    env['PYTHONIOENCODING']='utf-8'
    primary,stdout,stderr=run('primary')
    replay=None
    if primary['exit']!=0 or os.environ.get('MCEL_CE_TREE_FORCE_DIAGNOSTICS')=='1':
        print('TREE DIAG starting independently bounded instrumented replay; primary result unchanged',flush=True)
        replay,_,_=run('replay')
    dump(report_root/'report.json',{'profile':profile,'primary':primary,'replay':replay,'limits':{'fileOpenMsExclusive':2500,'eventLoopGapMsExclusive':1500}})
    assert primary['exit']==0,f'profile={profile} exit={primary["exit"]} watchdog={primary["watchdog"]} reports={report_root}\n{stdout}\n{stderr}'


def test_restore_same_directory_once_and_never_enumerate_remembered_folders():
    saved={WS:json.dumps({'schema':'mcel.code-editor.workspace.v1','repo':'one','openFiles':['src/a.js','src/b.js'],'activeFile':'src/b.js','terminal':None,'expandedDirectories':['docs','src']})}
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=fixture.isolated(browser,'one',saved=saved)
            assert fixture.state(page)['openFiles']==['src/a.js','src/b.js']
            assert listing_paths(page)==['','src'],listing_paths(page)
            assert page.locator(STATUS).inner_text()==''
            assert page.locator(TREE+' [data-mcel-tree-toggle="docs"]').get_attribute('aria-expanded')=='false'
            page.close()
            page=fixture.isolated(browser,None,saved=saved)
            assert listing_paths(page)==[]
            assert page.locator(STATUS).inner_text()=='Select a repository to list project files.'
            assert page.get_by_role('button',name='Refresh project files',exact=True).is_disabled()
        finally:browser.close()


if __name__=='__main__':
    assert sys.argv[1]=='--probe'
    directory=Path(sys.argv[3]) if len(sys.argv)>3 else ROOT/'runtime/reports/code-editor-tree-responsiveness/diagnostics'/('direct-'+uuid4().hex[:8])
    directory.mkdir(parents=True,exist_ok=True)
    browser_probe(sys.argv[2],directory,len(sys.argv)>4 and sys.argv[4]=='replay')
