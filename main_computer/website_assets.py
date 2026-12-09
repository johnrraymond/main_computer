"""Bounded public raster inventory and add-only normalized PNG admission.

The browser decodes selected local raster images and exports an 8-bit PNG.
No server-side filesystem paths, URLs, SVG, or arbitrary bytes are accepted.
Existing public images are observed, never rewritten by this interface.
"""
import base64
import hashlib
import os
from pathlib import Path
import re
import struct
import zlib

MAX_IMAGE = 4 * 1024 * 1024
MAX_TOTAL = 12 * 1024 * 1024
MAX_COUNT = 128
MAX_PIXELS = 8_000_000
IMPORT = re.compile(r'assets/ws-([0-9a-f]{64})\.png\Z')
SEGMENT = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\Z')
PRIVATE = re.compile(r'(?:^|[-_.])(secret|credentials?|private|password|token|backup|config)(?:[-_.]|$)', re.I)
MIMES = {'.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.gif':'image/gif', '.webp':'image/webp'}


def imported_path(name):
    return isinstance(name, str) and IMPORT.fullmatch(name) is not None


def linked(path):
    return path.is_symlink() or bool(getattr(path, 'is_junction', lambda: False)())


def public_image(name):
    parts = name.split('/')
    return (len(parts) >= 2 and parts[0] == 'assets' and all(SEGMENT.fullmatch(p) and not PRIVATE.search(p) and not p.endswith('.') for p in parts)
            and Path(name).suffix.lower() in MIMES)


def image_paths(root):
    root = Path(root)
    folder = root / 'assets'
    if linked(folder) or folder.resolve() != folder.absolute():
        raise ValueError('Indirect website asset directory refused')
    if not folder.exists():
        return {}
    if not folder.is_dir():
        raise ValueError('Website assets must be a directory')
    result = {}; seen = set()
    for parent, dirs, names in os.walk(folder, followlinks=False):
        for d in dirs:
            if linked(Path(parent)/d): raise ValueError('Linked website asset directory refused')
        dirs[:] = [d for d in dirs if SEGMENT.fullmatch(d) and not PRIVATE.search(d)]
        for name in names:
            p = Path(parent)/name; rel = p.relative_to(root).as_posix()
            if not public_image(rel): continue
            if linked(p) or p.resolve() != p.absolute() or not p.is_file(): raise ValueError('Linked or nonregular website image refused')
            if rel.casefold() in seen: raise ValueError('Case-ambiguous website asset names refused')
            seen.add(rel.casefold())
            result[rel] = p
    return dict(sorted(result.items()))


def revisions(root):
    # A large saved image must not break normal source editing. Only the
    # visual inventory/import request has the stricter in-memory budget.
    for name, path in image_paths(root).items():
        with path.open('rb') as stream:
            h = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                h.update(chunk)
        yield name, h.digest()


def inventory(root):
    result = {}; total = 0
    for name, path in image_paths(root).items():
        if len(result) >= MAX_COUNT or path.stat().st_size > min(MAX_IMAGE, MAX_TOTAL-total):
            raise ValueError('Website image inventory budget exceeded; use source editing for this project')
        with path.open('rb') as stream: data = stream.read(min(MAX_IMAGE, MAX_TOTAL-total)+1)
        if len(data)>MAX_IMAGE or total+len(data)>MAX_TOTAL: raise ValueError('Website image inventory budget exceeded')
        result[name] = data; total += len(data)
    return result


def mime_for(name, data):
    mime = MIMES[Path(name).suffix.lower()]
    valid = {'image/png': data.startswith(b'\x89PNG\r\n\x1a\n'), 'image/jpeg': data.startswith(b'\xff\xd8\xff'),
             'image/gif': data.startswith((b'GIF87a',b'GIF89a')), 'image/webp': data[:4]==b'RIFF' and data[8:12]==b'WEBP'}
    return mime if valid[mime] else None


def describe(root):
    return [{'path': name, 'mime': mime, 'data': base64.b64encode(data).decode('ascii')}
            for name, data in inventory(root).items() if (mime := mime_for(name, data))]


def validate_import(name, data):
    if not imported_path(name) or not isinstance(data, bytes) or len(data)>MAX_IMAGE or name != 'assets/ws-'+hashlib.sha256(data).hexdigest()+'.png':
        raise ValueError('Invalid content-addressed website image')
    # Only browser-normalized noninterlaced 8-bit RGB/RGBA PNGs. Check CRC,
    # dimensions, contiguous IDATs and bounded decompression; no appended data.
    if not data.startswith(b'\x89PNG\r\n\x1a\n'): raise ValueError('PNG image required')
    i=8; shape=None; compressed=[]; ended=False; idat_closed=False
    while i+12<=len(data):
        n, kind = struct.unpack_from('>I4s', data, i)
        if n > len(data)-i-12: raise ValueError('Truncated PNG chunk')
        body=data[i+8:i+8+n]; crc=struct.unpack_from('>I',data,i+8+n)[0]; i+=12+n
        if zlib.crc32(kind+body)&0xffffffff != crc: raise ValueError('Invalid PNG checksum')
        if shape is None and kind!=b'IHDR': raise ValueError('PNG header required')
        if kind==b'IHDR':
            if shape is not None or n!=13: raise ValueError('Invalid PNG header')
            w,h,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',body)
            if not w or not h or w*h>MAX_PIXELS or depth!=8 or color not in (2,6) or compression or filtering or interlace:
                raise ValueError('Unsupported PNG dimensions or encoding')
            shape=(w,h,3 if color==2 else 4)
        elif kind==b'IDAT':
            if idat_closed: raise ValueError('Noncontiguous PNG image data')
            compressed.append(body)
        elif kind==b'IEND':
            if n or i!=len(data) or not compressed: raise ValueError('Invalid PNG termination')
            ended=True; break
        else:
            if compressed: idat_closed=True
            # Browser encoders may emit color profile/physical density metadata.
            if kind not in (b'sRGB',b'gAMA',b'cHRM',b'pHYs',b'cICP'): raise ValueError('Unsupported PNG chunk')
    if not ended or shape is None: raise ValueError('Incomplete PNG image')
    w,h,channels=shape; stride=w*channels+1; expected=stride*h
    try:
        decoder=zlib.decompressobj(); pixels=decoder.decompress(b''.join(compressed),expected+1)
    except zlib.error as exc: raise ValueError('Invalid PNG compression') from exc
    if len(pixels)!=expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or any(pixels[row]>4 for row in range(0,expected,stride)):
        raise ValueError('Invalid PNG scanline data')


def admit_imports(root, supplied):
    if not isinstance(supplied, dict) or len(supplied)>MAX_COUNT: raise ValueError('Invalid staged website asset set')
    if not supplied: return {}
    existing=inventory(root); additions={}; names={n.casefold():n for n in existing}; total=sum(map(len,existing.values()))
    for name, encoded in supplied.items():
        if not imported_path(name) or not isinstance(encoded,str) or len(encoded)>4*((MAX_IMAGE+2)//3): raise ValueError('Invalid staged image')
        data=base64.b64decode(encoded,validate=True); validate_import(name,data)
        if name.casefold() in names and names[name.casefold()]!=name: raise ValueError('Case-ambiguous image path refused')
        if name in existing:
            if existing[name]!=data: raise ValueError('Imported image cannot replace existing bytes')
        else:
            additions[name]=data; total+=len(data)
    if total>MAX_TOTAL or len(existing)+len(additions)>MAX_COUNT: raise ValueError('Website image inventory budget exceeded')
    return additions
