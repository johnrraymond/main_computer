"""Independent XLS preflight contract; real writer/reader test requires test extras."""
from types import SimpleNamespace
import pytest
from tools import onlyoffice_interop_fixtures as f


@pytest.mark.parametrize('first,kind,names,version,expected', [
    (42,2,['Sheet1','Other'],80,True),
    ('42',1,['Sheet1','Other'],80,False),
    (None,0,['Sheet1','Other'],80,False),
    (41,2,['Sheet1','Other'],80,False),
    (42,2,['Sheet1'],80,False),
    (42,2,['Sheet1','Other'],50,False),
])
def test_independent_preflight(monkeypatch,first,kind,names,version,expected):
    released=[]
    def sheet(name):
        value,ctype=(first,kind) if name=='Sheet1' else (17,2)
        return SimpleNamespace(nrows=1,ncols=1,cell=lambda r,c:SimpleNamespace(value=value,ctype=ctype))
    book=SimpleNamespace(biff_version=version,sheet_names=lambda:names,sheet_by_name=sheet,release_resources=lambda:released.append(True))
    def open_book(*,file_contents):
        assert file_contents==b'exact source bytes'
        return book
    monkeypatch.setattr(f,'_runtime',lambda name:SimpleNamespace(XL_CELL_NUMBER=2,open_workbook=open_book))
    evidence=f.inspect_source_xls(b'exact source bytes')
    assert evidence['matches'] is expected
    assert released==[True]


def test_missing_dependency_explains_install(monkeypatch):
    def missing(name):raise ImportError(name)
    monkeypatch.setattr(f,'import_module',missing)
    with pytest.raises(AssertionError,match='python -m pip install xlwt==1.3.0 xlrd==2.0.2'):
        f.two_sheet_xls()


def test_actual_writer_reader_roundtrip():
    pytest.importorskip('xlwt')
    pytest.importorskip('xlrd')
    raw=f.two_sheet_xls()
    assert raw.startswith(bytes.fromhex('d0cf11e0a1b11ae1'))
    assert f.inspect_source_xls(raw)['matches'] is True
