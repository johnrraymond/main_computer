"""Provision pinned wwwBASIC source for the isolated ONLYOFFICE worker.

No npm executable, lifecycle scripts, or browser CDN access is needed.
"""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
import urllib.request

VERSION = '1.0.2'
REGISTRY = f'https://registry.npmjs.org/wwwbasic/{VERSION}'
TARBALL = f'https://registry.npmjs.org/wwwbasic/-/wwwbasic-{VERSION}.tgz'
ROOT = Path(__file__).resolve().parents[1]
RELATIVE = Path(f'runtime/onlyoffice/language-runtimes/wwwbasic-{VERSION}.js')


def fetch(url, limit):
    with urllib.request.urlopen(url, timeout=40) as response:
        if response.geturl() != url:
            raise ValueError('Unexpected registry redirect')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Registry asset exceeds size limit')
    return data


def provision(root=ROOT):
    meta = json.loads(fetch(REGISTRY, 1024 * 1024))
    if meta.get('name') != 'wwwbasic' or meta.get('version') != VERSION:
        raise ValueError('Unexpected package identity')
    dist = meta['dist']
    if dist['tarball'] != TARBALL:
        raise ValueError('Unexpected package URL')
    package = fetch(TARBALL, 8 * 1024 * 1024)
    integrity = dist.get('integrity', '')
    expected = 'sha512-' + base64.b64encode(hashlib.sha512(package).digest()).decode('ascii')
    if integrity != expected:
        raise ValueError('Package SHA-512 integrity check failed')
    with tarfile.open(fileobj=io.BytesIO(package), mode='r:gz') as archive:
        def member(name, limit):
            m = archive.getmember('package/' + name)
            if not m.isfile() or m.size > limit:
                raise ValueError('Invalid package member: ' + name)
            return archive.extractfile(m).read()
        source = member('wwwbasic.js', 2 * 1024 * 1024)
        license_text = member('LICENSE', 128 * 1024)
    source.decode('utf-8')
    if b'function Basic' not in source or b'ConsoleBindings' not in source:
        raise ValueError('Unexpected wwwBASIC source interface')
    path = root / RELATIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    for dest, content in ((path.with_suffix('.LICENSE'), license_text), (path, source)):
        temp = dest.with_suffix(dest.suffix + '.tmp')
        temp.write_bytes(content)
        temp.replace(dest)
    return path


if __name__ == '__main__':
    print('ONLYOFFICE_BASIC_RUNTIME', provision())
