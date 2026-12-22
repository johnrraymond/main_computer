"""Disposable lab-only arithmetic Worker; no evaluator data or production endpoints.

The Worker receives only the bounded query through the real Hub work protocol.
The requester obtains its result from the authenticated continuation, not the
Worker thread. No local fallback is allowed for a Ring 0 request.
"""
from __future__ import annotations

import contextlib
import json
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from main_computer.stable_hub_topology import StableHubTopologyError
from main_computer.stable_hub_ring0 import parse_ring0_price_wei
from main_computer.credit_units import credit_wei_to_decimal_text
from tools.hub_control.ring0_passes import local_ring0_topology
from tools.stable_hub_lab import run_lab as lab

MODEL = 'lab-bounded-addition-v1'
OPERATION = 'lab.addition'
ROOT = Path(__file__).resolve().parents[2]


def bounded_query(query):
    if not isinstance(query, dict) or set(query) != {'operation', 'operands'} or query['operation'] != 'add':
        raise ValueError('Only bounded addition fixtures are supported')
    a = query['operands']
    if not isinstance(a, list) or len(a) != 2 or any(type(x) is not int or not 0 <= x < 100 for x in a):
        raise ValueError('Only bounded addition fixtures are supported')
    return {'operation': 'add', 'operands': list(a)}


def execute(work, capability):
    if (work.get('ring') != 'ring-0' or work.get('model') != MODEL
            or work.get('operation') != OPERATION or set(work.get('capabilities', [])) != {OPERATION, capability}):
        raise ValueError('Unsupported lab work')
    a = bounded_query(work.get('input'))['operands']
    return {'status': 'success', 'response': {'model': MODEL, 'role': 'assistant', 'content': str(a[0] + a[1])}}


