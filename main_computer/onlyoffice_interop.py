"""Native XLSX import/export infrastructure, independent of retired spreadsheets."""
from __future__ import annotations
import csv
import io
import json
import math
import re
import secrets
import threading
import time
import http.client
import zipfile
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET
from main_computer.onlyoffice_secure_runtime import MAX_XLSX, shared_secret, fetch_edited_document

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
FORMATS = {'.xlsx', '.xls', '.csv', '.tsv'}
MAX_CELLS = 250_000
_CONVERSION_LOCK = threading.Lock()
_SOURCES_LOCK = threading.Lock()
_SOURCES = {}


def col_name(n):
    out = ''
    while n:
        n, rem = divmod(n-1,26)
        out = chr(65+rem)+out
    return out


def literal_xlsx(rows):
    """Text imports are literal, with only unambiguous numbers typed as numbers."""
    sheet = ET.Element('worksheet', xmlns=NS)
    data = ET.SubElement(sheet,'sheetData')
    count = 0
    for i, values in enumerate(rows,1):
        count += len(values)
        if i > 1048576 or len(values)>16384 or count>MAX_CELLS:
            raise ValueError('IMPORT_CELL_LIMIT')
        row = ET.SubElement(data,'row',r=str(i))
        for j, value in enumerate(values,1):
            if len(value)>32767 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]',value):
                raise ValueError('INVALID_IMPORT_CELL_TEXT')
            # Retain leading zeros, dates, identifiers and high-precision numbers.
            number = (len(value)<=17 and re.fullmatch(r'-?(?:0|[1-9]\d*)(?:\.\d+)?',value)
                      and len(re.sub(r'[^0-9]','',value))<=15 and math.isfinite(float(value)))
            c = ET.SubElement(row,'c',r=f'{col_name(j)}{i}',t='n' if number else 'inlineStr')
            if number: ET.SubElement(c,'v').text=value
            else: ET.SubElement(ET.SubElement(c,'is'),'t',{'xml:space':'preserve'}).text=value
    parts = {
        '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        '_rels/.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml':f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml':ET.tostring(sheet,encoding='utf-8',xml_declaration=True),
    }
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for path,content in parts.items(): z.writestr(path,content)
    return buf.getvalue()


def delimited_xlsx(data, suffix):
    if len(data)>MAX_XLSX: raise ValueError('IMPORT_SIZE_LIMIT')
    # Reject ambiguous encodings rather than silently replace text.
    text=data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    return literal_xlsx(csv.reader(io.StringIO(text,newline=''),delimiter='\t' if suffix=='.tsv' else ',',strict=True))


@contextmanager
def conversion_source(handler,data):
    """A bounded, ephemeral capability for *only* these input bytes, not a path."""
    if not _CONVERSION_LOCK.acquire(blocking=False): raise ValueError('CONVERSION_BUSY')
    token=secrets.token_hex(32)
    try:
        with _SOURCES_LOCK: _SOURCES[token]=(handler.server,time.monotonic()+150,data)
        yield token
    finally:
        with _SOURCES_LOCK: _SOURCES.pop(token,None)
        _CONVERSION_LOCK.release()


def read_conversion_source(handler,token):
    if not re.fullmatch(r'[0-9a-f]{64}',token): return None
    with _SOURCES_LOCK:
        item=_SOURCES.get(token)
        return item[2] if item and item[0] is handler.server and item[1]>=time.monotonic() else None


def convert_xls(handler,data):
    if not data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        raise ValueError('INVALID_XLS_CONTAINER')
    shared_secret(handler.server.config)
    base=urlsplit(handler._onlyoffice_internal_url())
    if (base.scheme not in {'http','https'} or base.hostname not in {'127.0.0.1','localhost','::1'} or base.username or base.password or base.query or base.fragment or base.path.rstrip('/')):
        raise ValueError('INVALID_PINNED_DOCUMENT_SERVER')
    with conversion_source(handler,data) as token:
        payload={'async':False,'filetype':'xls','outputtype':'xlsx','key':secrets.token_hex(16),'title':'source.xls','url':handler._onlyoffice_callback_base_url()+'/api/applications/onlyoffice/file?'+urlencode({'conversion':token})}
        handler._onlyoffice_attach_token(payload)
        conn=(http.client.HTTPSConnection if base.scheme=='https' else http.client.HTTPConnection)('127.0.0.1',base.port or (443 if base.scheme=='https' else 80),timeout=120)
        try:
            conn.request('POST','/converter',body=json.dumps(payload).encode(),headers={'Host':base.netloc,'Content-Type':'application/json','Accept':'application/json'})
            response=conn.getresponse()
            if response.status!=200: raise ValueError('CONVERTER_HTTP_'+str(response.status))
            raw=response.read(65537)
            if len(raw)>65536: raise ValueError('CONVERTER_RESPONSE_LIMIT')
            result=json.loads(raw)
            if result.get('endConvert') is not True or not isinstance(result.get('fileUrl'),str):
                raise ValueError('CONVERTER_REFUSED_'+str(result.get('error','INCOMPLETE'))[:30])
            # Reuse the existing pinned, redirect-free Document Server download.
            return fetch_edited_document(handler,result['fileUrl'])
        finally: conn.close()


def native_import(handler,data,suffix):
    if suffix not in FORMATS or not data or len(data)>MAX_XLSX: raise ValueError('INVALID_IMPORT_FORMAT_OR_SIZE')
    if suffix in {'.csv','.tsv'}: data=delimited_xlsx(data,suffix)
    elif suffix=='.xls': data=convert_xls(handler,data)
    if len(data)>MAX_XLSX or not handler._onlyoffice_looks_like_xlsx(data): raise ValueError('INVALID_NATIVE_XLSX')
    return data
