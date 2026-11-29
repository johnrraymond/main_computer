"""Check the actual XLSX encoder and the independent live acceptance oracle."""
import io
import zipfile
import pytest
from main_computer.onlyoffice_programs import variables_xlsx
from tools.mcel_onlyoffice_oo02_oo03_acceptance import verify_literal_export_bytes


def test_export_bytes_are_native_and_literal():
    diag = {}
    verify_literal_export_bytes(variables_xlsx({'total':42, 'literal':'=1+2'}), diag)
    assert all(diag.values())


def test_export_oracle_rejects_executable_formula():
    source = variables_xlsx({'total':42, 'literal':'=1+2'})
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as inp, zipfile.ZipFile(out,'w') as dest:
        for name in inp.namelist():
            content=inp.read(name)
            if name=='xl/worksheets/sheet1.xml':
                content=content.replace(b'<c r="C3" t="inlineStr"><is><t xml:space="preserve">=1+2</t></is></c>', b'<c r="C3"><f>1+2</f><v>3</v></c>')
                assert b'<f>1+2</f>' in content
            dest.writestr(name,content)
    with pytest.raises(AssertionError,match='contains executable formulas'):
        verify_literal_export_bytes(out.getvalue(),{})