class Ring0Verifier:
    """Own one registered Worker and one independent requester in the lab."""
    # The bounded document lab subclasses this transport; normal arithmetic
    # enrollment and verification remain unchanged.
    model = MODEL
    operation = OPERATION
    worker_ring = 0
    normalize_query = staticmethod(bounded_query)
    execute_work = staticmethod(execute)

    def validate_answer(self, answer):
        if (not isinstance(answer, str) or not answer.isascii() or not answer.isdecimal()
                or len(answer) > 3 or not 0 <= int(answer) <= 198):
            raise ValueError('Invalid reference result')

    def __init__(self, topology_path, directory, *, timeout=60, price=None, monitor=False, requester_key=None):
        self.path = Path(topology_path).resolve()
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.monitor = monitor
        self.shared_requester_key = requester_key
        self.requester_pass_file = None
        self.topology = local_ring0_topology(self.path, network='dev')
        if len(self.topology.hubs) != 2 or not self.topology.cluster_id.startswith('ring0-smoke-'):
            raise ValueError('Verifier requires the owned disposable Ring 0 smoke topology')
        self.entry, self.owner = self.topology.hubs
        self.timeout = timeout
        self.requested_price = None if price is None else credit_wei_to_decimal_text(parse_ring0_price_wei(price))
        self.price = None
        self.capability = 'lab-' + secrets.token_hex(12)
        self.sock = None
        self.thread = None
        self.stop = threading.Event()
        self.failed = threading.Event()
        self.pass_file = None
        self.lock = threading.Lock()

    def _harness(self, operation, *args, mutate=False):
        command = [sys.executable, str(ROOT / 'hub_mutate_harness.py'), operation, '--network', 'dev', *map(str, args)]
        if mutate or operation == 'get-ring0-price':
            command += ['--ring0-topology', str(self.path)]
        if mutate:
            command += ['--execute-mutations', '--yes-i-know-this-mutates-hub']
        out = subprocess.run(command, cwd=self.directory, capture_output=True, text=True, timeout=max(30, self.timeout))
        if out.returncode:
            raise ValueError('Lab Ring 0 harness operation failed: ' + operation)
        return json.loads(out.stdout)

    def start(self):
        if self.requested_price is not None:
            configured = self._harness('set-ring0-price', '--price', self.requested_price, mutate=True)
            if (configured.get('registry_verified') is not True
                    or configured.get('price_credits') != self.requested_price):
                raise ValueError('Lab Ring 0 price configuration not confirmed')
        pricing = self._harness('get-ring0-price')
        price = pricing.get('price_credits')
        if (pricing.get('registry_verified') is not True
                or pricing.get('cluster_id') != self.topology.cluster_id
                or pricing.get('price_credit_wei') != str(parse_ring0_price_wei(price))
                or (self.requested_price is not None and price != self.requested_price)):
            raise ValueError('Lab Ring 0 price readback not confirmed')
        self.price = credit_wei_to_decimal_text(parse_ring0_price_wei(price))
        worker_wallet = self.directory / 'verifier-wallet.json'
        requester_wallet = self.directory / 'verification-requester-wallet.json'
        _, wallet, _, _ = lab._load_or_create_wallet_private_key(worker_wallet)
        self.worker_wallet = wallet
        if self.worker_ring == 0:
            created = self._harness('create-ring0-pass', '--wallet', wallet)
            self.pass_file = Path(created['path'])
            registered = self._harness('register-ring0-pass', self.pass_file, mutate=True)
            if registered.get('status') != 'registered' or not registered.get('registry_verified'):
                raise ValueError('Lab Ring 0 pass was not registered')
        def enroll(path, ring, pass_path=None):
            result = lab.build_stable_msk_smoke_result(topology_path=self.path, wallet_path=path,
                request_hub_id=self.entry.hub_id, validate_hub_id=self.owner.hub_id,
                ring0_pass_path=pass_path, expected_ring=ring, timeout=self.timeout)
            if not result.get('ok') or result.get('assigned_ring') != ring:
                raise ValueError('Unexpected authoritative lab ring assignment')
            return result['multisession_key_id']
        worker_key = enroll(worker_wallet, self.worker_ring, self.pass_file)
        self.worker_key = worker_key
        if self.worker_ring == 3:
            self.price = self.ring3_price
        if self.shared_requester_key is not None:
            if not self.monitor and self.worker_ring != 3:raise ValueError('Shared requester is reserved for enrolled lab banks')
            self.requester_key = self.shared_requester_key
        elif self.monitor:
            _, requester, _, _ = lab._load_or_create_wallet_private_key(requester_wallet)
            created = self._harness('create-ring0-pass', '--wallet', requester)
            self.requester_pass_file = Path(created['path'])
            registered = self._harness('register-ring0-pass', self.requester_pass_file, mutate=True)
            if registered.get('status') != 'registered' or not registered.get('registry_verified'):
                raise ValueError('Lab Monitor pass was not registered')
            self.requester_key = enroll(requester_wallet, 0, self.requester_pass_file)
        else:
            self.requester_key = enroll(requester_wallet, 3)
        self.sock = lab._ws_connect(self.owner.hub_url, '/api/hub/v1/workers/live-session', timeout=self.timeout)
        lab._ws_send_json(self.sock, {'type': 'worker.auth', 'execution_protocol': 'durable-authorization-v1',
            'multisession_authorization': {'kind': 'multisession_key', 'multisession_key_id': worker_key},
            'market': {'rings': [f'ring-{self.worker_ring}'], 'price': {'amount': self.price, 'unit': 'credit'},
                       'models': [self.model], 'capabilities': [self.operation, self.capability], 'max_concurrency': 1}})
        auth = lab._ws_recv_json(self.sock)
        if (auth.get('type') != 'hub.auth.accepted' or auth.get('assigned_ring') != self.worker_ring
                or auth.get('market', {}).get('rings') != [f'ring-{self.worker_ring}']):
            raise ValueError('Hub did not admit the lab verifier to Ring 0')
        self.connection = auth['connection_id']
        ping = lab._ws_recv_json(self.sock)
        if ping.get('type') != 'hub.ping':
            raise ValueError('Lab verifier heartbeat not established')
        self._pong(ping['ping_id'])
        if lab._ws_recv_json(self.sock).get('type') != 'hub.pong.accepted':
            raise ValueError('Lab verifier heartbeat not accepted')
        self.thread = threading.Thread(target=self._serve, name='lab-ring0-arithmetic-worker', daemon=True)
        self.thread.start()
        return self

    def _pong(self, ping_id):
        lab._ws_send_json(self.sock, {'type': 'worker.pong', 'connection_id': self.connection, 'ping_id': ping_id})

    def _serve(self):
        pending = None
        last_pong = time.monotonic()
        try:
            while not self.stop.is_set():
                ready, _, _ = select.select([self.sock], [], [], .25)
                if not ready:
                    if time.monotonic() - last_pong >= 10:
                        self._pong('ping_' + secrets.token_hex(12));last_pong = time.monotonic()
                    continue
                message = lab._ws_recv_json(self.sock)
                kind = message.get('type')
                if kind == 'hub.ping':
                    self._pong(message['ping_id']);last_pong = time.monotonic()
                elif kind == 'hub.pong.accepted':
                    continue
                elif kind == 'hub.work.offer':
                    if pending is not None or message.get('worker_id') != self.connection:
                        raise ValueError('Unexpected lab work offer')
                    pending = {k: message[k] for k in ('session_id', 'request_id', 'run_id', 'worker_id')}
                    lab._ws_send_json(self.sock, {'type': 'worker.work.accepted', 'session_id': pending['session_id'], 'request_id': pending['request_id']})
                elif kind == 'hub.work.authorized':
                    if pending is None or any(message.get(k) != pending[k] for k in ('session_id', 'request_id')):
                        raise ValueError('Unmatched work authorization')
                    result = self.execute_work(message['work'], self.capability)
                    lab._ws_send_json(self.sock, {'type': 'worker.work.result', **pending, 'result': result})
                elif kind == 'hub.work.result.accepted':
                    if pending is None or message.get('session_id') != pending['session_id'] or message.get('ok') is not True:
                        raise ValueError('Lab result not accepted')
                    pending = None
                else:
                    raise ValueError('Unexpected Hub frame in lab verifier')
        except Exception:
            if not self.stop.is_set():
                self.failed.set()
            with contextlib.suppress(OSError):
                self.sock.shutdown(socket.SHUT_RDWR)

    def verify(self, query, *, original_session=None, request_id=None):
        query = self.normalize_query(query)
        with self.lock:
            if self.failed.is_set() or self.stop.is_set() or not self.thread or not self.thread.is_alive():
                raise ValueError('Lab Ring 0 Worker unavailable; restart the lab')
            request_id = request_id or 'req_' + secrets.token_hex(16)
            work = {'ring': f'ring-{self.worker_ring}', 'model': self.model, 'operation': self.operation,
                    'capabilities': [self.operation, self.capability], 'max_price': {'amount': self.price, 'unit': 'credit'}, 'input': query}
            if original_session is not None:
                work['verification_of'] = original_session
            try:
                reply = lab._post_json_url(self.entry.hub_url.rstrip('/') + '/api/hub/v1/work/requests',
                    {'request_id': request_id, 'multisession_authorization': {'kind': 'multisession_key', 'multisession_key_id': self.requester_key}, 'work': work}, timeout=max(30, self.timeout))
                if not reply.get('ok') or not reply.get('accepted') or reply.get('request_id') != request_id:
                    raise ValueError('Work not accepted')
                session = reply['session_id']
                url = self.owner.hub_url.rstrip('/') + '/api/hub/v1/work/sessions/' + session + '/stream'
                if reply.get('continuation_url') != url or reply.get('cluster_id') != self.topology.cluster_id:
                    raise ValueError('Unexpected continuation owner')
                # No continuation tokens or wallet identities enter receipts.
                deadline = time.monotonic() + self.timeout
                while time.monotonic() < deadline:
                    if self.failed.is_set():
                        raise ValueError('Lab Worker disconnected')
                    request = Request(url, headers={'Authorization': 'Bearer ' + reply['continuation_token']})
                    with urlopen(request, timeout=max(1, min(self.timeout, deadline-time.monotonic()))) as response:
                        state = json.load(response)
                    if state.get('session_id') != session or state.get('request_id') != request_id or state.get('cluster_id') != self.topology.cluster_id:
                        raise ValueError('Continuation identity mismatch')
                    if state.get('status') == 'succeeded':
                        record = state['accepted_session']
                        response = record['worker_result']['result']['response']
                        answer = response['content']
                        if response.get('model') != self.model:
                            raise ValueError('Invalid reference result model')
                        self.validate_answer(answer)
                        if record['payout']['charged_credits'] != self.price:
                            raise ValueError('Ring 0 charge does not match configured lab price')
                        proof = {'expected': answer, 'request_id': request_id, 'session_id': session,
                                'cluster_id': self.topology.cluster_id, 'model': self.model,
                                'charged_credits': record['payout']['charged_credits']}
                        if original_session is not None:
                            proof['verification_outcome'] = record.get('verification_outcome', 'unqualified')
                        return proof
                    if state.get('status') == 'failed':
                        raise ValueError('Reference work failed')
                    time.sleep(.1)
                raise ValueError('Reference work timed out')
            except Exception as exc:
                # Keep the reason: a generic failure here hid a work-summary
                # regression behind an unactionable message.
                raise ValueError(
                    'Live Ring 0 verification failed; no verification recorded: '
                    f'{type(exc).__name__}: {exc}') from None

    def close(self):
        self.stop.set()
        if self.sock is not None:
            with contextlib.suppress(OSError): self.sock.shutdown(socket.SHUT_RDWR)
            self.sock.close()
        if self.thread is not None:
            self.thread.join(timeout=self.timeout + 1)
            if self.thread.is_alive():
                raise ValueError('Lab Ring 0 Worker did not stop')
        for path in (self.pass_file, self.requester_pass_file):
            if path is not None:
                result = self._harness('revoke-ring0-pass', path, mutate=True)
                if result.get('status') != 'revoked':
                    raise ValueError('Lab Ring 0 pass cleanup not confirmed')
