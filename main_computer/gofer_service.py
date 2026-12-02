"""Managed, per-installation Gofer service. No provider credentials in MCEL."""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import email.policy
import hashlib
import http.cookiejar
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from copy import copy
from email.utils import parsedate_to_datetime
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import (Request, build_opener, HTTPRedirectHandler,
                            HTTPCookieProcessor, ProxyHandler)

from contextvars import copy_context
from main_computer import mcel_email_profile as prof
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json, state_directory, _write_new_private, _acquire_windows_proof_lock

_protect = prof.timed('security.acl')(_protect)
_private_folder = prof.timed('security.private_folder')(_private_folder)

# Exact image digest recorded by the successful Gofer laboratory runs.
IMAGE = 'ghcr.io/cristianadrielbraun/gofer@sha256:f41e11775c427d4740073d6c9bc7ad9f91ebdb3c01bec18fee915ebb72462d3f'
LABEL = 'com.main-computer.gofer.installation'
MAX_SOURCE = 16 * 1024 * 1024
PAGE_SIZE = 20
FOLDERS = {'inbox', 'sent', 'drafts', 'trash', 'spam', 'starred', 'all'}


class GoferError(RuntimeError):
    pass


class GoferDockerError(GoferError):
    """Safe diagnostics; never retain Docker stdout, stderr, argv or env."""
    def __init__(self, code, operation, reason, returncode=None):
        super().__init__(code)
        self.operation = operation
        self.reason = reason
        self.returncode = returncode

    def diagnostic(self):
        return {'operation': self.operation, 'reason': self.reason,
                'returncode': self.returncode}


def _docker_operation(args):
    # Do not report arbitrary arguments: exec and run may contain secrets.
    if len(args) >= 2 and (args[0], args[1]) in {
        ('image', 'inspect'), ('container', 'inspect'), ('volume', 'inspect'),
        ('volume', 'create'), ('image', 'ls'), ('container', 'ls'),
    }:
        return args[0] + ' ' + args[1]
    return args[0] if args and args[0] in {
        'version', 'info', 'pull', 'run', 'exec', 'update', 'rename',
        'start', 'stop', 'restart', 'logs', 'build',
    } else 'other'


def _docker_failure(stderr):
    value = (stderr or '').lower()
    # Windows named-pipe and Linux socket failures are not missing images.
    if any(x in value for x in ('cannot connect to the docker daemon',
            'error during connect', 'error during connection', 'docker daemon is not running',
            'failed to connect to the docker daemon', 'dockerdesktoplinuxengine',
            'docker_engine', 'connection refused', 'docker daemon is not responding')):
        return 'ENGINE_CONNECTION_FAILED'
    if any(x in value for x in ('permission denied', 'access is denied', 'unauthorized', 'authentication required', 'denied:')):
        return 'ACCESS_DENIED'
    if any(x in value for x in ('no such object', 'no such container', 'no such volume', 'no such image')):
        return 'OBJECT_NOT_FOUND'
    if any(x in value for x in ('port is already allocated', 'address already in use', 'ports are not available')):
        return 'PORT_CONFLICT'
    if any(x in value for x in ('already in use', 'already exists', 'conflict:')):
        return 'RESOURCE_CONFLICT'
    if 'no space left on device' in value or 'disk full' in value:
        return 'STORAGE_FULL'
    if 'container is not running' in value or 'is not running' in value:
        return 'CONTAINER_NOT_RUNNING'
    if any(x in value for x in ('manifest unknown', 'manifest not found', 'pull access denied')):
        return 'IMAGE_PULL_FAILED'
    if any(x in value for x in ('no matching manifest', 'image operating system', 'operating system is not supported')):
        return 'PLATFORM_MISMATCH'
    if any(x in value for x in ('internal server error', '500 internal server error', '503 service unavailable')):
        return 'ENGINE_SERVER_ERROR'
    return 'UNCLASSIFIED'


class GoferRateLimited(GoferError):
    def __init__(self, headers):
        super().__init__('GOFER_AUTH_RATE_LIMITED')
        value = headers.get('Retry-After', '')
        try:
            delay = int(value)
        except (TypeError, ValueError):
            try:
                delay = parsedate_to_datetime(value).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError, AttributeError):
                delay = 300
        self.delay = max(60, delay)


def check_rate(code, headers):
    if code == 429:
        raise GoferRateLimited(headers)


def installation(root):
    return hashlib.sha256(os.path.normcase(str(Path(root).resolve())).encode()).hexdigest()[:20]


def private_state(root):
    return _private_folder(state_directory().parent / 'Gofer' / installation(root)) / 'service.json'


@prof.timed('gofer.state')
def state(root, create=False):
    path = private_state(root)
    if not path.exists():
        if not create:
            raise GoferError('GOFER_NOT_CONFIGURED')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        record = {'installation': installation(root), 'port': port,
                  'setup': secrets.token_urlsafe(48), 'password': 'Mc!' + secrets.token_urlsafe(48),
                  'initialized': False}
        _replace_private(path, json.dumps(record).encode())
    _protect(path, directory=False)
    record = _load_json(path)
    if (record.get('installation') != installation(root) or type(record.get('port')) is not int
            or not 1024 <= record['port'] <= 65535
            or any(not isinstance(record.get(k), str) or len(record[k]) < 40 for k in ('setup', 'password'))):
        raise GoferError('GOFER_STATE_INVALID')
    return path, record


def configured_image(record):
    image = record.get('image', IMAGE)
    if image != IMAGE and (not isinstance(image, str) or not re.fullmatch(r'sha256:[a-f0-9]{64}', image)):
        raise GoferError('GOFER_IMAGE_ID_INVALID')
    return image


def local_store_mode(root):
    # Installation-scoped activation gate. No provider checks on the read path.
    # The directory is ACL-protected at creation; a malformed marker fails closed.
    try: base = state_directory()
    except RuntimeError: return False
    path = base.parent / 'Gofer' / installation(root) / 'atomic-cutover.json'
    if not path.exists():
        if (path.parent / 'atomic-migration-pending.json').exists():
            raise GoferError('GOFER_ATOMIC_MIGRATION_PENDING')
        return False
    try:
        data = _load_json(path)
        if data.get('schema') != 1 or data.get('installation') != installation(root) or data.get('verified') is not True:
            raise ValueError()
    except (OSError, ValueError, AttributeError):
        raise GoferError('GOFER_ATOMIC_CUTOVER_INVALID') from None
    return True


def container_name(record):
    return 'mc-gofer-' + record['installation']


def base_url(record):
    # A dedicated loopback hostname keeps Gofer cookies separate from MC
    # and other localhost services. The provider callback stays local.
    return 'http://gofer-' + record['installation'] + '.localhost:' + str(record['port'])


