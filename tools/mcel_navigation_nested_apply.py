"""Guarded E1b nested enrollment; requires the already-applied E1a history correction.
No deployment or network access. Check all known source fingerprints before editing.
"""
from pathlib import Path
import argparse
import hashlib
import os
import tempfile
ROOT=Path(__file__).resolve().parents[1]
OPTIONAL = set()
STAGES = {'main_computer/mcel_onlyoffice_application.py': {'final': '8817673e2d948397ed9d4f3948e2c126e7a1f4e6aa5b7330442a09c501f25826',
                                                  'inputs': {'fc3736903504ed2327391ee4a94b16e9bef1a5bb0796d94172e3eb18ed0a31a7': [(46,
                                                                                                                                   47,
                                                                                                                                   'const '
                                                                                                                                   "root=document.getElementById('mcel-onlyoffice-root');let "
                                                                                                                                   'workspace,app;\n',
                                                                                                                                   'const '
                                                                                                                                   "root=document.getElementById('mcel-onlyoffice-root');let "
                                                                                                                                   'workspace,app,port,navigationRoot=null,departed=false;\n'
                                                                                                                                   'function '
                                                                                                                                   'navigationState(){const '
                                                                                                                                   'editor=port.navigationState(),programs=workspace?.programs.navigationState()||{};return '
                                                                                                                                   '{busy:editor.busy||editor.pending||!!programs.busy,unknown:editor.active,draft:!!programs.draft};}\n'
                                                                                                                                   'function '
                                                                                                                                   'confirmDeparture(ownOpen=false){const '
                                                                                                                                   'blocked=()=>{const '
                                                                                                                                   'editor=port.navigationState(),programs=workspace.programs.navigationState();return '
                                                                                                                                   "editor.pending||(!ownOpen&&editor.busy)||programs.busy;};if(blocked()){workspace.notice.textContent='Finish "
                                                                                                                                   'the '
                                                                                                                                   'pending '
                                                                                                                                   'workbook '
                                                                                                                                   'or '
                                                                                                                                   'chat '
                                                                                                                                   'operation '
                                                                                                                                   "first.';return "
                                                                                                                                   'false;}const '
                                                                                                                                   'state=navigationState();if(!state.unknown&&!state.draft)return '
                                                                                                                                   'true;return '
                                                                                                                                   "window.confirm('Workbook "
                                                                                                                                   'save '
                                                                                                                                   'state '
                                                                                                                                   'is '
                                                                                                                                   'not '
                                                                                                                                   'verified. '
                                                                                                                                   'Save '
                                                                                                                                   'your '
                                                                                                                                   'workbook '
                                                                                                                                   'and '
                                                                                                                                   'code '
                                                                                                                                   'before '
                                                                                                                                   'leaving. '
                                                                                                                                   'Continue '
                                                                                                                                   'and '
                                                                                                                                   'allow '
                                                                                                                                   'the '
                                                                                                                                   'current '
                                                                                                                                   'editor '
                                                                                                                                   'or '
                                                                                                                                   'unsaved '
                                                                                                                                   'draft '
                                                                                                                                   'to '
                                                                                                                                   "close?')===true&&!blocked();}\n"
                                                                                                                                   'function '
                                                                                                                                   'guardUnload(event){if(navigationRoot?.isLive()){const '
                                                                                                                                   "s=navigationState();if(s.busy||s.unknown||s.draft){event.preventDefault();event.returnValue='';}}}\n"
                                                                                                                                   'function '
                                                                                                                                   'enroll(){if(departed)return '
                                                                                                                                   'false;if(navigationRoot?.isLive())return '
                                                                                                                                   'true;let '
                                                                                                                                   'shell=null;try{if(window.parent!==window)shell=window.parent.__mcelApplicationsShell;}catch(_){}if(!shell)return '
                                                                                                                                   'true;\n'
                                                                                                                                   '  '
                                                                                                                                   "if(window.frameElement?.dataset.mcelStagedResource==='true')return "
                                                                                                                                   'true;\n'
                                                                                                                                   '  '
                                                                                                                                   'navigationRoot=shell.registerResourceNavigation(window,{\n'
                                                                                                                                   '  '
                                                                                                                                   "bindingId:'onlyoffice-workspace',isCurrent:()=>!departed&&root.isConnected&&!port.isClosed(),\n"
                                                                                                                                   '  '
                                                                                                                                   'isDirty:()=>{const '
                                                                                                                                   's=navigationState();return '
                                                                                                                                   's.busy||s.unknown||s.draft;},confirmLeave:confirmDeparture,\n'
                                                                                                                                   '  '
                                                                                                                                   "authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{workspace.programs.invalidate();}\n"
                                                                                                                                   '  '
                                                                                                                                   "});if(!navigationRoot){app.unmount();root.textContent='ONLYOFFICE "
                                                                                                                                   'navigation '
                                                                                                                                   'enrollment '
                                                                                                                                   "refused';return "
                                                                                                                                   'false;}\n'
                                                                                                                                   '  '
                                                                                                                                   "window.addEventListener('beforeunload',guardUnload);return "
                                                                                                                                   'true;\n'
                                                                                                                                   '}\n'
                                                                                                                                   'function '
                                                                                                                                   'currentWorkbook(a){const '
                                                                                                                                   's=port.navigationState();return '
                                                                                                                                   '!departed&&!s.closed&&!s.selectionPending&&s.workbook===a.workbook&&s.editorToken===a.editorToken;}\n'
                                                                                                                                   'function '
                                                                                                                                   'guardTransition(phase){return '
                                                                                                                                   "!navigationRoot||confirmDeparture(phase==='open');}\n"
                                                                                                                                   '\n'),
                                                                                                                                  (48,
                                                                                                                                   49,
                                                                                                                                   'const '
                                                                                                                                   'port=McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:message=>{if(workspace)workspace.notice.textContent=message;},onIdle:()=>queueMicrotask(()=>{void '
                                                                                                                                   'drain();})});\n',
                                                                                                                                   'port=McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:message=>{if(workspace)workspace.notice.textContent=message;},onIdle:()=>queueMicrotask(()=>{void '
                                                                                                                                   'drain();}),admitTransition:guardTransition});\n'),
                                                                                                                                  (50,
                                                                                                                                   51,
                                                                                                                                   "workspace=McelOnlyOfficeWorkspace.mount(root,()=>app.execute('intent:upload-workbook'),app);\n",
                                                                                                                                   "workspace=McelOnlyOfficeWorkspace.mount(root,()=>app.execute('intent:upload-workbook'),app,{parent:()=>navigationRoot,current:currentWorkbook});\n"
                                                                                                                                   'if(!enroll())return;\n'),
                                                                                                                                  (85,
                                                                                                                                   86,
                                                                                                                                   "window.__mcelWorkbench=Object.freeze({app,appId:'onlyoffice'});\n",
                                                                                                                                   "window.__mcelWorkbench=Object.freeze({app,appId:'onlyoffice',navigationReport:()=>({root:navigationRoot?{...navigationRoot.lease,live:navigationRoot.isLive()}:null,...workspace.programs.navigationReport()})});\n"),
                                                                                                                                  (87,
                                                                                                                                   88,
                                                                                                                                   'app.onDispose(()=>{workspace.programs.invalidate();});\n',
                                                                                                                                   "app.onDispose(()=>{departed=true;window.removeEventListener('beforeunload',guardUnload);if(!navigationRoot?.release())workspace.programs.invalidate();navigationRoot=null;});\n"),
                                                                                                                                  (105,
                                                                                                                                   106,
                                                                                                                                   '  '
                                                                                                                                   'if(staged){prompt.dataset.ooNavigationHandoff=staged.handoffId;admitted=shell.acknowledgeStagedResource(window,staged.handoffId,true);if(!admitted)prompt.remove();}\n',
                                                                                                                                   '  '
                                                                                                                                   'if(staged){prompt.dataset.ooNavigationHandoff=staged.handoffId;admitted=shell.acknowledgeStagedResource(window,staged.handoffId,true);if(admitted){if(!enroll())return;}else '
                                                                                                                                   'prompt.remove();}\n')]}},
 'main_computer/web/applications/scripts/chat-console.js': {'final': '49487a1623cebdfc556da7201f429ea63f8e804db583c93315614a7ec0621916',
                                                            'inputs': {'7d74a9735d050637c0f4548f1f1e7617609d1c29cbae05b2892539a5a5a81e0e': [(4,
                                                                                                                                             4,
                                                                                                                                             '',
                                                                                                                                             '    '
                                                                                                                                             'const '
                                                                                                                                             'chatConsoleNavigationRuns '
                                                                                                                                             '= '
                                                                                                                                             'new '
                                                                                                                                             'Set();\n'),
                                                                                                                                            (3927,
                                                                                                                                             3927,
                                                                                                                                             '',
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'destroy=controller.destroy.bind(controller);\n'
                                                                                                                                             '      '
                                                                                                                                             'let '
                                                                                                                                             'retired=false;\n'
                                                                                                                                             '      '
                                                                                                                                             'controller.navigationBusy=()=>{\n'
                                                                                                                                             '        '
                                                                                                                                             'if(retired)return '
                                                                                                                                             'false;\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'id=embeddedLinkedThreadId();\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'state=chatConsoleState?.id===id?chatConsoleState:threadStore.get?.(id);\n'
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'chatConsoleNavigationRuns.size>0||chatConsoleActiveAiRequests.size>0||\n'
                                                                                                                                             '          '
                                                                                                                                             "(state?.cells||[]).some(c=>['running','reconnecting'].includes(c.status));\n"
                                                                                                                                             '      '
                                                                                                                                             '};\n'
                                                                                                                                             '      '
                                                                                                                                             'controller.destroy=()=>{\n'
                                                                                                                                             '        '
                                                                                                                                             'if(retired)return;retired=true;destroy();\n'
                                                                                                                                             '        '
                                                                                                                                             'if(chatConsoleEmbeddedSessions.get(host)===session){\n'
                                                                                                                                             '          '
                                                                                                                                             'chatConsoleEmbeddedSessions.delete(host);chatConsoleEmbeddedThreadControllers.delete(host);\n'
                                                                                                                                             '          '
                                                                                                                                             'delete '
                                                                                                                                             'host.dataset.chatConsoleEmbeddedShell;\n'
                                                                                                                                             '        '
                                                                                                                                             '}\n'
                                                                                                                                             '      '
                                                                                                                                             '};\n'),
                                                                                                                                            (4406,
                                                                                                                                             4407,
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'chatConsoleApplyEvaluationOutputToCurrentThread(sourceCell, '
                                                                                                                                             'outputCell, '
                                                                                                                                             'variantIndex, '
                                                                                                                                             'saveMessage);\n',
                                                                                                                                             '        '
                                                                                                                                             '// '
                                                                                                                                             'Saving '
                                                                                                                                             'a '
                                                                                                                                             'notebook '
                                                                                                                                             'can '
                                                                                                                                             'replace '
                                                                                                                                             'its '
                                                                                                                                             'state '
                                                                                                                                             'with '
                                                                                                                                             'a '
                                                                                                                                             'cloned '
                                                                                                                                             'snapshot.\n'
                                                                                                                                             '        '
                                                                                                                                             '// '
                                                                                                                                             'Settle '
                                                                                                                                             'the '
                                                                                                                                             'admitted '
                                                                                                                                             'cell '
                                                                                                                                             'in '
                                                                                                                                             'that '
                                                                                                                                             'snapshot, '
                                                                                                                                             'not '
                                                                                                                                             'the '
                                                                                                                                             'old '
                                                                                                                                             'run '
                                                                                                                                             'object.\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'currentSource=chatConsoleState.cells.find(c=>c.id===sourceCell.id&&c.type!=="output");\n'
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'chatConsoleApplyEvaluationOutputToCurrentThread(currentSource, '
                                                                                                                                             'outputCell, '
                                                                                                                                             'variantIndex, '
                                                                                                                                             'saveMessage);\n'),
                                                                                                                                            (4829,
                                                                                                                                             4829,
                                                                                                                                             '',
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'navigationRun={};chatConsoleNavigationRuns.add(navigationRun);\n'
                                                                                                                                             '      '
                                                                                                                                             'try '
                                                                                                                                             '{\n'),
                                                                                                                                            (5031,
                                                                                                                                             5032,
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(cell?.type '
                                                                                                                                             '=== '
                                                                                                                                             '"ai" '
                                                                                                                                             '&& '
                                                                                                                                             'cell.status '
                                                                                                                                             '!== '
                                                                                                                                             '"running" '
                                                                                                                                             '&& '
                                                                                                                                             'cell.status '
                                                                                                                                             '!== '
                                                                                                                                             '"reconnecting") '
                                                                                                                                             'chatConsoleActiveAiRequests.delete(cell.id);\n',
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(cell?.type '
                                                                                                                                             '=== '
                                                                                                                                             '"ai") '
                                                                                                                                             '{\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'settledThread=chatConsoleState?.id===evaluationThreadId?chatConsoleState:chatConsoleThreadsApi()?.get?.(evaluationThreadId);\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'settledCell=settledThread?.cells?.find(c=>c.id===cell.id);\n'
                                                                                                                                             '        '
                                                                                                                                             "if(settledCell&&!['running','reconnecting'].includes(settledCell.status))chatConsoleActiveAiRequests.delete(cell.id);\n"
                                                                                                                                             '      '
                                                                                                                                             '}\n'),
                                                                                                                                            (5033,
                                                                                                                                             5033,
                                                                                                                                             '',
                                                                                                                                             '      '
                                                                                                                                             '} '
                                                                                                                                             'finally '
                                                                                                                                             '{chatConsoleNavigationRuns.delete(navigationRun);}\n'),
                                                                                                                                            (5398,
                                                                                                                                             5398,
                                                                                                                                             '',
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'workbookThread '
                                                                                                                                             '= '
                                                                                                                                             '{id:chatConsoleState?.id||""};\n'),
                                                                                                                                            (5400,
                                                                                                                                             5401,
                                                                                                                                             '          '
                                                                                                                                             'workbookImport(outputCell, '
                                                                                                                                             'part, '
                                                                                                                                             'snippet, '
                                                                                                                                             'chatConsoleState);\n',
                                                                                                                                             '          '
                                                                                                                                             'workbookImport(outputCell, '
                                                                                                                                             'part, '
                                                                                                                                             'snippet, '
                                                                                                                                             'workbookThread);\n')]}},
 'main_computer/web/applications/scripts/mcel-applications-shell.js': {'final': '548caf4d88729fa5e968a2d3b1ef0c3af11b9cdbbb89a7773bfa7ea60d14498d',
                                                                       'inputs': {'27a63d6f21cd29ba3f1c69048b15c2cfb9ed302d1ced50ca3601e2f2c78f54e5': [(90,
                                                                                                                                                        90,
                                                                                                                                                        '',
                                                                                                                                                        '  '
                                                                                                                                                        'let '
                                                                                                                                                        'committedHistoryKey '
                                                                                                                                                        '= '
                                                                                                                                                        'null;\n'
                                                                                                                                                        '  '
                                                                                                                                                        'let '
                                                                                                                                                        'recoveringHistory '
                                                                                                                                                        '= '
                                                                                                                                                        'false;\n'
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'rememberHistory() '
                                                                                                                                                        '{try '
                                                                                                                                                        '{committedHistoryKey=root.navigation?.currentEntry?.key||null;}catch(_){committedHistoryKey=null;}}\n'
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'refusedDeparture() '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        'status.textContent="Navigation '
                                                                                                                                                        'refused: '
                                                                                                                                                        'finish '
                                                                                                                                                        'pending '
                                                                                                                                                        'work '
                                                                                                                                                        'or '
                                                                                                                                                        'explicitly '
                                                                                                                                                        'confirm '
                                                                                                                                                        'leaving '
                                                                                                                                                        'the '
                                                                                                                                                        'current '
                                                                                                                                                        'application.";\n'
                                                                                                                                                        '    '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n'
                                                                                                                                                        '  '
                                                                                                                                                        '}\n'),
                                                                                                                                                       (147,
                                                                                                                                                        147,
                                                                                                                                                        '',
                                                                                                                                                        '      '
                                                                                                                                                        'rememberHistory();\n'),
                                                                                                                                                       (294,
                                                                                                                                                        295,
                                                                                                                                                        '      '
                                                                                                                                                        'finishStage(t,"presented",null);return '
                                                                                                                                                        'true;\n',
                                                                                                                                                        '      '
                                                                                                                                                        'rememberHistory();finishStage(t,"presented",null);return '
                                                                                                                                                        'true;\n'),
                                                                                                                                                       (373,
                                                                                                                                                        374,
                                                                                                                                                        '      '
                                                                                                                                                        'select(app.id, '
                                                                                                                                                        'true);\n',
                                                                                                                                                        '      '
                                                                                                                                                        'select(app.id, '
                                                                                                                                                        'true, '
                                                                                                                                                        'null, '
                                                                                                                                                        'event.isTrusted);\n'),
                                                                                                                                                       (400,
                                                                                                                                                        402,
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'select(id, '
                                                                                                                                                        'push, '
                                                                                                                                                        'task '
                                                                                                                                                        '= '
                                                                                                                                                        'null) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(viewTransitionBusy) '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n',
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'select(id, '
                                                                                                                                                        'push, '
                                                                                                                                                        'task '
                                                                                                                                                        '= '
                                                                                                                                                        'null, '
                                                                                                                                                        'userConsent '
                                                                                                                                                        '= '
                                                                                                                                                        'false) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(viewTransitionBusy '
                                                                                                                                                        '|| '
                                                                                                                                                        'recoveringHistory) '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n'),
                                                                                                                                                       (412,
                                                                                                                                                        413,
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(changed '
                                                                                                                                                        '&& '
                                                                                                                                                        '!resourceCoordinator.canLeave()) '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n',
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(changed '
                                                                                                                                                        '&& '
                                                                                                                                                        '!(userConsent '
                                                                                                                                                        '? '
                                                                                                                                                        'resourceCoordinator.canLeaveWithConsent() '
                                                                                                                                                        ': '
                                                                                                                                                        'resourceCoordinator.canLeave())) '
                                                                                                                                                        'return '
                                                                                                                                                        'refusedDeparture();\n'),
                                                                                                                                                       (454,
                                                                                                                                                        455,
                                                                                                                                                        '        '
                                                                                                                                                        'if '
                                                                                                                                                        '(!resourceCoordinator.canLeave()) '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n',
                                                                                                                                                        '        '
                                                                                                                                                        'if '
                                                                                                                                                        '(!(userConsent '
                                                                                                                                                        '? '
                                                                                                                                                        'resourceCoordinator.canLeaveWithConsent() '
                                                                                                                                                        ': '
                                                                                                                                                        'resourceCoordinator.canLeave())) '
                                                                                                                                                        'return '
                                                                                                                                                        'refusedDeparture();\n'),
                                                                                                                                                       (460,
                                                                                                                                                        460,
                                                                                                                                                        '',
                                                                                                                                                        '    '
                                                                                                                                                        'rememberHistory();\n'),
                                                                                                                                                       (473,
                                                                                                                                                        474,
                                                                                                                                                        '  '
                                                                                                                                                        'root.addEventListener("popstate", '
                                                                                                                                                        '() '
                                                                                                                                                        '=> '
                                                                                                                                                        'select(currentId(), '
                                                                                                                                                        'false));\n',
                                                                                                                                                        '  '
                                                                                                                                                        'root.addEventListener("popstate", '
                                                                                                                                                        '() '
                                                                                                                                                        '=> '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        '// '
                                                                                                                                                        'A '
                                                                                                                                                        'refused '
                                                                                                                                                        'traversal '
                                                                                                                                                        'has '
                                                                                                                                                        'already '
                                                                                                                                                        'moved '
                                                                                                                                                        'the '
                                                                                                                                                        'browser. '
                                                                                                                                                        'Return '
                                                                                                                                                        'to '
                                                                                                                                                        'the '
                                                                                                                                                        'last\n'
                                                                                                                                                        '    '
                                                                                                                                                        '// '
                                                                                                                                                        'accepted '
                                                                                                                                                        'entry '
                                                                                                                                                        'without '
                                                                                                                                                        'pushing/replacing '
                                                                                                                                                        'and '
                                                                                                                                                        'pruning '
                                                                                                                                                        'the '
                                                                                                                                                        'Forward '
                                                                                                                                                        'branch.\n'
                                                                                                                                                        '    '
                                                                                                                                                        'const '
                                                                                                                                                        'previous=committedHistoryKey;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if(recoveringHistory){if(previous&&root.navigation?.currentEntry?.key===previous)recoveringHistory=false;return;}\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if(select(currentId(), '
                                                                                                                                                        'false))return;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if(previous&&root.navigation?.currentEntry?.key!==previous&&typeof '
                                                                                                                                                        'root.navigation?.traverseTo==="function") '
                                                                                                                                                        '{\n'
                                                                                                                                                        '      '
                                                                                                                                                        'recoveringHistory=true;\n'
                                                                                                                                                        '      '
                                                                                                                                                        'try '
                                                                                                                                                        '{root.navigation.traverseTo(previous).finished.then(()=>{recoveringHistory=false;if(root.navigation?.currentEntry?.key!==previous)status.textContent="Navigation '
                                                                                                                                                        'restoration '
                                                                                                                                                        'uncertain; '
                                                                                                                                                        'address '
                                                                                                                                                        'may '
                                                                                                                                                        'not '
                                                                                                                                                        'match '
                                                                                                                                                        'the '
                                                                                                                                                        'retained '
                                                                                                                                                        'application.";},()=>{recoveringHistory=false;status.textContent="Navigation '
                                                                                                                                                        'restoration '
                                                                                                                                                        'uncertain; '
                                                                                                                                                        'address '
                                                                                                                                                        'may '
                                                                                                                                                        'not '
                                                                                                                                                        'match '
                                                                                                                                                        'the '
                                                                                                                                                        'retained '
                                                                                                                                                        'application.";});return;}catch(_) '
                                                                                                                                                        '{recoveringHistory=false;}\n'
                                                                                                                                                        '    '
                                                                                                                                                        '}\n'
                                                                                                                                                        '    '
                                                                                                                                                        'status.textContent="Navigation '
                                                                                                                                                        'restoration '
                                                                                                                                                        'uncertain; '
                                                                                                                                                        'address '
                                                                                                                                                        'may '
                                                                                                                                                        'not '
                                                                                                                                                        'match '
                                                                                                                                                        'the '
                                                                                                                                                        'retained '
                                                                                                                                                        'application.";\n'
                                                                                                                                                        '  '
                                                                                                                                                        '});\n'),
                                                                                                                                                       (483,
                                                                                                                                                        484,
                                                                                                                                                        '      '
                                                                                                                                                        'select(app.id, '
                                                                                                                                                        'true);\n',
                                                                                                                                                        '      '
                                                                                                                                                        'select(app.id, '
                                                                                                                                                        'true, '
                                                                                                                                                        'null, '
                                                                                                                                                        'event.isTrusted);\n'),
                                                                                                                                                       (560,
                                                                                                                                                        561,
                                                                                                                                                        '    '
                                                                                                                                                        'layoutAuthority: '
                                                                                                                                                        '"mcel.layout-tree.v1", '
                                                                                                                                                        'select, '
                                                                                                                                                        'getActive: '
                                                                                                                                                        '() '
                                                                                                                                                        '=> '
                                                                                                                                                        'active,\n',
                                                                                                                                                        '    '
                                                                                                                                                        'layoutAuthority: '
                                                                                                                                                        '"mcel.layout-tree.v1", '
                                                                                                                                                        'select:(id,push,task=null)=>select(id,push,task), '
                                                                                                                                                        'getActive: '
                                                                                                                                                        '() '
                                                                                                                                                        '=> '
                                                                                                                                                        'active,\n')]}},
 'main_computer/web/applications/scripts/mcel-onlyoffice-port.js': {'final': '7b82760696d46c82fcd797793261a14dd9290d0ad17d8c4c7e9fe2d40c6dc1e2',
                                                                    'inputs': {'e17feec5f221ab500ef9430a7faf63de9267f83a018489eddf1d9f499f11b06a': [(50,
                                                                                                                                                     51,
                                                                                                                                                     '  '
                                                                                                                                                     'function '
                                                                                                                                                     'create(getHost,getFile,{fetcher=global.fetch.bind(global),mount=mountEditor,onStatus=()=>{},onIdle=()=>{}}={}){\n',
                                                                                                                                                     '  '
                                                                                                                                                     'function '
                                                                                                                                                     'create(getHost,getFile,{fetcher=global.fetch.bind(global),mount=mountEditor,onStatus=()=>{},onIdle=()=>{},admitTransition=()=>true}={}){\n'),
                                                                                                                                                    (72,
                                                                                                                                                     72,
                                                                                                                                                     '',
                                                                                                                                                     '      '
                                                                                                                                                     "if(editor&&(!selectionPending||force)&&admitTransition('open')!==true)throw "
                                                                                                                                                     "Error('WORKBOOK_TRANSITION_REFUSED');\n"),
                                                                                                                                                    (148,
                                                                                                                                                     148,
                                                                                                                                                     '',
                                                                                                                                                     '    '
                                                                                                                                                     'function '
                                                                                                                                                     'beforeCollectionSelection(id){return '
                                                                                                                                                     "id!=='intent:select-workbook'||!editor||admitTransition()===true;}\n"
                                                                                                                                                     '    '
                                                                                                                                                     '// '
                                                                                                                                                     'The '
                                                                                                                                                     'external '
                                                                                                                                                     'DocsAPI '
                                                                                                                                                     'host '
                                                                                                                                                     'does '
                                                                                                                                                     'not '
                                                                                                                                                     'currently '
                                                                                                                                                     'provide '
                                                                                                                                                     'a '
                                                                                                                                                     'durable '
                                                                                                                                                     'clean\n'
                                                                                                                                                     '    '
                                                                                                                                                     '// '
                                                                                                                                                     'witness. '
                                                                                                                                                     'An '
                                                                                                                                                     'open '
                                                                                                                                                     'editor '
                                                                                                                                                     'is '
                                                                                                                                                     'UNKNOWN, '
                                                                                                                                                     'including '
                                                                                                                                                     'after '
                                                                                                                                                     'force-save '
                                                                                                                                                     'request.\n'
                                                                                                                                                     '    '
                                                                                                                                                     'function '
                                                                                                                                                     'navigationState(){return '
                                                                                                                                                     'Object.freeze({active:!!editor,pending:!!pending,busy,closed,selectionPending,workbook:active,editorToken});}\n'),
                                                                                                                                                    (149,
                                                                                                                                                     150,
                                                                                                                                                     '    '
                                                                                                                                                     'return '
                                                                                                                                                     'Object.freeze({authorize,invoke,closeDocument,invalidateOpen,isClosed:()=>closed,isBusy:()=>busy,takeWrittenPath:()=>{const '
                                                                                                                                                     "path=writtenPath;writtenPath='';return "
                                                                                                                                                     'path;}});\n',
                                                                                                                                                     '    '
                                                                                                                                                     'return '
                                                                                                                                                     'Object.freeze({authorize,invoke,beforeCollectionSelection,navigationState,closeDocument,invalidateOpen,isClosed:()=>closed,isBusy:()=>busy,takeWrittenPath:()=>{const '
                                                                                                                                                     "path=writtenPath;writtenPath='';return "
                                                                                                                                                     'path;}});\n')]}},
 'main_computer/web/applications/scripts/mcel-onlyoffice-programs.js': {'final': '0067a65018bdcc66e1467369713990d5752fcbcada1d470137d0be62d5639760',
                                                                        'inputs': {'d3116f6f289b7bab8016febc00f2de65e85aae65497c78da1c39dc3cdec49e62': [(17,
                                                                                                                                                         18,
                                                                                                                                                         'function '
                                                                                                                                                         'mount(region,notice,app){\n',
                                                                                                                                                         'function '
                                                                                                                                                         'mount(region,notice,app,navigation={}){\n'),
                                                                                                                                                        (20,
                                                                                                                                                         21,
                                                                                                                                                         'const '
                                                                                                                                                         "q=s=>panel.querySelector('[data-oo-'+s+']'),source=q('source'),language=q('language'),output=q('output'),preview=q('preview'),history=q('history');let "
                                                                                                                                                         "anchor=null,documentState=null,selection=null,proposal=null,worker=null,chat=null,chatContext=null,epoch=0,busy=false,chatKey='',deferredThread='',needsOpen=false;\n",
                                                                                                                                                         'const '
                                                                                                                                                         "q=s=>panel.querySelector('[data-oo-'+s+']'),source=q('source'),language=q('language'),output=q('output'),preview=q('preview'),history=q('history');let "
                                                                                                                                                         "anchor=null,documentState=null,selection=null,proposal=null,worker=null,chat=null,chatContext=null,epoch=0,busy=false,chatKey='',deferredThread='',needsOpen=false,chatLease=null,snippetHandler=null;\n"),
                                                                                                                                                        (25,
                                                                                                                                                         26,
                                                                                                                                                         'function '
                                                                                                                                                         "invalidate(){epoch++;deferredThread='';needsOpen=false;worker?.cancel();worker=null;anchor=null;documentState=null;selection=null;chatContext=null;clearProposal();source.value='';history.replaceChildren();q('target').textContent='No "
                                                                                                                                                         'cell '
                                                                                                                                                         "loaded';chat?.destroy?.();chat=null;chatKey='';chatHost.replaceChildren();}\n",
                                                                                                                                                         'function '
                                                                                                                                                         'currentBinding(a,e){return '
                                                                                                                                                         'e===epoch&&same(a,anchor)&&(!navigation.current||navigation.current(a));}\n'
                                                                                                                                                         'function '
                                                                                                                                                         'focusChat(){chatLease?.focus();}\n'
                                                                                                                                                         'function '
                                                                                                                                                         "destroyChat(){chatHost.removeEventListener('focusin',focusChat);if(snippetHandler&&global.MainComputerWorkbookImportSnippet===snippetHandler)delete "
                                                                                                                                                         'global.MainComputerWorkbookImportSnippet;snippetHandler=null;const '
                                                                                                                                                         "owned=chat;chat=null;chatLease=null;chatKey='';owned?.destroy?.();chatHost.replaceChildren();delete "
                                                                                                                                                         'chatHost.dataset.chatConsoleEmbeddedShell;}\n'
                                                                                                                                                         'function '
                                                                                                                                                         'releaseChat(){const '
                                                                                                                                                         'lease=chatLease;if(lease?.release())return;destroyChat();}\n'
                                                                                                                                                         'function '
                                                                                                                                                         'navigationState(){const '
                                                                                                                                                         'entry=selection&&documentState?.cells?.[key(selection.sheet,selection.cell)];return '
                                                                                                                                                         "{busy:busy||!!worker||!!deferredThread||!!chat?.navigationBusy?.(),draft:!!proposal||(!!selection&&(source.value!==(entry?.source||'')||language.value!==(entry?.language||'javascript')))};}\n"
                                                                                                                                                         'function '
                                                                                                                                                         "invalidate(){epoch++;deferredThread='';needsOpen=false;worker?.cancel();worker=null;anchor=null;documentState=null;selection=null;chatContext=null;clearProposal();source.value='';history.replaceChildren();q('target').textContent='No "
                                                                                                                                                         'cell '
                                                                                                                                                         "loaded';releaseChat();}\n"),
                                                                                                                                                        (36,
                                                                                                                                                         37,
                                                                                                                                                         'function '
                                                                                                                                                         'mountChat(){if(!anchor||!documentState||region.hidden)return;const '
                                                                                                                                                         "a=anchor,e=epoch;if(chat&&chatKey===a.editorToken)return;chat?.destroy?.();chat=null;chatKey='';chatHost.replaceChildren();const "
                                                                                                                                                         "store=global.MainComputerChatThreads;require(store&&global.MainComputerChatConsole,'CHAT_UNAVAILABLE');store.load();let "
                                                                                                                                                         'id=documentState.thread;if(id&&!store.get(id)){const '
                                                                                                                                                         "message=document.createElement('p');message.textContent='The "
                                                                                                                                                         'linked '
                                                                                                                                                         'conversation '
                                                                                                                                                         'is '
                                                                                                                                                         'not '
                                                                                                                                                         'available '
                                                                                                                                                         'in '
                                                                                                                                                         'this '
                                                                                                                                                         'browser '
                                                                                                                                                         "profile.';const "
                                                                                                                                                         "replace=document.createElement('button');replace.textContent='Link "
                                                                                                                                                         'a '
                                                                                                                                                         'new '
                                                                                                                                                         "conversation';replace.type='button';replace.onclick=()=>void "
                                                                                                                                                         'action(async()=>{await '
                                                                                                                                                         "saveDoc({...documentState,thread:''});mountChat();});chatHost.append(message,replace);return;}if(!id){id=store.create({title:'ONLYOFFICE "
                                                                                                                                                         '· '
                                                                                                                                                         "'+a.workbook,metadata:{origin_app:'onlyoffice'},makeActive:false})?.id||'';}chatKey=a.editorToken;chat=global.MainComputerChatConsole.mountEmbedded(chatHost,{embedId:'onlyoffice',activeApp:'onlyoffice',idPrefix:'onlyoffice-advanced-chat',classPrefix:'onlyoffice-advanced',title:'Advanced "
                                                                                                                                                         'Chat '
                                                                                                                                                         "Console',notebookId:'onlyoffice-advanced-chat-notebook',statusId:'onlyoffice-advanced-chat-status',threadTitle:'ONLYOFFICE "
                                                                                                                                                         '· '
                                                                                                                                                         "'+a.workbook,threadId:id,getEmbeddedContext:()=>e===epoch?{target_kind:'workbook',target_path:a.workbook,...(chatContext||{})}:null,setLinkedThreadId:(thread)=>{if(e!==epoch||!same(a,anchor)||thread===documentState?.thread)return;deferredThread=thread;if(!busy){deferredThread='';void "
                                                                                                                                                         'action(()=>saveDoc({...documentState,thread}));}},status:message=>{if(message)notice.textContent=message;}});}\n',
                                                                                                                                                         'function '
                                                                                                                                                         'mountChat(){if(!anchor||!documentState||region.hidden)return;const '
                                                                                                                                                         'a=anchor,e=epoch;if(chat&&chatKey===a.editorToken)return;releaseChat();const '
                                                                                                                                                         "store=global.MainComputerChatThreads;require(store&&global.MainComputerChatConsole,'CHAT_UNAVAILABLE');store.load();let "
                                                                                                                                                         'id=documentState.thread;if(id&&!store.get(id)){const '
                                                                                                                                                         "message=document.createElement('p');message.textContent='The "
                                                                                                                                                         'linked '
                                                                                                                                                         'conversation '
                                                                                                                                                         'is '
                                                                                                                                                         'not '
                                                                                                                                                         'available '
                                                                                                                                                         'in '
                                                                                                                                                         'this '
                                                                                                                                                         'browser '
                                                                                                                                                         "profile.';const "
                                                                                                                                                         "replace=document.createElement('button');replace.textContent='Link "
                                                                                                                                                         'a '
                                                                                                                                                         'new '
                                                                                                                                                         "conversation';replace.type='button';replace.onclick=()=>void "
                                                                                                                                                         'action(async()=>{await '
                                                                                                                                                         "saveDoc({...documentState,thread:''});mountChat();});chatHost.append(message,replace);return;}if(!id){id=store.create({title:'ONLYOFFICE "
                                                                                                                                                         '· '
                                                                                                                                                         "'+a.workbook,metadata:{origin_app:'onlyoffice'},makeActive:false})?.id||'';}chatKey=a.editorToken;bindSnippet(a,e);chat=global.MainComputerChatConsole.mountEmbedded(chatHost,{embedId:'onlyoffice',activeApp:'onlyoffice',idPrefix:'onlyoffice-advanced-chat',classPrefix:'onlyoffice-advanced',title:'Advanced "
                                                                                                                                                         'Chat '
                                                                                                                                                         "Console',notebookId:'onlyoffice-advanced-chat-notebook',statusId:'onlyoffice-advanced-chat-status',threadTitle:'ONLYOFFICE "
                                                                                                                                                         '· '
                                                                                                                                                         "'+a.workbook,threadId:id,getEmbeddedContext:()=>currentBinding(a,e)?{target_kind:'workbook',target_path:a.workbook,...(chatContext||{})}:null,setLinkedThreadId:(thread)=>{if(!currentBinding(a,e)||thread===documentState?.thread)return;deferredThread=thread;if(!busy){deferredThread='';void "
                                                                                                                                                         'action(()=>saveDoc({...documentState,thread}));}},status:message=>{if(currentBinding(a,e)&&message)notice.textContent=message;}});\n'
                                                                                                                                                         '  '
                                                                                                                                                         'if(!chat){destroyChat();return;}\n'
                                                                                                                                                         '  '
                                                                                                                                                         'const '
                                                                                                                                                         'parent=navigation.parent?.();\n'
                                                                                                                                                         '  '
                                                                                                                                                         'if(parent){\n'
                                                                                                                                                         '    '
                                                                                                                                                         'const '
                                                                                                                                                         'owned=chat;\n'
                                                                                                                                                         '    '
                                                                                                                                                         'try '
                                                                                                                                                         '{\n'
                                                                                                                                                         '      '
                                                                                                                                                         "chatLease=parent.admit('workbook-chat','chat-console',{\n"
                                                                                                                                                         '        '
                                                                                                                                                         "bindingId:'workbook-'+a.editorToken,\n"
                                                                                                                                                         '        '
                                                                                                                                                         'isCurrent:()=>chat===owned&&currentBinding(a,e)&&chatHost.isConnected,\n'
                                                                                                                                                         '        '
                                                                                                                                                         'isDirty:()=>owned.navigationBusy?.()!==false,\n'
                                                                                                                                                         '        '
                                                                                                                                                         'authorize:()=>false, '
                                                                                                                                                         '// '
                                                                                                                                                         'workbook '
                                                                                                                                                         'operations '
                                                                                                                                                         'retain '
                                                                                                                                                         'their '
                                                                                                                                                         'capability '
                                                                                                                                                         'port\n'
                                                                                                                                                         '        '
                                                                                                                                                         "deliver:()=>({status:'refused',effect:'none'}),\n"
                                                                                                                                                         '        '
                                                                                                                                                         'dispose:()=>{if(chat===owned)destroyChat();else '
                                                                                                                                                         'owned.destroy();}\n'
                                                                                                                                                         '      '
                                                                                                                                                         '});\n'
                                                                                                                                                         '      '
                                                                                                                                                         "chatHost.addEventListener('focusin',focusChat);\n"
                                                                                                                                                         '    '
                                                                                                                                                         '}catch(error){destroyChat();throw '
                                                                                                                                                         "Error('WORKBOOK_CHAT_ENROLLMENT_REFUSED: "
                                                                                                                                                         "'+error.message);}\n"
                                                                                                                                                         '  '
                                                                                                                                                         '}\n'
                                                                                                                                                         '}\n'),
                                                                                                                                                        (46,
                                                                                                                                                         48,
                                                                                                                                                         'global.MainComputerWorkbookImportSnippet=(cell,part,snippet,thread)=>{void '
                                                                                                                                                         'action(async()=>{const '
                                                                                                                                                         "lang=({js:'javascript',py:'python',bas:'basic'})[snippet.language||snippet.kind]||String(snippet.language||snippet.kind||'').toLowerCase();require(languages.includes(lang),'UNSUPPORTED_SNIPPET_LANGUAGE');await "
                                                                                                                                                         "loadSelection();source.value=String(snippet.content||'');language.value=lang;await "
                                                                                                                                                         "saveDefinition({language:lang,source:source.value,thread:String(thread?.id||'').slice(0,256),snippet:String(snippet.id||part?.id||cell?.id||'').slice(0,256)});});};\n"
                                                                                                                                                         'return '
                                                                                                                                                         '{invalidate,opened};}\n',
                                                                                                                                                         'function '
                                                                                                                                                         'bindSnippet(a,e){\n'
                                                                                                                                                         '  '
                                                                                                                                                         'const '
                                                                                                                                                         'admitted=thread=>currentBinding(a,e)&&(!navigation.parent?.()||chatLease?.isLive())&&documentState?.thread===thread?.id;\n'
                                                                                                                                                         '  '
                                                                                                                                                         'snippetHandler=(cell,part,snippet,thread)=>{\n'
                                                                                                                                                         '    '
                                                                                                                                                         'if(!admitted(thread))return '
                                                                                                                                                         'false;\n'
                                                                                                                                                         '    '
                                                                                                                                                         'void '
                                                                                                                                                         "action(async()=>{require(admitted(thread),'WORKBOOK_CHAT_BINDING_STALE');const "
                                                                                                                                                         "lang=({js:'javascript',py:'python',bas:'basic'})[snippet.language||snippet.kind]||String(snippet.language||snippet.kind||'').toLowerCase();require(languages.includes(lang),'UNSUPPORTED_SNIPPET_LANGUAGE');await "
                                                                                                                                                         "loadSelection();require(admitted(thread),'WORKBOOK_CHAT_BINDING_STALE');source.value=String(snippet.content||'');language.value=lang;await "
                                                                                                                                                         "saveDefinition({language:lang,source:source.value,thread:String(thread?.id||'').slice(0,256),snippet:String(snippet.id||part?.id||cell?.id||'').slice(0,256)});});return "
                                                                                                                                                         'true;\n'
                                                                                                                                                         '  '
                                                                                                                                                         '};global.MainComputerWorkbookImportSnippet=snippetHandler;\n'
                                                                                                                                                         '}\n'
                                                                                                                                                         'return '
                                                                                                                                                         '{invalidate,opened,navigationState,navigationReport:()=>({child:chatLease?{...chatLease.lease,live:chatLease.isLive()}:null})};}\n')]}},
 'main_computer/web/applications/scripts/mcel-onlyoffice-workspace.js': {'final': 'b4fe639c71e8f07bc091375ca09fe54e7d4875006b2a6c2eda590cd1e7cf2f5a',
                                                                         'inputs': {'445572c2a826f3cf3ff8d4b619b7bc344b3d2cedc6e665195d4b0c2ecbe53017': [(12,
                                                                                                                                                          13,
                                                                                                                                                          '  '
                                                                                                                                                          'function '
                                                                                                                                                          'mount(root,importWorkbook,app){\n',
                                                                                                                                                          '  '
                                                                                                                                                          'function '
                                                                                                                                                          'mount(root,importWorkbook,app,navigation={}){\n'),
                                                                                                                                                         (43,
                                                                                                                                                          44,
                                                                                                                                                          '    '
                                                                                                                                                          'const '
                                                                                                                                                          'programs=global.McelOnlyOfficePrograms.mount(advanced,notice,app);\n',
                                                                                                                                                          '    '
                                                                                                                                                          'const '
                                                                                                                                                          'programs=global.McelOnlyOfficePrograms.mount(advanced,notice,app,navigation);\n')]}},
 'main_computer/web/applications/scripts/mcel-resource-navigation.js': {'final': 'c89d45a0cfe5ce44cc6fa356944aa4fbb4abc2ea5a5959f287548408f295d065',
                                                                        'inputs': {'9e9002994cca2ed7ed91b17eedfc2da3aaf4ce5dbdbe817c29ba95f2796541f4': [(79,
                                                                                                                                                         80,
                                                                                                                                                         '      '
                                                                                                                                                         'return '
                                                                                                                                                         'Object.freeze({bindingId:a.bindingId,isCurrent:a.isCurrent,isDirty:a.isDirty,authorize:a.authorize,deliver:a.deliver,dispose:a.dispose,reconcile:typeof '
                                                                                                                                                         'a.reconcile==="function"?a.reconcile:null,describeAddress:typeof '
                                                                                                                                                         'a.describeAddress==="function"?a.describeAddress:null});\n',
                                                                                                                                                         '      '
                                                                                                                                                         'return '
                                                                                                                                                         'Object.freeze({bindingId:a.bindingId,isCurrent:a.isCurrent,isDirty:a.isDirty,authorize:a.authorize,deliver:a.deliver,dispose:a.dispose,confirmLeave:typeof '
                                                                                                                                                         'a.confirmLeave==="function"?a.confirmLeave:null,reconcile:typeof '
                                                                                                                                                         'a.reconcile==="function"?a.reconcile:null,describeAddress:typeof '
                                                                                                                                                         'a.describeAddress==="function"?a.describeAddress:null});\n'),
                                                                                                                                                        (123,
                                                                                                                                                         123,
                                                                                                                                                         '',
                                                                                                                                                         '    '
                                                                                                                                                         '}\n'
                                                                                                                                                         '    '
                                                                                                                                                         '// '
                                                                                                                                                         'Release '
                                                                                                                                                         'describes '
                                                                                                                                                         'an '
                                                                                                                                                         'already-ending '
                                                                                                                                                         'host '
                                                                                                                                                         'lifetime, '
                                                                                                                                                         'not '
                                                                                                                                                         'permission '
                                                                                                                                                         'to\n'
                                                                                                                                                         '    '
                                                                                                                                                         '// '
                                                                                                                                                         'discard '
                                                                                                                                                         'a '
                                                                                                                                                         'running '
                                                                                                                                                         'workspace. '
                                                                                                                                                         'An '
                                                                                                                                                         'obsolete '
                                                                                                                                                         'lease '
                                                                                                                                                         'cannot '
                                                                                                                                                         'release '
                                                                                                                                                         'its '
                                                                                                                                                         'successor.\n'
                                                                                                                                                         '    '
                                                                                                                                                         'function '
                                                                                                                                                         'release(h) '
                                                                                                                                                         '{\n'
                                                                                                                                                         '      '
                                                                                                                                                         'const '
                                                                                                                                                         'n=from(h);if(!n||n.lease!==h||nodes.get(n.id)!==n||n.retired||mutating)return '
                                                                                                                                                         'false;\n'
                                                                                                                                                         '      '
                                                                                                                                                         'mutating=true;try '
                                                                                                                                                         '{retire(n);return '
                                                                                                                                                         'true;} '
                                                                                                                                                         'finally '
                                                                                                                                                         '{mutating=false;}\n'
                                                                                                                                                         '    '
                                                                                                                                                         '}\n'
                                                                                                                                                         '    '
                                                                                                                                                         'function '
                                                                                                                                                         'canLeaveWithConsent() '
                                                                                                                                                         '{\n'
                                                                                                                                                         '      '
                                                                                                                                                         'if(checking)return '
                                                                                                                                                         'false;prune();if(mutating)return '
                                                                                                                                                         'false;if(!root||safeToDiscard(root))return '
                                                                                                                                                         'true;\n'
                                                                                                                                                         '      '
                                                                                                                                                         'const '
                                                                                                                                                         'n=root,h=n.lease;\n'
                                                                                                                                                         '      '
                                                                                                                                                         '// '
                                                                                                                                                         'Only '
                                                                                                                                                         'the '
                                                                                                                                                         "root's "
                                                                                                                                                         'own '
                                                                                                                                                         'unknown/dirty '
                                                                                                                                                         'state '
                                                                                                                                                         'is '
                                                                                                                                                         'eligible '
                                                                                                                                                         'for '
                                                                                                                                                         'explicit\n'
                                                                                                                                                         '      '
                                                                                                                                                         '// '
                                                                                                                                                         'consent. '
                                                                                                                                                         'No '
                                                                                                                                                         'confirmation '
                                                                                                                                                         'can '
                                                                                                                                                         'override '
                                                                                                                                                         'a '
                                                                                                                                                         'busy/dirty '
                                                                                                                                                         'descendant.\n'
                                                                                                                                                         '      '
                                                                                                                                                         'if(n.busy||!descendants(n).slice(1).every(safeToDiscard)||!n.adapter.confirmLeave)return '
                                                                                                                                                         'false;\n'
                                                                                                                                                         '      '
                                                                                                                                                         'checking=true;\n'
                                                                                                                                                         '      '
                                                                                                                                                         'try '
                                                                                                                                                         '{return '
                                                                                                                                                         'n.adapter.confirmLeave()===true&&live(h)===n&&!n.busy&&descendants(n).slice(1).every(safeToDiscard);}\n'
                                                                                                                                                         '      '
                                                                                                                                                         'catch(_){return '
                                                                                                                                                         'false;}finally{checking=false;}\n'),
                                                                                                                                                        (292,
                                                                                                                                                         293,
                                                                                                                                                         '        '
                                                                                                                                                         'close:()=>close(h),rebind:adapter=>rebind(h,adapter),grant:(source,req)=>grant(h,source,req),revoke:id=>revoke(h,id),\n',
                                                                                                                                                         '        '
                                                                                                                                                         'close:()=>close(h),release:()=>release(h),rebind:adapter=>rebind(h,adapter),grant:(source,req)=>grant(h,source,req),revoke:id=>revoke(h,id),\n'),
                                                                                                                                                        (295,
                                                                                                                                                         296,
                                                                                                                                                         '    '
                                                                                                                                                         'return '
                                                                                                                                                         'Object.freeze({resolve,reserveActivation,planRestore,attachRoot,prune,invalidateRoot,canLeave:()=>{prune();return '
                                                                                                                                                         '!mutating&&(!root||safeToDiscard(root));}});\n',
                                                                                                                                                         '    '
                                                                                                                                                         'return '
                                                                                                                                                         'Object.freeze({resolve,reserveActivation,planRestore,attachRoot,prune,invalidateRoot,canLeaveWithConsent,canLeave:()=>{prune();return '
                                                                                                                                                         '!mutating&&(!root||safeToDiscard(root));}});\n')]}},
 'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js': {'final': '113f87930472a5f36622a944b79ceb4c7e7836d1934e862628d9312d66499ecd',
                                                                                 'inputs': {'96935bc0a5af3f6f0f151b0498f3d4ceb3b227813c2b096a5f10ef7fc062f110': [(1606,
                                                                                                                                                                  1606,
                                                                                                                                                                  '',
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(priorSelection!==selected '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'typeof '
                                                                                                                                                                  'port.beforeCollectionSelection==="function" '
                                                                                                                                                                  '&&\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'port.beforeCollectionSelection(id,selected,priorSelection)!==true)\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'fail("collection-transition-refused");\n')]}},
 'tests/test_mcel_mount_acceptance.py': {'final': 'aae8e9a3b1ff7847dc54014225a49b0a7b7d71cfc025fc130b62c06addc7b427',
                                         'inputs': {'1184160cf046db79cce30b75b908efee1c7b0f39cd0e671a25771a9b9646f87a': [(29,
                                                                                                                          30,
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          'sum(n '
                                                                                                                          'for '
                                                                                                                          '_,n,_ '
                                                                                                                          'in '
                                                                                                                          'gate.GROUPS) '
                                                                                                                          '== '
                                                                                                                          '129\n',
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          'sum(n '
                                                                                                                          'for '
                                                                                                                          '_,n,_ '
                                                                                                                          'in '
                                                                                                                          'gate.GROUPS) '
                                                                                                                          '== '
                                                                                                                          '133\n'),
                                                                                                                         (63,
                                                                                                                          64,
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          "result['testTotals']['passed']==129\n",
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          "result['testTotals']['passed']==133\n")]}},
 'tools/mcel_mount_acceptance.py': {'final': '7c879274659ae1edd24ac9108db03c8a1147f757a370c41123f139607044de00',
                                    'inputs': {'1bcf0a664c449c659c418b1c8ad976dbcae0a848c503590c30b99e08777d3099': [(29,
                                                                                                                     29,
                                                                                                                     '',
                                                                                                                     '    '
                                                                                                                     "('nested-navigation-enrollment', "
                                                                                                                     '4, '
                                                                                                                     "('test_mcel_nested_navigation_enrollment',)),\n")]}}}

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def prepare(root):
    pending = {}
    for rel, stage in STAGES.items():
        path = root / rel
        if not path.exists() and rel in OPTIONAL:
            print("MCA12H3 E1B NESTED OPTIONAL_NOT_INSTALLED", rel)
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
    print(f"MCA12H3 E1B NESTED preflight PASS files_to_change={len(pending)}")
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
    print("MCA12H3 E1B NESTED APPLIED")
    return len(pending)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    apply(ROOT, parser.parse_args().check)
