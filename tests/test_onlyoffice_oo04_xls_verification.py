"""No server or binary fixture needed for XLS conversion diagnostics tests."""
import io
import zipfile
from types import SimpleNamespace

import pytest
from tools import mcel_onlyoffice_oo04_oo05_acceptance as h


def converted(first='42', second='17', *, first_type='n', formula=False):
    # Sheet relationship IDs intentionally do not match their file numbering.
    x, r, p = h._X, h._R, h._P
    parts={
        'xl/workbook.xml':f'<workbook xmlns="{x}" xmlns:r="{r}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId9"/><sheet name="Other" sheetId="2" r:id="rId4"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':f'<Relationships xmlns="{p}"><Relationship Id="rId4" Type="{r}/worksheet" Target="/xl/worksheets/sheet1.xml"/><Relationship Id="rId9" Type="{r}/worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
    }
    def sheet(value, kind='n', f=False):
        v='' if value is None else f'<c r="A1" t="{kind}">'+('<f>40+2</f>' if f else '')+f'<v>{value}</v></c>'
        return f'<worksheet xmlns="{x}"><sheetData><row r="1">{v}</row></sheetData></worksheet>'
    parts['xl/worksheets/sheet2.xml']=sheet(first,first_type,formula)
    parts['xl/worksheets/sheet1.xml']=sheet(second)
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        for name,value in parts.items():z.writestr(name,value)
    return stream.getvalue()


@pytest.mark.parametrize('value', ['', 'not a number', None, True])
def test_numeric_mismatch_is_classified(monkeypatch,value):
    monkeypatch.setattr(h,'read',lambda *args:{'result':{'cells':[{'value':value,'formula':''}]}})
    evidence={}
    with pytest.raises(AssertionError,match='Imported cell mismatch: Sheet1!A1'):
        h.verify_cell(None,'Sheet1','A1',42,diag=evidence)
    assert evidence['Sheet1!A1']['value']==value
    assert evidence['Sheet1!A1']['matches'] is False


def test_converted_bytes_follow_sheet_relationships():
    result=h.inspect_converted_xls(converted())
    assert result['matches'] is True
    assert result['cells']['Sheet1!A1']['value']==42
    assert result['cells']['Other!A1']['value']==17


@pytest.mark.parametrize('kwargs',[{'first':None},{'second':'0'},{'first_type':'str'},{'formula':True}])
def test_converted_bytes_reject_loss_or_changed_type(kwargs):
    assert h.inspect_converted_xls(converted(**kwargs))['matches'] is False


@pytest.mark.parametrize('raw,live,success,match',[
    (converted(),[42,17],True,''),
    (converted(),['',17],False,'Converted XLSX correct but live cell verification failed'),
    (converted(first=None),['',17],False,'Converted XLSX numeric fixture verification failed'),
])
def test_verify_both_paths(monkeypatch,raw,live,success,match):
    def read(app,op,args=None):
        if op=='getWorksheets':return {'result':{'sheets':[{'name':'Sheet1'},{'name':'Other'}]}}
        return {'result':{'cells':[{'value':live[0 if args['sheet']=='Sheet1' else 1],'formula':''}]}}
    monkeypatch.setattr(h,'read',read)
    monkeypatch.setattr(h,'download_path',lambda *a:'/test?cap=secret')
    ctx=SimpleNamespace(request=SimpleNamespace(get=lambda *a,**kw:SimpleNamespace(status=200,body=lambda:raw)))
    diag={}
    if success:h.verify_xls(None,ctx,{},'fixture.xlsx',diag)
    else:
        with pytest.raises(AssertionError,match=match):h.verify_xls(None,ctx,{},'fixture.xlsx',diag)
    assert list(diag['live_cells'])==['Sheet1!A1','Other!A1']
    assert 'secret' not in str(diag)
    assert diag['live_cells']['Other!A1']['matches'] is True
