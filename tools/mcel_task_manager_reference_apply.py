"""Guarded E2-TM reference navigation migration; requires accepted E1c gate baseline.
No deployment or network access. Check all known source fingerprints before editing.
"""
from pathlib import Path
import argparse
import hashlib
import os
import tempfile
ROOT=Path(__file__).resolve().parents[1]
OPTIONAL = set()
STAGES = {'main_computer/mcel_semantic_other_apps_host.py': {'final': '4bacac67f7d841b0a0c679c6ad3e95f99a5f20ebc33c4e0c731aa0d2ff4f3d9a',
                                                    'inputs': {'5511d1aebd7814075e15ac8308d5d8de65b5b639089c761e4d23497fb829223c': [(88,
                                                                                                                                     88,
                                                                                                                                     '',
                                                                                                                                     '    '
                                                                                                                                     'if '
                                                                                                                                     'name '
                                                                                                                                     '== '
                                                                                                                                     '"task-manager":\n'
                                                                                                                                     '        '
                                                                                                                                     '# '
                                                                                                                                     'Contract/IR '
                                                                                                                                     'drift '
                                                                                                                                     'is '
                                                                                                                                     'an '
                                                                                                                                     'authoring '
                                                                                                                                     'failure, '
                                                                                                                                     'not '
                                                                                                                                     'a '
                                                                                                                                     'second '
                                                                                                                                     'runtime '
                                                                                                                                     'map.\n'
                                                                                                                                     '        '
                                                                                                                                     'route_views '
                                                                                                                                     '= '
                                                                                                                                     'task_manager_navigation_routes()\n'
                                                                                                                                     '        '
                                                                                                                                     'view_intent '
                                                                                                                                     '= '
                                                                                                                                     'intents["intent:switch-view"]\n'
                                                                                                                                     '        '
                                                                                                                                     'view_state '
                                                                                                                                     '= '
                                                                                                                                     'next(s '
                                                                                                                                     'for '
                                                                                                                                     's '
                                                                                                                                     'in '
                                                                                                                                     'ir["states"] '
                                                                                                                                     'if '
                                                                                                                                     's["id"] '
                                                                                                                                     '== '
                                                                                                                                     '"state:view")\n'
                                                                                                                                     '        '
                                                                                                                                     'if '
                                                                                                                                     '(list(route_views) '
                                                                                                                                     '!= '
                                                                                                                                     'view_intent["input"][0]["schema"]["enum"] '
                                                                                                                                     'or\n'
                                                                                                                                     '                '
                                                                                                                                     'list(route_views) '
                                                                                                                                     '!= '
                                                                                                                                     'view_state["schema"]["enum"] '
                                                                                                                                     'or\n'
                                                                                                                                     '                '
                                                                                                                                     'view_state["initial"] '
                                                                                                                                     '!= '
                                                                                                                                     'next(iter(route_views))):\n'
                                                                                                                                     '            '
                                                                                                                                     'raise '
                                                                                                                                     'CandidateHostError("Task '
                                                                                                                                     'Manager '
                                                                                                                                     'addressable '
                                                                                                                                     'view '
                                                                                                                                     'declaration '
                                                                                                                                     'mismatch")\n'),
                                                                                                                                    (161,
                                                                                                                                     161,
                                                                                                                                     '',
                                                                                                                                     ' '
                                                                                                                                     'const '
                                                                                                                                     'initialView={initial_view_payload};\n'),
                                                                                                                                    (164,
                                                                                                                                     164,
                                                                                                                                     '',
                                                                                                                                     '    '
                                                                                                                                     'initialNavigationPath:{json.dumps(routes.get(initial_view) '
                                                                                                                                     'if '
                                                                                                                                     'promoted '
                                                                                                                                     'and '
                                                                                                                                     'initial_view '
                                                                                                                                     'else '
                                                                                                                                     'None)},\n'),
                                                                                                                                    (167,
                                                                                                                                     169,
                                                                                                                                     ' '
                                                                                                                                     'const '
                                                                                                                                     'initialView={initial_view_payload};\n'
                                                                                                                                     ' '
                                                                                                                                     'if(initialView '
                                                                                                                                     '&& '
                                                                                                                                     'initialView!=="server-processes") '
                                                                                                                                     'app.execute("intent:switch-view",{{choice:initialView}}).catch(e=>{{status.dataset.error="true";status.textContent="Initial '
                                                                                                                                     'view '
                                                                                                                                     'refused: '
                                                                                                                                     '"+String(e?.message||e);}});\n',
                                                                                                                                     ' '
                                                                                                                                     'if(!{str(promoted).lower()} '
                                                                                                                                     '&& '
                                                                                                                                     'initialView '
                                                                                                                                     '&& '
                                                                                                                                     'initialView!=="server-processes") '
                                                                                                                                     'app.execute("intent:switch-view",{{choice:initialView}}).catch(e=>{{status.dataset.error="true";status.textContent="Initial '
                                                                                                                                     'view '
                                                                                                                                     'refused: '
                                                                                                                                     '"+String(e?.message||e);}});\n')]}},
 'main_computer/web/applications/scripts/dom-bindings/navigation.js': {'final': 'b1601398b1572b06c95a60d1fd3abacb73c741eccfd487e2cb3275c73de65ba1',
                                                                       'inputs': {'dc89d7429d1d3c6f67b96912ea16a488efcebee1d31646dd563fc9be7b20e132': [(78,
                                                                                                                                                        99,
                                                                                                                                                        '    '
                                                                                                                                                        '}\n'
                                                                                                                                                        '\n'
                                                                                                                                                        '    '
                                                                                                                                                        'function '
                                                                                                                                                        'normalizedTaskNotebookTab(tabName) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '      '
                                                                                                                                                        'return '
                                                                                                                                                        'tabName '
                                                                                                                                                        '=== '
                                                                                                                                                        '"connections"\n'
                                                                                                                                                        '        '
                                                                                                                                                        '? '
                                                                                                                                                        '"connections"\n'
                                                                                                                                                        '        '
                                                                                                                                                        ': '
                                                                                                                                                        'tabName '
                                                                                                                                                        '=== '
                                                                                                                                                        '"all-processes"\n'
                                                                                                                                                        '          '
                                                                                                                                                        '? '
                                                                                                                                                        '"all-processes"\n'
                                                                                                                                                        '          '
                                                                                                                                                        ': '
                                                                                                                                                        'tabName '
                                                                                                                                                        '=== '
                                                                                                                                                        '"hardware"\n'
                                                                                                                                                        '            '
                                                                                                                                                        '? '
                                                                                                                                                        '"hardware"\n'
                                                                                                                                                        '            '
                                                                                                                                                        ': '
                                                                                                                                                        '"server-processes";\n'
                                                                                                                                                        '    '
                                                                                                                                                        '}\n'
                                                                                                                                                        '\n'
                                                                                                                                                        '    '
                                                                                                                                                        'function '
                                                                                                                                                        'taskNotebookTabFromPath(pathname '
                                                                                                                                                        '= '
                                                                                                                                                        'window.location.pathname) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '      '
                                                                                                                                                        'const '
                                                                                                                                                        'cleaned '
                                                                                                                                                        '= '
                                                                                                                                                        'String(pathname '
                                                                                                                                                        '|| '
                                                                                                                                                        '"").replace(/\\/+$/, '
                                                                                                                                                        '"") '
                                                                                                                                                        '|| '
                                                                                                                                                        '"/";\n'
                                                                                                                                                        '      '
                                                                                                                                                        'const '
                                                                                                                                                        'parts '
                                                                                                                                                        '= '
                                                                                                                                                        'cleaned.split("/").filter(Boolean);\n'
                                                                                                                                                        '      '
                                                                                                                                                        'if '
                                                                                                                                                        '(parts.length '
                                                                                                                                                        '< '
                                                                                                                                                        '3 '
                                                                                                                                                        '|| '
                                                                                                                                                        'parts[1] '
                                                                                                                                                        '!== '
                                                                                                                                                        '"task-manager") '
                                                                                                                                                        'return '
                                                                                                                                                        '"server-processes";\n'
                                                                                                                                                        '      '
                                                                                                                                                        'return '
                                                                                                                                                        'normalizedTaskNotebookTab(parts[2]);\n'
                                                                                                                                                        '    '
                                                                                                                                                        '}\n'
                                                                                                                                                        '\n'
                                                                                                                                                        '    '
                                                                                                                                                        'function '
                                                                                                                                                        'taskManagerTabPath(tabName) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '      '
                                                                                                                                                        'return '
                                                                                                                                                        '`/applications/task-manager/${normalizedTaskNotebookTab(tabName)}`;\n',
                                                                                                                                                        '')]}},
 'main_computer/web/applications/scripts/mcel-applications-shell.js': {'final': '076f99c15def1789363fb31c85f3c5f3b5e3302ca2554af96c637a1e9be932fb',
                                                                       'inputs': {'548caf4d88729fa5e968a2d3b1ef0c3af11b9cdbbb89a7773bfa7ea60d14498d': [(178,
                                                                                                                                                        186,
                                                                                                                                                        '  '
                                                                                                                                                        '}\n'
                                                                                                                                                        '  '
                                                                                                                                                        'function '
                                                                                                                                                        'navigateView(child, '
                                                                                                                                                        'path) '
                                                                                                                                                        '{\n'
                                                                                                                                                        '    '
                                                                                                                                                        '// '
                                                                                                                                                        'Legacy '
                                                                                                                                                        'view-only '
                                                                                                                                                        'compatibility '
                                                                                                                                                        'adapter; '
                                                                                                                                                        'canonical '
                                                                                                                                                        'controls '
                                                                                                                                                        'use '
                                                                                                                                                        'the\n'
                                                                                                                                                        '    '
                                                                                                                                                        '// '
                                                                                                                                                        'registration-bound '
                                                                                                                                                        'method, '
                                                                                                                                                        'which '
                                                                                                                                                        'rejects '
                                                                                                                                                        'stale '
                                                                                                                                                        'handles '
                                                                                                                                                        'after '
                                                                                                                                                        'remount.\n'
                                                                                                                                                        '    '
                                                                                                                                                        'const '
                                                                                                                                                        'receiver '
                                                                                                                                                        '= '
                                                                                                                                                        'liveReceiver();\n'
                                                                                                                                                        '    '
                                                                                                                                                        'if '
                                                                                                                                                        '(!receiver '
                                                                                                                                                        '|| '
                                                                                                                                                        'receiver.child '
                                                                                                                                                        '!== '
                                                                                                                                                        'child) '
                                                                                                                                                        'return '
                                                                                                                                                        'false;\n'
                                                                                                                                                        '    '
                                                                                                                                                        'return '
                                                                                                                                                        'requestNavigation(receiver, '
                                                                                                                                                        '{schema:viewProtocol.requestSchema, '
                                                                                                                                                        'operation:viewProtocol.operation,\n'
                                                                                                                                                        '      '
                                                                                                                                                        'appId:active, '
                                                                                                                                                        'path}).status '
                                                                                                                                                        '=== '
                                                                                                                                                        '"completed";\n',
                                                                                                                                                        ''),
                                                                                                                                                       (581,
                                                                                                                                                        582,
                                                                                                                                                        '    '
                                                                                                                                                        'routePreview, '
                                                                                                                                                        'canonicalPromoted, '
                                                                                                                                                        'registerViewNavigation, '
                                                                                                                                                        'navigateView,\n',
                                                                                                                                                        '    '
                                                                                                                                                        'routePreview, '
                                                                                                                                                        'canonicalPromoted, '
                                                                                                                                                        'registerViewNavigation,\n')]}},
 'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js': {'final': '4352cfdc4cd6263011b36560b6ff30507c96e3a7ea22f2a7a3662b93bdad98e0',
                                                                                 'inputs': {'113f87930472a5f36622a944b79ceb4c7e7836d1934e862628d9312d66499ecd': [(1048,
                                                                                                                                                                  1048,
                                                                                                                                                                  '',
                                                                                                                                                                  '    '
                                                                                                                                                                  'let '
                                                                                                                                                                  'addressableView=null;\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  'const '
                                                                                                                                                                  'addressRoutes=options.navigationRoutes==null?null:Object.freeze({...options.navigationRoutes});\n'),
                                                                                                                                                                 (1052,
                                                                                                                                                                  1053,
                                                                                                                                                                  '          '
                                                                                                                                                                  'if(typeof '
                                                                                                                                                                  'shell?.navigateView==="function" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'typeof '
                                                                                                                                                                  'shell?.registerViewNavigation==="function")return '
                                                                                                                                                                  'shell;\n',
                                                                                                                                                                  '          '
                                                                                                                                                                  'if(shell)return '
                                                                                                                                                                  'shell; '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Present '
                                                                                                                                                                  'but '
                                                                                                                                                                  'incompatible '
                                                                                                                                                                  'shell '
                                                                                                                                                                  'must '
                                                                                                                                                                  'refuse, '
                                                                                                                                                                  'never '
                                                                                                                                                                  'become '
                                                                                                                                                                  'standalone.\n'),
                                                                                                                                                                 (1096,
                                                                                                                                                                  1096,
                                                                                                                                                                  '',
                                                                                                                                                                  '    '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Addressable '
                                                                                                                                                                  'views '
                                                                                                                                                                  'have '
                                                                                                                                                                  'one '
                                                                                                                                                                  'complete '
                                                                                                                                                                  'route '
                                                                                                                                                                  'table. '
                                                                                                                                                                  'Validate '
                                                                                                                                                                  'the '
                                                                                                                                                                  "host's\n"
                                                                                                                                                                  '    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'projection '
                                                                                                                                                                  'against '
                                                                                                                                                                  'semantic '
                                                                                                                                                                  'source '
                                                                                                                                                                  'before '
                                                                                                                                                                  'rendering '
                                                                                                                                                                  'or '
                                                                                                                                                                  'installing '
                                                                                                                                                                  'a\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'receiver. '
                                                                                                                                                                  'Restoration '
                                                                                                                                                                  'initializes '
                                                                                                                                                                  'renderer '
                                                                                                                                                                  'state, '
                                                                                                                                                                  'not '
                                                                                                                                                                  'a '
                                                                                                                                                                  'navigation '
                                                                                                                                                                  'command.\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  'if(addressRoutes){\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'candidates=[...c.intents.values()].filter(i=>i.viewTransition&&i.input?.length===1&&Array.isArray(i.input[0].schema?.enum));\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'assert(candidates.length===1,"addressable-view-intent-ambiguous");\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'intent=candidates[0], '
                                                                                                                                                                  'parameter=intent.input[0], '
                                                                                                                                                                  'values=parameter.schema.enum;\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'assert(Object.keys(addressRoutes).length===values.length '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'values.every(v=>own(addressRoutes,v)&&\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'typeof '
                                                                                                                                                                  'addressRoutes[v]==="string"&&/^\\/(?!\\/)[A-Za-z0-9/_-]+$/.test(addressRoutes[v]))&&\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'new '
                                                                                                                                                                  'Set(Object.values(addressRoutes)).size===values.length,"addressable-view-routes-invalid");\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'stateId=ref(intent.viewTransition.target);\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'assert(c.states.get(stateId)?.authority==="renderer-local"&&values.includes(state.get(stateId)),"addressable-view-default-invalid");\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'addressableView={intent,parameter,stateId,initial:state.get(stateId),routes:addressRoutes,navigate:null};\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'if(options.initialNavigationPath!=null){\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'const '
                                                                                                                                                                  'value=values.find(v=>addressRoutes[v]===options.initialNavigationPath);\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'assert(value!==undefined,"initial-navigation-path-not-declared");\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'state.set(stateId,clone(value));\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  '}\n'),
                                                                                                                                                                 (1475,
                                                                                                                                                                  1475,
                                                                                                                                                                  '',
                                                                                                                                                                  '    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'An '
                                                                                                                                                                  'addressable '
                                                                                                                                                                  'view '
                                                                                                                                                                  'is '
                                                                                                                                                                  'not '
                                                                                                                                                                  'a '
                                                                                                                                                                  'resource '
                                                                                                                                                                  'or '
                                                                                                                                                                  'identity '
                                                                                                                                                                  'change. '
                                                                                                                                                                  'Distinguish\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'read '
                                                                                                                                                                  'freshness/dispatch '
                                                                                                                                                                  'admission '
                                                                                                                                                                  'from '
                                                                                                                                                                  'already-attempted '
                                                                                                                                                                  'effects.\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  'let '
                                                                                                                                                                  'viewNavigationEpoch=0;\n'),
                                                                                                                                                                 (1483,
                                                                                                                                                                  1484,
                                                                                                                                                                  '    '
                                                                                                                                                                  'const '
                                                                                                                                                                  'notebookReadPending=id=>notebookReadRuns.get(id)?.context===identityContextEpoch;\n',
                                                                                                                                                                  '    '
                                                                                                                                                                  'const '
                                                                                                                                                                  'notebookReadPending=id=>{const '
                                                                                                                                                                  'run=notebookReadRuns.get(id);return '
                                                                                                                                                                  'run?.context===identityContextEpoch&&run?.view===viewNavigationEpoch;};\n'),
                                                                                                                                                                 (1561,
                                                                                                                                                                  1561,
                                                                                                                                                                  '',
                                                                                                                                                                  '    '
                                                                                                                                                                  'function '
                                                                                                                                                                  'assertIntentAvailable(intent){\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'id=intent.id;\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'controls=[...c.nodes.values()].filter(n=>ref(n.intent)===id);\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'if(controls.length '
                                                                                                                                                                  '&& '
                                                                                                                                                                  '!controls.some(n=>applicable(n) '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'enabled(n)))\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'fail("operational-condition-not-satisfied");\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'if(!operationActionDispatchAllowed(id))fail("operational-condition-not-satisfied");\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  'function '
                                                                                                                                                                  'applyViewTransition(intent,value,shadowRevision=null){\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'const '
                                                                                                                                                                  'stateId=ref(intent.viewTransition.target);\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'assert(c.states.get(stateId)?.authority==="renderer-local","invalid-view-transition");\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'if(read(stateId)!==value){\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'if(addressableView?.intent===intent)++viewNavigationEpoch;\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'else '
                                                                                                                                                                  '++identityContextEpoch;\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'state.set(stateId,clone(value));\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'for(const '
                                                                                                                                                                  'control '
                                                                                                                                                                  'of '
                                                                                                                                                                  'c.nodes.values())if(control.nodeKind==="control" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'ref(control.intent)===intent.id)\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'for(const '
                                                                                                                                                                  'item '
                                                                                                                                                                  'of '
                                                                                                                                                                  'control.resetOutputs||[])state.set(ref(item.state),item.value);\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'notify(shadowRevision);\n'
                                                                                                                                                                  '      '
                                                                                                                                                                  'if(typeof '
                                                                                                                                                                  'global.CustomEvent==="function" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'typeof '
                                                                                                                                                                  'root.dispatchEvent==="function")\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'root.dispatchEvent(new '
                                                                                                                                                                  'global.CustomEvent("mcel:view-transition",{detail:{\n'
                                                                                                                                                                  '          '
                                                                                                                                                                  'intentId:intent.id,stateId,value:clone(value)\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  '}}));\n'
                                                                                                                                                                  '    '
                                                                                                                                                                  '}\n'),
                                                                                                                                                                 (1584,
                                                                                                                                                                  1589,
                                                                                                                                                                  '        '
                                                                                                                                                                  'const '
                                                                                                                                                                  'controls=[...c.nodes.values()].filter(n=>ref(n.intent)===id);\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'if(controls.length '
                                                                                                                                                                  '&& '
                                                                                                                                                                  '!controls.some(n=>applicable(n) '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'enabled(n)))\n'
                                                                                                                                                                  '          '
                                                                                                                                                                  'fail("operational-condition-not-satisfied");\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'if(!operationActionDispatchAllowed(id))\n'
                                                                                                                                                                  '          '
                                                                                                                                                                  'fail("operational-condition-not-satisfied");\n',
                                                                                                                                                                  '        '
                                                                                                                                                                  'assertIntentAvailable(intent);\n'),
                                                                                                                                                                 (1678,
                                                                                                                                                                  1690,
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(read(ref(t.target))!==input[key])++identityContextEpoch;\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  'state.set(ref(t.target),clone(input[key]));\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  'for(const '
                                                                                                                                                                  'control '
                                                                                                                                                                  'of '
                                                                                                                                                                  'c.nodes.values())if(control.nodeKind==="control" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'ref(control.intent)===id)\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'for(const '
                                                                                                                                                                  'item '
                                                                                                                                                                  'of '
                                                                                                                                                                  'control.resetOutputs||[])state.set(ref(item.state),item.value);\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  'notify(shadowRevision);\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  '// '
                                                                                                                                                                  'An '
                                                                                                                                                                  'observational '
                                                                                                                                                                  'lifecycle '
                                                                                                                                                                  'event: '
                                                                                                                                                                  'the '
                                                                                                                                                                  'rendered '
                                                                                                                                                                  'view '
                                                                                                                                                                  'changed.\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Hosts '
                                                                                                                                                                  'may '
                                                                                                                                                                  'prepare '
                                                                                                                                                                  'optional '
                                                                                                                                                                  'capabilities '
                                                                                                                                                                  'without '
                                                                                                                                                                  'making '
                                                                                                                                                                  'the\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  '// '
                                                                                                                                                                  'selection '
                                                                                                                                                                  'itself '
                                                                                                                                                                  'a '
                                                                                                                                                                  'capability '
                                                                                                                                                                  'intent '
                                                                                                                                                                  'or '
                                                                                                                                                                  'changing '
                                                                                                                                                                  'its '
                                                                                                                                                                  'receipt.\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(typeof '
                                                                                                                                                                  'global.CustomEvent==="function" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'typeof '
                                                                                                                                                                  'root.dispatchEvent==="function")\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'root.dispatchEvent(new '
                                                                                                                                                                  'global.CustomEvent("mcel:view-transition",{detail:{\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'intentId:id,stateId:ref(t.target),value:clone(input[key])\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '}}));\n',
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(addressableView?.intent===intent){\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Every '
                                                                                                                                                                  'entry '
                                                                                                                                                                  'point '
                                                                                                                                                                  '(link, '
                                                                                                                                                                  'selector, '
                                                                                                                                                                  'public '
                                                                                                                                                                  'execute) '
                                                                                                                                                                  'goes '
                                                                                                                                                                  'through\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '// '
                                                                                                                                                                  'one '
                                                                                                                                                                  'acknowledged '
                                                                                                                                                                  'navigation '
                                                                                                                                                                  'binding. '
                                                                                                                                                                  'The '
                                                                                                                                                                  'receiver '
                                                                                                                                                                  'applies '
                                                                                                                                                                  'only\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '// '
                                                                                                                                                                  'local '
                                                                                                                                                                  'state '
                                                                                                                                                                  'and '
                                                                                                                                                                  'cannot '
                                                                                                                                                                  'recursively '
                                                                                                                                                                  'dispatch '
                                                                                                                                                                  'a '
                                                                                                                                                                  'navigation.\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'if(!addressableView.navigate)fail("addressable-view-receiver-unavailable");\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'const '
                                                                                                                                                                  'outcome=addressableView.navigate(input[key],()=>{\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(read(ref(t.target))!==input[key])applyViewTransition(intent,input[key],shadowRevision);\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '});\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'if(outcome.status!=="completed")return '
                                                                                                                                                                  'receipt(intent,\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'outcome.status==="uncertain"?"failed":"refused-before-attempt",\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  '"view-navigation-"+outcome.status+":"+(outcome.reason||"unconfirmed"));\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'return '
                                                                                                                                                                  'receipt(intent,"completed");\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '            '
                                                                                                                                                                  'applyViewTransition(intent,input[key],shadowRevision);\n'),
                                                                                                                                                                 (1743,
                                                                                                                                                                  1744,
                                                                                                                                                                  '        '
                                                                                                                                                                  'const '
                                                                                                                                                                  'requestContextEpoch=identityContextEpoch;\n',
                                                                                                                                                                  '        '
                                                                                                                                                                  'const '
                                                                                                                                                                  'requestContextEpoch=identityContextEpoch,requestViewEpoch=viewNavigationEpoch;\n'
                                                                                                                                                                  '        '
                                                                                                                                                                  'const '
                                                                                                                                                                  'viewObsolete=()=>requestViewEpoch!==viewNavigationEpoch;\n'),
                                                                                                                                                                 (1750,
                                                                                                                                                                  1751,
                                                                                                                                                                  '          '
                                                                                                                                                                  'notebookReadRuns.set(id,{token:notebookReadToken,context:requestContextEpoch});\n',
                                                                                                                                                                  '          '
                                                                                                                                                                  'notebookReadRuns.set(id,{token:notebookReadToken,context:requestContextEpoch,view:requestViewEpoch});\n'),
                                                                                                                                                                 (1775,
                                                                                                                                                                  1776,
                                                                                                                                                                  '          '
                                                                                                                                                                  '(intent.risk!=="consequential" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'runObsolete());\n',
                                                                                                                                                                  '          '
                                                                                                                                                                  '(intent.risk!=="consequential" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  '(viewObsolete() '
                                                                                                                                                                  '|| '
                                                                                                                                                                  'runObsolete()));\n'),
                                                                                                                                                                 (1786,
                                                                                                                                                                  1787,
                                                                                                                                                                  '        '
                                                                                                                                                                  'if(contextObsolete() '
                                                                                                                                                                  '|| '
                                                                                                                                                                  'obsoleteRead())return '
                                                                                                                                                                  '{disposition:"superseded"};\n',
                                                                                                                                                                  '        '
                                                                                                                                                                  'if(contextObsolete() '
                                                                                                                                                                  '|| '
                                                                                                                                                                  'viewObsolete() '
                                                                                                                                                                  '|| '
                                                                                                                                                                  'obsoleteRead())return '
                                                                                                                                                                  '{disposition:"superseded"};\n'),
                                                                                                                                                                 (3181,
                                                                                                                                                                  3182,
                                                                                                                                                                  '            '
                                                                                                                                                                  'let '
                                                                                                                                                                  'viewRegistration=null;\n',
                                                                                                                                                                  '            '
                                                                                                                                                                  'const '
                                                                                                                                                                  'addressable=addressableView?.intent===intent;\n'),
                                                                                                                                                                 (3190,
                                                                                                                                                                  3191,
                                                                                                                                                                  '              '
                                                                                                                                                                  'const '
                                                                                                                                                                  'route=options.navigationRoutes?.[value];\n',
                                                                                                                                                                  '              '
                                                                                                                                                                  'const '
                                                                                                                                                                  'route=addressable?addressableView.routes[value]:null;\n'),
                                                                                                                                                                 (3207,
                                                                                                                                                                  3219,
                                                                                                                                                                  '                  '
                                                                                                                                                                  'const '
                                                                                                                                                                  'parentShell=embeddedNavigationShell();\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(parentShell){\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'The '
                                                                                                                                                                  'registration '
                                                                                                                                                                  'is '
                                                                                                                                                                  'tied '
                                                                                                                                                                  'to '
                                                                                                                                                                  'this '
                                                                                                                                                                  'exact '
                                                                                                                                                                  'document '
                                                                                                                                                                  'and '
                                                                                                                                                                  'mount.\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Never '
                                                                                                                                                                  'silently '
                                                                                                                                                                  'fall '
                                                                                                                                                                  'back '
                                                                                                                                                                  'to '
                                                                                                                                                                  'independent '
                                                                                                                                                                  'child '
                                                                                                                                                                  'history.\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'if(viewRegistration)viewRegistration.requestNavigation({\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'schema:"mcel.navigation-view-request.v1",operation:"navigate-view",\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'appId:ir.application.appId,path:route\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '});\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'return;\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(global.location?.protocol?.startsWith("http") '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'global.history?.pushState '
                                                                                                                                                                  '&&\n'
                                                                                                                                                                  '                     '
                                                                                                                                                                  'global.location.pathname!==route)global.history.pushState(null,"",route);\n',
                                                                                                                                                                  '                  '
                                                                                                                                                                  'void '
                                                                                                                                                                  'execute(intent.id,{[params[0].sourceName]:value});\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'return;\n'),
                                                                                                                                                                 (3236,
                                                                                                                                                                  3237,
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(options.navigationRoutes '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'global.addEventListener) '
                                                                                                                                                                  '{\n',
                                                                                                                                                                  '            '
                                                                                                                                                                  'if(addressable '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'global.addEventListener) '
                                                                                                                                                                  '{\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'assert(!addressableView.navigate,"addressable-view-control-duplicate");\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'const '
                                                                                                                                                                  'binding=addressableView,routes=binding.routes;\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'const '
                                                                                                                                                                  'base=Object.values(routes)[0]?.split("/").slice(0,-1).join("/");\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  'let '
                                                                                                                                                                  'viewRegistration=null, '
                                                                                                                                                                  'pending=null, '
                                                                                                                                                                  'restoring=false;\n'),
                                                                                                                                                                 (3238,
                                                                                                                                                                  3240,
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'routes=options.navigationRoutes;\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'base=Object.values(routes)[0]?.split("/").slice(0,-1).join("/");\n',
                                                                                                                                                                  ''),
                                                                                                                                                                 (3241,
                                                                                                                                                                  3247,
                                                                                                                                                                  '                  '
                                                                                                                                                                  '(path===base '
                                                                                                                                                                  '? '
                                                                                                                                                                  'params[0].schema.enum[0] '
                                                                                                                                                                  ': '
                                                                                                                                                                  'null);\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(disposed '
                                                                                                                                                                  '|| '
                                                                                                                                                                  '!value)return '
                                                                                                                                                                  'false;\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'stateId=ref(intent.viewTransition.target);\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(read(stateId)!==value) '
                                                                                                                                                                  '{\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'item.input.value=value;\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'item.input.dispatchEvent(new '
                                                                                                                                                                  'Event("change",{bubbles:true}));\n',
                                                                                                                                                                  '                  '
                                                                                                                                                                  '(path===base '
                                                                                                                                                                  '? '
                                                                                                                                                                  'binding.initial '
                                                                                                                                                                  ': '
                                                                                                                                                                  'null);\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(disposed '
                                                                                                                                                                  '|| '
                                                                                                                                                                  '!value '
                                                                                                                                                                  '|| '
                                                                                                                                                                  'restoring)return '
                                                                                                                                                                  'false;\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(pending){\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(pending.path!==path||pending.applied)return '
                                                                                                                                                                  'false;\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'pending.applied=true;pending.apply();\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  '}else{\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Traversal/launcher '
                                                                                                                                                                  'restoration '
                                                                                                                                                                  'is '
                                                                                                                                                                  'local, '
                                                                                                                                                                  'never '
                                                                                                                                                                  'another\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '// '
                                                                                                                                                                  'request, '
                                                                                                                                                                  'and '
                                                                                                                                                                  'cannot '
                                                                                                                                                                  'invoke '
                                                                                                                                                                  'a '
                                                                                                                                                                  'capability '
                                                                                                                                                                  'operation.\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'restoring=true;\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'try{\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'assertIntentAvailable(intent);\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'if(read(binding.stateId)!==value){\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'applyViewTransition(intent,value);\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'receipt(intent,"completed");\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '}finally{restoring=false;}\n'),
                                                                                                                                                                 (3248,
                                                                                                                                                                  3251,
                                                                                                                                                                  '                '
                                                                                                                                                                  '// '
                                                                                                                                                                  'A '
                                                                                                                                                                  'view '
                                                                                                                                                                  'transition '
                                                                                                                                                                  'is '
                                                                                                                                                                  'renderer-local '
                                                                                                                                                                  'and '
                                                                                                                                                                  'updates '
                                                                                                                                                                  'state '
                                                                                                                                                                  'before\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  '// '
                                                                                                                                                                  'execute() '
                                                                                                                                                                  'yields. '
                                                                                                                                                                  'A '
                                                                                                                                                                  'control '
                                                                                                                                                                  'value '
                                                                                                                                                                  'alone '
                                                                                                                                                                  'is '
                                                                                                                                                                  'not '
                                                                                                                                                                  'acknowledgement.\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'return '
                                                                                                                                                                  '!disposed '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'read(stateId)===value;\n',
                                                                                                                                                                  '                '
                                                                                                                                                                  'return '
                                                                                                                                                                  '!disposed '
                                                                                                                                                                  '&& '
                                                                                                                                                                  'read(binding.stateId)===value;\n'),
                                                                                                                                                                 (3254,
                                                                                                                                                                  3254,
                                                                                                                                                                  '',
                                                                                                                                                                  '                '
                                                                                                                                                                  'assert(typeof '
                                                                                                                                                                  'parentShell.registerViewNavigation==="function","shell-view-protocol-mismatch");\n'),
                                                                                                                                                                 (3260,
                                                                                                                                                                  3261,
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'syncHistory=()=>syncView(global.location?.pathname);\n',
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'syncHistory=()=>{\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'try{if(!syncView(global.location?.pathname))receipt(intent,"refused-before-attempt","view-history-not-admitted");}\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'catch(_){if(!disposed)receipt(intent,"failed","view-navigation-uncertain:history-restoration");}\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  '};\n'),
                                                                                                                                                                 (3264,
                                                                                                                                                                  3264,
                                                                                                                                                                  '',
                                                                                                                                                                  '              '
                                                                                                                                                                  'binding.navigate=(value,apply)=>{\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'if(disposed||pending||restoring||!own(routes,value))return '
                                                                                                                                                                  '{status:"refused",reason:"view-not-current"};\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'const '
                                                                                                                                                                  'path=routes[value];pending={path,apply,applied:false};\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'try{\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(parentShell){\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'Capture '
                                                                                                                                                                  'the '
                                                                                                                                                                  'original '
                                                                                                                                                                  'lease. '
                                                                                                                                                                  'A '
                                                                                                                                                                  'replaced '
                                                                                                                                                                  'parent '
                                                                                                                                                                  'receiver\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '// '
                                                                                                                                                                  'cannot '
                                                                                                                                                                  'turn '
                                                                                                                                                                  'this '
                                                                                                                                                                  'child '
                                                                                                                                                                  'into '
                                                                                                                                                                  'an '
                                                                                                                                                                  'independent '
                                                                                                                                                                  'history '
                                                                                                                                                                  'writer.\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'const '
                                                                                                                                                                  'outcome=viewRegistration.requestNavigation({\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'schema:"mcel.navigation-view-request.v1",operation:"navigate-view",\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'appId:ir.application.appId,path\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  '});\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'if(outcome?.status==="completed" '
                                                                                                                                                                  '&& '
                                                                                                                                                                  '(!pending.applied||read(binding.stateId)!==value||disposed))\n'
                                                                                                                                                                  '                      '
                                                                                                                                                                  'return '
                                                                                                                                                                  '{status:"uncertain",reason:"receiver-acknowledgement-mismatch"};\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'return '
                                                                                                                                                                  'outcome||{status:"uncertain",reason:"missing-shell-receipt"};\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(!syncView(path))return '
                                                                                                                                                                  '{status:"refused",reason:"view-not-accepted"};\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'if(global.location?.protocol?.startsWith("http")&&global.location.pathname!==path){\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'assert(typeof '
                                                                                                                                                                  'global.history?.pushState==="function","standalone-history-unavailable");\n'
                                                                                                                                                                  '                    '
                                                                                                                                                                  'global.history.pushState(null,"",path);\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  '}\n'
                                                                                                                                                                  '                  '
                                                                                                                                                                  'return '
                                                                                                                                                                  '{status:"completed"};\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  '}catch(_){return '
                                                                                                                                                                  '{status:"uncertain",reason:"view-delivery-or-history-failed"};}\n'
                                                                                                                                                                  '                '
                                                                                                                                                                  'finally{pending=null;}\n'
                                                                                                                                                                  '              '
                                                                                                                                                                  '};\n')]}},
 'tests/test_mcel_mount_acceptance.py': {'final': '92e85adda13803e0cd06b88eb362f5a582fcd0da0d7905bd364c66cef3bd6a75',
                                         'inputs': {'9fae55b2d658f66b064fcada53ed45cf92ad71c9d469c5334a8b5a950f57f24b': [(29,
                                                                                                                          30,
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          'sum(n '
                                                                                                                          'for '
                                                                                                                          '_,n,_ '
                                                                                                                          'in '
                                                                                                                          'gate.GROUPS) '
                                                                                                                          '== '
                                                                                                                          '148\n',
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          'sum(n '
                                                                                                                          'for '
                                                                                                                          '_,n,_ '
                                                                                                                          'in '
                                                                                                                          'gate.GROUPS) '
                                                                                                                          '== '
                                                                                                                          '159\n'),
                                                                                                                         (63,
                                                                                                                          64,
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          "result['testTotals']['passed']==148\n",
                                                                                                                          '    '
                                                                                                                          'assert '
                                                                                                                          "result['testTotals']['passed']==159\n")]}},
 'tests/test_mcel_shell_view_navigation.py': {'final': '871cdfdc86f666fb52b963953bb3d48f38cf7158afe405706e2f214d461d018d',
                                              'inputs': {'3e757713c54f17fff283f450b0979fdeb7dd82fe826cf345b69106bbb6737fd1': [(86,
                                                                                                                               87,
                                                                                                                               '                '
                                                                                                                               'frame.locator(f\'[data-value="{view}"][role="button"]\').click()\n',
                                                                                                                               '                '
                                                                                                                               'if '
                                                                                                                               'view '
                                                                                                                               '== '
                                                                                                                               "'operations':\n"
                                                                                                                               '                    '
                                                                                                                               'frame.locator(f\'[data-value="{view}"][role="button"]\').click()\n'
                                                                                                                               '                '
                                                                                                                               'elif '
                                                                                                                               'view '
                                                                                                                               '== '
                                                                                                                               "'cpu-gpu':\n"
                                                                                                                               '                    '
                                                                                                                               'receipt=child.evaluate(\'v=>__mcelWorkbench.app.execute("intent:switch-view",{choice:v})\',view)\n'
                                                                                                                               '                    '
                                                                                                                               'assert '
                                                                                                                               "receipt['disposition']=='completed',receipt\n"
                                                                                                                               '                '
                                                                                                                               'else:\n'
                                                                                                                               '                    '
                                                                                                                               "child.evaluate('''v=>{const "
                                                                                                                               "s=document.querySelector('[data-mcel-navigation-state-adapter]');s.value=v;s.dispatchEvent(new "
                                                                                                                               "Event('change',{bubbles:true}));}''',view)\n"),
                                                                                                                              (92,
                                                                                                                               94,
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               'not '
                                                                                                                               "page.evaluate('''() "
                                                                                                                               '=> '
                                                                                                                               '__mcelApplicationsShell.navigateView(window, '
                                                                                                                               "'/applications/task-manager/operations')''')\n"
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               'not '
                                                                                                                               "child.evaluate('''() "
                                                                                                                               '=> '
                                                                                                                               'parent.__mcelApplicationsShell.navigateView(window, '
                                                                                                                               "'/applications/task-manager/invalid')''')\n",
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "page.evaluate('typeof "
                                                                                                                               "__mcelApplicationsShell.navigateView')=='undefined'\n"
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "page.evaluate('()=>__mcelApplicationsShell.registerViewNavigation(window,()=>true)') "
                                                                                                                               'is '
                                                                                                                               'None\n'
                                                                                                                               '            '
                                                                                                                               'refused=child.evaluate(\'()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"invalid"})\')\n'
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "refused['disposition']=='refused-before-attempt'\n"),
                                                                                                                              (138,
                                                                                                                               140,
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               'not '
                                                                                                                               'child.evaluate(\'parent.__mcelApplicationsShell.navigateView(window,"/applications/task-manager/not-admitted")\')\n'
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               'not '
                                                                                                                               'page.evaluate(\'__mcelApplicationsShell.navigateView(window,"/applications/task-manager/operations")\')\n',
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "page.evaluate('typeof "
                                                                                                                               "__mcelApplicationsShell.navigateView')=='undefined'\n"
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "page.evaluate('()=>__mcelApplicationsShell.registerViewNavigation(window,()=>true)') "
                                                                                                                               'is '
                                                                                                                               'None\n'
                                                                                                                               '            '
                                                                                                                               'refused=child.evaluate(\'()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"not-admitted"})\')\n'
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "refused['disposition']=='refused-before-attempt' \n"),
                                                                                                                              (144,
                                                                                                                               145,
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               'not '
                                                                                                                               'child.evaluate(\'parent.__mcelApplicationsShell.navigateView(window,"/applications/task-manager/operations")\')\n',
                                                                                                                               '            '
                                                                                                                               'assert '
                                                                                                                               "child.evaluate('''async()=>{try{await "
                                                                                                                               '__mcelWorkbench.app.execute("intent:switch-view",{choice:"operations"});return '
                                                                                                                               'false;}catch(e){return '
                                                                                                                               'String(e).includes("disposed");}}\'\'\')\n')]}},
 'tests/test_mcel_signal_acceptance_closure_diagnostics.py': {'final': '746ae9d9899cd080a7db552ded3d0d33e8eace85c8c8adb77b1f3952708bfdb4',
                                                              'inputs': {'4219f73c175d8cb7cccab2b4a14476496c2b253e833767537762d18a3f9aa984': [(58,
                                                                                                                                               60,
                                                                                                                                               '    '
                                                                                                                                               'assert '
                                                                                                                                               'len(task.FULL_TESTS)==8\n'
                                                                                                                                               '    '
                                                                                                                                               'assert '
                                                                                                                                               'len(task.SMOKE_TESTS)==6\n',
                                                                                                                                               '    '
                                                                                                                                               'assert '
                                                                                                                                               'len(task.FULL_TESTS)==9\n'
                                                                                                                                               '    '
                                                                                                                                               'assert '
                                                                                                                                               '"tests/test_mcel_task_manager_reference_navigation.py" '
                                                                                                                                               'in '
                                                                                                                                               'task.FULL_TESTS\n'
                                                                                                                                               '    '
                                                                                                                                               'assert '
                                                                                                                                               'len(task.SMOKE_TESTS)==7\n')]}},
 'tests/test_viewport_applications_static_core.py': {'final': 'f14a10efa1c8bbe0fc06427cc676935e694bc0d329517bb0f5c028ea471c4424',
                                                     'inputs': {'9a3a6cd41ece9427c2d33f17c28423e6670c770db29f28a0691ef631edb49b5c': [(150,
                                                                                                                                      152,
                                                                                                                                      '        '
                                                                                                                                      'self.assertIn("function '
                                                                                                                                      'taskNotebookTabFromPath", '
                                                                                                                                      'APPLICATIONS_INDEX_HTML)\n'
                                                                                                                                      '        '
                                                                                                                                      'self.assertIn("/applications/task-manager/${normalizedTaskNotebookTab(tabName)}", '
                                                                                                                                      'APPLICATIONS_INDEX_HTML)\n',
                                                                                                                                      '        '
                                                                                                                                      'self.assertNotIn("function '
                                                                                                                                      'taskManagerTabPath(", '
                                                                                                                                      'APPLICATIONS_INDEX_HTML)\n'
                                                                                                                                      '        '
                                                                                                                                      'self.assertNotIn("/applications/task-manager/${normalizedTaskNotebookTab(tabName)}", '
                                                                                                                                      'APPLICATIONS_INDEX_HTML)\n')]}},
 'tools/mcel_mount_acceptance.py': {'final': '4ab2d477989748da520f48e96635b66d37a8f9bcaacaabc81fc09e133c3a910b',
                                    'inputs': {'46d157f5138c54ae7954ce379c4c453b4191e80f94e5052eb9f0090dfe9f801b': [(33,
                                                                                                                     33,
                                                                                                                     '',
                                                                                                                     '    '
                                                                                                                     "('task-manager-reference-navigation', "
                                                                                                                     '11, '
                                                                                                                     "('test_mcel_task_manager_reference_navigation',)),\n")]}},
 'tools/mcel_mount_inventory.py': {'final': '3257857a1eb7c62c2d6cfeeb29814fb968383e4e80744e178feb4a98ad92d87a',
                                   'inputs': {'02d339e6eab54c42b3b7409263019db0f17be34d2706c2df262ee8cb5bb86b79': [(231,
                                                                                                                    232,
                                                                                                                    '                      '
                                                                                                                    '(shell, '
                                                                                                                    "r'function "
                                                                                                                    "navigateView\\('),\n",
                                                                                                                    '                      '
                                                                                                                    '(shell, '
                                                                                                                    "r'function "
                                                                                                                    "requestNavigation\\('),\n")]}},
 'tools/mcel_task_manager_full_functional_acceptance.py': {'final': '46b1e1b8ddedf4c3e5af6403aa0029bf89c7dbed468d1de14ecd2540987ed93c',
                                                           'inputs': {'eb15532edb34eed787922c1ca8d2804a382aaa6a1158b2a12f194bedb8c13def': [(28,
                                                                                                                                            28,
                                                                                                                                            '',
                                                                                                                                            '    '
                                                                                                                                            "'tests/test_mcel_task_manager_reference_navigation.py',\n"),
                                                                                                                                           (38,
                                                                                                                                            38,
                                                                                                                                            '',
                                                                                                                                            '    '
                                                                                                                                            "'tests/test_mcel_task_manager_reference_navigation.py::test_single_route_authority_and_no_retired_helpers',\n"),
                                                                                                                                           (46,
                                                                                                                                            46,
                                                                                                                                            '',
                                                                                                                                            '    '
                                                                                                                                            "'tests/test_mcel_task_manager_reference_navigation.py',\n"
                                                                                                                                            '    '
                                                                                                                                            "'main_computer/mcel_navigation_contract.py',\n"
                                                                                                                                            '    '
                                                                                                                                            "'main_computer/web/applications/scripts/mcel-applications-shell.js',\n"
                                                                                                                                            '    '
                                                                                                                                            "'main_computer/web/applications/scripts/dom-bindings/navigation.js',\n")]}}}

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def prepare(root):
    pending = {}
    for rel, stage in STAGES.items():
        path = root / rel
        if not path.exists() and rel in OPTIONAL:
            print("MCA12H3 E2 TM REFERENCE OPTIONAL_NOT_INSTALLED", rel)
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
    print(f"MCA12H3 E2 TM REFERENCE preflight PASS files_to_change={len(pending)}")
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
    print("MCA12H3 E2 TM REFERENCE APPLIED")
    return len(pending)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    apply(ROOT, parser.parse_args().check)
