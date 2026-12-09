"""SLH read-only, Hub-authoritative organization credit reconciliation (P1).

An MSK proves account association, not spending authority.  This local SQLite
store contains only a verified binding and last observed balance; it cannot
mint, reserve, settle, or claim Hub credits.  P3/P4 obligations and transfers
must never infer spendability from a stale snapshot.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import ssl
import sqlite3
import threading
import time
import weakref
from pathlib import Path
from urllib.parse import quote, urlsplit

from main_computer.credit_units import credit_wei_to_decimal_text
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.hub_credit_models import normalize_address

from .authority import SLHError
from .marketplace_auto import load_authorization, read_settings

DB_NAME = 'organization-wallet.sqlite3'
# Windows signer publication performs several independently verified ACL
# operations under the SQLite writer transaction. Queue same-process writers
# before entering SQLite; allow a bounded cross-process wait for publication.
DB_BUSY_TIMEOUT_SECONDS = 180
_DB_ADMISSION_GUARD = threading.Lock()
_DB_ADMISSIONS = weakref.WeakValueDictionary()


def _db_admission(path):
    key = os.path.normcase(str(path.resolve()))
    with _DB_ADMISSION_GUARD:
        lock = _DB_ADMISSIONS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DB_ADMISSIONS[key] = lock
        return lock
MAX_RESPONSE_BYTES = 128 * 1024
MAX_OBSERVATION_AGE_SECONDS = 120
_SHA256 = re.compile(r'^[a-f0-9]{64}$')
_NONNEGATIVE = re.compile(r'^(0|[1-9][0-9]*)$')


def _nonnegative_wei(value, field):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise SLHError('INVALID_HUB_BALANCE', 502)
    raw = str(value)
    if len(raw) > 78 or not _NONNEGATIVE.fullmatch(raw):
        raise SLHError('INVALID_HUB_BALANCE', 502)
    return int(raw)


def _identity(value, field):
    if not isinstance(value, str) or not 1 <= len(value) <= 160 or not value.strip():
        raise SLHError('INVALID_HUB_IDENTITY', 502)
    return value.strip()


# Persistent financial authority. A Hub ID is only provenance; the trusted
# canonical origin serves the shared cluster ledger, not a particular process.
NETWORK_BINDING_FIELDS = ('hub_url', 'cluster_id', 'chain_id')
ACCOUNT_BINDING_FIELDS = NETWORK_BINDING_FIELDS + ('account_id',)
WALLET_BINDING_FIELDS = ACCOUNT_BINDING_FIELDS + ('wallet_address',)


def same_financial_binding(left, right, *, fields=WALLET_BINDING_FIELDS):
    return all(left[k] == right[k] for k in fields)


def verify_hub_scope(response, *, cluster_id, chain_id, require_chain=True):
    """Validate a response from the already trusted Hub origin, not its node ID.

    Invalid MSK replies and work receipts may omit the chain by protocol;
    a successful MSK proof and discovery must always supply it.
    """
    hub = _identity(response.get('hub_id'), 'hub_id')
    cluster = _identity(response.get('cluster_id'), 'cluster_id')
    raw_chain = response.get('chain_id')
    if (cluster != cluster_id or
            ((require_chain or raw_chain is not None) and str(raw_chain or '') != chain_id)):
        raise SLHError('HUB_IDENTITY_MISMATCH', 409)
    return hub


def discover_financial_network(reader, url, binding=None, *, registry=None):
    """Resolve the network through the canonical registry and trusted origin.

    The origin authenticates the service; its cluster is pinned on first bind.
    Concrete peer membership is checked separately when routing to an owner.
    """
    from main_computer.hub_networks import load_hub_network_registry
    registry = registry if registry is not None else load_hub_network_registry()
    identity = reader.request('GET', '/api/hub/v1/hub-identity')
    network = identity.get('network')
    if not isinstance(network, dict):
        raise SLHError('HUB_NETWORK_NOT_CONFIGURED', 409)
    chain = str(network.get('chain_id') or '')
    profile = registry.networks.get(network.get('network_key'))
    lab = (reader.trust_mode == 'LAB_ONLY' and profile is not None
           and profile.network_key == 'dev' and network.get('network_kind') == 'dev')
    if (identity.get('ok') is not True or identity.get('service') != 'main_computer.stable_hub' or profile is None
            or str(profile.chain_id) != chain or not chain.isdecimal()
            or (not lab and (reader.trust_mode == 'LAB_ONLY' or
                             profile.hub_url.rstrip('/') != url.rstrip('/')))):
        raise SLHError('HUB_NETWORK_NOT_CONFIGURED', 409)
    hub = _identity(identity.get('hub_id'), 'hub_id')
    cluster = _identity(identity.get('cluster_id'), 'cluster_id')
    if binding:
        if not same_financial_binding(binding, {'hub_url': url, 'cluster_id': cluster,
                                              'chain_id': chain}, fields=NETWORK_BINDING_FIELDS):
            raise SLHError('HUB_IDENTITY_MISMATCH', 409)
        if reader.trust_mode != binding['trust_mode']:
            raise SLHError('HUB_TRUST_CHANGED', 409)
    return identity, profile, hub, cluster, chain


def _digest_key(key):
    if not isinstance(key, str) or not key or len(key) > 4096:
        raise SLHError('INVALID_MARKETPLACE_AUTHORIZATION', 409)
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


class HubCreditReader:
    """Single-origin, nonredirecting JSON client: CA-valid HTTPS or explicit cert pin.

    Plain HTTP is accepted only on the same machine for the isolated lab; a
    loopback observation is marked LAB_ONLY and is not production attestation.
    """

    def __init__(self, url: str, tls_sha256: str | None = None):
        parsed = urlsplit(url)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname or
                parsed.username is not None or parsed.password is not None or
                parsed.query or parsed.fragment or parsed.path not in ('', '/') or
                len(url) > 2048):
            raise SLHError('UNTRUSTED_HUB_ORIGIN', 409)
        try:
            port = parsed.port
        except ValueError as exc:
            raise SLHError('UNTRUSTED_HUB_ORIGIN', 409) from exc
        self.host = parsed.hostname
        self.port = port or (443 if parsed.scheme == 'https' else 80)
        self.scheme = parsed.scheme
        self.tls_sha256 = tls_sha256
        if tls_sha256 is not None and (not isinstance(tls_sha256, str) or
                                       not _SHA256.fullmatch(tls_sha256)):
            raise SLHError('INVALID_HUB_TLS_PIN', 400)
        if self.scheme == 'http' and (self.host not in ('127.0.0.1', '::1', 'localhost') or tls_sha256):
            raise SLHError('UNTRUSTED_HUB_ORIGIN', 409)
        self.trust_mode = ('LAB_ONLY' if self.scheme == 'http' else
                           'TLS_PINNED' if tls_sha256 else 'SYSTEM_TLS')

    def request(self, method: str, path: str, data: dict | None = None,
                *, bearer_token: str = ""):
        if method not in ('POST', 'GET') or not path.startswith('/api/hub/v1/'):
            raise SLHError('INVALID_HUB_REQUEST')
        connection = None
        try:
            if self.scheme == 'https':
                # Explicit pin may authenticate an otherwise self-signed Hub;
                # never transmit the MSK before the peer certificate is checked.
                ctx = ssl.create_default_context()
                if self.tls_sha256 is not None:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                connection = http.client.HTTPSConnection(self.host, self.port, timeout=5, context=ctx)
                connection.connect()
                if self.tls_sha256 is not None:
                    cert = connection.sock.getpeercert(binary_form=True)
                    if not cert or hashlib.sha256(cert).hexdigest() != self.tls_sha256:
                        raise SLHError('HUB_TLS_PIN_MISMATCH', 503)
            else:
                connection = http.client.HTTPConnection(self.host, self.port, timeout=5)
            raw = json.dumps(data, separators=(',', ':')).encode() if data is not None else None
            headers = {'Content-Type': 'application/json', 'Accept': 'application/json',
                       'Connection': 'close'}
            if bearer_token:
                headers['Authorization'] = 'Bearer ' + bearer_token
            connection.request(method, path, body=raw, headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                error=SLHError('HUB_ACCOUNT_UNAVAILABLE', 503)
                error.upstream_status=response.status
                raise error
            size = response.getheader('Content-Length')
            if size is not None and (not size.isdigit() or int(size) > MAX_RESPONSE_BYTES):
                raise SLHError('INVALID_HUB_RESPONSE', 502)
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise SLHError('INVALID_HUB_RESPONSE', 502)
            value = json.loads(body)
            if not isinstance(value, dict):
                raise SLHError('INVALID_HUB_RESPONSE', 502)
            return value
        except SLHError:
            raise
        except (OSError, TimeoutError, ValueError, json.JSONDecodeError, http.client.HTTPException) as exc:
            raise SLHError('HUB_ACCOUNT_UNAVAILABLE', 503) from exc
        finally:
            if connection is not None:
                connection.close()


class OrganizationWallet:
    def __init__(self, state_dir: Path, *, reader_factory=HubCreditReader, clock=time.time):
        self.path = Path(state_dir) / DB_NAME
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.reader_factory = reader_factory
        self.clock = clock
        self._lock = threading.RLock()
        self._db_admission = _db_admission(self.path)
        with self._db() as db:
            db.execute('''
            CREATE TABLE IF NOT EXISTS binding(
              singleton INTEGER PRIMARY KEY CHECK(singleton=1),
              hub_url TEXT NOT NULL, cluster_id TEXT NOT NULL, hub_id TEXT NOT NULL,
              chain_id TEXT NOT NULL, wallet_address TEXT NOT NULL, account_id TEXT NOT NULL,
              msk_digest TEXT NOT NULL, tls_sha256 TEXT, trust_mode TEXT NOT NULL,
              revision INTEGER NOT NULL, bound_at INTEGER NOT NULL)
            ''')
            db.execute('''
            CREATE TABLE IF NOT EXISTS observation(
              singleton INTEGER PRIMARY KEY CHECK(singleton=1), binding_revision INTEGER NOT NULL,
              observed_at INTEGER NOT NULL, available_credit_wei TEXT NOT NULL,
              held_credit_wei TEXT NOT NULL, spent_credit_wei TEXT NOT NULL,
              bridge_completed_credit_wei TEXT NOT NULL, hub_earned_credit_wei TEXT, proof_digest TEXT NOT NULL,
              state TEXT NOT NULL, reason TEXT NOT NULL)
            ''')
            # Existing bindings are already pinned to Hub, wallet address, and
            # MSK digest. The old incidental field adds no authority.
            fields = {row['name'] for row in db.execute('PRAGMA table_info(binding)')}
            if 'org_id' in fields:
                db.execute('ALTER TABLE binding DROP COLUMN org_id')
        if os.name == 'posix':
            os.chmod(self.path, 0o600)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=DB_BUSY_TIMEOUT_SECONDS)
        db.row_factory = sqlite3.Row
        return _DBContext(db, self._db_admission)

    def _binding(self, db):
        row = db.execute('SELECT * FROM binding WHERE singleton=1').fetchone()
        return dict(row) if row else None

    def _observation(self, db):
        row = db.execute('SELECT * FROM observation WHERE singleton=1').fetchone()
        return dict(row) if row else None

    def _settings(self):
        settings = read_settings(self.path.parent)
        auth = load_authorization(self.path.parent)
        if not settings['hub_url'] or auth is None:
            raise SLHError('ORG_WALLET_AUTHORIZATION_REQUIRED', 409)
        return settings['hub_url'], auth['multisession_key_id']

    def _validate(self, reader, key_id, *, cluster_id, chain_id):
        result = reader.request('POST', '/api/hub/v1/credits/multisession-keys/validate', {
            'multisession_authorization': {'kind': 'multisession_key', 'multisession_key_id': key_id},
        })
        if result.get('ok') is not True or result.get('valid') is not True or result.get('ready') is not True:
            raise SLHError('HUB_MSK_INVALID', 409)
        actual_hub = verify_hub_scope(result, cluster_id=cluster_id, chain_id=chain_id)
        actual_cluster, actual_chain = cluster_id, chain_id
        if result.get('multisession_key_id') != key_id:
            raise SLHError('HUB_IDENTITY_MISMATCH', 409)
        try:
            wallet = normalize_address(result['wallet_address'])
            account = wallet_account_id(wallet)
        except (ValueError, KeyError, TypeError) as exc:
            raise SLHError('INVALID_HUB_IDENTITY', 502) from exc
        if result.get('account_id') != account:
            raise SLHError('HUB_WALLET_MISMATCH', 409)
        return {'hub_id': actual_hub, 'cluster_id': actual_cluster,
                'chain_id': actual_chain, 'wallet_address': wallet, 'account_id': account}

    def _balance(self, reader, wallet, account, key_id):
        result = reader.request('GET', '/api/hub/v1/credits/balance?wallet_address=' + quote(wallet, safe=''),
                                bearer_token=key_id)
        if (result.get('ok') is not True or result.get('wallet_address') != wallet or
                result.get('account_id') != account or result.get('unit') != 'compute_credit'):
            raise SLHError('HUB_BALANCE_IDENTITY_MISMATCH', 409)
        body = result.get('account')
        if (not isinstance(body, dict) or body.get('account_id') != account or
                body.get('wallet_address') != wallet or
                body.get('owner_address', wallet) != wallet):
            raise SLHError('HUB_BALANCE_IDENTITY_MISMATCH', 409)
        quantities = {}
        for key in ('available_credit_wei', 'held_credit_wei',
                    'spent_credit_wei', 'bridge_completed_credit_wei'):
            if key not in body and key == 'available_credit_wei':
                raise SLHError('INVALID_HUB_BALANCE', 502)
            quantities[key] = str(_nonnegative_wei(body.get(key, '0'), key))
        if 'available_credits_display' in body and body['available_credits_display'] != credit_wei_to_decimal_text(int(quantities['available_credit_wei'])):
            raise SLHError('INVALID_HUB_BALANCE', 502)
        quantities['hub_earned_credit_wei'] = (str(_nonnegative_wei(body['earned_credit_wei'], 'earned_credit_wei'))
                                               if 'earned_credit_wei' in body else None)
        return quantities, hashlib.sha256(json.dumps(result, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def validate_new_authorization(self, hub_url: str | None, key_id: str):
        # A new public MSK must not silently point Workers at an unrelated
        # financial wallet after organization binding has been established.
        with self._lock, self._db() as db:
            binding = self._binding(db)
        if binding is None:
            return  # First authorization still requires explicit verified bind.
        if hub_url != binding['hub_url']:
            raise SLHError('WALLET_MIGRATION_REQUIRED', 409)
        reader = self.reader_factory(binding['hub_url'], binding['tls_sha256'])
        proof = self._validate(reader, key_id,
                               cluster_id=binding['cluster_id'], chain_id=binding['chain_id'])
        if proof['wallet_address'] != binding['wallet_address'] or proof['account_id'] != binding['account_id']:
            raise SLHError('HUB_WALLET_MISMATCH', 409)

    def bind(self, *, expected_revision: int, expected_hub_id: str, expected_cluster_id: str,
             expected_chain_id: str, tls_sha256: str | None = None):
        if type(expected_revision) is not int or expected_revision < 0:
            raise SLHError('WALLET_REVISION_REQUIRED', 400)
        # Legacy API field: validate its shape, never pin the serving node.
        _identity(expected_hub_id, 'hub_id')
        expected_cluster_id = _identity(expected_cluster_id, 'cluster_id')
        expected_chain_id = _identity(expected_chain_id, 'chain_id')
        with self._lock:
            hub_url, key = self._settings()
            reader = self.reader_factory(hub_url, tls_sha256)
            # Explicit production binds use the same canonical discovery as
            # startup. Keep the existing disposable loopback lab contract.
            if reader.trust_mode != 'LAB_ONLY':
                _, _, _, cluster, chain = discover_financial_network(reader, hub_url)
                if (cluster, chain) != (expected_cluster_id, expected_chain_id):
                    raise SLHError('HUB_IDENTITY_MISMATCH', 409)
            proof = self._validate(reader, key,
                                   cluster_id=expected_cluster_id, chain_id=expected_chain_id)
            candidate = {'hub_url': hub_url, 'cluster_id': expected_cluster_id,
                         'chain_id': expected_chain_id, 'wallet_address': proof['wallet_address'],
                         'account_id': proof['account_id']}
            # Refuse a different financial authority before accepting its balance.
            with self._db() as db:
                prior = self._binding(db)
                if prior and not same_financial_binding(prior, candidate):
                    raise SLHError('WALLET_MIGRATION_REQUIRED', 409)
            quantities, digest = self._balance(reader, proof['wallet_address'], proof['account_id'], key)
            now = int(self.clock())
            with self._db() as db:
                current = self._binding(db)
                revision = current['revision'] if current else 0
                if revision != expected_revision:
                    raise SLHError('WALLET_REVISION_CONFLICT', 409)
                if current and not same_financial_binding(current, candidate):
                    # No unproved wallet rotation while obligations could exist.
                    raise SLHError('WALLET_MIGRATION_REQUIRED', 409)
                new_revision = revision + 1
                db.execute('INSERT OR REPLACE INTO binding VALUES(1,?,?,?,?,?,?,?,?,?,?,?)',
                           (hub_url, expected_cluster_id, current['hub_id'] if current else proof['hub_id'],
                            expected_chain_id, proof['wallet_address'], proof['account_id'],
                            _digest_key(key), tls_sha256, reader.trust_mode, new_revision, now))
                self._save_observation(db, new_revision, now, quantities, digest)
            return self.status()

    @staticmethod
    def _save_observation(db, revision, now, quantities, digest):
        db.execute('INSERT OR REPLACE INTO observation VALUES(1,?,?,?,?,?,?,?,?,?,?)',
                   (revision, now, quantities['available_credit_wei'], quantities['held_credit_wei'],
                    quantities['spent_credit_wei'], quantities['bridge_completed_credit_wei'],
                    quantities['hub_earned_credit_wei'], digest, 'CURRENT', ''))

    def _mark_stale(self, reason):
        with self._db() as db:
            if self._observation(db):
                db.execute('UPDATE observation SET state=?, reason=? WHERE singleton=1', ('STALE', reason))

    def reconcile(self):
        with self._lock:
            try:
                with self._db() as db:
                    binding = self._binding(db)
                if binding is None:
                    raise SLHError('ORG_WALLET_NOT_BOUND', 409)
                hub_url, key = self._settings()
                if (hub_url != binding['hub_url'] or _digest_key(key) != binding['msk_digest']):
                    raise SLHError('WALLET_BINDING_CHANGED', 409)
                reader = self.reader_factory(hub_url, binding['tls_sha256'])
                if reader.trust_mode != binding['trust_mode']:
                    raise SLHError('HUB_TRUST_CHANGED', 409)
                proof = self._validate(reader, key,
                                       cluster_id=binding['cluster_id'], chain_id=binding['chain_id'])
                if proof['wallet_address'] != binding['wallet_address'] or proof['account_id'] != binding['account_id']:
                    raise SLHError('HUB_WALLET_MISMATCH', 409)
                quantities, digest = self._balance(reader, binding['wallet_address'], binding['account_id'], key)
                now = int(self.clock())
                with self._db() as db:
                    active = self._binding(db)
                    if active != binding:
                        raise SLHError('WALLET_REVISION_CONFLICT', 409)
                    self._save_observation(db, binding['revision'], now, quantities, digest)
            except SLHError as exc:
                self._mark_stale(exc.code)
                raise
            return self.status()

    def portfolio(self, body):
        if type(body) is not dict or set(body) != {'limit','before'}:
            raise SLHError('INVALID_WALLET_REQUEST',400)
        with self._lock:
            status = self.reconcile()
            binding = status['binding']
            url,key = self._settings()
            with self._db() as db:
                private = self._binding(db)
            reader = self.reader_factory(url,private['tls_sha256'])
            view = reader.request('POST','/api/hub/v1/credits/wallet-portfolio',
                {'wallet_address':binding['wallet_address'],**body},bearer_token=key)
            if not view.get('ok') or any(view.get(k)!=binding[k] for k in ('wallet_address','account_id','cluster_id','chain_id')):
                raise SLHError('HUB_WALLET_MISMATCH',502)
            return {'wallet':status,'portfolio':view,'managedSigner':self.managed_signer_available(binding['wallet_address'])}

    def _managed_signer(self, wallet):
        # Separate explicit authority; never repurpose Pinky's restricted signer.
        from main_computer.multisession_key_signing import private_key_to_address
        raw = os.environ.get('MAIN_COMPUTER_ORG_WALLET_TRANSFER_SIGNER_FILE','').strip()
        if not raw:
            raise SLHError('ORG_TRANSFER_SIGNER_NOT_CONFIGURED',409)
        path=Path(raw)
        if path.is_symlink() or not path.is_file() or (os.name=='posix' and path.stat().st_mode & 0o077):
            raise SLHError('ORG_TRANSFER_SIGNER_UNAVAILABLE',409)
        try:
            secret=path.read_text(encoding='ascii').strip()
            if private_key_to_address(secret).lower()!=wallet:
                raise ValueError('wrong signer')
        except (ValueError,OSError,TypeError) as exc:
            raise SLHError('ORG_TRANSFER_SIGNER_MISMATCH',409) from exc
        return secret

    def managed_signer_available(self,wallet):
        try:
            self._managed_signer(wallet)
            return True
        except SLHError:
            return False

    def managed_transfer(self, body, *, status_only=False):
        from main_computer.org_credit_transfer import canonical_transfer_intent
        from main_computer.multisession_key_signing import sign_personal_message
        if type(body) is not dict or set(body)!={'intent'}:
            raise SLHError('INVALID_WALLET_REQUEST',400)
        intent=body['intent']
        try:
            message=canonical_transfer_intent(intent)
        except (ValueError,TypeError) as exc:
            raise SLHError('INVALID_WALLET_REQUEST',400) from exc
        with self._lock:
            with self._db() as db:
                binding=self._binding(db)
            if not binding or any(intent[k]!=binding[k] for k in ('wallet_address','cluster_id','chain_id')):
                raise SLHError('WALLET_TRANSFER_BINDING_MISMATCH',409)
            secret=self._managed_signer(binding['wallet_address'])
            return self.transfer({'intent':intent,'signature':sign_personal_message(message,secret)},status_only=status_only)

    def transfer(self, body, *, status_only=False):
        """Relay an explicit wallet signature, never an MSK spending grant."""
        from main_computer.org_credit_transfer import verify_transfer_signature
        if type(body) is not dict or set(body) != {'intent', 'signature'}:
            raise SLHError('INVALID_WALLET_REQUEST', 400)
        intent = body['intent']
        try:
            message = verify_transfer_signature(intent, body['signature'])
        except (ValueError, TypeError) as exc:
            raise SLHError('WALLET_SIGNATURE_REFUSED', 403) from exc
        with self._lock:
            with self._db() as db:
                binding = self._binding(db)
            if binding is None:
                raise SLHError('ORG_WALLET_NOT_BOUND', 409)
            if any(intent[field] != binding[field] for field in ('wallet_address','cluster_id','chain_id')):
                raise SLHError('WALLET_TRANSFER_BINDING_MISMATCH', 409)
            url, key = self._settings()
            if url != binding['hub_url'] or _digest_key(key) != binding['msk_digest']:
                raise SLHError('WALLET_BINDING_CHANGED', 409)
            reader = self.reader_factory(url, binding['tls_sha256'])
            if reader.trust_mode != binding['trust_mode']:
                raise SLHError('HUB_TRUST_CHANGED', 409)
            proof = self._validate(reader, key,
                                   cluster_id=binding['cluster_id'], chain_id=binding['chain_id'])
            if proof['wallet_address'] != binding['wallet_address'] or proof['account_id'] != binding['account_id']:
                raise SLHError('HUB_WALLET_MISMATCH', 409)
            if status_only:
                receipt=reader.request('POST','/api/hub/v1/credits/org-transfer-status',body)
                if receipt.get('ok') is not True or any(receipt.get(field)!=value for field,value in intent.items()):
                    raise SLHError('TRANSFER_RECEIPT_UNVERIFIED',502)
                return receipt
            # A lost response can conceal a committed debit. Invalidate the
            # observation before submission, and never infer success locally.
            self._mark_stale('TRANSFER_RECONCILIATION_REQUIRED')
            receipt = reader.request('POST', '/api/hub/v1/credits/org-transfers', body)
            if (receipt.get('ok') is not True or receipt.get('status') != 'confirmed' or
                not isinstance(receipt.get('receipt_id'), str) or not receipt['receipt_id'] or
                receipt.get('intent_digest') != hashlib.sha256(message.encode('ascii')).hexdigest() or
                any(receipt.get(field) != value for field, value in intent.items())):
                raise SLHError('TRANSFER_RECEIPT_UNVERIFIED', 502)
            return receipt

    def status(self):
        with self._lock, self._db() as db:
            binding = self._binding(db)
            observation = self._observation(db)
            if binding is None:
                return {'schema':'main-computer.slh-org-wallet.v1','state':'UNBOUND',
                        'spendable_authorized':False, 'binding':None, 'balance':None}
            public = {k: binding[k] for k in (
                'hub_url','cluster_id','hub_id','chain_id','wallet_address',
                'account_id','revision','bound_at','trust_mode')}
            state = 'STALE'
            reason = 'NO_VERIFIED_OBSERVATION'
            if observation:
                state = observation['state']
                reason = observation['reason']
                if observation['binding_revision'] != binding['revision']:
                    state, reason = 'STALE','BINDING_REVISION_CHANGED'
                else:
                    age = int(self.clock()) - observation['observed_at']
                    if not 0 <= age <= MAX_OBSERVATION_AGE_SECONDS:
                        state, reason = 'STALE','OBSERVATION_EXPIRED'
            try:
                hub_url, key = self._settings()
                if (hub_url != binding['hub_url'] or _digest_key(key) != binding['msk_digest']):
                    state, reason = 'STALE','WALLET_BINDING_CHANGED'
            except SLHError as exc:
                state, reason = 'STALE', exc.code
            # This is an observation, not a spending authorization; P4 must
            # fetch and debit atomically from the authoritative Hub.
            balance = None
            if observation:
                balance = {key: observation[key] for key in (
                    'available_credit_wei','held_credit_wei', 'spent_credit_wei',
                    'bridge_completed_credit_wei','hub_earned_credit_wei',
                    'observed_at','proof_digest')}
                balance['available_credits_display'] = credit_wei_to_decimal_text(int(observation['available_credit_wei']))
                balance['held_credits_display'] = credit_wei_to_decimal_text(int(observation['held_credit_wei']))
                balance['hub_earned_credits_display'] = (
                    credit_wei_to_decimal_text(int(observation['hub_earned_credit_wei']))
                    if observation['hub_earned_credit_wei'] is not None else None)
                balance['unclaimed_worker_earnings'] = 'NOT_PROVEN_BY_BALANCE_ENDPOINT'
                balance['pending_payouts'] = 'NOT_EXPOSED_BY_BALANCE_ENDPOINT'
            return {'schema':'main-computer.slh-org-wallet.v1', 'state':state,
                    'reason': reason if state!='CURRENT' else None,
                    'spendable_authorized':False,  # read-only observation, never a debit grant
                    'binding':public, 'balance':balance}


class _DBContext:
    def __init__(self, db, admission):
        self.db = db
        self.admission = admission
    def __enter__(self):
        acquired = False
        try:
            self.admission.acquire()
            acquired = True
            self.db.execute('BEGIN IMMEDIATE')
            return self.db
        except BaseException:
            try:
                self.db.close()
            finally:
                if acquired:
                    self.admission.release()
            raise
    def __exit__(self, typ, exc, tb):
        try:
            if typ is None:
                self.db.commit()
            else:
                self.db.rollback()
        finally:
            try:
                self.db.close()
            finally:
                self.admission.release()
