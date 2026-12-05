"""Fail-closed bounded inspection of compressed Office publication content.
Raw Git blob regex scanning alone cannot see strings inside XLSX/DOCX XML.
No external network, unzip-to-files, or executable macro processing.
"""
from __future__ import annotations
import hashlib
import io
import re
import zipfile
import xml.etree.ElementTree as ET

MAX_EXPANDED=32*1024*1024
MAX_ENTRY=8*1024*1024
MAX_ENTRIES=2048

class OfficeScanError(ValueError):pass

def inspect_office(path,raw,patterns,builtin):
    suffix=path.lower().rsplit('.',1)[-1];is_office=suffix in ('xlsx','docx','pptx','xlsm','docm','pptm')
    if not is_office and not raw.startswith((b'PK\x03\x04',b'PK\x05\x06',b'PK\x07\x08')):return 0,[]
    if suffix not in ('xlsx','docx','pptx'):raise OfficeScanError('Unreviewed archive or macro-enabled package cannot be published.')
    expected={'xlsx':'xl/workbook.xml','docx':'word/document.xml','pptx':'ppt/presentation.xml'}[suffix]
    findings=[];expanded=0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist();names={i.filename.casefold() for i in infos}
            if len(infos)>MAX_ENTRIES or len(names)!=len(infos) or expected not in names or '[content_types].xml' not in names:raise OfficeScanError('Invalid or over-budget Office package.')
            for i in infos:
                n=i.filename;low=n.casefold()
                if n.startswith(('/','\\')) or '\\' in n or ':' in n or '..' in n.split('/') or i.flag_bits&1 or i.file_size>MAX_ENTRY:raise OfficeScanError('Unsafe, encrypted or over-budget Office entry.')
                if any(x in low for x in ('vbaproject','/embeddings/','/activex/','/externallinks/','/connections.xml','/macrosheets/')):raise OfficeScanError('Unreviewed embedded code, object or external connection.')
                expanded+=i.file_size
                if expanded>MAX_EXPANDED:raise OfficeScanError('Office expansion exceeds scanner budget.')
                if i.is_dir():continue
                data=z.read(i)
                if len(data)!=i.file_size or data.startswith((b'PK\x03\x04',b'\xd0\xcf\x11\xe0')):raise OfficeScanError('Nested archive or opaque embedded compound document.')
                views=[n.encode(),data]
                if low.endswith(('.xml','.rels')):
                    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():raise OfficeScanError('XML entity declarations refused.')
                    # OOXML expected to be UTF-8; reject UTF-16/opaque encodings
                    # rather than letting byte scanning silently miss secrets.
                    try:data.decode('utf-8-sig')
                    except UnicodeError:raise OfficeScanError('Unsupported Office XML encoding.')
                    root=ET.fromstring(data)
                    if low.endswith('.rels') and any(e.get('TargetMode','').lower()=='external' for e in root.iter()):raise OfficeScanError('External Office relationships require review.')
                    # XML entities and split text runs can hide simple tokens.
                    views.append(''.join(root.itertext()).encode('utf-8'))
                    views.append('\n'.join(str(v) for e in root.iter() for v in e.attrib.values()).encode('utf-8'))
                for rule,pattern in patterns.items():
                    if any((re.search(pattern,v) if rule in builtin else pattern in v) for v in views):
                        findings.append({'rule':rule,'entry_id':hashlib.sha256(n.encode()).hexdigest()[:16]})
                        if len(findings)>=64:raise OfficeScanError('Office findings exceed bounded scanner budget.')
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError,ET.ParseError,OSError,UnicodeError) as exc:
        raise OfficeScanError('Office package could not be safely inspected.') from None
    return expanded,findings


def inspect_saved_content(path,raw,patterns,builtin):
    """Inspect Office packages and decoded editor draft strings. No rendering.
    Raw blob scanning remains mandatory in the caller, even for non-editors.
    """
    expanded,findings=inspect_office(path,raw,patterns,builtin)
    if not path.lower().endswith('.json'):return expanded,findings
    import json
    import html
    from html.parser import HTMLParser
    try:v=json.loads(raw)
    except (ValueError,UnicodeError):return expanded,findings
    if not isinstance(v,dict) or v.get('format')!=1 or not isinstance(v.get('html'),str) or 'layout' not in v:return expanded,findings
    class Text(HTMLParser):
        def __init__(self):super().__init__(convert_charrefs=True);self.text=[];self.attrs=[]
        def handle_data(self,data):self.text.append(data)
        def handle_starttag(self,tag,attrs):self.attrs.extend(v for _,v in attrs if isinstance(v,str))
        def handle_startendtag(self,tag,attrs):self.handle_starttag(tag,attrs)
    parser=Text()
    try:parser.feed(v['html']);parser.close()
    except Exception:raise OfficeScanError('Editor HTML could not be safely inspected.') from None
    views=[html.unescape(v['html']),''.join(parser.text),'\n'.join(parser.attrs)]
    stack=[v];count=0
    while stack:
        item=stack.pop();count+=1
        if count>100000:raise OfficeScanError('Editor JSON exceeds inspection node budget.')
        if isinstance(item,dict):stack.extend(item.keys());stack.extend(item.values())
        elif isinstance(item,list):stack.extend(item)
        elif isinstance(item,str):views.append(item)
    total=0
    for view in views:
        data=view.encode('utf-8');total+=len(data)
        if total>MAX_EXPANDED:raise OfficeScanError('Decoded editor document exceeds scanner budget.')
        for rule,pattern in patterns.items():
            if (re.search(pattern,data) if rule in builtin else pattern in data):
                item={'rule':rule,'entry_id':'decoded-draft'}
                if item not in findings:findings.append(item)
    return expanded+total,findings
