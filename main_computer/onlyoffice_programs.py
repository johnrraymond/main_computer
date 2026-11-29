"""Native ONLYOFFICE code definitions and safe, literal chat-variable XLSX export."""
import io
import hashlib
import json
import math
import re
import threading
import zipfile
from xml.etree import ElementTree as ET

LOCK = threading.RLock()
LANGUAGES = {'javascript', 'python', 'basic'}


def validate_program(doc):
    if not isinstance(doc, dict) or set(doc) != {'thread', 'cells'}:
        raise ValueError('INVALID_PROGRAM_DOCUMENT')
    thread, cells = doc['thread'], doc['cells']
    if not isinstance(thread, str) or len(thread) > 256 or not isinstance(cells, dict) or len(cells) > 256:
        raise ValueError('PROGRAM_LIMIT')
    for key, entry in cells.items():
        if not isinstance(entry, dict) or set(entry) != {'sheet', 'cell', 'language', 'source', 'history'}:
            raise ValueError('INVALID_CODE_DEFINITION')
        sheet, cell = entry['sheet'], entry['cell']
        if not isinstance(sheet, str) or not 0 < len(sheet) <= 31 or not isinstance(cell, str) or not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]{0,6}', cell):
            raise ValueError('INVALID_CODE_ADDRESS')
        if key != json.dumps([sheet, cell], ensure_ascii=False, separators=(',', ':')):
            raise ValueError('INVALID_CODE_KEY')
        if entry['language'] not in LANGUAGES or not isinstance(entry['source'], str) or len(entry['source']) > 64000:
            raise ValueError('INVALID_CODE_SOURCE')
        if not isinstance(entry['history'], list) or len(entry['history']) > 20:
            raise ValueError('INVALID_CODE_HISTORY')
        for h in entry['history']:
            if not isinstance(h, dict) or set(h) != {'language', 'source', 'thread', 'snippet'} or h['language'] not in LANGUAGES or any(not isinstance(h[k], str) or len(h[k]) > (64000 if k == 'source' else 256) for k in ('source','thread','snippet')):
                raise ValueError('INVALID_CODE_HISTORY')
    if len(json.dumps(doc, ensure_ascii=True, allow_nan=False)) > 2_000_000:
        raise ValueError('PROGRAM_LIMIT')
    return doc



def program_path(root, workbook):
    root = root.resolve()
    name = hashlib.sha256(workbook.resolve().relative_to(root).as_posix().encode('utf-8')).hexdigest()
    path = (root / '.programs' / (name + '.json')).resolve()
    if path.parent != root / '.programs':
        raise ValueError('Unsafe program metadata path')
    return path


def read_program(path):
    if not path.exists():
        return {'revision': '', 'thread': '', 'cells': {}}
    data = path.read_bytes()
    value = validate_program(json.loads(data))
    return {'revision': hashlib.sha256(data).hexdigest(), 'thread': value['thread'], 'cells': value['cells']}


def update_program(path, revision, document, atomic_write):
    with LOCK:
        current = read_program(path)
        if revision != current['revision']:
            raise ValueError('PROGRAM_REVISION_CONFLICT')
        value = validate_program(document)
        data = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('utf-8')
        atomic_write(path, data)
        return read_program(path)


NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'


def variables_xlsx(variables):
    if not isinstance(variables, dict) or not 0 < len(variables) <= 4096:
        raise ValueError('VARIABLE_LIMIT')
    sheet = ET.Element('worksheet', xmlns=NS)
    rows = ET.SubElement(sheet, 'sheetData')
    def typed(value):
        if value is None:
            return 'null', 'null'
        if isinstance(value, bool):
            return 'boolean', value
        if isinstance(value, (int, float)):
            # Excel numeric precision is limited to 15 significant digits.
            # Keep large integers literal rather than silently rounding them.
            if isinstance(value, int) and abs(value) >= 10**15:
                return 'number (literal)', str(value)
            if math.isfinite(value):
                return 'number', value
            raise ValueError('NONFINITE_VARIABLE')
        if isinstance(value, str):
            return 'string', value
        return 'json', json.dumps(value, ensure_ascii=False, allow_nan=False)
    data = [('Name', 'Type', 'Value'), *((name, *typed(value)) for name, value in variables.items())]
    for i, pair in enumerate(data, 1):
        row = ET.SubElement(rows, 'row', r=str(i))
        for col, value in zip('ABC', pair):
            if isinstance(value, bool):
                c = ET.SubElement(row, 'c', r=f'{col}{i}', t='b')
                ET.SubElement(c, 'v').text = '1' if value else '0'
                continue
            if isinstance(value, (int, float)):
                c = ET.SubElement(row, 'c', r=f'{col}{i}', t='n')
                ET.SubElement(c, 'v').text = str(value)
                continue
            # Literal strings, never evaluate exported text as an Excel formula.
            value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, allow_nan=False)
            value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', '\ufffd', value)
            if len(value) > 32767:
                raise ValueError('VARIABLE_VALUE_LIMIT')
            c = ET.SubElement(row, 'c', r=f'{col}{i}', t='inlineStr')
            ET.SubElement(ET.SubElement(c, 'is'), 't', {'xml:space': 'preserve'}).text = value
    parts = {
        '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        '_rels/.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Variables" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml': ET.tostring(sheet, encoding='utf-8', xml_declaration=True),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as out:
        for name, content in parts.items():
            out.writestr(name, content)
    return buf.getvalue()