@prof.timed('gofer.docker_process')
def docker(*args, env=None, timeout=30, allow_missing=False):
    operation = _docker_operation(args)
    try:
        proc = subprocess.run(['docker', *args], env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors='replace', timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise GoferDockerError('GOFER_DOCKER_UNAVAILABLE', operation, 'COMMAND_TIMEOUT') from None
    except FileNotFoundError:
        raise GoferDockerError('GOFER_DOCKER_UNAVAILABLE', operation, 'CLI_NOT_FOUND') from None
    except OSError:
        raise GoferDockerError('GOFER_DOCKER_UNAVAILABLE', operation, 'CLI_START_FAILED') from None
    if proc.returncode:
        reason = _docker_failure(proc.stderr)
        if allow_missing and reason == 'OBJECT_NOT_FOUND' and operation in {
                'image inspect', 'container inspect', 'volume inspect'}:
            return None
        raise GoferDockerError('GOFER_DOCKER_COMMAND_FAILED', operation, reason, proc.returncode)
    return proc.stdout


@prof.timed('gofer.container_inspect')
def inspect(record, *, require_running=False):
    raw = docker('container', 'inspect', container_name(record), allow_missing=True)
    if raw is None:
        if require_running:
            raise GoferError('GOFER_NOT_RUNNING')
        return None
    obj = json.loads(raw)[0]
    bindings = obj['HostConfig'].get('PortBindings') or {}
    expected = [{'HostIp': '127.0.0.1', 'HostPort': str(record['port'])}]
    mounts = obj.get('Mounts', [])
    if (obj['Config'].get('Labels', {}).get(LABEL) != record['installation']
            or obj['Config'].get('Image') != configured_image(record)
            or bindings != {'8090/tcp': expected}
            or not any(m.get('Type') == 'volume' and m.get('Name') == container_name(record)+'-data'
                       and m.get('Destination') == '/data' for m in mounts)):
        raise GoferError('GOFER_CONTAINER_IDENTITY_MISMATCH')
    if require_running and not obj['State']['Running']:
        raise GoferError('GOFER_NOT_RUNNING')
    return obj


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Forms(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.forms, self.meta, self.current = {}, {}, None
        self.compose_depth, self.senders = 0, {}
        self.compose_inventory_seen = False
        self.compose_metadata_shapes = set()
        self.compose_invalid = False
        # The deployed Gofer also renders its compose selector outside the
        # inert template. Keep this evidence separate until independently
        # reconciled with the authenticated account settings page.
        self.native_senders, self.settings_accounts = {}, {}
        self.native_invalid = self.settings_invalid = False
        self.sidebar_accounts = set()
        self.sidebar_external_accounts = set()
        self.local_folder_accounts = set()
        self.feed(raw.decode('utf-8', 'replace'))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'template':
            if a.get('id') == 'compose-account-data':
                self.compose_inventory_seen = True
            if self.compose_depth or a.get('id') == 'compose-account-data':
                self.compose_depth += 1
        if self.compose_depth:
            # Gofer has a compact, inert account template as well as the full
            # compose-menu markup. The identity is the ID/address pair, not a
            # particular decorative menu-item marker. Never read mail body DOM.
            keys = tuple(sorted(k for k in a if k.startswith('data-')))
            if keys:
                self.compose_metadata_shapes.add(keys)
            if not a.get('data-identity-id') and not a.get('data-identity-email'):
                aid = a.get('data-account-id') or a.get('data-compose-account-id') or ''
                address = a.get('data-account-email') or a.get('data-compose-account-email') or ''
                if aid and address:
                    if (not 0 < len(aid) <= 150 or not re.fullmatch(r'[^\s@]+@[^\s@]+',address)
                            or len(address)>320):
                        self.compose_invalid = True
                    else:
                        row = {'email':address, 'name':(a.get('data-account-name') or a.get('data-compose-account-name') or '')[:200],
                               'default_identity':a.get('data-account-default-identity',a.get('data-compose-account-default-identity',''))}
                        if aid in self.senders and self.senders[aid] != row:
                            self.compose_invalid = True
                        self.senders[aid] = row
                elif 'data-compose-account-item' in a:
                    self.compose_invalid = True
        if tag == 'div' and a.get('data-sidebar-account'):
            self.sidebar_accounts.add(a['data-sidebar-account'])
            if a['data-sidebar-account'] != '__unified__' and a.get('data-sidebar-account-provider') != 'local':
                self.sidebar_external_accounts.add(a['data-sidebar-account'])
        if not self.compose_depth and tag == 'button' and 'data-compose-account-item' in a:
            if not a.get('data-identity-id') and not a.get('data-identity-email'):
                aid, address = a.get('data-account-id') or '', a.get('data-account-email') or ''
                if (not self.valid_account(aid, address) or
                        'data-account-default-identity' not in a or
                        'data-account-name' not in a):
                    self.native_invalid = True
                else:
                    row = {'email': address, 'name': (a.get('data-account-name') or '')[:200],
                           'default_identity': a.get('data-account-default-identity') or ''}
                    if aid in self.native_senders and self.native_senders[aid] != row:
                        self.native_invalid = True
                    self.native_senders[aid] = row
        if tag == 'div' and 'data-settings-account-card' in a:
            aid, address = a.get('data-account-id') or '', a.get('data-account-email') or ''
            deleting = a.get('data-account-deleting')
            # Gofer's explicit Local Folders card is storage, never a sender.
            # Do not exempt arbitrary missing-email cards or trust an ID prefix.
            if 'data-local-folders-card' in a:
                if (not 0 < len(aid) <= 150 or address or deleting is None or
                        deleting.lower() not in ('', 'false', '0', 'true', '1') or
                        aid in self.settings_accounts):
                    self.settings_invalid = True
                else:
                    self.local_folder_accounts.add(aid)
            elif (not self.valid_account(aid, address) or aid in self.local_folder_accounts or deleting is None or
                    deleting.lower() not in ('', 'false', '0', 'true', '1')):
                self.settings_invalid = True
            else:
                row = {'email': address, 'deleting': deleting.lower() in ('true', '1')}
                if aid in self.settings_accounts and self.settings_accounts[aid] != row:
                    self.settings_invalid = True
                self.settings_accounts[aid] = row
        if tag == 'form':
            self.current = a.get('action') or a.get('hx-post') or ''
            self.forms.setdefault(self.current, {})
        elif tag == 'input' and self.current is not None and a.get('type') == 'hidden' and a.get('name'):
            self.forms[self.current][a['name']] = a.get('value', '')
        elif tag == 'meta' and a.get('name') and a.get('content'):
            self.meta[a['name']] = a['content']

    @staticmethod
    def valid_account(aid, address):
        return (0 < len(aid) <= 150 and len(address) <= 320 and
                bool(re.fullmatch(r'[^\s@]+@[^\s@]+', address)))

    def compose_rows(self):
        if (not self.compose_inventory_seen or self.compose_invalid or self.native_invalid or
                (not self.senders and self.compose_metadata_shapes)):
            raise GoferError('GOFER_ACCOUNT_INVENTORY_UNAVAILABLE')
        rows = dict(self.senders)
        for aid, row in self.native_senders.items():
            if aid in rows and rows[aid] != row:
                raise GoferError('GOFER_ACCOUNT_INVENTORY_MISMATCH')
            rows[aid] = row
        return rows

    def handle_endtag(self, tag):
        if tag == 'template' and self.compose_depth:
            self.compose_depth -= 1
        if tag == 'form':
            self.current = None


class Client:
    def __init__(self, record):
        self.base = base_url(record)
        # Connect to the exact IPv4 publish binding, not the system resolver/proxy.
        self.target = 'http://127.0.0.1:' + str(record['port'])
        self.jar = http.cookiejar.CookieJar()
        self.opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(self.jar))
        self.forms = Forms(b'')

    @prof.timed('gofer.http')
    def call(self, path, method='GET', form=None, json_data=None, page=None, timeout=12, multipart=None):
        if not path.startswith('/') or path.startswith('//') or '\\' in path:
            raise GoferError('GOFER_PATH_INVALID')
        headers = {'Host': self.base.removeprefix('http://'), 'Origin': self.base,
                   'Referer': self.base+(page or '/'), 'Accept': '*/*', 'User-Agent': 'MainComputer-Gofer/1'}
        data = None
        if method != 'GET':
            hidden = self.forms.forms.get(path, {})
            token = next((v for k,v in hidden.items() if 'csrf' in k.lower()), None) or self.forms.meta.get('csrf-token')
            if token:
                headers['X-CSRF-Token'] = token
            headers['HX-Request'] = 'false' if page else 'true'
            if form is not None:
                data = urlencode({**hidden, **form}, doseq=True).encode()
                headers['Content-Type'] = 'application/x-www-form-urlencoded'
            elif multipart is not None:
                data, headers['Content-Type'] = multipart
            elif json_data is not None:
                data = json.dumps(json_data).encode()
                headers['Content-Type'] = 'application/json'
        req = Request(self.target+path, data=data, headers=headers, method=method)
        # CookieJar scopes to the request URL (127.0.0.1), not the Host header.
        # Gofer's host-only cookie stays in this private server-side jar.
        try:
            response = self.opener.open(req, timeout=timeout)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read(MAX_SOURCE+1)
            if len(raw)>MAX_SOURCE:
                raise GoferError('GOFER_RESPONSE_TOO_LARGE')
            return response.code, response.headers, raw

    def page(self, path):
        code, _, raw = self.call(path)
        if code != 200:
            raise GoferError('GOFER_PAGE_UNAVAILABLE')
        self.forms = Forms(raw)

    def post(self, path, fields, page=None):
        if page:
            self.page(page)
        return self.call(path, 'POST', form=fields, page=page)

    def obj(self, path):
        code, headers, raw = self.call(path)
        if code != 200 or 'json' not in headers.get('Content-Type', '').lower():
            raise GoferError('GOFER_NATIVE_JSON_UNAVAILABLE')
        return json.loads(raw)

    @prof.timed('gofer.session_probe')
    def session_status(self):
        code, headers, raw = self.call('/mail/search/ids?scope=all&q=mc-session-probe-97f1a6b843')
        check_rate(code, headers)
        if code in (401, 403) or (code in (302, 303) and headers.get('Location', '').split('?')[0] == '/login'):
            return False
        if code != 200 or 'json' not in headers.get('Content-Type', '').lower():
            raise GoferError('GOFER_SESSION_PROBE_UNAVAILABLE')
        try:
            data = json.loads(raw)
        except ValueError:
            raise GoferError('GOFER_SESSION_PROBE_UNAVAILABLE') from None
        if not isinstance(data, dict) or not isinstance(data.get('ids'), list):
            raise GoferError('GOFER_SESSION_PROBE_UNAVAILABLE')
        return True

    def valid(self):
        try:
            return self.session_status()
        except (GoferError, ValueError, OSError):
            return False

    @prof.timed('gofer.login')
    def authenticate(self, record):
        # Live verified: direct password POST uses identifier, not username.
        code, h, raw = self.call('/login')
        check_rate(code, h)
        if code == 200:
            self.forms = Forms(raw)
            code, h, _ = self.call('/login', 'POST', form={
                'identifier':'mc-owner', 'password':record['password']}, page='/login')
            check_rate(code, h)
            if code in (302, 303) and self.session_status():
                return
            if code >= 500:
                raise GoferError('GOFER_AUTH_SERVICE_UNAVAILABLE')
        elif code not in (302, 303):
            raise GoferError('GOFER_AUTH_SERVICE_UNAVAILABLE')
        if record.get('initialized'):
            raise GoferError('GOFER_OWNER_LOGIN_FAILED')
        # Only the fresh-install setup token can authorize initialization.
        code, h, raw = self.call('/setup')
        check_rate(code, h)
        if code != 200:
            raise GoferError('GOFER_SETUP_REFUSED')
        self.forms = Forms(raw)
        code, h, _ = self.post('/setup', {'token':record['setup']})
        check_rate(code, h)
        if code not in (302,303) or '/setup/owner' not in h.get('Location',''):
            raise GoferError('GOFER_SETUP_REFUSED')
        code, h, raw = self.call('/setup/owner')
        check_rate(code, h)
        if code != 200:
            raise GoferError('GOFER_SETUP_REFUSED')
        self.forms = Forms(raw)
        code, h, _ = self.post('/setup/owner', {'name':'Main Computer Owner','username':'mc-owner',
                           'password':record['password'],'password_confirmation':record['password']})
        check_rate(code, h)
        if code not in (302,303) or '/settings/security' not in h.get('Location','') or not self.session_status():
            raise GoferError('GOFER_OWNER_SETUP_UNVERIFIED')

    @prof.timed('gofer.inventory')
    def sending_accounts(self):
        self.page('/')
        home = self.forms
        rows = home.compose_rows()
        # Preserve the pinned inert-template contract. For the actual live
        # selector, or a potentially false empty inventory, require a second
        # authenticated observation from account settings. Do not derive a
        # sending grant from sidebar IDs, settings cards alone or message HTML.
        if home.native_senders or home.sidebar_accounts or not rows:
            try:
                self.page('/settings/accounts')
                settings = self.forms
                settings_rows = settings.compose_rows()
                if settings.settings_invalid:
                    raise GoferError('GOFER_ACCOUNT_INVENTORY_UNAVAILABLE')
                configured = settings.settings_accounts
                if (any(row['deleting'] for row in configured.values()) or
                        set(rows) != set(configured) or rows != settings_rows or
                        any(row['email'] != configured[aid]['email'] for aid, row in rows.items()) or
                        (home.sidebar_external_accounts - set(rows)) or
                        (settings.sidebar_external_accounts - set(rows)) or
                        (settings.local_folder_accounts & set(rows))):
                    raise GoferError('GOFER_ACCOUNT_INVENTORY_MISMATCH')
            finally:
                self.forms = home
        return rows

    @prof.timed('gofer.grouping_check')
    def ungroup(self):
        if self.obj('/api/settings/ui').get('group_conversations') != 'false':
            self.page('/')
            code, _, raw = self.call('/api/settings/ui','PATCH',json_data={'group_conversations':'false'})
            if code != 200 or json.loads(raw).get('ok') is not True or self.obj('/api/settings/ui').get('group_conversations') != 'false':
                raise GoferError('GOFER_INDIVIDUAL_ENUMERATION_UNVERIFIED')

    @prof.timed('gofer.ids')
    def ids(self, folder='all', query='', account=''):
        self.ungroup()
        if folder not in FOLDERS:
            raise ValueError('INVALID_FOLDER')
        def folder_ids():
            try:
                return self.obj('/mail/folder/'+folder+'/ids')
            except GoferError:
                if folder != 'inbox': raise
                return self.obj('/mail/folder/unified-inbox/ids')
        def checked(data):
            if (not isinstance(data,dict) or not isinstance(data.get('ids'),list)
                    or type(data.get('total')) is not int):
                raise GoferError('GOFER_INVALID_ID_INVENTORY')
            rows = data['ids']
            if any(not isinstance(r,dict) or not str(r.get('id','')).isdigit() or not r.get('account') for r in rows):
                raise GoferError('GOFER_INVALID_ID_INVENTORY')
            if len({str(r['id']) for r in rows}) != len(rows):
                raise GoferError('GOFER_DUPLICATE_ID_INVENTORY')
            return rows, bool(data.get('truncated') or data['total'] != len(rows))
        if query or folder == 'all':
            params = {'scope':'account' if account else 'all'}
            # Gofer's pinned search handler parses read/unread as explicit
            # filter parameters, independently of the free-text query.
            flag_filter = {'is:read': 'read', 'is:unread': 'unread'}.get(query.strip().lower())
            if flag_filter:
                params[flag_filter] = '1'
            elif query:
                params['q'] = query
            if account: params['scope_account_id'] = account
            data = self.obj('/mail/search/ids?'+urlencode(params))
        else:
            data = folder_ids()
        rows, truncated = checked(data)
        if query and folder != 'all':
            native, folder_truncated = checked(folder_ids())
            members = {(str(r['id']),str(r['account'])) for r in native}
            rows = [r for r in rows if (str(r['id']),str(r['account'])) in members]
            truncated = truncated or folder_truncated
        if account:
            rows = [r for r in rows if str(r['account']) == account]
        total = data['total'] if not account and (folder == 'all' or not query) else len(rows)
        if folder == 'all' and account and truncated:
            total = max(total, data['total'])
        return rows, total, truncated

    @prof.timed('gofer.message_hydration')
    def message(self, mid, *, local_only=False):
        mid = message_id(mid)
        code, headers, raw = self.call('/api/messages/'+mid+'/source?download='+('0' if local_only else '1'))
        if local_only and headers.get('X-MC-Gofer-Local-Source')!='2':
            # Never accept a legacy source endpoint that can silently download.
            raise GoferError('GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED')
        if code != 200 or 'message/rfc822' not in headers.get('Content-Type','').lower():
            raise GoferError('GOFER_MESSAGE_UNAVAILABLE')
        return BytesParser(policy=email.policy.default).parsebytes(raw)


def message_id(value):
    value = str(value)
    if not re.fullmatch(r'[0-9]{1,20}', value):
        raise ValueError('INVALID_MESSAGE_ID')
    return value


class PlainHTML(HTMLParser):
    def __init__(self, value):
        super().__init__(convert_charrefs=True)
        self.parts, self.suppressed = [], 0
        self.feed(value)

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','head','template'): self.suppressed += 1
        elif not self.suppressed and tag in ('p','br','div','li','tr'): self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','head','template'): self.suppressed = max(0,self.suppressed-1)

    def handle_data(self, data):
        if not self.suppressed: self.parts.append(data)


def body_text(msg):
    part = msg.get_body(preferencelist=('plain','html'))
    if part is None: return ''
    try:
        text = part.get_content()
        if not isinstance(text,str): return ''
        if part.get_content_type() == 'text/html': text = ''.join(PlainHTML(text).parts)
        return text
    except (LookupError, UnicodeError, ValueError): return ''


def summary(msg, row):
    text = body_text(msg)
    return {'id':str(row['id']), 'account':str(row.get('account','')),
            'sender':str(msg.get('From',''))[:500], 'subject':str(msg.get('Subject','(No subject)'))[:500],
            'date':str(msg.get('Date',''))[:150], 'snippet':' '.join(text.split())[:160],
            'attachments':any(True for _ in msg.iter_attachments())}


# Single owner profile per installation. Never accept a client-supplied base URL,
# cookie, header, native route, or credential. Revalidate container identity on each call.
_LOCK = threading.RLock()
_WRITE_LOCK = threading.RLock()


@contextmanager
def _auth_lock(path):
    lock = path.with_name('owner-auth.lock')
    try:
        _write_new_private(lock, b'0')
    except FileExistsError:
        pass
    _protect(lock, directory=False)
    with lock.open('r+b') as f:
        if os.name == 'nt':
            import msvcrt
            with prof.span("security.file_lock_wait"):
                _acquire_windows_proof_lock(f.fileno(), lock_module=msvcrt)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            with prof.span("security.file_lock_wait"):
                fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def _auth_state(path):
    if not path.exists():
        return {}
    _protect(path, directory=False)
    return _load_json(path)


def _save_auth(path, value):
    _replace_private(path, json.dumps(value).encode())


@prof.timed('gofer.cookie_load')
def _load_cookies(client, path):
    if not path.exists():
        return
    _protect(path, directory=False)
    jar = http.cookiejar.LWPCookieJar(str(path))
    jar.load(ignore_discard=True, ignore_expires=False)
    for cookie in jar:
        client.jar.set_cookie(cookie)


@prof.timed('gofer.cookie_save')
def _save_cookies(client, path):
    jar = http.cookiejar.LWPCookieJar()
    for cookie in client.jar:
        jar.set_cookie(cookie)
    _replace_private(path, ('#LWP-Cookies-2.0\n' + jar.as_lwp_str(ignore_discard=True)).encode())


@prof.timed('gofer.authenticate_total')
def authenticated(root, record, path):
    cooldown = path.with_name('owner-auth.json')
    cookies = path.with_name('owner-session.cookies')
    with prof.measured_lock(_LOCK, "gofer.auth_process_lock"), _auth_lock(path):
        # CLI startup and the resident viewport share one protected session.
        record = _load_json(path)
        prior = _auth_state(cooldown)
        if time.time() < prior.get('until', 0):
            raise GoferError('GOFER_AUTH_COOLDOWN')
        c = Client(record)
        _load_cookies(c, cookies)
        if len(c.jar):
            previous = [(x.name, x.value, x.expires, x.domain, x.path) for x in c.jar]
            try:
                if c.session_status():
                    # Write only on rotation; avoid costly ACL work on each read.
                    if previous != [(x.name, x.value, x.expires, x.domain, x.path) for x in c.jar]:
                        _save_cookies(c, cookies)
                    if prior:
                        _save_auth(cooldown, {})
                    if not record.get('initialized'):
                        record['initialized'] = True
                        _replace_private(path, json.dumps(record).encode())
                    return c
            except GoferRateLimited as exc:
                _save_auth(cooldown, {'until':time.time()+exc.delay, 'error':str(exc)})
                raise
        failures = min(int(prior.get('failures', 0))+1, 5)
        delay = min(900, 60 * 2**(failures-1))
        # Persist before submitting credentials, including on process crashes.
        _save_auth(cooldown, {'until':time.time()+delay, 'failures':failures})
        c.jar.clear()
        try:
            c.authenticate(record)
        except GoferRateLimited as exc:
            _save_auth(cooldown, {'until':time.time()+max(delay, exc.delay), 'failures':failures, 'error':str(exc)})
            raise
        except (GoferError, OSError, ValueError):
            _save_auth(cooldown, {'until':time.time()+delay, 'failures':failures})
            raise
        _save_cookies(c, cookies)
        if not record.get('initialized'):
            record['initialized'] = True
            _replace_private(path, json.dumps(record).encode())
        _save_auth(cooldown, {})
        return c



_PRIVATE_SECURITY_PAGE = '/settings/security'
_PRIVATE_TARGET_FORM = '/settings/security/mail/private-target'


def _revoke_administrative_session(client, record):
    """Sign out only this session and verify its pre-logout cookie cannot replay."""
    try:
        if not client.session_status():
            return
        client.page(_PRIVATE_SECURITY_PAGE)
        if '/auth/logout' not in client.forms.forms:
            raise GoferError('GOFER_ADMIN_LOGOUT_UNAVAILABLE')
        witness = Client(record)
        for cookie in client.jar:
            witness.jar.set_cookie(copy(cookie))
        try:
            if not witness.session_status():
                raise GoferError('GOFER_ADMIN_LOGOUT_WITNESS_UNAVAILABLE')
            # The witness retains the last known-valid cookie, independent of
            # the logout response clearing the initiating client's cookie jar.
            code, headers, _ = client.call('/auth/logout', 'POST', form={},
                                            page=_PRIVATE_SECURITY_PAGE)
            check_rate(code, headers)
            if code not in (200, 204, 302, 303) or witness.session_status():
                raise GoferError('GOFER_ADMIN_LOGOUT_UNVERIFIED')
        finally:
            witness.jar.clear()
    finally:
        client.jar.clear()
        client.forms = Forms(b'')


@contextmanager
def fresh_private_target_admin(root):
    """Separate fresh owner authentication for native private-target management.

    Never load or persist the ordinary owner cookie jar. No setup, factor
    enrollment, or guessed step-up POST. The caller must separately authorize
    each exact target and verify any writes; this context grants no exception.
    """
    path, record = state(root)
    c = None
    authenticated_here = False
    try:
        with prof.measured_lock(_LOCK, 'gofer.auth_process_lock'), _auth_lock(path):
            record = _load_json(path)
            if record.get('initialized') is not True:
                raise GoferError('GOFER_ADMIN_OWNER_NOT_INITIALIZED')
            inspect(record, require_running=True)
            ordinary_cooldown = _auth_state(path.with_name('owner-auth.json'))
            admin_path = path.with_name('owner-admin-auth.json')
            prior = _auth_state(admin_path)
            if time.time() < max(ordinary_cooldown.get('until', 0), prior.get('until', 0)):
                raise GoferError('GOFER_AUTH_COOLDOWN')
            failures = min(int(prior.get('failures', 0))+1, 5)
            delay = min(900, 60 * 2**(failures-1))
            _save_auth(admin_path, {'until':time.time()+delay, 'failures':failures})
            c = Client(record)
            try:
                c.authenticate(record)
            except GoferRateLimited as exc:
                _save_auth(admin_path, {'until':time.time()+max(delay, exc.delay), 'failures':failures})
                raise
            authenticated_here = True
            _save_auth(admin_path, {})
        c.page(_PRIVATE_SECURITY_PAGE)
        if _PRIVATE_TARGET_FORM not in c.forms.forms:
            raise GoferError('GOFER_ADMIN_PRIVATE_TARGET_UNAVAILABLE')
        yield c
    finally:
        if c is not None:
            if authenticated_here or len(c.jar):
                _revoke_administrative_session(c, record)
            else:
                c.jar.clear()


def _lifecycle_lock(root):
    # Separate from the owner-auth lock: start authenticates while holding this.
    return _auth_lock(_private_folder(private_state(root).parent / 'lifecycle') / 'lock')


# Script-only recovery: never invoke this from ordinary HTTP requests or
# replay a mail mutation. The caller must explicitly authorize a restart.
_INTERNAL_HEALTH_PROBE = r"""
const http = require('http');
const os = require('os');
const addresses = [...new Set(Object.values(os.networkInterfaces()).flat()
    .filter(a => a.family === 'IPv4').map(a => a.address))];
function probe(host) {
    return new Promise(resolve => {
        const request = http.get({host, port: 8090, path: '/healthz'}, response => {
            response.resume();
            response.on('end', () => resolve(response.statusCode === 200));
            response.on('error', () => resolve(false));
        });
        request.setTimeout(4000, () => request.destroy());
        request.on('error', () => resolve(false));
    });
}
Promise.all(addresses.map(probe)).then(results => {
    process.stdout.write(addresses.includes('127.0.0.1') &&
        addresses.some(a => !a.startsWith('127.')) && results.every(Boolean)
        ? 'HEALTHY' : 'UNHEALTHY');
});
"""


def _published_health(record):
    try:
        status, _, _ = Client(record).call('/healthz', timeout=5)
    except (TimeoutError, URLError) as exc:
        # A refused connection, DNS error, HTTP rejection, etc. is NOT the
        # specific accepted-TCP/no-HTTP-response failure witnessed on Windows.
        if isinstance(exc, TimeoutError) or isinstance(exc.reason, TimeoutError):
            return 'TIMEOUT'
        raise GoferError('GOFER_PUBLISHED_ENDPOINT_UNREACHABLE') from None
    except OSError:
        raise GoferError('GOFER_PUBLISHED_ENDPOINT_UNREACHABLE') from None
    if status != 200:
        raise GoferError('GOFER_PUBLISHED_HEALTH_REJECTED')
    return 'HEALTHY'


def _recover_published_endpoint(record):
    """Caller holds lifecycle lock and has authorized one container restart."""
    before = inspect(record, require_running=True)
    cid = before.get('Id')
    started = before.get('State', {}).get('StartedAt')
    if not isinstance(cid, str) or not re.fullmatch(r'[a-f0-9]{64}', cid) or not started:
        raise GoferError('GOFER_RECOVERY_CONTAINER_ID_UNVERIFIED')
    if _published_health(record) == 'HEALTHY':
        return 'HEALTHY'
    # Confirm TCP acceptance independently, and health on both internal
    # interfaces. A stopped service or broken listener is not this fault.
    try:
        with socket.create_connection(('127.0.0.1', record['port']), timeout=3):
            pass
    except OSError:
        raise GoferError('GOFER_PUBLISHED_TCP_UNREACHABLE') from None
    try:
        internal = docker('exec', cid, 'node', '-e', _INTERNAL_HEALTH_PROBE, timeout=12).strip()
    except GoferError:
        raise GoferError('GOFER_INTERNAL_HEALTH_UNVERIFIED') from None
    if internal != 'HEALTHY':
        raise GoferError('GOFER_INTERNAL_HEALTH_UNVERIFIED')
    # Avoid restarting a transiently slow endpoint or a changed container.
    if _published_health(record) == 'HEALTHY':
        return 'TRANSIENT_RECOVERED'
    current = inspect(record, require_running=True)
    if current.get('Id') != cid or current['State'].get('StartedAt') != started:
        raise GoferError('GOFER_RECOVERY_CONTAINER_CHANGED')
    print('MC_GOFER_RECOVERY PUBLISHED_ENDPOINT_UNREACHABLE; restarting exact Gofer container once (pending jobs may resume)', flush=True)
    docker('restart', cid, timeout=120)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        current = inspect(record, require_running=True)
        if current.get('Id') != cid:
            raise GoferError('GOFER_RECOVERY_CONTAINER_CHANGED')
        try:
            healthy = _published_health(record) == 'HEALTHY'
        except GoferError:
            healthy = False
        if healthy and current['State'].get('StartedAt') != started:
            print('MC_GOFER_RECOVERY PASS', flush=True)
            return 'RESTARTED'
        time.sleep(1)
    raise GoferError('GOFER_PUBLISHED_ENDPOINT_RECOVERY_FAILED')


def recover_published_endpoint(root):
    """Explicitly authorized preflight/cleanup recovery, serialized with install."""
    with _lifecycle_lock(root):
        _, record = state(root)
        return _recover_published_endpoint(record)


def start(root):
    with _lifecycle_lock(root):
        return _start(root)


def _start(root):
    path, record = state(root, create=True)
    obj = inspect(record)
    if obj is None:
        print('MC_GOFER PROVISIONING pinned-image (first start may pull the image)',flush=True)
        env = dict(os.environ, GOFER_BASE_URL=base_url(record), GOFER_SETUP_TOKEN=record['setup'], GOFER_AUTH_MODE='personal',
                   GOFER_ADDR='0.0.0.0:8090', GOFER_AVATAR_PROVIDERS='none')
        # No plaintext-mail or insecure-LAN exemptions. OAuth client settings
        # may be explicitly supplied by the operator at first creation.
        keys = ['GOFER_BASE_URL','GOFER_SETUP_TOKEN','GOFER_AUTH_MODE','GOFER_ADDR','GOFER_AVATAR_PROVIDERS']
        keys += [k for k in ('GOOGLE_OAUTH_CLIENT_ID','GOOGLE_OAUTH_CLIENT_SECRET','MICROSOFT_OAUTH_CLIENT_ID','MICROSOFT_OAUTH_CLIENT_SECRET','MICROSOFT_OAUTH_TENANT') if env.get(k)]
        args = ['run','-d','--name',container_name(record),'--label',LABEL+'='+record['installation'],
                '--restart=unless-stopped','--publish',f"127.0.0.1:{record['port']}:8090",
                '--mount',f'type=volume,source={container_name(record)}-data,target=/data']
        for key in keys: args.extend(['--env',key])
        if configured_image(record) != IMAGE:
            env['GOFER_JMAP_EXPERIMENT'] = 'true'
            args.extend(['--env','GOFER_JMAP_EXPERIMENT'])
        docker(*args,configured_image(record),env=env,timeout=600)
    else:
        # Migrate the existing installation in place; never replace its volume.
        if (obj.get('HostConfig', {}).get('RestartPolicy') or {}).get('Name') != 'unless-stopped':
            docker('update','--restart=unless-stopped',container_name(record))
        if not obj['State']['Running']:
            docker('start',container_name(record),timeout=90)
    obj = inspect(record,require_running=True)
    if (obj.get('HostConfig', {}).get('RestartPolicy') or {}).get('Name') != 'unless-stopped':
        raise GoferError('GOFER_RESTART_POLICY_UNVERIFIED')
    print('MC_GOFER VERIFYING local owner session',flush=True)
    end = time.monotonic()+45
    while time.monotonic()<end:
        try:
            if Client(record).call('/healthz',timeout=3)[0]==200: break
        except OSError: pass
        time.sleep(1)
    else: raise GoferError('GOFER_NOT_READY')
    with _LOCK:
        authenticated(root,record,path)
    return base_url(record)


def stop(root):
    with _lifecycle_lock(root):
        return _stop(root)


def _stop(root):
    try: _, record = state(root)
    except GoferError as exc:
        if str(exc)=='GOFER_NOT_CONFIGURED': return
        raise
    obj = inspect(record)
    if obj and obj['State']['Running']:
        docker('stop','--time','20',container_name(record),timeout=45)



_PROVIDER_TLS = {
    'gmail': ('imap.gmail.com', 993, 'smtp.gmail.com', 465),
    'yahoo': ('imap.mail.yahoo.com', 993, 'smtp.mail.yahoo.com', 465),
}


def enrollment_fields(payload):
    """Accept only encrypted IMAP/SMTP; no native route, OAuth token or owner secret."""
    provider = payload.get('provider')
    if provider not in ('gmail', 'yahoo', 'other'):
        raise ValueError('INVALID_MAIL_PROVIDER')
    address = payload.get('email', '')
    password = payload.get('password', '')
    if not isinstance(address, str) or len(address) > 320 or not re.fullmatch(r'[^\s@]+@[^\s@]+', address):
        raise ValueError('INVALID_MAIL_ADDRESS')
    if not isinstance(password, str) or not 0 < len(password) <= 4096 or any(c in password for c in ('\r', '\n', '\x00')):
        raise ValueError('INVALID_MAIL_PASSWORD')
    if provider in _PROVIDER_TLS:
        imap, ip, smtp, sp = _PROVIDER_TLS[provider]
        it = st = 'tls'
        user = address
        # App passwords may be displayed with grouping spaces by providers.
        password = password.replace(' ', '')
        if not password:
            raise ValueError('INVALID_MAIL_PASSWORD')
    else:
        imap, smtp = payload.get('imap_host'), payload.get('smtp_host')
        ip, sp = payload.get('imap_port'), payload.get('smtp_port')
        it, st = payload.get('imap_tls_mode'), payload.get('smtp_tls_mode')
        user = payload.get('username') or address
    for host in (imap, smtp):
        if not isinstance(host, str) or len(host) > 253 or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', host):
            raise ValueError('INVALID_MAIL_HOST')
    if any(type(p) is not int or not 1 <= p <= 65535 for p in (ip, sp)) or it not in ('tls','starttls') or st not in ('tls','starttls'):
        raise ValueError('INVALID_MAIL_TLS')
    if not isinstance(user,str) or not 0 < len(user) <= 320 or any(c in user for c in ('\r','\n','\x00')):
        raise ValueError('INVALID_MAIL_USERNAME')
    su = payload.get('smtp_username', user) if provider == 'other' else user
    sw = payload.get('smtp_password', password) if provider == 'other' else password
    if not isinstance(su,str) or not 0 < len(su) <= 320 or any(c in su for c in ('\r','\n','\x00')):
        raise ValueError('INVALID_MAIL_USERNAME')
    if not isinstance(sw,str) or not 0 < len(sw) <= 4096 or any(c in sw for c in ('\r','\n','\x00')):
        raise ValueError('INVALID_MAIL_PASSWORD')
    return {'provider':'imap','email_address':address,'display_name':address,
            'imap_host':imap,'imap_port':ip,'imap_tls_mode':it,
            'smtp_host':smtp,'smtp_port':sp,'smtp_tls_mode':st,
            'username':user,'password':password,'auth_method':'plain',
            'smtp_username':su,'smtp_password':sw,'proxy':''}


def enroll_account(client, payload):
    return enroll_fields(client, enrollment_fields(payload))

def enroll_fields(client, fields, *, before_write=None):
    address = fields['email_address'].casefold()
    before = client.sending_accounts()
    if any(a['email'].casefold() == address for a in before.values()):
        raise GoferError('GOFER_ACCOUNT_ALREADY_CONNECTED')
    client.page('/settings/accounts')
    code, headers, _ = client.call('/api/accounts/test', 'POST', form=fields, timeout=22)
    if code != 200 or headers.get('X-Gofer-Connection-Test') != 'ok':
        raise GoferError('GOFER_PROVIDER_CONNECTION_REFUSED')
    # Upstream returns optional calendar/contact wizard HTML after saving.
    # Never forward that HTML or retry an ambiguous write; verify via account metadata.
    client.page('/settings/accounts')
    if before_write is not None: before_write()
    try:
        code, headers, _ = client.call('/api/accounts', 'POST', form=fields, timeout=35)
    except (OSError, GoferError, ValueError):
        code, headers = None, {}
    for attempt in range(5):
        try:
            after = client.sending_accounts()
            matches = [key for key, val in after.items() if key not in before and val['email'].casefold() == address]
            if len(matches) > 1:
                break
            if len(matches) == 1:
                aid = headers.get('X-Gofer-Account-ID','')
                if aid and aid != matches[0]:
                    break
                return {'ok':True,'senders':after,'account':matches[0]}
        except (OSError, GoferError, ValueError):
            pass
        if attempt < 4:
            time.sleep(1)
    raise GoferError('GOFER_ENROLLMENT_UNCERTAIN_REFRESH')

MAX_ATTACHMENT_BYTES = 1_000_000
MAX_ATTACHMENTS = 8
_ATTACHMENT_NAME = re.compile(r'[^\x00-\x1f\x7f/\\"\r\n]{1,200}\Z')
_ATTACHMENT_TYPE = re.compile(r'[A-Za-z0-9!#$&^_.+\-]+/[A-Za-z0-9!#$&^_.+\-]+\Z')


def compose_attachments(payload):
    """Validate every attachment before staging any bytes."""
    rows = payload.get('attachments', [])
    if not isinstance(rows, list) or len(rows) > MAX_ATTACHMENTS:
        raise ValueError('INVALID_COMPOSE_ATTACHMENTS')
    out = []; total = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'name', 'content_type', 'data'}:
            raise ValueError('INVALID_COMPOSE_ATTACHMENT')
        name, kind, encoded = (row[k] for k in ('name','content_type','data'))
        if (not isinstance(name,str) or not _ATTACHMENT_NAME.fullmatch(name) or name in ('.','..')
                or not isinstance(kind,str) or len(kind)>127 or not _ATTACHMENT_TYPE.fullmatch(kind)
                or not isinstance(encoded,str) or len(encoded)>1_333_336):
            raise ValueError('INVALID_COMPOSE_ATTACHMENT')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise ValueError('INVALID_COMPOSE_ATTACHMENT') from None
        total += len(raw)
        if total > MAX_ATTACHMENT_BYTES or not raw:
            raise ValueError('INVALID_COMPOSE_ATTACHMENT_SIZE')
        out.append((name, kind, raw))
    return out


