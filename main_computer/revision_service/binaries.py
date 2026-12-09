"""Immutable binary revisions under the existing Revision Control authority.
Local operator publication only. No execution, mutable remote tags or fallback.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.request
from contextlib import contextmanager
from main_computer.revision_remote import Gitea, NoRedirect, canonical, oid
from .service import fail
from .remote_ops import translated

NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}\Z')
SHA = re.compile(r'[0-9a-f]{64}\Z')
MAX_BLOB = 64 * 1024**3
MAX_MANIFEST = 16384
SCHEMA = 'mc.revision.binary.v1'


def exact(value, pattern, label):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        fail('INVALID_BINARY_REVISION', 'Invalid ' + label)
    return value


def raw_manifest(value):
    return canonical(value).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(path):
    h = hashlib.sha256(); size = 0
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            size += len(chunk)
            if size > MAX_BLOB: fail('BINARY_TOO_LARGE', 'Binary exceeds 64 GiB limit.')
            h.update(chunk)
    return size, h.hexdigest()


def verify_manifest(raw, name, revision):
    exact(name, NAME, 'artifact name'); exact(revision, SHA, 'manifest digest')
    if len(raw) > MAX_MANIFEST or sha(raw) != revision:
        fail('MANIFEST_MISMATCH', 'Manifest does not match pinned revision.', 409)
    try: m = json.loads(raw)
    except (ValueError, UnicodeError): fail('INVALID_MANIFEST', 'Malformed manifest.', 409)
    if not isinstance(m, dict) or set(m) != {'schema','name','source_revision','evidence_sha256','blob_sha256','size','platform','verification'} or raw_manifest(m) != raw:
        fail('INVALID_MANIFEST', 'Noncanonical manifest.', 409)
    if m['schema'] != SCHEMA or m['name'] != name or m['verification'] != 'operator-supplied-evidence-not-service-certified':
        fail('INVALID_MANIFEST', 'Manifest identity or verification designation invalid.', 409)
    with translated(): oid(m['source_revision'])
    exact(m['blob_sha256'], SHA, 'blob digest'); exact(m['evidence_sha256'], SHA, 'evidence digest')
    if type(m['size']) is not int or not 0 < m['size'] <= MAX_BLOB or m['platform'] not in ('linux-x86_64','linux-aarch64','opaque'):
        fail('INVALID_MANIFEST', 'Invalid artifact size or platform.', 409)
    return m


def verify_blob(path, m):
    if fingerprint(path) != (m['size'], m['blob_sha256']):
        fail('BLOB_MISMATCH', 'Artifact size or SHA-256 differs from manifest.', 409)
    if m['platform'] != 'opaque':
        with Path(path).open('rb') as f: header = f.read(20)
        machine = 62 if m['platform'] == 'linux-x86_64' else 183
        if len(header) < 20 or header[:6] != b'\x7fELF\x02\x01' or int.from_bytes(header[18:20], 'little') != machine or int.from_bytes(header[16:18], 'little') not in (2,3):
            fail('PLATFORM_MISMATCH', 'Expected matching little-endian ELF64 executable.', 409)


@contextmanager
def temporary(directory):
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=directory, prefix='.partial-'); os.close(fd)
    path = Path(name)
    try: yield path
    finally: path.unlink(missing_ok=True)


def atomic_write(path, raw):
    with temporary(path.parent) as tmp:
        with tmp.open('wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, path)


class PackageTransport:
    """Same incumbent account and explicit credential policy as Git publication."""
    def __init__(self, gitea=None):
        self.gitea = gitea or Gitea()
    @contextmanager
    def request(self, method, name, revision, filename, data=None, length=None):
        exact(name, NAME, 'artifact name'); exact(revision, SHA, 'manifest digest')
        if filename not in ('manifest.json','artifact.bin'): fail('INVALID_BINARY_ROUTE','Unexpected package filename.')
        with translated():
            self.gitea.identity()
            auth = self.gitea.auth()
        url = f'{self.gitea.base}/api/packages/{self.gitea.user}/generic/mc-binary-{name}/{revision}/{filename}'
        headers = {'Authorization':auth,'Accept':'application/octet-stream'}
        if data is not None: headers.update({'Content-Length':str(length),'Content-Type':'application/octet-stream'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            response = opener.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            status=e.code; e.close()
            if method == 'PUT' and status == 409:
                yield None; return
            fail('BINARY_REMOTE_REFUSED', f'Gitea package request returned HTTP {status}.', 409 if status in (404,409) else 503)
        except (OSError, ValueError): fail('BINARY_REMOTE_UNAVAILABLE','Gitea package request failed.',503)
        with response:
            if response.status != (201 if method=='PUT' else 200): fail('BINARY_REMOTE_REFUSED','Unexpected Gitea package response.',503)
            yield response
    def put(self, name, revision, filename, path):
        with Path(path).open('rb') as data:
            with self.request('PUT',name,revision,filename,data,Path(path).stat().st_size): pass
    def get(self, name, revision, filename, path, maximum):
        with self.request('GET',name,revision,filename) as response, Path(path).open('wb') as stream:
            total=0
            for chunk in iter(lambda: response.read(1024*1024),b''):
                total += len(chunk)
                if total>maximum: fail('BINARY_TOO_LARGE','Remote object exceeds expected size.',409)
                stream.write(chunk)
            stream.flush(); os.fsync(stream.fileno())


class BinaryRevisions:
    def __init__(self, state_root, transport=None):
        self.root=Path(state_root)/'binary-revisions'
        self.transport=transport or PackageTransport()
    def directory(self,name,revision):
        return self.root/'cache'/exact(name,NAME,'artifact name')/exact(revision,SHA,'manifest digest')
    def publish(self,name,path,source_revision,evidence,platform):
        from .official_binaries import OfficialBinaries
        policy=OfficialBinaries(self.root.parent)
        with policy.transaction() as db:
            policy.manual(db)
            return self._publish(name,path,source_revision,evidence,platform)
    def _publish(self,name,path,source_revision,evidence,platform):
        exact(name,NAME,'artifact name')
        with translated(): oid(source_revision)
        # Snapshot before publishing: source mutations cannot change admitted bytes.
        with temporary(self.root) as snapshot:
            size=0; h=hashlib.sha256()
            with Path(path).open('rb') as src, snapshot.open('wb') as dst:
                for chunk in iter(lambda:src.read(1024*1024),b''):
                    size+=len(chunk)
                    if size>MAX_BLOB: fail('BINARY_TOO_LARGE','Binary exceeds 64 GiB limit.')
                    h.update(chunk); dst.write(chunk)
            m={'schema':SCHEMA,'name':name,'source_revision':source_revision,'evidence_sha256':fingerprint(evidence)[1],'blob_sha256':h.hexdigest(),'size':size,'platform':platform,'verification':'operator-supplied-evidence-not-service-certified'}
            raw=raw_manifest(m); revision=sha(raw); verify_manifest(raw,name,revision); verify_blob(snapshot,m)
            directory=self.directory(name,revision)
            with temporary(directory) as check, temporary(directory) as manifest:
                manifest.write_bytes(raw)
                # Manifest is the publication completion marker, written last.
                # Even a successful PUT or 409 must be independently read back.
                self.transport.put(name,revision,'artifact.bin',snapshot)
                self.transport.get(name,revision,'artifact.bin',check,size); verify_blob(check,m)
                self.transport.put(name,revision,'manifest.json',manifest)
                self.transport.get(name,revision,'manifest.json',check,MAX_MANIFEST)
                verify_manifest(check.read_bytes(),name,revision)
                os.replace(snapshot,directory/'artifact.bin')
                atomic_write(directory/'manifest.json',raw)
        return {'name':name,'revision':revision,'manifest':m,'status':'PUBLISHED_VERIFIED_BYTES'}
    def fetch(self,name,revision):
        directory=self.directory(name,revision)
        with temporary(directory) as manifest, temporary(directory) as blob:
            self.transport.get(name,revision,'manifest.json',manifest,MAX_MANIFEST)
            raw=manifest.read_bytes(); m=verify_manifest(raw,name,revision)
            self.transport.get(name,revision,'artifact.bin',blob,m['size']); verify_blob(blob,m)
            os.replace(blob,directory/'artifact.bin'); atomic_write(directory/'manifest.json',raw)
        return self.cached(name,revision)
    def cached(self,name,revision):
        directory=self.directory(name,revision)
        try:
            with (directory/'manifest.json').open('rb') as f: raw=f.read(MAX_MANIFEST+1)
            m=verify_manifest(raw,name,revision); path=directory/'artifact.bin'; verify_blob(path,m)
        except FileNotFoundError: fail('BINARY_NOT_CACHED','Pinned artifact not cached.',404)
        return {'name':name,'revision':revision,'manifest':m,'path':str(path),'status':'VERIFIED_BYTES_NOT_EXECUTION_AUTHORITY'}
    def select(self,name,revision):
        from .official_binaries import OfficialBinaries
        policy=OfficialBinaries(self.root.parent)
        with policy.transaction() as db:
            policy.manual(db)
            record=self.cached(name,revision)
            atomic_write(self.root/'selected'/name,revision.encode('ascii'))
            return record
    def selected(self,name):
        name=exact(name,NAME,'artifact name')
        try:
            with (self.root/'selected'/name).open('rb') as f: revision=f.read(65).decode('ascii')
        except (FileNotFoundError, UnicodeError): fail('BINARY_NOT_SELECTED','No pinned binary revision selected.',404)
        return self.cached(name,revision)
