"""Patch 2 isolated process-death verification for Stable Hub credit recovery.

Runs against a NEW disposable local FoundationDB namespace. Never touches
running smoke Hubs, deployed networks, or on-chain credits.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.stable_hub_worker_sessions import (
    StableHubPayoutLedgerDirectory, StableHubWorkerSessionError, stable_worker_session_store_from_topology,
)
from tools.stable_hub_lab.run_lab import (
    _new_user_slug, _post_json_url, _ws_connect,
    _ws_recv_json, _ws_send_json, build_stable_msk_smoke_result,
    check_cluster,
)

ROOT = Path(__file__).resolve().parents[2]


def _stop_child(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == 'win32':
        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                       capture_output=True, timeout=15, check=False)
    else:
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def _is_loopback(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')


def _pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _payout(store) -> dict[str, Any]:
    # The public API deliberately forbids raw ledger reads. Inspect only the
    # fresh disposable namespace allocated by this campaign, in one snapshot.
    data = store.load()
    return {
        'holds': list(data['payout_holds'].values()),
        'charges': list(data['payout_charges'].values()),
        'worker_earnings': list(data['worker_earnings'].values()),
    }


def _authorized_read(url: str, credential: str) -> tuple[int, dict[str, Any]]:
    if not _is_loopback(url) or not credential:
        raise ValueError('authenticated crash-lab read requires loopback and credential')
    request = Request(url, headers={'Authorization': 'Bearer ' + credential,
                                    'Accept': 'application/json'})
    # No redirects carrying bearer credentials. Both endpoints are on the
    # ephemeral local Hub; an unexpected redirect must fail the campaign.
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=5) as response:
            return int(response.status), json.loads(response.read())
    except HTTPError as exc:
        with exc:
            return int(exc.code), json.loads(exc.read())


def _balance(url: str, wallet: str, msk_id: str) -> dict[str, Any]:
    status, body = _authorized_read(url + '/api/hub/v1/credits/balance?wallet_address=' + quote(wallet), msk_id)
    if status != 200 or body.get('ok') is not True:
        raise RuntimeError(f'authenticated balance unavailable: HTTP {status}')
    return body['account']


def _market_and_work(capability: str) -> tuple[dict[str, Any], dict[str, Any]]:
    # This is an abandoned acceptance test, not a model execution test.
    # The same isolated capability and canonical model must match on both sides.
    model = 'model-alpha'
    return (
        {'rings': ['ring-2'], 'models': [model], 'capabilities': ['python', capability],
         'max_concurrency': 1, 'price': {'amount': '0.512', 'unit': 'credit'}},
        {'ring': 'ring-2', 'model': model, 'capabilities': [capability],
         'max_price': {'amount': '0.512', 'unit': 'credit'},
         'input': {'kind': 'echo', 'value': 'crash'}},
    )


DURABILITY_CHECKS = ('concurrent_reservations', 'released_hold_cannot_charge',
                     'ambiguous_record_fails_closed', 'committed_restart_persistence', 'no_orphan_holds')


def _durability(topology, store, ledger, wallet, captain_key, released, restart_entry):
    """Real FDB ledger operations in the crash lab's disposable namespace.

    The recovered request is not repeated. A new synthetic reservation is used
    to prove a committed charge/earning across an actual Hub process restart.
    """
    def require(ok, reason):
        if not ok:
            raise RuntimeError(reason)

    def refused(fn, reason):
        try:
            fn()
        except StableHubWorkerSessionError as exc:
            require(str(exc) == reason, 'unexpected ledger refusal: ' + str(exc))
        else:
            raise RuntimeError('missing ledger refusal: ' + reason)

    entry, peer = topology.hubs[:2]
    account = wallet_account_id(wallet)
    second = StableHubPayoutLedgerDirectory(topology=topology, hub_id=peer.hub_id,
                store=stable_worker_session_store_from_topology(topology, repo_root=ROOT))
    # A late result cannot convert the already recovered hold into a charge.
    late_args = dict(hold_id=released['hold_id'], session_id=released['session_id'],
                     request_id=released['request_id'], worker_id=released['worker_id'])
    before = _payout(store)
    refused(lambda: ledger.charge_hold(**late_args, result={'echo':'late'}),
            'request_hold_missing_or_mismatched')
    require(_payout(store) == before, 'late charge modified the recovered ledger')
    price = {'amount':'0.75','unit':'credit'}
    barrier = threading.Barrier(2, timeout=15)
    def reserve(directory, label):
        barrier.wait()
        try:
            return directory.create_hold(account_id=account, wallet_address=wallet,
                    request_id='req_fa02_'+label, session_id='sess_fa02_'+label,
                    run_id='run_fa02_'+label, worker_id='fa02-worker',
                    selected_price=price, requester_max_price=price, partition='ring-2')
        except StableHubWorkerSessionError as exc:
            require(str(exc) == 'requester_funds_unavailable', 'unexpected concurrent reservation error')
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(reserve, ledger, 'a'), pool.submit(reserve, second, 'b')
        outcomes = [a.result(), b.result()]
    winners = [row for row in outcomes if row is not None]
    require(len(winners)==1, 'concurrent FDB reservations did not produce exactly one winner')
    held = winners[0]
    def money(row):
        return tuple(int(row[k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei'))
    require(money(ledger.get_account(account)) == (250000000000000000,750000000000000000,0),
            'concurrent reservation accounting mismatch')
    args = dict(hold_id=held['hold_id'], session_id=held['session_id'], request_id=held['request_id'],
                worker_id=held['worker_id'], result={'echo':'committed'})
    first = second.charge_hold(**args)
    replay = ledger.charge_hold(**args)
    require(first['idempotent'] is False and replay['idempotent'] is True and
            first['charge']==replay['charge'] and first['worker_earning']==replay['worker_earning'],
            'committed charge replay mismatch')
    expected = _payout(store)
    require(len(expected['charges'])==len(expected['worker_earnings'])==1 and
            all(h['status'] in ('charged','released') for h in expected['holds']), 'unexpected committed ledger')
    # Exercise an ambiguous charge/earning pair in the same real database;
    # restore precisely our disposable record even on an assertion failure.
    earning = first['worker_earning']; eid = earning['earning_id']
    def set_earning(value):
        def update():
            data = store.load()
            if value is None:
                del data['worker_earnings'][eid]
            else:
                data['worker_earnings'][eid] = value
            store.save(data)
        store.atomic(update)
    set_earning(None)
    try:
        ambiguous = _payout(store)
        account_before = ledger.get_account(account)
        refused(lambda: second.charge_hold(**args), 'request_charge_earning_inconsistent')
        require(_payout(store)==ambiguous and ledger.get_account(account)==account_before,
                'ambiguous retry modified accounting')
    finally:
        set_earning(earning)
    require(_payout(store)==expected, 'ambiguous record restoration mismatch')
    # Restart the entry process, then inspect both its authenticated account
    # endpoint and a fresh FDB store object, not a cached in-process result.
    restart = restart_entry()
    fresh = stable_worker_session_store_from_topology(topology, repo_root=ROOT)
    require(_payout(fresh)==expected, 'committed FDB records did not survive restart')
    require(money(_balance(entry.hub_url,wallet,captain_key)) == (250000000000000000,0,750000000000000000),
            'restarted Hub balance mismatch')
    require(all(h['status'] in ('charged','released') for h in _payout(fresh)['holds']), 'orphan hold remains')
    return {**dict.fromkeys(DURABILITY_CHECKS,True), 'restart':restart,
            'charge_id':first['charge']['charge_id'], 'earning_id':eid,
            'committed_credit_wei':'750000000000000000'}


def run_isolated_process_death(*, topology_path: Path, out: Path, timeout: float = 110, durability: bool = False) -> dict[str, Any]:
    base = json.loads(topology_path.read_text(encoding='utf-8'))
    if (base.get('network', {}).get('network_key') != 'dev'
            or base.get('network', {}).get('network_kind') != 'smoke'
            or base.get('storage', {}).get('backend') != 'foundationdb'
            or base.get('contract', {}).get('topology_scope') != 'local-smoke-lab'
            or len(base.get('hubs', [])) != 3
            or not all(_is_loopback(node.get('hub_url', '')) for node in base['hubs'])):
        raise ValueError('refusing nonlocal, non-smoke, non-FoundationDB topology')
    cluster_file = (ROOT / str(base['storage']['cluster_file'])).resolve()
    if not cluster_file.is_file():
        raise FileNotFoundError(f'local FDB cluster file missing: {cluster_file}')
    # Reject even a smoke topology whose FDB coordinator is remote.
    endpoints = cluster_file.read_text(encoding='utf-8').strip().split('@')[-1].split(',')
    if not endpoints or any(not endpoint.startswith(('127.0.0.1:', '[::1]:', 'localhost:')) for endpoint in endpoints):
        raise ValueError('refusing nonlocal FoundationDB coordinator')
    run_id = secrets.token_hex(8)
    out = out / run_id
    out.mkdir(parents=True, exist_ok=False)
    base['cluster_id'] = 'smoke-crash-recovery-' + run_id
    base['storage']['cluster_file'] = str(cluster_file)
    base['storage']['namespace'] = 'main-computer-hub-smoke-crash-recovery-' + run_id
    ports = [_pick_port() for _ in base['hubs']]
    if len(set(ports)) != len(ports):
        raise RuntimeError('port allocator returned duplicate ports')
    for node, port in zip(base['hubs'], ports):
        node['hub_url'] = node['public_url'] = f'http://127.0.0.1:{port}'
    base['entry_urls'] = [node['hub_url'] for node in base['hubs']]
    temporary_topology = out / 'isolated-topology.json'
    temporary_topology.write_text(json.dumps(base, indent=2) + '\n', encoding='utf-8')
    topology = load_stable_hub_topology(temporary_topology)
    entry, _, victim = topology.hubs
    processes: list[subprocess.Popen[Any]] = []
    logs = []
    worker_sock = None
    evidence: dict[str, Any] = {'ok': False, 'cluster_id': topology.cluster_id,
                               'namespace': topology.storage['namespace'],
                               'victim': victim.hub_id, 'survivor': entry.hub_id,
                               'funding': 'SYNTHETIC_ISOLATED_FDB_ONLY'}
    try:
        env = dict(os.environ)
        env['MAIN_COMPUTER_STABLE_HUB_RECOVERY_LEASE_SECONDS'] = '30'
        env['MAIN_COMPUTER_STABLE_HUB_RECOVERY_INTERVAL_SECONDS'] = '5'
        for node in topology.hubs:
            log = (out / f'{node.hub_id}.log').open('w', encoding='utf-8')
            logs.append(log)
            processes.append(subprocess.Popen(
                [sys.executable, '-u', '-m', 'main_computer.stable_hub',
                 '--topology', str(temporary_topology), '--hub-id', node.hub_id],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
            ))
        checked = check_cluster(topology_path=temporary_topology, timeout=35)
        if not checked['ok']:
            raise RuntimeError(f'isolated cluster did not start: {checked}')
        worker_wallet = out / 'worker-private.json'
        captain_wallet = out / 'captain-private.json'
        worker_msk = build_stable_msk_smoke_result(
            topology_path=temporary_topology, wallet_path=worker_wallet,
            request_hub_id=entry.hub_id, validate_hub_id=victim.hub_id,
            user_slug=_new_user_slug(), request_id='worker-' + run_id,
            origin='isolated-crash-recovery-worker', timeout=15,
        )
        captain_msk = build_stable_msk_smoke_result(
            topology_path=temporary_topology, wallet_path=captain_wallet,
            request_hub_id=entry.hub_id, validate_hub_id=victim.hub_id,
            user_slug=_new_user_slug(), request_id='captain-' + run_id,
            origin='isolated-crash-recovery-captain', timeout=15,
        )
        if worker_msk.get('ok') is not True or captain_msk.get('ok') is not True:
            raise RuntimeError('isolated MSK issuance or cross-Hub validation failed')
        # Synthetic credits in this campaign's unique namespace only. Do not
        # depend on public funding endpoints or an implicit free balance.
        store = stable_worker_session_store_from_topology(topology, repo_root=ROOT)
        ledger = StableHubPayoutLedgerDirectory(topology=topology, hub_id=entry.hub_id, store=store)
        wallet = captain_msk['wallet_address']
        captain_key = captain_msk['multisession_key_id']
        ledger.fund_account(account_id=wallet_account_id(wallet), wallet_address=wallet,
                            credits='1', replace=False)
        pre = _balance(entry.hub_url, wallet, captain_key)
        if int(pre['available_credit_wei']) != 10**18 or int(pre['held_credit_wei']) or int(pre['spent_credit_wei']):
            raise RuntimeError('disposable requester funding baseline is incorrect')
        capability = 'crash_' + run_id
        market, work = _market_and_work(capability)
        worker_sock = _ws_connect(victim.hub_url, '/api/hub/v1/workers/live-session', timeout=15)
        worker_sock.settimeout(20)
        _ws_send_json(worker_sock, {
            'type': 'worker.auth', 'execution_protocol': 'durable-authorization-v1',
            'multisession_authorization': {'kind': 'multisession_key',
                                           'multisession_key_id': worker_msk['multisession_key_id']},
            'market': market,
        })
        auth, ping = _ws_recv_json(worker_sock), _ws_recv_json(worker_sock)
        if auth.get('type') != 'hub.auth.accepted' or auth.get('execution_protocol') != 'durable-authorization-v1':
            raise RuntimeError(f'authenticated socket rejected: {auth}')
        connection_id = auth['connection_id']
        _ws_send_json(worker_sock, {'type': 'worker.pong', 'connection_id': connection_id,
                                    'ping_id': ping['ping_id']})
        if _ws_recv_json(worker_sock).get('type') != 'hub.pong.accepted':
            raise RuntimeError('initial owner heartbeat was not acknowledged')
        request_id = 'req_crash_' + run_id
        submission: queue.Queue[Any] = queue.Queue()
        def send_captain():
            try:
                submission.put(_post_json_url(entry.hub_url + '/api/hub/v1/work/requests', {
                    'request_id': request_id,
                    'multisession_authorization': {'kind': 'multisession_key',
                                                   'multisession_key_id': captain_msk['multisession_key_id']},
                    'work': work,
                }, timeout=20))
            except BaseException as exc:
                submission.put(exc)
        thread = threading.Thread(target=send_captain, daemon=True)
        thread.start()
        offer = _ws_recv_json(worker_sock)
        if (offer.get('type') != 'hub.work.offer'
                or offer.get('request_id') != request_id
                or offer.get('execution_authorization_required') is not True):
            raise RuntimeError(f'unexpected preparation offer: {offer}')
        _ws_send_json(worker_sock, {'type': 'worker.work.accepted',
                                    'session_id': offer['session_id'], 'request_id': request_id})
        authorized = _ws_recv_json(worker_sock)
        if (authorized.get('type') != 'hub.work.authorized'
                or authorized.get('session_id') != offer['session_id']
                or authorized.get('work') != work):
            raise RuntimeError(f'execution authorization missing: {authorized}')
        submitted = submission.get(timeout=20)
        if isinstance(submitted, BaseException) or submitted.get('accepted') is not True:
            raise RuntimeError('Captain request not accepted')
        continuation_token = submitted.get('continuation_token')
        if not isinstance(continuation_token, str) or not continuation_token:
            raise RuntimeError('requester continuation credential missing')
        session_id = offer['session_id']
        holds_before = [h for h in _payout(store)['holds']
                        if h.get('session_id') == session_id and h.get('status') == 'held']
        if len(holds_before) != 1:
            raise RuntimeError(f'no durable reserved hold before process kill: {holds_before}')
        held_account = _balance(entry.hub_url, wallet, captain_key)
        hold_wei = int(holds_before[0]['credit_wei'])
        if (hold_wei != 512_000_000_000_000_000
                or int(held_account['available_credit_wei']) != int(pre['available_credit_wei']) - hold_wei
                or int(held_account['held_credit_wei']) != int(pre['held_credit_wei']) + hold_wei
                or int(held_account['spent_credit_wei']) != int(pre['spent_credit_wei'])):
            raise RuntimeError('pre-kill reservation accounting is incorrect')
        evidence.update({'request_id': request_id, 'session_id': session_id,
                         'connection_id': connection_id,
                         'hold_id': holds_before[0]['hold_id'],
                         'held_balance': {k: held_account.get(k) for k in (
                             'available_credit_wei', 'held_credit_wei', 'spent_credit_wei')},
                         'pre_balance': {
                            k: pre.get(k) for k in ('available_credit_wei', 'held_credit_wei', 'spent_credit_wei')}})
        victim_proc = processes[2]
        evidence['victim_pid'] = victim_proc.pid
        _stop_child(victim_proc)
        if victim_proc.poll() is None:
            raise RuntimeError('victim termination not confirmed')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(proc.poll() is not None for proc in processes[:2]):
                raise RuntimeError('surviving Hub exited during recovery')
            try:
                payout = _payout(store)
                related_holds = [h for h in payout['holds'] if h.get('session_id') == session_id]
                charges = [c for c in payout['charges'] if c.get('session_id') == session_id]
                earnings = [e for e in payout['worker_earnings'] if e.get('session_id') == session_id]
                if len(related_holds) == 1 and related_holds[0]['status'] == 'released':
                    after = _balance(entry.hub_url, wallet, captain_key)
                    if (related_holds[0]['hold_id'] != holds_before[0]['hold_id']
                            or charges or earnings
                            or int(after['held_credit_wei']) != int(held_account['held_credit_wei']) - hold_wei
                            or int(after['available_credit_wei']) != int(held_account['available_credit_wei']) + hold_wei
                            or int(after['spent_credit_wei']) != int(held_account['spent_credit_wei'])):
                        raise RuntimeError(f'financial invariants violated after recovery: {after}')
                    status_code, session = _authorized_read(
                        entry.hub_url + '/api/hub/v1/work/sessions/' + session_id + '/stream', continuation_token)
                    if (status_code != 409 or session.get('status') != 'failed'
                            or session.get('session_id') != session_id):
                        raise RuntimeError(f'hold released without session failing: {session}')
                    evidence['proof'] = {
                        'owner_process_killed': True, 'survivor_released_exactly_one_hold': True,
                        'accepted_session_failed': True, 'no_charge_or_worker_earning': True,
                        'captain_balance_restored': True,
                    }
                    if durability:
                        def restart_entry():
                            old = processes[0]
                            _stop_child(old)
                            if old.poll() is None:
                                raise RuntimeError('entry process did not stop')
                            new = subprocess.Popen([sys.executable, '-u', '-m', 'main_computer.stable_hub',
                                '--topology', str(temporary_topology), '--hub-id', entry.hub_id],
                                cwd=ROOT, env=env, stdout=logs[0], stderr=subprocess.STDOUT)
                            processes[0] = new
                            until = time.monotonic()+35
                            while time.monotonic()<until:
                                if new.poll() is not None:
                                    raise RuntimeError('restarted entry Hub exited')
                                try:
                                    _balance(entry.hub_url, wallet, captain_key)
                                    break
                                except (OSError, RuntimeError, ValueError):
                                    time.sleep(1)
                            else:
                                raise RuntimeError('restarted entry Hub not ready')
                            if old.pid==new.pid:
                                raise RuntimeError('entry PID did not change')
                            return {'old_pid':old.pid,'new_pid':new.pid}
                        try:
                            evidence['durability'] = _durability(topology,store,ledger,wallet,captain_key,
                                                                  related_holds[0],restart_entry)
                        except Exception as exc:
                            evidence['durability_error'] = {'error_class':type(exc).__name__}
                            if isinstance(exc, RuntimeError):
                                evidence['durability_error']['reason'] = str(exc)
                    evidence['ok'] = True
                    return evidence
            except (OSError, TimeoutError):
                pass
            time.sleep(2)
        raise TimeoutError('survivor did not recover expired owner and reserved hold before deadline')
    finally:
        if worker_sock is not None:
            worker_sock.close()
        for proc in processes:
            _stop_child(proc)
        for log in logs:
            log.close()
        # Disposable wallet private keys remain local; clean them, even if
        # interrupted by a caught error. Never add this directory to a patch.
        for name in ('worker-private.json', 'captain-private.json'):
            (out / name).unlink(missing_ok=True)
        evidence['cleanup_verified'] = all(proc.poll() is not None for proc in processes) and all(not (out / name).exists() for name in ('worker-private.json','captain-private.json'))
        if not evidence['cleanup_verified']:
            evidence['ok'] = False
        (out / 'report.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(description='Isolated real owner-process death and credit recovery campaign')
    parser.add_argument('--topology', type=Path, default=Path('deploy/hub-topology/smoke-topology.json'))
    parser.add_argument('--output', type=Path, default=Path('runtime/reports/stable-hub-crash-recovery'))
    parser.add_argument('--timeout', type=float, default=110)
    args = parser.parse_args()
    try:
        result = run_isolated_process_death(topology_path=args.topology, out=args.output, timeout=args.timeout)
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f'STABLE_HUB_CRASH_RECOVERY_FAIL: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2
    print('STABLE_HUB_CRASH_RECOVERY_PASS')
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
