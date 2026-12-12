import hashlib
import json
import zipfile
import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('sc16c_export',Path(__file__).resolve().parents[1]/'tools/nanojev_sc16c_export.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)


def put(root,name,value):
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value if isinstance(value,bytes) else json.dumps(value).encode());return p


def test_export(tmp_path):
    r=tmp_path/'repo';a='runtime/reports/nanojev_ai15/a/';b='runtime/reports/nanojev_ai16/b/'
    g=r/'runtime/reports/gamer-v1/linked'
    put(r,a+'report.json',{'status':'COMPLETE','head_identities':{'wide':{'run':str(g)}}})
    put(r,a+'plan.json',{});put(r,a+'donors.json',{});put(r,a+'predictions/wide/survey/x.json',{'raw':1})
    put(r,b+'report.json',{'status':'INTERRUPTED','heads':{'wide':{'status':'COMPLETE'}}})
    put(r,b+'plan.json',{});put(r,b+'legacy.json',[]);put(r,b+'wide-prefunk-model.json',{'weights':[1]})
    put(r,b+'features/survey/x.json',{'feature':[1]});put(r,b+'matrix/wide/confirmation/x.json',{'score':1})
    put(r,b+'weights.pt',b'not evidence');put(r,b+'unrelated.json',{});put(r,'runtime/reports/gamer-v1/linked/to_numerical/report.json',{})
    z=tmp_path/'e.zip';m=E.export(r,z,raw=True)
    assert len(m['files'])==11
    assert [v['status'] for v in m['runs']]==['COMPLETE','INTERRUPTED']
    with zipfile.ZipFile(z) as f:
        assert not any(n.endswith('.pt') or n.endswith('unrelated.json') for n in f.namelist())
        assert json.loads(f.read('SC16C_EXPORT_MANIFEST.json'))==m
        for v in m['files']:assert hashlib.sha256(f.read(v['path'])).hexdigest()==v['sha256']
    with pytest.raises(FileExistsError):E.export(r,z)
    assert z.exists()


def test_no_data(tmp_path):
    with pytest.raises(ValueError,match='NO_AI15_AI16'):E.export(tmp_path,tmp_path/'none.zip')
    assert not (tmp_path/'none.zip').exists()


def test_partial_and_missing(tmp_path):
    put(tmp_path,'runtime/reports/nanojev_ai15/a/report.json',{'status':'RUNNING'})
    m=E.export(tmp_path,tmp_path/'out.zip')
    assert m['runs'][0]['missing_core']==['donors.json','plan.json']
    assert m['warnings']


def test_changed_source(tmp_path,monkeypatch):
    p=put(tmp_path,'runtime/reports/nanojev_ai15/a/report.json',{})
    original=E.collect;calls=0
    def change(root, **kw):
        nonlocal calls
        calls+=1
        if calls==2:p.write_text('{"new":true}')
        return original(root, **kw)
    monkeypatch.setattr(E,'collect',change)
    with pytest.raises(RuntimeError,match='EVIDENCE_CHANGED'):E.export(tmp_path,tmp_path/'out.zip')
    assert not (tmp_path/'out.zip').exists()


def test_summary_preflight(tmp_path, capsys):
    r=tmp_path/'repo'; a='runtime/reports/nanojev_ai15/a/'
    put(r,a+'report.json',{'status':'COMPLETE'})
    put(r,a+'predictions/wide/survey/huge.json',b'x'*(2*1024**2))
    put(r,a+'wide-survey-scores.json',{'x':1})
    z=tmp_path/'out.zip'
    assert E.main(['--repo-root',str(r),'--output',str(z)])==0
    assert not z.exists()
    assert E.inventory(r)['files']==2
    m=E.export(r,z,max_mib=1)
    assert len(m['files'])==2
    assert m['source_bytes']<1024


def test_hard_limit_and_run_selection(tmp_path):
    a='runtime/reports/nanojev_ai15/a/'
    b='runtime/reports/nanojev_ai15/b/'
    put(tmp_path,a+'report.json',{})
    put(tmp_path,b+'report.json',{})
    put(tmp_path,a+'features/wide/huge.json',b'x'*(2*1024**2))
    z=tmp_path/'out.zip'
    with pytest.raises(ValueError,match='EXPORT_TOO_LARGE'):
        E.export(tmp_path,z,raw=True,selected_runs=['nanojev_ai15/a'],max_mib=1)
    assert not z.exists()
    assert E.inventory(tmp_path,selected_runs=['nanojev_ai15/b'])['files']==1
    with pytest.raises(ValueError,match='UNKNOWN_RUN'):
        E.inventory(tmp_path,selected_runs=['nanojev_ai15/missing'])
    with pytest.raises(SystemExit):
        E.main(['--repo-root',str(tmp_path),'--raw'])
