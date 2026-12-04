"""Production codec and slot coordinator, synthetic durable adapter; no HTTP claims."""
import json
from pathlib import Path
import shutil
import subprocess
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError

NODE=Path(__file__).with_name('mcel_workspace_address_authority_cases.cjs')
def node(*args, input=None):
    executable=shutil.which('node')
    assert executable, 'Node required for production address coordinator acceptance'
    return subprocess.run([executable,str(NODE),*map(str,args)],input=input,text=True,capture_output=True,check=True,timeout=30).stdout

def test_portable_addresses_python_browser_parity():
    addresses=[('task-manager','/applications/task-manager/all-processes?query=python+%26+worker+%2B+%CE%B2&limit=23&includeConnections=false'),('task-manager','/applications/task-manager/hardware?limit=5'),('onlyoffice','/applications/onlyoffice?workbook=reports%2FBudget.xlsx'),('chat-console','/applications/chat-console?thread=thread-42')]
    for _,href in addresses: make_destination('workspace.probe',href)
    result=json.loads(node('codec',input=json.dumps(addresses)))
    assert all(result)
    from urllib.parse import urlsplit,parse_qsl
    assert [(urlsplit(h).path,dict(parse_qsl(urlsplit(h).query))) for _,h in addresses]==[(urlsplit(h).path,dict(parse_qsl(urlsplit(h).query))) for h in result]

def test_private_malformed_and_wrong_view_addresses_refused():
    cases=[]
    for id,query in [('task-manager','query=%FF'),('task-manager','limit=4'),('task-manager','limit=101'),('task-manager','query=%'),('task-manager','query=a&query=b'),('task-manager','includeConnections=yes'),('onlyoffice','workbook=..%2Fsecret.xlsx'),('onlyoffice','workbook=C%3Asecret.xlsx'),('onlyoffice','workbook=Book.xlsx&thread=x'),('chat-console','thread=foo&mcel-shell-child=1'),('chat-console','thread=%00'),('chat-console','thread=')]:
        cases.append((id,f'/applications/{id}?{query}'))
    cases.append(('task-manager','/applications/task-manager/operations?query=x'))
    for _,href in cases:
        with pytest.raises(NavigationContractError): make_destination('workspace.probe',href)
    assert json.loads(node('codec',input=json.dumps(cases)))==[None]*len(cases)

def test_production_slots_independent_and_persistent_across_processes(tmp_path):
    store=tmp_path/'addresses.json'
    assert 'PASS write' in node('write',store)
    assert 'PASS read' in node('read',store)
    assert json.loads(store.read_text())=={'/applications/onlyoffice?workbook=A.xlsx':{'first':'/applications/chat-console?thread=new','second':'/applications/chat-console?thread=two'},'/applications/onlyoffice?workbook=B.xlsx':{'first':'/applications/chat-console?thread=three'}}
