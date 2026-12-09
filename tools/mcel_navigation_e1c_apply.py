"""Guarded E1c durable export; requires the 20261203-134358 E1b source baseline.
No deployment or network access. Check all known source fingerprints before editing.
"""
from pathlib import Path
import argparse
import hashlib
import os
import tempfile
ROOT=Path(__file__).resolve().parents[1]
OPTIONAL = set()
STAGES = {'main_computer/hardened_ingress.py': {'final': 'd5c33e40334fc732b5603e7b1c7ab0d4eb466ea60232c67b63491e7515606dd5',
                                       'inputs': {'290c2111d187cd2fc360b8dbd91cf9be7d8c686511df949e0c450e28b0b69a33': [(102,
                                                                                                                        102,
                                                                                                                        '',
                                                                                                                        '    if '
                                                                                                                        'hasattr(handler, '
                                                                                                                        "'mc_navigation_owner'):\n"
                                                                                                                        '        del '
                                                                                                                        'handler.mc_navigation_owner\n'),
                                                                                                                       (137,
                                                                                                                        137,
                                                                                                                        '',
                                                                                                                        '    # The local '
                                                                                                                        'bootstrap has one '
                                                                                                                        'OS-owned '
                                                                                                                        'authority; its '
                                                                                                                        'revocable '
                                                                                                                        'sessions\n'
                                                                                                                        '    # are not '
                                                                                                                        'independent user '
                                                                                                                        'accounts. Bind '
                                                                                                                        'durable receipts '
                                                                                                                        'to the authority\n'
                                                                                                                        '    # key only '
                                                                                                                        'after successful '
                                                                                                                        'signed ingress '
                                                                                                                        'verification. The '
                                                                                                                        'workbook root\n'
                                                                                                                        '    # further '
                                                                                                                        'scopes the '
                                                                                                                        'ledger. No '
                                                                                                                        'caller-supplied '
                                                                                                                        'owner or cookie '
                                                                                                                        'is stored.\n'
                                                                                                                        '    from '
                                                                                                                        'main_computer.mcel_navigation_receipts '
                                                                                                                        'import ROUTES as '
                                                                                                                        'navigation_routes\n'
                                                                                                                        '    if path in '
                                                                                                                        'navigation_routes:\n'
                                                                                                                        '        '
                                                                                                                        'handler.mc_navigation_owner '
                                                                                                                        '= '
                                                                                                                        'hmac.new(verifier.authority.key, '
                                                                                                                        "b'MC-NAVIGATION-OWNER-V1', "
                                                                                                                        'hashlib.sha256).hexdigest()\n')]}},
 'main_computer/mcel_calculator_expanded_host.py': {'final': 'b30a1abfdcb8264066a4c2fd6f5d20ca6e6faaec2c27b232b2f420091e4a4dd0',
                                                    'inputs': {'2419f193cc3bc9ef88aa2b7718aafc2e338fab453d3dabcadadc006be5f1cb31': [(24,
                                                                                                                                     24,
                                                                                                                                     '',
                                                                                                                                     '    '
                                                                                                                                     "'main_computer/web/applications/scripts/mcel-resource-navigation.js',\n")]}},
 'main_computer/mcel_chat_console_host.py': {'final': 'b066b36bc82caa2e64c625ce37e762c6bf746fe3bc3a37e7959414eba43493cc',
                                             'inputs': {'0703e84a51e95393e04a5e48db2ba1f4054724027c69dcfe641e8693853842a0': [(34,
                                                                                                                              34,
                                                                                                                              '',
                                                                                                                              '    '
                                                                                                                              '"main_computer/web/applications/scripts/mcel-resource-navigation.js",\n')]}},
 'main_computer/mcel_onlyoffice_application.py': {'final': '7efd19654ae1d7ba786dd5fd912dc9d2b0a33d1e9419a89aedbd0dccb0118b79',
                                                  'inputs': {'8817673e2d948397ed9d4f3948e2c126e7a1f4e6aa5b7330442a09c501f25826': [(124,
                                                                                                                                   125,
                                                                                                                                   'const '
                                                                                                                                   "blob=params.get('chat_vars');if(blob){const "
                                                                                                                                   'r=await '
                                                                                                                                   "app.execute('intent:import-chat-variables',{blob});if(r.disposition==='completed'){const "
                                                                                                                                   'u=new '
                                                                                                                                   "URL(location.href);u.searchParams.delete('chat_vars');u.searchParams.delete('thread');history.replaceState(history.state,'',u);}else "
                                                                                                                                   "workspace.notice.textContent='Chat "
                                                                                                                                   'variable '
                                                                                                                                   'import '
                                                                                                                                   'failed: '
                                                                                                                                   "'+String(r.reason||r.disposition);}})();\n",
                                                                                                                                   'const '
                                                                                                                                   "blob=params.get('chat_vars');if(blob){const "
                                                                                                                                   'r=await '
                                                                                                                                   "app.execute('intent:import-chat-variables',{blob});if(r.disposition!=='completed')workspace.notice.textContent='Export "
                                                                                                                                   'receipt '
                                                                                                                                   'unavailable: '
                                                                                                                                   "'+String(r.reason||r.disposition)+' "
                                                                                                                                   '— '
                                                                                                                                   'recover '
                                                                                                                                   'explicitly '
                                                                                                                                   'from '
                                                                                                                                   'Chat '
                                                                                                                                   'Console. '
                                                                                                                                   'No '
                                                                                                                                   'workbook '
                                                                                                                                   'was '
                                                                                                                                   'created '
                                                                                                                                   'by '
                                                                                                                                   "navigation.';}})();\n")]}},
 'main_computer/viewport_routes_chat_console.py': {'final': '575b849dbd1d132aa5a5228302b0426fe6710095b6232ec3e43080e7f6a29318',
                                                   'inputs': {'c452f9390390bf0e7a9e4a510f8b57ba5e8a7e92a23fce4c1d87588c543f8f63': [(67,
                                                                                                                                    67,
                                                                                                                                    '',
                                                                                                                                    '        '
                                                                                                                                    'from '
                                                                                                                                    'main_computer.mcel_navigation_receipts '
                                                                                                                                    'import '
                                                                                                                                    'for_handler, '
                                                                                                                                    'ReceiptError, '
                                                                                                                                    'operation_id, '
                                                                                                                                    'MAX_REQUEST\n'),
                                                                                                                                   (68,
                                                                                                                                    68,
                                                                                                                                    '',
                                                                                                                                    '            '
                                                                                                                                    'ledger, '
                                                                                                                                    'owner '
                                                                                                                                    '= '
                                                                                                                                    'for_handler(self)\n'
                                                                                                                                    '            '
                                                                                                                                    'if '
                                                                                                                                    "int(self.headers.get('Content-Length', "
                                                                                                                                    "'0')) "
                                                                                                                                    '> '
                                                                                                                                    'MAX_REQUEST:\n'
                                                                                                                                    '                '
                                                                                                                                    'raise '
                                                                                                                                    "ReceiptError('EXPORT_SIZE_LIMIT', "
                                                                                                                                    '400)\n'),
                                                                                                                                   (69,
                                                                                                                                    97,
                                                                                                                                    '            '
                                                                                                                                    'variables '
                                                                                                                                    '= '
                                                                                                                                    'self._chat_console_clean_shared_variables(body.get("variables") '
                                                                                                                                    'if '
                                                                                                                                    'isinstance(body, '
                                                                                                                                    'dict) '
                                                                                                                                    'else '
                                                                                                                                    '{})\n'
                                                                                                                                    '            '
                                                                                                                                    'if '
                                                                                                                                    'not '
                                                                                                                                    'variables:\n'
                                                                                                                                    '                '
                                                                                                                                    'raise '
                                                                                                                                    'ValueError("No '
                                                                                                                                    'shared '
                                                                                                                                    'variables '
                                                                                                                                    'were '
                                                                                                                                    'provided.")\n'
                                                                                                                                    '            '
                                                                                                                                    'blob_id '
                                                                                                                                    '= '
                                                                                                                                    'uuid.uuid4().hex\n'
                                                                                                                                    '            '
                                                                                                                                    'payload '
                                                                                                                                    '= {\n'
                                                                                                                                    '                '
                                                                                                                                    '"version": '
                                                                                                                                    '1,\n'
                                                                                                                                    '                '
                                                                                                                                    '"kind": '
                                                                                                                                    '"chat-console-shared-variables",\n'
                                                                                                                                    '                '
                                                                                                                                    '"id": '
                                                                                                                                    'blob_id,\n'
                                                                                                                                    '                '
                                                                                                                                    '"variables": '
                                                                                                                                    'variables,\n'
                                                                                                                                    '                '
                                                                                                                                    '"source": '
                                                                                                                                    'self._chat_console_clean_shared_variables(body.get("source") '
                                                                                                                                    'if '
                                                                                                                                    'isinstance(body, '
                                                                                                                                    'dict) '
                                                                                                                                    'else '
                                                                                                                                    '{}, '
                                                                                                                                    'limit=4000),\n'
                                                                                                                                    '                '
                                                                                                                                    '"created_at": '
                                                                                                                                    'datetime.now(timezone.utc).isoformat(),\n'
                                                                                                                                    '            '
                                                                                                                                    '}\n'
                                                                                                                                    '            '
                                                                                                                                    'path '
                                                                                                                                    '= '
                                                                                                                                    'self._chat_console_shared_variables_path(blob_id)\n'
                                                                                                                                    '            '
                                                                                                                                    'path.write_text(json.dumps(payload, '
                                                                                                                                    'indent=2, '
                                                                                                                                    'ensure_ascii=False) '
                                                                                                                                    '+ '
                                                                                                                                    '"\\n", '
                                                                                                                                    'encoding="utf-8")\n'
                                                                                                                                    '            '
                                                                                                                                    'source '
                                                                                                                                    '= '
                                                                                                                                    'payload.get("source") '
                                                                                                                                    'if '
                                                                                                                                    'isinstance(payload.get("source"), '
                                                                                                                                    'dict) '
                                                                                                                                    'else '
                                                                                                                                    '{}\n'
                                                                                                                                    '            '
                                                                                                                                    'thread_id '
                                                                                                                                    '= '
                                                                                                                                    'str(source.get("thread_id") '
                                                                                                                                    'or '
                                                                                                                                    'source.get("active_thread_id") '
                                                                                                                                    'or '
                                                                                                                                    '"").strip()\n'
                                                                                                                                    '            '
                                                                                                                                    'spreadsheet_url '
                                                                                                                                    '= '
                                                                                                                                    'f"/applications/onlyoffice?chat_vars={blob_id}"\n'
                                                                                                                                    '            '
                                                                                                                                    'if '
                                                                                                                                    'thread_id:\n'
                                                                                                                                    '                '
                                                                                                                                    'spreadsheet_url '
                                                                                                                                    '= '
                                                                                                                                    'f"{spreadsheet_url}&thread={quote(thread_id)}"\n'
                                                                                                                                    '            '
                                                                                                                                    'self.server.signal("api-chat-console-shared-variables-export", '
                                                                                                                                    'id=blob_id, '
                                                                                                                                    'count=len(variables))\n'
                                                                                                                                    '            '
                                                                                                                                    'self._send_json({\n'
                                                                                                                                    '                '
                                                                                                                                    '"ok": '
                                                                                                                                    'True,\n'
                                                                                                                                    '                '
                                                                                                                                    '"id": '
                                                                                                                                    'blob_id,\n'
                                                                                                                                    '                '
                                                                                                                                    '"count": '
                                                                                                                                    'len(variables),\n'
                                                                                                                                    '                '
                                                                                                                                    '"variables": '
                                                                                                                                    'variables,\n'
                                                                                                                                    '                '
                                                                                                                                    '"spreadsheet_url": '
                                                                                                                                    'spreadsheet_url,\n'
                                                                                                                                    '                '
                                                                                                                                    '"thread_id": '
                                                                                                                                    'thread_id,\n'
                                                                                                                                    '            '
                                                                                                                                    '})\n',
                                                                                                                                    '            '
                                                                                                                                    'op = '
                                                                                                                                    "operation_id(body.get('operation_id'))\n"
                                                                                                                                    '            '
                                                                                                                                    'if '
                                                                                                                                    'set(body) '
                                                                                                                                    '== '
                                                                                                                                    "{'operation_id', "
                                                                                                                                    "'resume'} "
                                                                                                                                    'and '
                                                                                                                                    "body['resume'] "
                                                                                                                                    'is '
                                                                                                                                    'True:\n'
                                                                                                                                    '                '
                                                                                                                                    'result '
                                                                                                                                    '= '
                                                                                                                                    'ledger.complete(owner, '
                                                                                                                                    'op)\n'
                                                                                                                                    '            '
                                                                                                                                    'elif '
                                                                                                                                    'set(body) '
                                                                                                                                    '== '
                                                                                                                                    "{'operation_id', "
                                                                                                                                    "'variables', "
                                                                                                                                    "'source'}:\n"
                                                                                                                                    '                '
                                                                                                                                    'variables '
                                                                                                                                    '= '
                                                                                                                                    "self._chat_console_clean_shared_variables(body['variables'])\n"
                                                                                                                                    '                '
                                                                                                                                    'source '
                                                                                                                                    '= '
                                                                                                                                    "self._chat_console_clean_shared_variables(body['source'], "
                                                                                                                                    'limit=4000)\n'
                                                                                                                                    '                '
                                                                                                                                    '# '
                                                                                                                                    'Refuse '
                                                                                                                                    'silently '
                                                                                                                                    'truncated '
                                                                                                                                    'snapshots; '
                                                                                                                                    'the '
                                                                                                                                    'receipt '
                                                                                                                                    'represents\n'
                                                                                                                                    '                '
                                                                                                                                    '# '
                                                                                                                                    'exactly '
                                                                                                                                    'the '
                                                                                                                                    'submitted '
                                                                                                                                    'semantic '
                                                                                                                                    'payload, '
                                                                                                                                    'not a '
                                                                                                                                    'lossy '
                                                                                                                                    'subset.\n'
                                                                                                                                    '                '
                                                                                                                                    'if '
                                                                                                                                    'variables '
                                                                                                                                    '!= '
                                                                                                                                    "body['variables'] "
                                                                                                                                    'or '
                                                                                                                                    'source '
                                                                                                                                    '!= '
                                                                                                                                    "body['source']:\n"
                                                                                                                                    '                    '
                                                                                                                                    'raise '
                                                                                                                                    "ReceiptError('INVALID_EXPORT_PAYLOAD', "
                                                                                                                                    '400)\n'
                                                                                                                                    '                '
                                                                                                                                    'ledger.reserve(owner, '
                                                                                                                                    'op, '
                                                                                                                                    'variables, '
                                                                                                                                    'source)\n'
                                                                                                                                    '                '
                                                                                                                                    'result '
                                                                                                                                    '= '
                                                                                                                                    'ledger.complete(owner, '
                                                                                                                                    'op)\n'
                                                                                                                                    '            '
                                                                                                                                    'else:\n'
                                                                                                                                    '                '
                                                                                                                                    'raise '
                                                                                                                                    "ReceiptError('INVALID_EXPORT_REQUEST', "
                                                                                                                                    '400)\n'
                                                                                                                                    '            '
                                                                                                                                    "self._send_json({'ok': "
                                                                                                                                    'True, '
                                                                                                                                    '**result})\n'
                                                                                                                                    '        '
                                                                                                                                    'except '
                                                                                                                                    'ReceiptError '
                                                                                                                                    'as '
                                                                                                                                    'exc:\n'
                                                                                                                                    '            '
                                                                                                                                    "self._send_json({'ok': "
                                                                                                                                    'False, '
                                                                                                                                    "'error': "
                                                                                                                                    'str(exc)}, '
                                                                                                                                    'status=HTTPStatus(exc.status))\n'),
                                                                                                                                   (98,
                                                                                                                                    100,
                                                                                                                                    '            '
                                                                                                                                    'self.server.signal("api-chat-console-error", '
                                                                                                                                    'route="shared-variables-export", '
                                                                                                                                    'error=exc)\n'
                                                                                                                                    '            '
                                                                                                                                    'self._send_json({"ok": '
                                                                                                                                    'False, '
                                                                                                                                    '"error": '
                                                                                                                                    'str(exc)}, '
                                                                                                                                    'status=HTTPStatus.BAD_REQUEST)\n',
                                                                                                                                    '            '
                                                                                                                                    "self.server.signal('api-chat-console-error', "
                                                                                                                                    "route='shared-variables-export', "
                                                                                                                                    'error=exc)\n'
                                                                                                                                    '            '
                                                                                                                                    "self._send_json({'ok': "
                                                                                                                                    'False, '
                                                                                                                                    "'error': "
                                                                                                                                    "'EXPORT_OUTCOME_UNCERTAIN'}, "
                                                                                                                                    'status=HTTPStatus.SERVICE_UNAVAILABLE)\n')]}},
 'main_computer/viewport_routes_onlyoffice.py': {'final': 'f2d21855deac9741e071275bfbfb460cbf8833429bbd77f882093489cdabb12f',
                                                 'inputs': {'b9962d2be467f49da1e86cfa02ebc605b48880c0d70739948d62f0dcb6f8904a': [(41,
                                                                                                                                  41,
                                                                                                                                  '',
                                                                                                                                  '        '
                                                                                                                                  '# '
                                                                                                                                  'Compatibility '
                                                                                                                                  'route '
                                                                                                                                  'name, '
                                                                                                                                  'now '
                                                                                                                                  'strictly '
                                                                                                                                  'a '
                                                                                                                                  'read-only '
                                                                                                                                  'receipt '
                                                                                                                                  'resolution.\n'
                                                                                                                                  '        '
                                                                                                                                  '# A URL '
                                                                                                                                  '(including '
                                                                                                                                  'historical '
                                                                                                                                  'blob '
                                                                                                                                  'IDs) '
                                                                                                                                  'must '
                                                                                                                                  'never '
                                                                                                                                  'create '
                                                                                                                                  'a '
                                                                                                                                  'workbook.\n'
                                                                                                                                  '        '
                                                                                                                                  'from '
                                                                                                                                  'main_computer.mcel_navigation_receipts '
                                                                                                                                  'import '
                                                                                                                                  'for_handler, '
                                                                                                                                  'ReceiptError\n'),
                                                                                                                                 (42,
                                                                                                                                  43,
                                                                                                                                  '            '
                                                                                                                                  'from '
                                                                                                                                  'main_computer.onlyoffice_programs '
                                                                                                                                  'import '
                                                                                                                                  'LOCK, '
                                                                                                                                  'variables_xlsx, '
                                                                                                                                  'validate_program\n',
                                                                                                                                  '            '
                                                                                                                                  'ledger, '
                                                                                                                                  'owner = '
                                                                                                                                  'for_handler(self, '
                                                                                                                                  'create=False)\n'),
                                                                                                                                 (44,
                                                                                                                                  68,
                                                                                                                                  '            '
                                                                                                                                  'blob_id '
                                                                                                                                  '= '
                                                                                                                                  "str(body.get('blob_id') "
                                                                                                                                  "or '')\n"
                                                                                                                                  '            '
                                                                                                                                  'blob = '
                                                                                                                                  "json.loads(self._chat_console_shared_variables_path(blob_id).read_text(encoding='utf-8'))\n"
                                                                                                                                  '            '
                                                                                                                                  'if '
                                                                                                                                  "blob.get('kind') "
                                                                                                                                  '!= '
                                                                                                                                  "'chat-console-shared-variables':\n"
                                                                                                                                  '                '
                                                                                                                                  'raise '
                                                                                                                                  "ValueError('Invalid "
                                                                                                                                  'shared '
                                                                                                                                  'variable '
                                                                                                                                  "blob')\n"
                                                                                                                                  '            '
                                                                                                                                  'variables '
                                                                                                                                  '= '
                                                                                                                                  "self._chat_console_clean_shared_variables(blob.get('variables'))\n"
                                                                                                                                  '            '
                                                                                                                                  'source '
                                                                                                                                  '= '
                                                                                                                                  "blob.get('source') "
                                                                                                                                  'or {}\n'
                                                                                                                                  '            '
                                                                                                                                  'thread '
                                                                                                                                  '= '
                                                                                                                                  "str(source.get('thread_id') "
                                                                                                                                  'or '
                                                                                                                                  "source.get('active_thread_id') "
                                                                                                                                  "or '')\n"
                                                                                                                                  '            '
                                                                                                                                  'data = '
                                                                                                                                  'variables_xlsx(variables)\n'
                                                                                                                                  '            '
                                                                                                                                  '# Each '
                                                                                                                                  'invocation '
                                                                                                                                  'creates '
                                                                                                                                  'a fresh '
                                                                                                                                  'native '
                                                                                                                                  'workbook; '
                                                                                                                                  'no '
                                                                                                                                  'overwrite.\n'
                                                                                                                                  '            '
                                                                                                                                  'import '
                                                                                                                                  'uuid\n'
                                                                                                                                  '            '
                                                                                                                                  'name = '
                                                                                                                                  "'Chat "
                                                                                                                                  "variables-' "
                                                                                                                                  '+ '
                                                                                                                                  'uuid.uuid4().hex[:16] '
                                                                                                                                  '+ '
                                                                                                                                  "'.xlsx'\n"
                                                                                                                                  '            '
                                                                                                                                  'with '
                                                                                                                                  'LOCK:\n'
                                                                                                                                  '                '
                                                                                                                                  'path = '
                                                                                                                                  'self._onlyoffice_safe_path(name, '
                                                                                                                                  'must_exist=False)\n'
                                                                                                                                  '                '
                                                                                                                                  'if '
                                                                                                                                  'path.exists():\n'
                                                                                                                                  '                    '
                                                                                                                                  'raise '
                                                                                                                                  "ValueError('Workbook "
                                                                                                                                  'already '
                                                                                                                                  "exists')\n"
                                                                                                                                  '                '
                                                                                                                                  'value = '
                                                                                                                                  "validate_program({'thread': "
                                                                                                                                  'thread, '
                                                                                                                                  "'cells': "
                                                                                                                                  '{}})\n'
                                                                                                                                  '                '
                                                                                                                                  'meta = '
                                                                                                                                  'self._onlyoffice_program_path(path)\n'
                                                                                                                                  '                '
                                                                                                                                  'self._onlyoffice_atomic_write(path, '
                                                                                                                                  'data)\n'
                                                                                                                                  '                '
                                                                                                                                  'try:\n'
                                                                                                                                  '                    '
                                                                                                                                  'self._onlyoffice_atomic_write(meta, '
                                                                                                                                  "json.dumps(value).encode('utf-8'))\n"
                                                                                                                                  '                '
                                                                                                                                  'except '
                                                                                                                                  'Exception:\n'
                                                                                                                                  '                    '
                                                                                                                                  'path.unlink(missing_ok=True)\n'
                                                                                                                                  '                    '
                                                                                                                                  'raise\n'
                                                                                                                                  '            '
                                                                                                                                  "self._send_json({'ok': "
                                                                                                                                  'True, '
                                                                                                                                  '**self._onlyoffice_file_payload(path)})\n',
                                                                                                                                  '            '
                                                                                                                                  'if '
                                                                                                                                  'set(body) '
                                                                                                                                  '!= '
                                                                                                                                  "{'blob_id'}:\n"
                                                                                                                                  '                '
                                                                                                                                  'raise '
                                                                                                                                  "ReceiptError('INVALID_RECEIPT_LOOKUP', "
                                                                                                                                  '400)\n'
                                                                                                                                  '            '
                                                                                                                                  'result '
                                                                                                                                  '= '
                                                                                                                                  'ledger.lookup(owner, '
                                                                                                                                  "body['blob_id'])\n"
                                                                                                                                  '            '
                                                                                                                                  "self._send_json({'ok': "
                                                                                                                                  'True, '
                                                                                                                                  '**result})\n'
                                                                                                                                  '        '
                                                                                                                                  'except '
                                                                                                                                  'ReceiptError '
                                                                                                                                  'as '
                                                                                                                                  'exc:\n'
                                                                                                                                  '            '
                                                                                                                                  "self._send_json({'ok': "
                                                                                                                                  'False, '
                                                                                                                                  "'error': "
                                                                                                                                  'str(exc)}, '
                                                                                                                                  'status=HTTPStatus(exc.status))\n'),
                                                                                                                                 (69,
                                                                                                                                  70,
                                                                                                                                  '            '
                                                                                                                                  "self._send_json({'ok': "
                                                                                                                                  'False, '
                                                                                                                                  "'error': "
                                                                                                                                  'str(exc)}, '
                                                                                                                                  'status=HTTPStatus.BAD_REQUEST)\n',
                                                                                                                                  '            '
                                                                                                                                  "self.server.signal('api-onlyoffice-error', "
                                                                                                                                  "route='resolve-chat-export', "
                                                                                                                                  'error=exc)\n'
                                                                                                                                  '            '
                                                                                                                                  "self._send_json({'ok': "
                                                                                                                                  'False, '
                                                                                                                                  "'error': "
                                                                                                                                  "'RECEIPT_LOOKUP_UNAVAILABLE'}, "
                                                                                                                                  'status=HTTPStatus.SERVICE_UNAVAILABLE)\n')]}},
 'main_computer/web/applications/scripts/chat-console.js': {'final': '4c9f099cdadd9b00754bc52ded74c5dab7b18f1e781ac6b4ce50f8fb6ba43aa7',
                                                            'inputs': {'49487a1623cebdfc556da7201f429ea63f8e804db583c93315614a7ec0621916': [(3934,
                                                                                                                                             3935,
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'chatConsoleNavigationRuns.size>0||chatConsoleActiveAiRequests.size>0||\n',
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'chatConsoleExportsInFlight.size>0||chatConsoleNavigationRuns.size>0||chatConsoleActiveAiRequests.size>0||\n'),
                                                                                                                                            (3996,
                                                                                                                                             3997,
                                                                                                                                             '          '
                                                                                                                                             'chatConsoleSaveStatus.textContent '
                                                                                                                                             '= '
                                                                                                                                             'error.message '
                                                                                                                                             '|| '
                                                                                                                                             '"shared '
                                                                                                                                             'variable '
                                                                                                                                             'export '
                                                                                                                                             'failed";\n',
                                                                                                                                             '          '
                                                                                                                                             'chatConsoleSetStatus(error.message '
                                                                                                                                             '|| '
                                                                                                                                             '"shared '
                                                                                                                                             'variable '
                                                                                                                                             'export '
                                                                                                                                             'failed");\n'),
                                                                                                                                            (4100,
                                                                                                                                             4104,
                                                                                                                                             '    '
                                                                                                                                             'async '
                                                                                                                                             'function '
                                                                                                                                             'exportChatConsoleVariablesToSpreadsheet() '
                                                                                                                                             '{\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'variables '
                                                                                                                                             '= '
                                                                                                                                             'typeof '
                                                                                                                                             'chatConsoleVariableSnapshot '
                                                                                                                                             '=== '
                                                                                                                                             '"function" '
                                                                                                                                             '? '
                                                                                                                                             'chatConsoleVariableSnapshot() '
                                                                                                                                             ': '
                                                                                                                                             '{};\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(!variables '
                                                                                                                                             '|| '
                                                                                                                                             '!Object.keys(variables).length) '
                                                                                                                                             '{\n'
                                                                                                                                             '        '
                                                                                                                                             'throw '
                                                                                                                                             'new '
                                                                                                                                             'Error("No '
                                                                                                                                             'shared '
                                                                                                                                             'variables '
                                                                                                                                             'are '
                                                                                                                                             'available '
                                                                                                                                             'to '
                                                                                                                                             'export.");\n',
                                                                                                                                             '    '
                                                                                                                                             '// '
                                                                                                                                             'Persist '
                                                                                                                                             'the '
                                                                                                                                             'original '
                                                                                                                                             'intent '
                                                                                                                                             'before '
                                                                                                                                             'sending '
                                                                                                                                             'any '
                                                                                                                                             'request. '
                                                                                                                                             'Only '
                                                                                                                                             'a '
                                                                                                                                             'deliberate\n'
                                                                                                                                             '    '
                                                                                                                                             '// '
                                                                                                                                             'new-export '
                                                                                                                                             'action '
                                                                                                                                             'can '
                                                                                                                                             'replace '
                                                                                                                                             'a '
                                                                                                                                             'completed '
                                                                                                                                             'operation. '
                                                                                                                                             'An '
                                                                                                                                             'uncertain '
                                                                                                                                             'response\n'
                                                                                                                                             '    '
                                                                                                                                             '// '
                                                                                                                                             'keeps '
                                                                                                                                             'the '
                                                                                                                                             'original '
                                                                                                                                             'snapshot '
                                                                                                                                             'and '
                                                                                                                                             'id; '
                                                                                                                                             'retries '
                                                                                                                                             'never '
                                                                                                                                             'synthesize '
                                                                                                                                             'a '
                                                                                                                                             'new '
                                                                                                                                             'id.\n'
                                                                                                                                             '    '
                                                                                                                                             'const '
                                                                                                                                             'chatConsoleExportsInFlight '
                                                                                                                                             '= '
                                                                                                                                             'new '
                                                                                                                                             'Set();\n'
                                                                                                                                             '    '
                                                                                                                                             'const '
                                                                                                                                             'chatConsoleExportKey '
                                                                                                                                             '= '
                                                                                                                                             'thread '
                                                                                                                                             '=> '
                                                                                                                                             '"mcel.chat-export.v1:" '
                                                                                                                                             '+ '
                                                                                                                                             'encodeURIComponent(thread);\n'
                                                                                                                                             '    '
                                                                                                                                             'function '
                                                                                                                                             'chatConsoleReadExport(thread) '
                                                                                                                                             '{\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'raw '
                                                                                                                                             '= '
                                                                                                                                             'localStorage.getItem(chatConsoleExportKey(thread));\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(raw '
                                                                                                                                             '=== '
                                                                                                                                             'null) '
                                                                                                                                             'return '
                                                                                                                                             'null;\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'entry '
                                                                                                                                             '= '
                                                                                                                                             'JSON.parse(raw);\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(!entry '
                                                                                                                                             '|| '
                                                                                                                                             '!/^[a-f0-9]{32}$/.test(entry.id) '
                                                                                                                                             '|| '
                                                                                                                                             'entry.thread '
                                                                                                                                             '!== '
                                                                                                                                             'thread '
                                                                                                                                             '||\n'
                                                                                                                                             '          '
                                                                                                                                             '!["pending", '
                                                                                                                                             '"completed"].includes(entry.state) '
                                                                                                                                             '||\n'
                                                                                                                                             '          '
                                                                                                                                             '(entry.state '
                                                                                                                                             '=== '
                                                                                                                                             '"pending" '
                                                                                                                                             '&& '
                                                                                                                                             '(entry.request?.operation_id '
                                                                                                                                             '!== '
                                                                                                                                             'entry.id '
                                                                                                                                             '|| '
                                                                                                                                             'entry.request?.source?.thread_id '
                                                                                                                                             '!== '
                                                                                                                                             'thread)))\n'
                                                                                                                                             '        '
                                                                                                                                             'throw '
                                                                                                                                             'Error("Invalid '
                                                                                                                                             'saved '
                                                                                                                                             'export '
                                                                                                                                             'intent; '
                                                                                                                                             'recovery '
                                                                                                                                             'refused.");\n'
                                                                                                                                             '      '
                                                                                                                                             'return '
                                                                                                                                             'entry;\n'
                                                                                                                                             '    '
                                                                                                                                             '}\n'
                                                                                                                                             '    '
                                                                                                                                             'function '
                                                                                                                                             'chatConsoleSaveExport(thread, '
                                                                                                                                             'entry) '
                                                                                                                                             '{\n'
                                                                                                                                             '      '
                                                                                                                                             'localStorage.setItem(chatConsoleExportKey(thread), '
                                                                                                                                             'JSON.stringify(entry));\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(chatConsoleReadExport(thread)?.id '
                                                                                                                                             '!== '
                                                                                                                                             'entry.id) '
                                                                                                                                             'throw '
                                                                                                                                             'Error("Export '
                                                                                                                                             'intent '
                                                                                                                                             'could '
                                                                                                                                             'not '
                                                                                                                                             'be '
                                                                                                                                             'persisted.");\n'
                                                                                                                                             '    '
                                                                                                                                             '}\n'
                                                                                                                                             '    '
                                                                                                                                             'async '
                                                                                                                                             'function '
                                                                                                                                             'exportChatConsoleVariablesToSpreadsheet({fresh=false, '
                                                                                                                                             'expectedThread=chatConsoleState?.id, '
                                                                                                                                             'popup=null}={}) '
                                                                                                                                             '{\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'thread=String(expectedThread||"");\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(!thread '
                                                                                                                                             '|| '
                                                                                                                                             'chatConsoleState?.id!==thread) '
                                                                                                                                             'throw '
                                                                                                                                             'Error("Export '
                                                                                                                                             'source '
                                                                                                                                             'thread '
                                                                                                                                             'changed.");\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'snapshot=typeof '
                                                                                                                                             'chatConsoleVariableSnapshot==="function"?chatConsoleVariableSnapshot():JSON.parse(JSON.stringify(chatConsoleState?.variables||{}));\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'source={application:"chat-console",thread_id:thread,active_thread_id:thread,\n'
                                                                                                                                             '        '
                                                                                                                                             'thread_title:chatConsoleState?.title||"",selected_cell_id:chatConsoleState?.selected_cell_id||"",\n'
                                                                                                                                             '        '
                                                                                                                                             'cell_count:Array.isArray(chatConsoleState?.cells)?chatConsoleState.cells.length:0,exported_at:chatConsoleNow()};\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'run=async()=>{\n'
                                                                                                                                             '        '
                                                                                                                                             'if(chatConsoleState?.id!==thread)throw '
                                                                                                                                             'Error("Export '
                                                                                                                                             'source '
                                                                                                                                             'thread '
                                                                                                                                             'changed.");\n'
                                                                                                                                             '        '
                                                                                                                                             'let '
                                                                                                                                             'entry=chatConsoleReadExport(thread);\n'
                                                                                                                                             '        '
                                                                                                                                             'if(fresh&&entry?.state==="pending")throw '
                                                                                                                                             'Error("Recover '
                                                                                                                                             'the '
                                                                                                                                             'unresolved '
                                                                                                                                             'export '
                                                                                                                                             'before '
                                                                                                                                             'starting '
                                                                                                                                             'another.");\n'
                                                                                                                                             '        '
                                                                                                                                             'if(!entry||fresh){\n'
                                                                                                                                             '          '
                                                                                                                                             'if(!snapshot||!Object.keys(snapshot).length)throw '
                                                                                                                                             'Error("No '
                                                                                                                                             'shared '
                                                                                                                                             'variables '
                                                                                                                                             'are '
                                                                                                                                             'available '
                                                                                                                                             'to '
                                                                                                                                             'export.");\n'
                                                                                                                                             '          '
                                                                                                                                             'const '
                                                                                                                                             'id=Array.from(crypto.getRandomValues(new '
                                                                                                                                             'Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");\n'
                                                                                                                                             '          '
                                                                                                                                             'entry={id,thread,state:"pending",request:{operation_id:id,variables:snapshot,source}};\n'
                                                                                                                                             '          '
                                                                                                                                             'if(new '
                                                                                                                                             'TextEncoder().encode(JSON.stringify(entry.request)).length>1000000)throw '
                                                                                                                                             'Error("Export '
                                                                                                                                             'size '
                                                                                                                                             'limit '
                                                                                                                                             'exceeded.");\n'
                                                                                                                                             '          '
                                                                                                                                             'chatConsoleSaveExport(thread,entry);\n'
                                                                                                                                             '        '
                                                                                                                                             '}\n'
                                                                                                                                             '        '
                                                                                                                                             'chatConsoleSetStatus("resolving '
                                                                                                                                             'spreadsheet '
                                                                                                                                             'export...");\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'response=await '
                                                                                                                                             'fetch("/api/applications/chat-console/shared-variables/export",{\n'
                                                                                                                                             '          '
                                                                                                                                             'method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},\n'
                                                                                                                                             '          '
                                                                                                                                             'body:JSON.stringify(entry.state==="pending"?entry.request:{operation_id:entry.id,resume:true})\n'
                                                                                                                                             '        '
                                                                                                                                             '});\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'data=await '
                                                                                                                                             'response.json().catch(()=>({}));\n'
                                                                                                                                             '        '
                                                                                                                                             'if(!response.ok||data.ok!==true){\n'
                                                                                                                                             '          '
                                                                                                                                             '// '
                                                                                                                                             'These '
                                                                                                                                             'explicit '
                                                                                                                                             'validation '
                                                                                                                                             'refusals '
                                                                                                                                             'occur '
                                                                                                                                             'before '
                                                                                                                                             'reservation. '
                                                                                                                                             'Do '
                                                                                                                                             'not\n'
                                                                                                                                             '          '
                                                                                                                                             '// '
                                                                                                                                             'clear '
                                                                                                                                             'the '
                                                                                                                                             'persisted '
                                                                                                                                             'intent '
                                                                                                                                             'on '
                                                                                                                                             'transport '
                                                                                                                                             'errors, '
                                                                                                                                             'conflicts '
                                                                                                                                             'or '
                                                                                                                                             '5xx.\n'
                                                                                                                                             '          '
                                                                                                                                             'if(response.status===400&&["INVALID_EXPORT_PAYLOAD","EXPORT_SIZE_LIMIT","NO_SHARED_VARIABLES"].includes(data.error)&&chatConsoleReadExport(thread)?.id===entry.id)\n'
                                                                                                                                             '            '
                                                                                                                                             'localStorage.removeItem(chatConsoleExportKey(thread));\n'
                                                                                                                                             '          '
                                                                                                                                             'throw '
                                                                                                                                             'Error(data.error||`Export '
                                                                                                                                             'outcome '
                                                                                                                                             'uncertain '
                                                                                                                                             '(HTTP '
                                                                                                                                             '${response.status}); '
                                                                                                                                             'recover '
                                                                                                                                             'the '
                                                                                                                                             'same '
                                                                                                                                             'export.`);\n'
                                                                                                                                             '        '
                                                                                                                                             '}\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'destination=McelResourceNavigation.completedExportDestination(data,entry.id);\n'
                                                                                                                                             '        '
                                                                                                                                             'chatConsoleSaveExport(thread,{id:entry.id,thread,state:"completed"});\n'
                                                                                                                                             '        '
                                                                                                                                             'if(popup){if(!popup.closed){try{popup.location.replace(new '
                                                                                                                                             'URL(destination.href,location.origin).href);}catch(_){popup.close();}}}\n'
                                                                                                                                             '        '
                                                                                                                                             'else '
                                                                                                                                             'window.open(destination.href,"_blank","noopener");\n'
                                                                                                                                             '        '
                                                                                                                                             'if(chatConsoleState?.id===thread){chatConsoleSetStatus(`shared '
                                                                                                                                             'variables '
                                                                                                                                             'exported '
                                                                                                                                             '(${data.count}); '
                                                                                                                                             'use '
                                                                                                                                             'Open '
                                                                                                                                             'exported '
                                                                                                                                             'spreadsheet '
                                                                                                                                             'if '
                                                                                                                                             'the '
                                                                                                                                             'tab '
                                                                                                                                             'was '
                                                                                                                                             'blocked`);chatConsoleRefreshExportControls();}\n'
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'data;\n'
                                                                                                                                             '      '
                                                                                                                                             '};\n'
                                                                                                                                             '      '
                                                                                                                                             'if(chatConsoleExportsInFlight.has(thread))throw '
                                                                                                                                             'Error("Export '
                                                                                                                                             'already '
                                                                                                                                             'in '
                                                                                                                                             'progress.");\n'
                                                                                                                                             '      '
                                                                                                                                             'chatConsoleExportsInFlight.add(thread);\n'
                                                                                                                                             '      '
                                                                                                                                             'try{\n'
                                                                                                                                             '        '
                                                                                                                                             '// '
                                                                                                                                             'Same-origin '
                                                                                                                                             'tabs '
                                                                                                                                             'serialize '
                                                                                                                                             'recovery '
                                                                                                                                             'of '
                                                                                                                                             'a '
                                                                                                                                             "notebook's "
                                                                                                                                             'pending '
                                                                                                                                             'intent.\n'
                                                                                                                                             '        '
                                                                                                                                             'if(navigator.locks?.request)return '
                                                                                                                                             'await '
                                                                                                                                             'navigator.locks.request(chatConsoleExportKey(thread),{ifAvailable:true},lock=>{\n'
                                                                                                                                             '          '
                                                                                                                                             'if(!lock)throw '
                                                                                                                                             'Error("An '
                                                                                                                                             'export '
                                                                                                                                             'for '
                                                                                                                                             'this '
                                                                                                                                             'thread '
                                                                                                                                             'is '
                                                                                                                                             'already '
                                                                                                                                             'in '
                                                                                                                                             'progress '
                                                                                                                                             'in '
                                                                                                                                             'another '
                                                                                                                                             'tab.");return '
                                                                                                                                             'run();\n'
                                                                                                                                             '        '
                                                                                                                                             '});\n'
                                                                                                                                             '        '
                                                                                                                                             '// '
                                                                                                                                             'Older '
                                                                                                                                             'browsers '
                                                                                                                                             'cannot '
                                                                                                                                             'coordinate '
                                                                                                                                             'tabs; '
                                                                                                                                             'server '
                                                                                                                                             'idempotence '
                                                                                                                                             'still\n'
                                                                                                                                             '        '
                                                                                                                                             '// '
                                                                                                                                             'serializes '
                                                                                                                                             'a '
                                                                                                                                             'repeated '
                                                                                                                                             'operation '
                                                                                                                                             'ID. '
                                                                                                                                             'Distinct '
                                                                                                                                             'explicit '
                                                                                                                                             'clicks '
                                                                                                                                             'remain '
                                                                                                                                             'distinct.\n'
                                                                                                                                             '        '
                                                                                                                                             'return '
                                                                                                                                             'await '
                                                                                                                                             'run();\n'
                                                                                                                                             '      '
                                                                                                                                             '}finally{chatConsoleExportsInFlight.delete(thread);}\n'
                                                                                                                                             '    '
                                                                                                                                             '}\n'
                                                                                                                                             '    '
                                                                                                                                             'function '
                                                                                                                                             'chatConsoleRefreshExportControls(){\n'
                                                                                                                                             '      '
                                                                                                                                             'for(const '
                                                                                                                                             'target '
                                                                                                                                             'of '
                                                                                                                                             'chatConsoleNotebookTargets()){\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'controls=target.querySelector("[data-chat-export-controls]");\n'
                                                                                                                                             '        '
                                                                                                                                             'if(controls)controls.replaceWith(chatConsoleExportControls(target));\n'),
                                                                                                                                            (4105,
                                                                                                                                             4125,
                                                                                                                                             '      '
                                                                                                                                             'chatConsoleSetStatus("exporting '
                                                                                                                                             'shared '
                                                                                                                                             'variables...");\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'response '
                                                                                                                                             '= '
                                                                                                                                             'await '
                                                                                                                                             'fetch("/api/applications/chat-console/shared-variables/export", '
                                                                                                                                             '{\n'
                                                                                                                                             '        '
                                                                                                                                             'method: '
                                                                                                                                             '"POST",\n'
                                                                                                                                             '        '
                                                                                                                                             'headers: '
                                                                                                                                             '{"Content-Type": '
                                                                                                                                             '"application/json"},\n'
                                                                                                                                             '        '
                                                                                                                                             'body: '
                                                                                                                                             'JSON.stringify({\n'
                                                                                                                                             '          '
                                                                                                                                             'variables,\n'
                                                                                                                                             '          '
                                                                                                                                             'source: '
                                                                                                                                             '{\n'
                                                                                                                                             '            '
                                                                                                                                             'application: '
                                                                                                                                             '"chat-console",\n'
                                                                                                                                             '            '
                                                                                                                                             'thread_id: '
                                                                                                                                             'chatConsoleState?.id '
                                                                                                                                             '|| '
                                                                                                                                             '"",\n'
                                                                                                                                             '            '
                                                                                                                                             'active_thread_id: '
                                                                                                                                             'chatConsoleState?.id '
                                                                                                                                             '|| '
                                                                                                                                             '"",\n'
                                                                                                                                             '            '
                                                                                                                                             'thread_title: '
                                                                                                                                             'chatConsoleState?.title '
                                                                                                                                             '|| '
                                                                                                                                             '"",\n'
                                                                                                                                             '            '
                                                                                                                                             'selected_cell_id: '
                                                                                                                                             'chatConsoleState?.selected_cell_id '
                                                                                                                                             '|| '
                                                                                                                                             '"",\n'
                                                                                                                                             '            '
                                                                                                                                             'cell_count: '
                                                                                                                                             'Array.isArray(chatConsoleState?.cells) '
                                                                                                                                             '? '
                                                                                                                                             'chatConsoleState.cells.length '
                                                                                                                                             ': '
                                                                                                                                             '0,\n'
                                                                                                                                             '            '
                                                                                                                                             'exported_at: '
                                                                                                                                             'chatConsoleNow(),\n'
                                                                                                                                             '          '
                                                                                                                                             '},\n'
                                                                                                                                             '        '
                                                                                                                                             '})\n'
                                                                                                                                             '      '
                                                                                                                                             '});\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'data '
                                                                                                                                             '= '
                                                                                                                                             'await '
                                                                                                                                             'response.json().catch(() '
                                                                                                                                             '=> '
                                                                                                                                             '({}));\n'
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(!response.ok '
                                                                                                                                             '|| '
                                                                                                                                             'data.ok '
                                                                                                                                             '=== '
                                                                                                                                             'false) '
                                                                                                                                             '{\n'
                                                                                                                                             '        '
                                                                                                                                             'throw '
                                                                                                                                             'new '
                                                                                                                                             'Error(data.error '
                                                                                                                                             '|| '
                                                                                                                                             '`shared '
                                                                                                                                             'variable '
                                                                                                                                             'export '
                                                                                                                                             'returned '
                                                                                                                                             '${response.status}`);\n',
                                                                                                                                             '    '
                                                                                                                                             '}\n'
                                                                                                                                             '    '
                                                                                                                                             'function '
                                                                                                                                             'chatConsoleExportControls(target) '
                                                                                                                                             '{\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'thread=String(chatConsoleState?.id||""), '
                                                                                                                                             'group=document.createElement("div");\n'
                                                                                                                                             '      '
                                                                                                                                             'group.className="chat-console-insert-strip";group.dataset.chatExportControls="true";\n'
                                                                                                                                             '      '
                                                                                                                                             'const '
                                                                                                                                             'host=target.closest("[data-chat-console-embed]"), '
                                                                                                                                             'session=host&&chatConsoleEmbeddedSessions.get(host);\n'
                                                                                                                                             '      '
                                                                                                                                             'function '
                                                                                                                                             'launch(fresh,event){\n'
                                                                                                                                             '        '
                                                                                                                                             'if(!group.isConnected||!target.isConnected||chatConsoleState?.id!==thread||(host&&chatConsoleEmbeddedSessions.get(host)!==session))return;\n'
                                                                                                                                             '        '
                                                                                                                                             'let '
                                                                                                                                             'popup=null;\n'
                                                                                                                                             '        '
                                                                                                                                             'if(event.isTrusted){try{popup=window.open("about:blank","_blank");if(popup)popup.opener=null;}catch(_){popup=null;}}\n'
                                                                                                                                             '        '
                                                                                                                                             'exportChatConsoleVariablesToSpreadsheet({fresh,expectedThread:thread,popup}).catch(error=>{\n'
                                                                                                                                             '          '
                                                                                                                                             'if(popup&&!popup.closed)popup.close();\n'
                                                                                                                                             '          '
                                                                                                                                             'if(chatConsoleState?.id===thread){chatConsoleSetStatus(error.message||"Export '
                                                                                                                                             'outcome '
                                                                                                                                             'uncertain; '
                                                                                                                                             'recover '
                                                                                                                                             'the '
                                                                                                                                             'same '
                                                                                                                                             'export.");chatConsoleRefreshExportControls();}\n'
                                                                                                                                             '        '
                                                                                                                                             '});\n'),
                                                                                                                                            (4126,
                                                                                                                                             4128,
                                                                                                                                             '      '
                                                                                                                                             'if '
                                                                                                                                             '(!data.spreadsheet_url) '
                                                                                                                                             '{\n'
                                                                                                                                             '        '
                                                                                                                                             'throw '
                                                                                                                                             'new '
                                                                                                                                             'Error("Spreadsheet '
                                                                                                                                             'import '
                                                                                                                                             'URL '
                                                                                                                                             'was '
                                                                                                                                             'not '
                                                                                                                                             'returned.");\n',
                                                                                                                                             '      '
                                                                                                                                             'let '
                                                                                                                                             'saved=null;try{saved=chatConsoleReadExport(thread);}catch(_){/* '
                                                                                                                                             'show '
                                                                                                                                             'recovery '
                                                                                                                                             'action; '
                                                                                                                                             'execution '
                                                                                                                                             'fails '
                                                                                                                                             'closed '
                                                                                                                                             '*/}\n'
                                                                                                                                             '      '
                                                                                                                                             'group.append(chatConsoleButton(saved?.state==="pending"?"Recover '
                                                                                                                                             'spreadsheet '
                                                                                                                                             'export":saved?.state==="completed"?"Open '
                                                                                                                                             'exported '
                                                                                                                                             'spreadsheet":"Export '
                                                                                                                                             'variables '
                                                                                                                                             'to '
                                                                                                                                             'spreadsheet",event=>launch(false,event)));\n'
                                                                                                                                             '      '
                                                                                                                                             'if(saved?.state==="completed")group.append(chatConsoleButton("New '
                                                                                                                                             'spreadsheet '
                                                                                                                                             'export",event=>launch(true,event)));\n'
                                                                                                                                             '      '
                                                                                                                                             'if(saved?.state==="completed"){\n'
                                                                                                                                             '        '
                                                                                                                                             'const '
                                                                                                                                             'link=document.createElement("a");link.href="/applications/onlyoffice?chat_vars="+saved.id;link.target="_blank";link.rel="noopener";link.textContent="Open '
                                                                                                                                             'workbook '
                                                                                                                                             'link";group.append(link);\n'),
                                                                                                                                            (4129,
                                                                                                                                             4132,
                                                                                                                                             '      '
                                                                                                                                             'window.open(data.spreadsheet_url, '
                                                                                                                                             '"_blank", '
                                                                                                                                             '"noopener");\n'
                                                                                                                                             '      '
                                                                                                                                             'chatConsoleSetStatus(`shared '
                                                                                                                                             'variables '
                                                                                                                                             'exported '
                                                                                                                                             '(${data.count '
                                                                                                                                             '|| '
                                                                                                                                             'Object.keys(variables).length})`);\n'
                                                                                                                                             '      '
                                                                                                                                             'return '
                                                                                                                                             'data;\n',
                                                                                                                                             '      '
                                                                                                                                             'return '
                                                                                                                                             'group;\n'),
                                                                                                                                            (4220,
                                                                                                                                             4220,
                                                                                                                                             '',
                                                                                                                                             '          '
                                                                                                                                             'const '
                                                                                                                                             'controls=target.querySelector("[data-chat-export-controls]");\n'
                                                                                                                                             '          '
                                                                                                                                             'if(controls&&!controls.contains(document.activeElement))controls.replaceWith(chatConsoleExportControls(target));\n'),
                                                                                                                                            (4235,
                                                                                                                                             4235,
                                                                                                                                             '',
                                                                                                                                             '      '
                                                                                                                                             'target.append(chatConsoleExportControls(target));\n')]}},
 'main_computer/web/applications/scripts/mcel-onlyoffice-port.js': {'final': '9c625faa3c0fb2457c1fa799fea70e09214a0b93925a634fc19a49391b8afd73',
                                                                    'inputs': {'7b82760696d46c82fcd797793261a14dd9290d0ad17d8c4c7e9fe2d40c6dc1e2': [(7,
                                                                                                                                                     8,
                                                                                                                                                     '    '
                                                                                                                                                     "'import-chat-variables':['workbook-writer','import-chat','importChatVariables','source-write',['blob']],\n",
                                                                                                                                                     '    '
                                                                                                                                                     "'import-chat-variables':['workbook-reader','import-chat','importChatVariables','external-read',['blob']],\n"),
                                                                                                                                                    (143,
                                                                                                                                                     144,
                                                                                                                                                     '        '
                                                                                                                                                     'case '
                                                                                                                                                     "'importChatVariables':{if(!/^[a-f0-9]{32}$/.test(a.blob))throw "
                                                                                                                                                     "Error('INVALID_CHAT_BLOB');const "
                                                                                                                                                     'd=await '
                                                                                                                                                     "post('import-chat-variables',{blob_id:a.blob});const "
                                                                                                                                                     'updated=await '
                                                                                                                                                     'list();writtenPath=String(d.path);return '
                                                                                                                                                     'updated;}\n',
                                                                                                                                                     '        '
                                                                                                                                                     'case '
                                                                                                                                                     "'importChatVariables':{if(!/^[a-f0-9]{32}$/.test(a.blob))throw "
                                                                                                                                                     "Error('INVALID_CHAT_BLOB');const "
                                                                                                                                                     'd=await '
                                                                                                                                                     "post('import-chat-variables',{blob_id:a.blob});if(d.schema!=='mcel.navigation-export-receipt.v1'||d.status!=='completed'||d.operation_id!==a.blob||!/^Chat "
                                                                                                                                                     'variables-[a-f0-9]{32}\\.xlsx$/.test(d.path))throw '
                                                                                                                                                     "Error('INVALID_EXPORT_RECEIPT');const "
                                                                                                                                                     'updated=await '
                                                                                                                                                     'list(settlement);if(!updated.some(row=>row.path===d.path))throw '
                                                                                                                                                     "Error('COMPLETED_RESOURCE_MISSING');if(!settlement)throw "
                                                                                                                                                     "Error('ONLYOFFICE_READ_SETTLEMENT_REQUIRED');settlement.stageCommit(()=>{writtenPath=d.path;});return "
                                                                                                                                                     'updated;}\n')]}},
 'main_computer/web/applications/scripts/mcel-resource-navigation.js': {'final': '77956cfa426d7e839418bcbabe905269befbc2a469d53a760ddf952894ac124d',
                                                                        'inputs': {'c89d45a0cfe5ce44cc6fa356944aa4fbb4abc2ea5a5959f287548408f295d065': [(313,
                                                                                                                                                         314,
                                                                                                                                                         '  '
                                                                                                                                                         'global.McelResourceNavigation=Object.freeze({create,schema,receiptSchema});\n',
                                                                                                                                                         '  '
                                                                                                                                                         'function '
                                                                                                                                                         'completedExportDestination(receipt, '
                                                                                                                                                         'id) '
                                                                                                                                                         '{\n'
                                                                                                                                                         '    '
                                                                                                                                                         "require(record(receipt)&&receipt.schema==='mcel.navigation-export-receipt.v1'&&receipt.status==='completed'&&receipt.effect==='workbook-created'&&/^[a-f0-9]{32}$/.test(id)&&receipt.operation_id===id&&receipt.id===id,'export-receipt-invalid');\n"
                                                                                                                                                         '    '
                                                                                                                                                         'const '
                                                                                                                                                         "href='/applications/onlyoffice?chat_vars='+id;\n"
                                                                                                                                                         '    '
                                                                                                                                                         'require(receipt.spreadsheet_url===href&&/^Chat '
                                                                                                                                                         "variables-[a-f0-9]{32}\\.xlsx$/.test(receipt.path),'export-destination-invalid');\n"
                                                                                                                                                         '    '
                                                                                                                                                         'return '
                                                                                                                                                         "Object.freeze({schema:'mcel.navigation-export-destination.v1',appId:'onlyoffice',placement:'new-tab',href,handoffId:id});\n"
                                                                                                                                                         '  '
                                                                                                                                                         '}\n'
                                                                                                                                                         '  '
                                                                                                                                                         'global.McelResourceNavigation=Object.freeze({create,schema,receiptSchema,completedExportDestination});\n')]}},
 'main_computer/web/applications.html': {'final': '467e6baf24b70d04d65df7121b5c956347f6abe280ac0a6c9c57518e71763520',
                                         'inputs': {'9e539360167c37ba80460b5799055be94eb63974690ebd298716abbfed8cc09a': [(290,
                                                                                                                          290,
                                                                                                                          '',
                                                                                                                          '    <!-- '
                                                                                                                          '@include '
                                                                                                                          'applications/scripts/mcel-resource-navigation.js '
                                                                                                                          '-->\n')]}},
 'mcel_apps/onlyoffice/application.js': {'final': '2426dfa9175cb96ec220046e5eef817385e2b1426887c743ef84a59ac7177a47',
                                         'inputs': {'7c4f1091718c3b95259e82dab858b286d8c8cf76d3df2a7ed7e3ff403d1ab917': [(37,
                                                                                                                          38,
                                                                                                                          '  '
                                                                                                                          "write.operation('import-chat','importChatVariables',{inputs:{blob:text},result:rows});\n",
                                                                                                                          '  '
                                                                                                                          "read.operation('import-chat','importChatVariables',{inputs:{blob:text},result:rows});\n"),
                                                                                                                         (40,
                                                                                                                          41,
                                                                                                                          '  const '
                                                                                                                          "importChat=dsl.intent.capabilityRequest('import-chat-variables',write,{operation:'import-chat',inputs:{blob:text},resultTo:files,confirmationRequired:false});\n",
                                                                                                                          '  const '
                                                                                                                          "importChat=dsl.intent.capabilityRequest('import-chat-variables',read,{operation:'import-chat',inputs:{blob:text},resultTo:files,confirmationRequired:false});\n")]}},
 'tests/test_mcel_chat_console_retirement.py': {'final': '0646fdea1dc7e0306876f0afd47bdcae5f4d3266dfc45b4978ac79d2ba71aaf1',
                                                'inputs': {'d4594c17e9d5aebca8e9cc6baf15ad365254e67d5273537a8e28c2df0d5f54b7': [(77,
                                                                                                                                 78,
                                                                                                                                 '                '
                                                                                                                                 "page.evaluate('''() "
                                                                                                                                 '=> { '
                                                                                                                                 'window.fetch=async '
                                                                                                                                 '(path, '
                                                                                                                                 "options)=>{if(path!=='/api/applications/chat-console/shared-variables/export')throw "
                                                                                                                                 'Error(path);window.__exportPayload=JSON.parse(options.body);return '
                                                                                                                                 "{ok:true,json:async()=>({ok:true,spreadsheet_url:'/fixture-spreadsheet',count:1})};};window.open=()=>{}; "
                                                                                                                                 "}''')\n",
                                                                                                                                 '                '
                                                                                                                                 "page.evaluate('''() "
                                                                                                                                 '=> { '
                                                                                                                                 'window.fetch=async '
                                                                                                                                 '(path, '
                                                                                                                                 "options)=>{if(path!=='/api/applications/chat-console/shared-variables/export')throw "
                                                                                                                                 'Error(path);window.__exportPayload=JSON.parse(options.body);const '
                                                                                                                                 'id=window.__exportPayload.operation_id;return '
                                                                                                                                 "{ok:true,json:async()=>({ok:true,schema:'mcel.navigation-export-receipt.v1',id,operation_id:id,status:'completed',effect:'workbook-created',path:'Chat "
                                                                                                                                 "variables-'+id+'.xlsx',spreadsheet_url:'/applications/onlyoffice?chat_vars='+id,count:1})};};window.open=()=>{}; "
                                                                                                                                 "}''')\n")]}},
 'tests/test_mcel_mount_acceptance.py': {'final': '9fae55b2d658f66b064fcada53ed45cf92ad71c9d469c5334a8b5a950f57f24b',
                                         'inputs': {'aae8e9a3b1ff7847dc54014225a49b0a7b7d71cfc025fc130b62c06addc7b427': [(29,
                                                                                                                          30,
                                                                                                                          '    assert '
                                                                                                                          'sum(n for _,n,_ '
                                                                                                                          'in gate.GROUPS) '
                                                                                                                          '== 133\n',
                                                                                                                          '    assert '
                                                                                                                          'sum(n for _,n,_ '
                                                                                                                          'in gate.GROUPS) '
                                                                                                                          '== 148\n'),
                                                                                                                         (63,
                                                                                                                          64,
                                                                                                                          '    assert '
                                                                                                                          "result['testTotals']['passed']==133\n",
                                                                                                                          '    assert '
                                                                                                                          "result['testTotals']['passed']==148\n")]}},
 'tests/test_onlyoffice_oo06_retirement.py': {'final': '000da66766259d1e999dcf1cac50ea760524b7ff41219024535a170fb665d7d8',
                                              'inputs': {'1b18b13931415558a76703f1225a0a9448b346e7ba017016428d3999c7588420': [(31,
                                                                                                                               33,
                                                                                                                               '    assert '
                                                                                                                               "'return "
                                                                                                                               '"spreadsheet", '
                                                                                                                               '"onlyoffice"\' '
                                                                                                                               'in (ROOT / '
                                                                                                                               '"main_computer/viewport_routes_file_explorer.py").read_text(encoding="utf-8")\n'
                                                                                                                               '    assert '
                                                                                                                               "'/applications/onlyoffice?chat_vars=' "
                                                                                                                               'in (ROOT / '
                                                                                                                               '"main_computer/viewport_routes_chat_console.py").read_text(encoding="utf-8")\n',
                                                                                                                               '    from '
                                                                                                                               'main_computer.mcel_navigation_contract '
                                                                                                                               'import '
                                                                                                                               'file_resource_handler\n'
                                                                                                                               '    assert '
                                                                                                                               'file_resource_handler("spreadsheet") '
                                                                                                                               '== '
                                                                                                                               '"onlyoffice"\n'
                                                                                                                               '    assert '
                                                                                                                               "'return "
                                                                                                                               '"spreadsheet", '
                                                                                                                               'file_resource_handler("spreadsheet")\' '
                                                                                                                               'in (ROOT / '
                                                                                                                               '"main_computer/viewport_routes_file_explorer.py").read_text(encoding="utf-8")\n'
                                                                                                                               '    assert '
                                                                                                                               "'/applications/onlyoffice?chat_vars=' "
                                                                                                                               'in (ROOT / '
                                                                                                                               '"main_computer/mcel_navigation_receipts.py").read_text(encoding="utf-8")\n'
                                                                                                                               '    assert '
                                                                                                                               "'ledger.lookup(owner' "
                                                                                                                               'in (ROOT / '
                                                                                                                               '"main_computer/viewport_routes_onlyoffice.py").read_text(encoding="utf-8")\n')]}},
 'tools/mcel_chat_console_functional_parity_frob.py': {'final': '74273d1e904bd9c47a956b36900dad3a539556a8a84d7ac797f3c108192d9978',
                                                       'inputs': {'5ef7e7e2e6937fed38750153a793995c0905f7cf4a12ebc8274ba6558499e49b': [(52,
                                                                                                                                        53,
                                                                                                                                        'POST_SCRIPTS '
                                                                                                                                        '= '
                                                                                                                                        '("chat-console.js",)\n',
                                                                                                                                        'POST_SCRIPTS '
                                                                                                                                        '= '
                                                                                                                                        '("mcel-resource-navigation.js", '
                                                                                                                                        '"chat-console.js",)\n')]}},
 'tools/mcel_mount_acceptance.py': {'final': '46d157f5138c54ae7954ce379c4c453b4191e80f94e5052eb9f0090dfe9f801b',
                                    'inputs': {'7c879274659ae1edd24ac9108db03c8a1147f757a370c41123f139607044de00': [(30,
                                                                                                                     30,
                                                                                                                     '',
                                                                                                                     '    '
                                                                                                                     "('durable-export-receipts', "
                                                                                                                     '10, '
                                                                                                                     "('test_mcel_durable_export_receipts',)),\n"
                                                                                                                     '    '
                                                                                                                     "('durable-export-gateway', "
                                                                                                                     '1, '
                                                                                                                     "('test_mcel_durable_export_gateway',)),\n"
                                                                                                                     '    '
                                                                                                                     "('durable-export-browser', "
                                                                                                                     '4, '
                                                                                                                     "('test_mcel_durable_export_browser',)),\n")]}}}

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def prepare(root):
    pending = {}
    for rel, stage in STAGES.items():
        path = root / rel
        if not path.exists() and rel in OPTIONAL:
            print("MCA12H3 E1C DURABLE OPTIONAL_NOT_INSTALLED", rel)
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
    print(f"MCA12H3 E1C DURABLE preflight PASS files_to_change={len(pending)}")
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
    print("MCA12H3 E1C DURABLE APPLIED")
    return len(pending)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    apply(ROOT, parser.parse_args().check)
