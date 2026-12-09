"""Guarded E1a history correction; requires the already-applied E1 pilot.
No deployment or network access. Check all known source fingerprints before editing.
"""
from pathlib import Path
import argparse
import hashlib
import os
import tempfile
ROOT=Path(__file__).resolve().parents[1]
OPTIONAL = set()
STAGES = {'main_computer/web/applications/scripts/mcel-applications-shell.js': {'final': '27a63d6f21cd29ba3f1c69048b15c2cfb9ed302d1ced50ca3601e2f2c78f54e5',
                                                                       'inputs': {'e907207b6a5fd0faa584cf6d98062d49940ddc5da56ca69194db55f19e4264f9': [(379,
                                                                                                                                                        379,
                                                                                                                                                        '',
                                                                                                                                                        '  '
                                                                                                                                                        '// '
                                                                                                                                                        'The '
                                                                                                                                                        'shell '
                                                                                                                                                        'owns '
                                                                                                                                                        'address '
                                                                                                                                                        'history. '
                                                                                                                                                        'Assigning '
                                                                                                                                                        'src '
                                                                                                                                                        'on '
                                                                                                                                                        'a '
                                                                                                                                                        'previously '
                                                                                                                                                        'loaded\n'
                                                                                                                                                        '  '
                                                                                                                                                        '// '
                                                                                                                                                        'iframe '
                                                                                                                                                        'can '
                                                                                                                                                        'append '
                                                                                                                                                        'a '
                                                                                                                                                        'child '
                                                                                                                                                        'session-history '
                                                                                                                                                        'step '
                                                                                                                                                        '(and '
                                                                                                                                                        'prune '
                                                                                                                                                        'Forward '
                                                                                                                                                        'after\n'
                                                                                                                                                        '  '
                                                                                                                                                        '// '
                                                                                                                                                        'popstate). '
                                                                                                                                                        'A '
                                                                                                                                                        'new '
                                                                                                                                                        'child '
                                                                                                                                                        'with '
                                                                                                                                                        'its '
                                                                                                                                                        'initial '
                                                                                                                                                        'URL '
                                                                                                                                                        'set '
                                                                                                                                                        'before '
                                                                                                                                                        'insertion '
                                                                                                                                                        'has '
                                                                                                                                                        'no\n'
                                                                                                                                                        '  '
                                                                                                                                                        '// '
                                                                                                                                                        'previous '
                                                                                                                                                        'child '
                                                                                                                                                        'destination '
                                                                                                                                                        'to '
                                                                                                                                                        'traverse. '
                                                                                                                                                        'Same-view '
                                                                                                                                                        'navigation '
                                                                                                                                                        'never '
                                                                                                                                                        'uses\n'
                                                                                                                                                        '  '
                                                                                                                                                        '// '
                                                                                                                                                        'this '
                                                                                                                                                        'path. '
                                                                                                                                                        'Keep '
                                                                                                                                                        'the '
                                                                                                                                                        'shell '
                                                                                                                                                        'and '
                                                                                                                                                        'its '
                                                                                                                                                        'launcher '
                                                                                                                                                        'mounted.\n'
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'replaceNativeFrame(app, '
                                                                                                                                                        'href) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        'const '
                                                                                                                                                        'previous '
                                                                                                                                                        '= '
                                                                                                                                                        'frame;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'const '
                                                                                                                                                        'next '
                                                                                                                                                        '= '
                                                                                                                                                        'document.createElement("iframe");\n'
                                                                                                                                                        '    '
                                                                                                                                                        'next.id '
                                                                                                                                                        '= '
                                                                                                                                                        'previous.id;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'next.className '
                                                                                                                                                        '= '
                                                                                                                                                        'previous.className;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'next.referrerPolicy '
                                                                                                                                                        '= '
                                                                                                                                                        'previous.referrerPolicy;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'next.title '
                                                                                                                                                        '= '
                                                                                                                                                        'app.mount '
                                                                                                                                                        '=== '
                                                                                                                                                        '"overview" '
                                                                                                                                                        '? '
                                                                                                                                                        '"MCEL '
                                                                                                                                                        'application" '
                                                                                                                                                        ': '
                                                                                                                                                        'app.title '
                                                                                                                                                        '+ '
                                                                                                                                                        '" '
                                                                                                                                                        '(canonical '
                                                                                                                                                        'application)";\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(href '
                                                                                                                                                        '!== '
                                                                                                                                                        'null) '
                                                                                                                                                        'next.src '
                                                                                                                                                        '= '
                                                                                                                                                        'href;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'next.addEventListener("load", '
                                                                                                                                                        'onFrameLoad);\n'
                                                                                                                                                        '    '
                                                                                                                                                        'viewReceiver '
                                                                                                                                                        '= '
                                                                                                                                                        'null;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'retireResourceDocument();\n'
                                                                                                                                                        '    '
                                                                                                                                                        'previous.removeEventListener("load", '
                                                                                                                                                        'onFrameLoad);\n'
                                                                                                                                                        '    '
                                                                                                                                                        'try '
                                                                                                                                                        '{ '
                                                                                                                                                        'previous.contentWindow.__mcelWorkbench.app.unmount(); '
                                                                                                                                                        '} '
                                                                                                                                                        'catch '
                                                                                                                                                        '(_) '
                                                                                                                                                        '{}\n'
                                                                                                                                                        '    '
                                                                                                                                                        'frame '
                                                                                                                                                        '= '
                                                                                                                                                        'next;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'previous.replaceWith(next);\n'
                                                                                                                                                        '  '
                                                                                                                                                        '}\n'),
                                                                                                                                                       (414,
                                                                                                                                                        416,
                                                                                                                                                        '      '
                                                                                                                                                        'viewReceiver '
                                                                                                                                                        '= '
                                                                                                                                                        'null;\n'
                                                                                                                                                        '      '
                                                                                                                                                        'retireResourceDocument();\n',
                                                                                                                                                        ''),
                                                                                                                                                       (423,
                                                                                                                                                        429,
                                                                                                                                                        '      '
                                                                                                                                                        'if '
                                                                                                                                                        '(app.mount '
                                                                                                                                                        '!== '
                                                                                                                                                        '"overview") '
                                                                                                                                                        '{\n'
                                                                                                                                                        '        '
                                                                                                                                                        'frame.title '
                                                                                                                                                        '= '
                                                                                                                                                        'app.title '
                                                                                                                                                        '+ '
                                                                                                                                                        '" '
                                                                                                                                                        '(canonical '
                                                                                                                                                        'application)";\n'
                                                                                                                                                        '        '
                                                                                                                                                        'frame.src '
                                                                                                                                                        '= '
                                                                                                                                                        'childHref(app, '
                                                                                                                                                        'task, '
                                                                                                                                                        '!push); '
                                                                                                                                                        '// '
                                                                                                                                                        'Explicit '
                                                                                                                                                        'native '
                                                                                                                                                        'child, '
                                                                                                                                                        'never '
                                                                                                                                                        'shell '
                                                                                                                                                        'recursion\n'
                                                                                                                                                        '      '
                                                                                                                                                        '} '
                                                                                                                                                        'else '
                                                                                                                                                        '{\n'
                                                                                                                                                        '        '
                                                                                                                                                        'frame.removeAttribute("src");\n'
                                                                                                                                                        '      '
                                                                                                                                                        '}\n',
                                                                                                                                                        '      '
                                                                                                                                                        'replaceNativeFrame(app, '
                                                                                                                                                        'app.mount '
                                                                                                                                                        '=== '
                                                                                                                                                        '"overview" '
                                                                                                                                                        '? '
                                                                                                                                                        'null '
                                                                                                                                                        ': '
                                                                                                                                                        'childHref(app, '
                                                                                                                                                        'task, '
                                                                                                                                                        '!push));\n'),
                                                                                                                                                       (441,
                                                                                                                                                        443,
                                                                                                                                                        '        '
                                                                                                                                                        'retireResourceDocument();\n'
                                                                                                                                                        '        '
                                                                                                                                                        'frame.src '
                                                                                                                                                        '= '
                                                                                                                                                        'desired;\n',
                                                                                                                                                        '        '
                                                                                                                                                        'replaceNativeFrame(app, '
                                                                                                                                                        'desired);\n'),
                                                                                                                                                       (518,
                                                                                                                                                        519,
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'onFrameLoad() '
                                                                                                                                                        '{\n',
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'onFrameLoad(event) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        '// '
                                                                                                                                                        'An '
                                                                                                                                                        'abandoned '
                                                                                                                                                        'document '
                                                                                                                                                        'must '
                                                                                                                                                        'not '
                                                                                                                                                        'reconcile '
                                                                                                                                                        'a '
                                                                                                                                                        'new '
                                                                                                                                                        'destination '
                                                                                                                                                        'into '
                                                                                                                                                        'history.\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(event.currentTarget '
                                                                                                                                                        '!== '
                                                                                                                                                        'frame) '
                                                                                                                                                        'return;\n'),
                                                                                                                                                       (536,
                                                                                                                                                        537,
                                                                                                                                                        '        '
                                                                                                                                                        'frame.src '
                                                                                                                                                        '= '
                                                                                                                                                        'native.pathname '
                                                                                                                                                        '+ '
                                                                                                                                                        'native.search;\n',
                                                                                                                                                        '        '
                                                                                                                                                        'replaceNativeFrame(destination, '
                                                                                                                                                        'native.pathname '
                                                                                                                                                        '+ '
                                                                                                                                                        'native.search);\n')]}},
 'tests/test_mcel_resource_activation_http.py': {'final': 'e81149e679076aa33d1745844d8e486f2101727f9743debd0014fea75cae1b32',
                                                 'inputs': {'12f97544e63853804abcd4330008de5afc905d9f6ad323a90f037d4ea9cb4453': [(4,
                                                                                                                                  4,
                                                                                                                                  '',
                                                                                                                                  'from '
                                                                                                                                  'datetime '
                                                                                                                                  'import '
                                                                                                                                  'datetime, '
                                                                                                                                  'timezone\n'
                                                                                                                                  'import '
                                                                                                                                  'json\n'
                                                                                                                                  'from '
                                                                                                                                  'pathlib '
                                                                                                                                  'import '
                                                                                                                                  'Path\n'
                                                                                                                                  'import '
                                                                                                                                  'uuid\n'),
                                                                                                                                 (33,
                                                                                                                                  33,
                                                                                                                                  '',
                                                                                                                                  '        '
                                                                                                                                  'cdp=p.context.new_cdp_session(p)\n'
                                                                                                                                  '        '
                                                                                                                                  'trace=[];passed=False\n'
                                                                                                                                  '        '
                                                                                                                                  'def '
                                                                                                                                  'witness(label):\n'
                                                                                                                                  '            '
                                                                                                                                  "entry={'phase':label,'url':p.url}\n"
                                                                                                                                  '            '
                                                                                                                                  'try:\n'
                                                                                                                                  '                '
                                                                                                                                  "raw=cdp.send('Page.getNavigationHistory')\n"
                                                                                                                                  '                '
                                                                                                                                  "entry['currentIndex']=raw['currentIndex']\n"
                                                                                                                                  '                '
                                                                                                                                  "entry['entries']=[{'id':e['id'],'url':e['url'],'transitionType':e.get('transitionType')} "
                                                                                                                                  'for e '
                                                                                                                                  'in '
                                                                                                                                  "raw['entries']]\n"
                                                                                                                                  '                '
                                                                                                                                  'entry[\'shell\']=p.evaluate("""()=>{const '
                                                                                                                                  "f=document.querySelector('#mcel-shell-frame');return "
                                                                                                                                  '{active:window.__mcelApplicationsShell?.getActive()??null,src:f?.getAttribute(\'src\')??null,child:f?.contentWindow?.__mcelWorkbench?.appId??null,childURL:f?.contentWindow?.location.href??null,importCalls:window.importCalls?.length??null}}""")\n'
                                                                                                                                  '            '
                                                                                                                                  'except '
                                                                                                                                  'Exception '
                                                                                                                                  'as '
                                                                                                                                  "e:entry['observationError']=str(e)[:500]\n"
                                                                                                                                  '            '
                                                                                                                                  'trace.append(entry)\n'
                                                                                                                                  '            '
                                                                                                                                  'return '
                                                                                                                                  'entry\n'
                                                                                                                                  '        '
                                                                                                                                  'def '
                                                                                                                                  'identity(entry):\n'
                                                                                                                                  '            '
                                                                                                                                  'return '
                                                                                                                                  "[(e['id'],e['url']) "
                                                                                                                                  'for e '
                                                                                                                                  'in '
                                                                                                                                  "entry['entries']]\n"
                                                                                                                                  '        '
                                                                                                                                  'def '
                                                                                                                                  'ready(app):\n'
                                                                                                                                  '            '
                                                                                                                                  'p.wait_for_function(\'app=>window.__mcelApplicationsShell?.getActive()===app&&document.querySelector("#mcel-shell-frame")?.contentWindow?.__mcelWorkbench?.appId===app\',arg=app)\n'
                                                                                                                                  '            '
                                                                                                                                  "f=p.locator('#mcel-shell-frame').element_handle().content_frame()\n"
                                                                                                                                  '            '
                                                                                                                                  'if '
                                                                                                                                  "app=='onlyoffice':\n"
                                                                                                                                  '                '
                                                                                                                                  'f.wait_for_function("__mcelWorkbench.app.readState(\'state:server-status\')?.startsWith(\'Document '
                                                                                                                                  'Server '
                                                                                                                                  'reachable\')")\n'
                                                                                                                                  '            '
                                                                                                                                  'return '
                                                                                                                                  'f\n'
                                                                                                                                  '        '
                                                                                                                                  'def '
                                                                                                                                  'assert_no_handoff():\n'
                                                                                                                                  '            '
                                                                                                                                  'assert '
                                                                                                                                  "p.frame_locator('#mcel-shell-frame').locator('[data-oo-file-handoff],[data-oo-navigation-handoff]').count()==0\n"
                                                                                                                                  '            '
                                                                                                                                  'assert '
                                                                                                                                  "p.evaluate('importCalls.length')==0\n"),
                                                                                                                                 (37,
                                                                                                                                  39,
                                                                                                                                  '            '
                                                                                                                                  "p.frame_locator('#mcel-shell-frame').locator('#mcel-workbench').wait_for()\n"
                                                                                                                                  '            '
                                                                                                                                  'f=p.locator(\'#mcel-shell-frame\').element_handle().content_frame();f.wait_for_function("window.__mcelWorkbench?.appId===\'file-explorer\'")\n',
                                                                                                                                  '            '
                                                                                                                                  "f=ready('file-explorer');witness('source-ready')\n"),
                                                                                                                                 (46,
                                                                                                                                  51,
                                                                                                                                  '            '
                                                                                                                                  "p.go_back(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/file-explorer');p.frame_locator('#mcel-shell-frame').locator('#mcel-workbench').wait_for()\n"
                                                                                                                                  '            '
                                                                                                                                  "p.go_forward(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/onlyoffice');p.frame_locator('#mcel-shell-frame').locator('#onlyoffice-status').wait_for()\n"
                                                                                                                                  '            '
                                                                                                                                  'assert '
                                                                                                                                  "p.frame_locator('#mcel-shell-frame').locator('[data-oo-file-handoff]').count()==0\n"
                                                                                                                                  '            '
                                                                                                                                  "p.reload(wait_until='domcontentloaded');p.frame_locator('#mcel-shell-frame').locator('#onlyoffice-status').wait_for();assert "
                                                                                                                                  "p.frame_locator('#mcel-shell-frame').locator('[data-oo-file-handoff]').count()==0;assert "
                                                                                                                                  "p.evaluate('importCalls.length')==0\n"
                                                                                                                                  '        '
                                                                                                                                  'finally:p.close()\n',
                                                                                                                                  '            '
                                                                                                                                  "assert_no_handoff();before=witness('cancelled-before-back')\n"
                                                                                                                                  '            '
                                                                                                                                  "p.go_back(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/file-explorer',wait_until='domcontentloaded');ready('file-explorer')\n"
                                                                                                                                  '            '
                                                                                                                                  "after=witness('back-restored')\n"
                                                                                                                                  '            '
                                                                                                                                  'assert '
                                                                                                                                  'identity(after)==identity(before) '
                                                                                                                                  'and '
                                                                                                                                  "after['currentIndex']==before['currentIndex']-1, "
                                                                                                                                  "'Back "
                                                                                                                                  'altered '
                                                                                                                                  'browser '
                                                                                                                                  'history: '
                                                                                                                                  "'+repr(trace)\n"
                                                                                                                                  '            '
                                                                                                                                  "p.go_forward(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/onlyoffice',wait_until='domcontentloaded');ready('onlyoffice')\n"
                                                                                                                                  '            '
                                                                                                                                  "forward=witness('forward-restored');assert "
                                                                                                                                  'identity(forward)==identity(before) '
                                                                                                                                  'and '
                                                                                                                                  "forward['currentIndex']==before['currentIndex'], "
                                                                                                                                  "'Forward "
                                                                                                                                  'altered '
                                                                                                                                  'browser '
                                                                                                                                  'history: '
                                                                                                                                  "'+repr(trace)\n"
                                                                                                                                  '            '
                                                                                                                                  'assert_no_handoff()\n'
                                                                                                                                  '            '
                                                                                                                                  "p.reload(wait_until='domcontentloaded');ready('onlyoffice');assert "
                                                                                                                                  "p.url==origin+'/applications/onlyoffice';assert_no_handoff();witness('refresh-restored');passed=True\n"
                                                                                                                                  '        '
                                                                                                                                  'finally:\n'
                                                                                                                                  '            '
                                                                                                                                  'if not '
                                                                                                                                  "passed:witness('failure')\n"
                                                                                                                                  '            '
                                                                                                                                  "root=Path(__file__).resolve().parents[1]/'runtime/reports/mcel_navigation_http'\n"
                                                                                                                                  '            '
                                                                                                                                  "path=root/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])/'report.json'\n"
                                                                                                                                  '            '
                                                                                                                                  'path.parent.mkdir(parents=True,exist_ok=False)\n'
                                                                                                                                  '            '
                                                                                                                                  "path.write_text(json.dumps({'schema':'mcel.navigation-http.v1','status':'PASS' "
                                                                                                                                  'if '
                                                                                                                                  'passed '
                                                                                                                                  'else '
                                                                                                                                  "'FAIL','trace':trace},indent=2)+'\\n',encoding='utf-8')\n"
                                                                                                                                  '            '
                                                                                                                                  "print('MCEL "
                                                                                                                                  'NAVIGATION '
                                                                                                                                  "HTTP', "
                                                                                                                                  "'PASS' "
                                                                                                                                  'if '
                                                                                                                                  'passed '
                                                                                                                                  'else '
                                                                                                                                  "'FAIL', "
                                                                                                                                  "'report='+str(path),flush=True)\n"
                                                                                                                                  '            '
                                                                                                                                  'p.close()\n')]}},
 'tools/mcel_mount_acceptance.py': {'final': '1bcf0a664c449c659c418b1c8ad976dbcae0a848c503590c30b99e08777d3099',
                                    'inputs': {'efb9676c4a760e812a079c9df12ad9aaf532c7f02ce9109a15bd4a598ddf0986': [(28,
                                                                                                                     28,
                                                                                                                     '',
                                                                                                                     '    '
                                                                                                                     "('shell-history-restoration', "
                                                                                                                     '2, '
                                                                                                                     "('test_mcel_shell_history_restoration',)),\n")]}},
 'tests/test_mcel_mount_acceptance.py': {'final': '1184160cf046db79cce30b75b908efee1c7b0f39cd0e671a25771a9b9646f87a',
                                         'inputs': {'7c564acee2220789d7744c7037e6ba956f99929bdac9d4f44283249ab568e9b9': [(29,
                                                                                                                          30,
                                                                                                                          '    assert '
                                                                                                                          'sum(n for _,n,_ '
                                                                                                                          'in gate.GROUPS) '
                                                                                                                          '== 127\n',
                                                                                                                          '    assert '
                                                                                                                          'sum(n for _,n,_ '
                                                                                                                          'in gate.GROUPS) '
                                                                                                                          '== 129\n'),
                                                                                                                         (63,
                                                                                                                          64,
                                                                                                                          '    assert '
                                                                                                                          "result['testTotals']['passed']==127\n",
                                                                                                                          '    assert '
                                                                                                                          "result['testTotals']['passed']==129\n")]}}}

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def prepare(root):
    pending = {}
    for rel, stage in STAGES.items():
        path = root / rel
        if not path.exists() and rel in OPTIONAL:
            print("MCA12H3 E1 HISTORY OPTIONAL_NOT_INSTALLED", rel)
            continue
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(f"{rel}: missing or unsafe source")
        raw = path.read_bytes()
        original = raw.decode("utf-8")
        text = original.replace("\r\n", "\n")
        fingerprint = digest(text)
        if fingerprint == stage["final"]:
            continue
        edits = stage["inputs"].get(fingerprint)
        if edits is None:
            raise RuntimeError(f"{rel}: unexpected source fingerprint; no guarded edits applied")
        lines = text.splitlines(keepends=True)
        for start, end, before, after in reversed(edits):
            if "".join(lines[start:end]) != before:
                raise RuntimeError(f"{rel}: edit anchor mismatch")
            lines[start:end] = after.splitlines(keepends=True)
        changed = "".join(lines)
        if digest(changed) != stage["final"]:
            raise RuntimeError(f"{rel}: result fingerprint mismatch")
        if "\r\n" in original:
            changed = changed.replace("\n", "\r\n")
        pending[path] = (raw, changed.encode("utf-8"))
    return pending


def apply(root=ROOT, check=False):
    pending = prepare(root)
    print(f"MCA12H3 E1 HISTORY preflight PASS files_to_change={len(pending)}")
    if check:
        return len(pending)
    staged, applied = [], []
    try:
        for path, (original, replacement) in pending.items():
            fd, name = tempfile.mkstemp(prefix=".mca12h3-", dir=path.parent)
            tmp = Path(name)
            staged.append((path, tmp, original))
            with os.fdopen(fd, "wb") as handle:
                handle.write(replacement)
            os.chmod(tmp, path.stat().st_mode & 0o777)
        for path, _, original in staged:
            if path.read_bytes() != original:
                raise RuntimeError(f"{path}: changed during preflight")
        for path, tmp, original in staged:
            os.replace(tmp, path)
            applied.append((path, original))
    except Exception:
        for path, original in reversed(applied):
            path.write_bytes(original)
        raise
    finally:
        for _, tmp, _ in staged:
            tmp.unlink(missing_ok=True)
    print("MCA12H3 E1 HISTORY APPLIED")
    return len(pending)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    apply(ROOT, parser.parse_args().check)
