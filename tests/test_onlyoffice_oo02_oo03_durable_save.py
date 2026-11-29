"""Regression: the secure request facade exposes status, not Playwright's ok."""
import base64
import io
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

from tools.mcel_functional_auth import BrowserResponse, ORIGIN
from tools import mcel_onlyoffice_oo02_oo03_acceptance as acceptance


def response(status, values=None):
    raw = io.BytesIO()
    if values is not None:
        ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        rows = ''.join(f'<row r="{i}"><c r="{ref}"><v>{value}</v></c></row>'
                       for i, (ref, value) in enumerate(values.items(), 1))
        with zipfile.ZipFile(raw, 'w') as book:
            book.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}"><sheets><sheet name="Sheet1"/></sheets></workbook>')
            book.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{ns}"><sheetData>{rows}</sheetData></worksheet>')
    return BrowserResponse({'status': status, 'headers': {}, 'body': base64.b64encode(raw.getvalue()).decode()})


EXPECTED = {'B1': 34, 'B2': 11, 'B3': 23, 'B4': 44}
PATH = 'disposable.xlsx'
DOWNLOAD = '/api/applications/onlyoffice/file?path=disposable.xlsx&cap=fixture'
CONFIG = {'config': {'document': {'url': 'http://internal.invalid' + DOWNLOAD}}}


def setup(responses, disposition='completed'):
    page = Mock()
    app = Mock()
    app.evaluate.return_value = {'disposition': disposition}
    request = Mock()
    request.get.side_effect = responses
    return page, app, SimpleNamespace(request=request), {}


def test_real_response_contract_and_retry():
    good = response(200, EXPECTED)
    assert not hasattr(good, 'ok')
    page, app, ctx, result = setup([response(503), response(200, {'B1': 34}), good])
    acceptance.verify_durable_save(page, app, ctx, CONFIG, PATH, result)
    assert result['durable_save'] == {'checkpoint': 'complete', 'attempts': 3, 'http': 200,
                                      'matching_cells': dict.fromkeys(EXPECTED, True)}
    assert ctx.request.get.call_count == 3
    ctx.request.get.assert_called_with(ORIGIN + DOWNLOAD, timeout=15000)
    app.evaluate.assert_called_once()
    assert 'cap=' not in str(result)


def test_wrong_value_cannot_pass(monkeypatch):
    page, app, ctx, result = setup([response(200, {**EXPECTED, 'B4': 0})])
    ticks = iter([0, 0, 121])
    monkeypatch.setattr(acceptance, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(AssertionError, match='not durably saved'):
        acceptance.verify_durable_save(page, app, ctx, CONFIG, PATH, result)
    assert result['durable_save']['matching_cells']['B4'] is False


def test_refused_save_never_downloads():
    page, app, ctx, result = setup([], disposition='failed')
    with pytest.raises(AssertionError, match='Force-save refused'):
        acceptance.verify_durable_save(page, app, ctx, CONFIG, PATH, result)
    ctx.request.get.assert_not_called()
    assert result['durable_save']['checkpoint'] == 'force-save'


def test_invalid_grant_never_downloads():
    page, app, ctx, result = setup([])
    with pytest.raises(AssertionError, match='Invalid workbook download grant'):
        acceptance.verify_durable_save(page, app, ctx, CONFIG, 'other.xlsx', result)
    ctx.request.get.assert_not_called()
    assert result['durable_save']['checkpoint'] == 'download-grant'
