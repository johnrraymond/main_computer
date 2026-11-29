"""Generate and independently certify disposable BIFF8 XLS fixtures.

These dependencies are for acceptance tests only, not the production importer.
Install with: python -m pip install xlwt==1.3.0 xlrd==2.0.2
"""
from __future__ import annotations

import io
from importlib import import_module

EXPECTED_XLS_CELLS = {'Sheet1': 42, 'Other': 17}
_INSTALL = 'python -m pip install xlwt==1.3.0 xlrd==2.0.2'


def _runtime(name):
    try:
        return import_module(name)
    except ImportError as exc:
        raise AssertionError('XLS fixture test dependency missing: '+name+'; run '+_INSTALL) from exc


def two_sheet_xls() -> bytes:
    """Create an actual Excel 97–2003 workbook via a mature BIFF8 writer."""
    xlwt = _runtime('xlwt')
    workbook = xlwt.Workbook(encoding='utf-8')
    for name, number in EXPECTED_XLS_CELLS.items():
        workbook.add_sheet(name).write(0, 0, number)
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def inspect_source_xls(raw: bytes) -> dict:
    """Read source bytes using an independent BIFF reader, not our writer."""
    xlrd = _runtime('xlrd')
    book = xlrd.open_workbook(file_contents=raw)
    try:
        names = book.sheet_names()
        evidence = {'biff_version': book.biff_version, 'worksheets': names, 'cells': {}}
        for name, expected in EXPECTED_XLS_CELLS.items():
            value, kind = None, None
            if name in names:
                sheet = book.sheet_by_name(name)
                if sheet.nrows and sheet.ncols:
                    cell = sheet.cell(0, 0)
                    value, kind = cell.value, cell.ctype
            evidence['cells'][name+'!A1'] = {
                'expected': expected, 'value': value, 'xls_type': kind,
                'matches': kind == xlrd.XL_CELL_NUMBER and value == expected,
            }
        evidence['matches'] = (book.biff_version == 80 and names == list(EXPECTED_XLS_CELLS)
                               and all(c['matches'] for c in evidence['cells'].values()))
        return evidence
    finally:
        book.release_resources()