def stage_compose_attachments(client, rows):
    fields = {k:[] for k in ('attachment_id','attachment_filename','attachment_content_type','attachment_size')}
    for name, kind, raw in rows:
        boundary = 'MCEL' + secrets.token_hex(24)
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="attachment"; filename="{name}"\r\n'
                f'Content-Type: {kind}\r\n\r\n').encode('utf-8')
        body = head + raw + f'\r\n--{boundary}--\r\n'.encode('ascii')
        code, _, response = client.call('/compose/attachments', 'POST', multipart=(body, 'multipart/form-data; boundary='+boundary))
        try:
            obj = json.loads(response)
            aid = obj['id']
            if (code != 200 or not isinstance(aid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',aid)
                    or aid in fields['attachment_id'] or obj['filename'] != name or obj['size'] != len(raw)
                    or obj['content_type'].lower() != kind.lower()):
                raise ValueError()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise GoferError('GOFER_ATTACHMENT_STAGE_REFUSED') from None
        for key,value in zip(fields,(aid,name,kind,str(len(raw)))):
            fields[key].append(value)
    return fields


def mark_message_read(c, mid, account):
    """Set the desired read state using the existing local flag pathway.

    Native read is a toggle. Require a positive, unambiguous account-scoped
    state witness under the same MCEL write lock before issuing it. Never
    retry a toggle after an uncertain response. Other Gofer clients and its
    provider worker do not share the MCEL lock.
    """
    mid = message_id(mid)
    if not isinstance(account, str) or not account or len(account) > 150:
        raise ValueError('INVALID_FLAG_ACCOUNT')
    c.page('/')  # Obtain the same native mutation context as manual flags.
    states = []
    for query in ('is:read', 'is:unread'):
        rows, total, truncated = c.ids('all', query, account)
        if truncated or total != len(rows) or any(str(r['account']) != account for r in rows):
            raise GoferError('GOFER_READ_FLAG_STATE_UNVERIFIED')
        states.append(any(str(r['id']) == mid for r in rows))
    seen, unseen = states
    if seen == unseen:
        raise GoferError('GOFER_READ_FLAG_STATE_UNVERIFIED')
    if seen:
        return {'ok':True,'state':'already_read'}
    code, _, _ = c.post('/api/messages/'+mid+'/read', {})
    if not 200 <= code < 300:
        raise GoferError('GOFER_FLAG_REFUSED')
    return {'ok':True,'state':'requested'}


# Only concrete, account-bound roles exposed by MCEL. Never use a unified
# alias, virtual Starred/All Mail folder or another account as a write target.
MUTABLE_ROLES = {'inbox', 'sent', 'drafts', 'spam', 'trash'}


class MutationFolders(HTMLParser):
    def __init__(self, raw, account):
        super().__init__(convert_charrefs=True)
        self.account = account
        self.roles = {}
        self.concrete = set()
        self.feed(raw.decode('utf-8', errors='strict'))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag != 'a' or a.get('data-mail-drop-account') != self.account:
            return
        fid = a.get('data-mail-drop-folder', '')
        role = (a.get('data-folder-role') or '').lower()
        if not fid or role in ('starred', 'all', 'unified'):
            return
        if len(fid) > 500 or any(ord(ch) < 32 for ch in fid):
            raise GoferError('GOFER_FOLDER_ID_INVALID')
        self.concrete.add(fid)
        role = 'spam' if role == 'junk' else role
        if role in MUTABLE_ROLES:
            self.roles.setdefault(role, set()).add(fid)

    def resolve(self, role):
        ids = self.roles.get(role, set())
        if len(ids) != 1:
            raise GoferError('GOFER_FOLDER_ROLE_UNVERIFIED')
        fid = next(iter(ids))
        if any(fid in v for k,v in self.roles.items() if k != role):
            raise GoferError('GOFER_FOLDER_ROLE_AMBIGUOUS')
        return fid


def native_folder_members(c, fid, account):
    data = c.obj('/mail/folder/'+quote(fid, safe='')+'/ids')
    if (not isinstance(data,dict) or not isinstance(data.get('ids'),list)
            or type(data.get('total')) is not int or data.get('truncated')
            or data['total'] != len(data['ids'])):
        raise GoferError('GOFER_FOLDER_MEMBERSHIP_UNVERIFIED')
    ids = set()
    for row in data['ids']:
        if not isinstance(row,dict) or row.get('account') != account:
            raise GoferError('GOFER_FOLDER_ACCOUNT_MISMATCH')
        mid = message_id(row.get('id',''))
        if mid in ids: raise GoferError('GOFER_FOLDER_MEMBERSHIP_UNVERIFIED')
        ids.add(mid)
    return ids


def folder_mutation(c, payload):
    mid = message_id(payload.get('id',''))
    account, source, kind = (payload.get(k) for k in ('account','source','kind'))
    target, confirmation = payload.get('target',''), payload.get('confirmation','')
    if (not isinstance(account,str) or not account or len(account)>150
            or not isinstance(source,str) or source not in MUTABLE_ROLES
            or kind not in ('move','trash','restore','permanent-delete')):
        raise ValueError('INVALID_FOLDER_MUTATION')
    if kind == 'move':
        if source == 'trash' or target not in MUTABLE_ROLES-{'trash'} or source == target or confirmation:
            raise ValueError('INVALID_MOVE_DESTINATION')
    elif kind == 'trash':
        if source == 'trash' or target or confirmation: raise ValueError('INVALID_TRASH_SOURCE')
        target = 'trash'
    elif kind == 'restore':
        if source != 'trash' or target or confirmation: raise ValueError('INVALID_RESTORE_SOURCE')
        target = 'inbox'
    else:
        if source != 'trash' or target or confirmation != 'DELETE':
            raise ValueError('PERMANENT_DELETE_CONFIRMATION_REQUIRED')
    if account not in c.sending_accounts():
        raise GoferError('GOFER_FOLDER_ACCOUNT_UNVERIFIED')
    c.ungroup()
    code, _, raw = c.call('/')
    if code != 200: raise GoferError('GOFER_FOLDER_INVENTORY_UNAVAILABLE')
    inventory = MutationFolders(raw,account)
    src = inventory.resolve(source)
    if mid not in native_folder_members(c,src,account):
        raise GoferError('GOFER_FOLDER_SOURCE_MEMBERSHIP_MISSING')
    if kind == 'permanent-delete':
        # Refuse if another observed concrete folder holds this same message.
        # A trash action can never fall through to this destructive route.
        for fid in inventory.concrete-{src}:
            if mid in native_folder_members(c,fid,account):
                raise GoferError('GOFER_PERMANENT_DELETE_MULTIPLE_FOLDERS')
        c.page('/')
        code,_,_ = c.call('/api/messages/'+mid+'?'+urlencode({'folder_id':src,'permanent':'1'}),'DELETE')
    else:
        dst = inventory.resolve(target)
        if src == dst: raise GoferError('GOFER_FOLDER_ROLE_AMBIGUOUS')
        c.page('/')
        code,_,_ = c.call('/api/messages/move','POST',json_data={'targets':[{'id':mid,'thread':False}], 'folder_id':dst, 'source_folder_id':src})
    if not 200<=code<300: raise GoferError('GOFER_FOLDER_MUTATION_REFUSED')
    # Native acknowledgement is not proof of remote persistence. Never retry
    # an ambiguous write; subsequent local/remote reads witness the outcome.
    return {'ok':True,'state':'requested'}


def operation(root, payload, *, mailbox_only=False, local_only=False):
    action = payload.get('action')
    if action not in {'status','list','detail','attachment','sync','flag','send','enroll','folder-mutation'}:
        raise ValueError('INVALID_EMAIL_ACTION')
    path, record = state(root)
    inspect(record,require_running=True)
    # Authentication retains its private cross-process lock. Read operations
    # use independent clients; only consequential mutations serialize.
    from contextlib import nullcontext
    with (_WRITE_LOCK if action in {'enroll','sync','flag','send','folder-mutation'} else nullcontext()):
        c = authenticated(root,record,path)
        if action == 'status':
            return {'ok':True,'engine':'Gofer','senders':c.sending_accounts()}
        if action == 'enroll':
            return enroll_account(c, payload)
        if action == 'list':
            folder = payload.get('folder','inbox')
            query = payload.get('query','')
            account = payload.get('account','')
            offset = payload.get('offset',0)
            if not isinstance(query,str) or len(query)>500 or not isinstance(account,str) or len(account)>150 or type(offset) is not int or offset<0:
                raise ValueError('INVALID_MAIL_QUERY')
            rows,total,truncated = c.ids(folder,query,account)
            selected = rows[offset:offset+PAGE_SIZE]
            def hydrate(row):
                try: return summary(c.message(row['id'],local_only=True) if local_only else c.message(row['id']),row)
                except (GoferError,OSError,ValueError):
                    return {'id':str(row['id']),'account':str(row['account']),'unavailable':True}
            with prof.span("gofer.hydrate_page"), concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                if prof.active():
                    futures=[pool.submit(copy_context().run,hydrate,row) for row in selected]
                    messages=[future.result() for future in futures]
                else:
                    messages=list(pool.map(hydrate,selected))
            if mailbox_only:
                return {'ok':True,'messages':messages,'total':total,'available':len(rows),
                        'offset':offset,'page_size':PAGE_SIZE,'truncated':truncated}
            senders = c.sending_accounts()
            accounts = sorted(senders)
            # Navigation comes from the complete account metadata, not this folder's rows.
            # Unknown rows may be local mail or an account changed concurrently.
            if account and account not in senders:
                raise GoferError('GOFER_ACCOUNT_NOT_FOUND')
            return {'ok':True,'messages':messages,'accounts':accounts,'senders':senders,'total':total,'available':len(rows),
                    'offset':offset,'page_size':PAGE_SIZE,'truncated':truncated}
        if action == 'sync':
            c.page('/')
            code,_,_=c.post('/api/mail/sync',{})
            if not 200<=code<300: raise GoferError('GOFER_SYNC_REFUSED')
            return {'ok':True,'state':'requested'}
        if action in ('detail','attachment'):
            msg = c.message(payload.get('id',''),local_only=True) if local_only else c.message(payload.get('id',''))
            parts=list(msg.iter_attachments())
            if action=='attachment':
                index=payload.get('index')
                if type(index) is not int or not 0<=index<len(parts): raise ValueError('INVALID_ATTACHMENT')
                part=parts[index]; raw=part.get_payload(decode=True) or b''
                if len(raw)>1_000_000: raise GoferError('ATTACHMENT_TOO_LARGE_USE_GOFER')
                return {'ok':True,'name':str(part.get_filename() or 'attachment')[:200], 'data':base64.b64encode(raw).decode()}
            return {'ok':True,**summary(msg,{'id':payload['id']}),'to':str(msg.get('To',''))[:1000],
                    'reply_to':str(msg.get('Reply-To') or msg.get('From',''))[:500],
                    'message_id':str(msg.get('Message-ID',''))[:500], 'body':body_text(msg)[:250000],
                    'files':[{'index':i,'name':str(p.get_filename() or 'attachment')[:200]} for i,p in enumerate(parts)]}
        if action == 'folder-mutation':
            if not local_only: raise GoferError('EMAIL_FOLDER_MUTATION_REQUIRES_GOFER_LOCAL_STORE')
            return folder_mutation(c,payload)
        if action == 'flag':
            kind=payload.get('kind')
            if kind == 'mark-read':
                if not local_only: raise GoferError('EMAIL_MARK_READ_REQUIRES_GOFER_LOCAL_STORE')
                return mark_message_read(c, payload.get('id',''), payload.get('account',''))
            if kind not in ('read','star'): raise ValueError('INVALID_FLAG')
            c.page('/')
            code,_,_=c.post('/api/messages/'+message_id(payload.get('id',''))+'/'+kind,{})
            if not 200<=code<300: raise GoferError('GOFER_FLAG_REFUSED')
            return {'ok':True,'state':'requested'}
        if action == 'send':
            attachments=compose_attachments(payload)
            if attachments and not local_only: raise GoferError('EMAIL_ATTACHMENT_REQUIRES_GOFER_LOCAL_STORE')
            fields={k:payload.get(k,'') for k in ('account_id','to','subject','body','in_reply_to','references')}
            if any(not isinstance(v,str) for v in fields.values()) or not fields['account_id'] or not fields['to'] or not fields['subject'] or not fields['body']:
                raise ValueError('INVALID_COMPOSE')
            if len(fields['body'])>100000 or any(len(fields[k])>1000 or '\r' in fields[k] or '\n' in fields[k] for k in fields if k!='body'):
                raise ValueError('INVALID_COMPOSE')
            # Do not permit a synthetic/unknown sending identity. Empty accounts
            # are managed in Gofer until a native inventory contract is certified.
            senders=c.sending_accounts()
            sender=senders.get(fields['account_id'])
            if not sender or sender['email'] != payload.get('from_email') or sender['default_identity']:
                raise GoferError('GOFER_SENDER_NOT_VERIFIED_USE_NATIVE')
            c.page('/')
            if attachments: fields.update(stage_compose_attachments(c,attachments))
            code,_,_=c.post('/compose',fields)
            if not 200<=code<400: raise GoferError('GOFER_SEND_REFUSED')
            # Native handler response alone is not delivery evidence; never retry.
            return {'ok':True,'state':'submitted_unverified'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('start','stop','status','credentials'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    args=parser.parse_args(argv)
    try:
        if args.action=='start': print('MC_GOFER READY '+start(args.root),flush=True)
        elif args.action=='stop': stop(args.root); print('MC_GOFER STOPPED (data retained)',flush=True)
        elif args.action=='status':
            _,record=state(args.root); inspect(record,require_running=True)
            print('MC_GOFER RUNNING '+base_url(record),flush=True)
        else:
            _,record=state(args.root); inspect(record,require_running=True)
            print('Open '+base_url(record)+' in your local browser.\nUsername: mc-owner\nPassword: '+record['password'])
        return 0
    except (RuntimeError,OSError,ValueError,KeyError,TypeError) as exc:
        print('MC_GOFER BLOCKED '+(str(exc) if isinstance(exc,GoferError) else type(exc).__name__),flush=True)
        return 1


if __name__=='__main__': raise SystemExit(main())
