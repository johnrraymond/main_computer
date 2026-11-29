"""Bounded installation-scoped, read-only mail jobs. Never queue mutations.

Polls return snapshots without waiting for provider IO. A job token is random,
expires, and is usable only through the authenticated installation's mail route.
The Gofer and native Atomic lanes have independent bounded admission.
"""
from __future__ import annotations
from concurrent.futures import Future
import secrets
import threading
import time
import re
from pathlib import Path
from main_computer import mcel_email_profile as prof
from main_computer import gofer_service as g, mcel_email_public_accounts as public

_LOCK = threading.RLock()
_JOBS = {}
_ATOMIC_LISTS = {}
_ATOMIC_LISTS_LOCK = threading.Lock()
_LANES = {'gofer': threading.BoundedSemaphore(4), 'atomic': threading.BoundedSemaphore(6), 'discovery': threading.BoundedSemaphore(2)}
MAX_JOBS = 48
MAX_AGE = 420
RETENTION = 90


def _error(exc):
    if isinstance(exc, g.GoferError) and re.fullmatch(r'[A-Z][A-Z_0-9]{1,100}', str(exc)):
        return str(exc)
    return 'INVALID_EMAIL_REQUEST' if isinstance(exc, ValueError) else 'EMAIL_READ_UNAVAILABLE'


def _atomic_list(root, owner, aid, request):
    # The Atomic CLI serializes credential access. Concurrent unified and
    # selected-account reads of the same page should share provider IO rather
    # than queue duplicate CLI calls. Never share across authenticated owners.
    key = (str(Path(root).resolve()), owner, aid, request['folder'],
           request['query'], request['offset'])
    with _ATOMIC_LISTS_LOCK:
        future = _ATOMIC_LISTS.get(key)
        leader = future is None
        if leader:
            future = _ATOMIC_LISTS[key] = Future()
    if not leader:
        with prof.span("atomic.shared_read_wait"):
            return future.result()
    try:
        result = public.atomic_operation(root, aid, request)
        future.set_result(result)
        return result
    except BaseException as exc:
        future.set_exception(exc)
        raise
    finally:
        with _ATOMIC_LISTS_LOCK:
            _ATOMIC_LISTS.pop(key, None)


def _scan(root, aid, request, unified, owner=''):
    if not unified:
        if aid.startswith(public.PREFIX):
            return _atomic_list(root, owner, aid, request)
        return g.operation(root, request, mailbox_only=True)
    offset = request['offset']
    rows = []
    result = None
    for start in range(0, min(public.MAX_UNIFIED, offset + g.PAGE_SIZE), g.PAGE_SIZE):
        q = {**request, 'account': aid, 'offset': start}
        r = _atomic_list(root, owner, aid, q) if aid else g.operation(root, q, mailbox_only=True)
        if result is None:
            result = r
        rows.extend(r['messages'])
        if start + g.PAGE_SIZE >= r['available']:
            break
    return {**result, 'messages': rows}


def _work(job, key, lane, fn):
    semaphore = _LANES[lane]
    # No unbounded queue of provider reads. A busy lane is visible and retryable.
    if not semaphore.acquire(blocking=False):
        with _LOCK:
            job['errors'][key] = 'EMAIL_PROVIDER_BUSY'
        return
    trace = job.get("trace")
    source = trace.lane(key, lane) if trace else None
    submitted = time.monotonic()
    def run():
        started = time.monotonic()
        if trace: trace.record(source, "worker.dispatch", submitted, started)
        try:
            with prof.bind(trace, source), prof.span("provider.total"):
                result = fn()
            with prof.bind(trace, source), prof.measured_lock(_LOCK, "worker.publish_lock"):
                if not job['closed']:
                    job['results'][key] = result
                    job['timings_ms'][key] = round((time.monotonic()-started)*1000)
                    _pending(job,time.monotonic())
        except Exception as exc:
            with prof.bind(trace, source), prof.measured_lock(_LOCK, "worker.publish_lock"):
                if not job['closed']:
                    job['errors'][key] = _error(exc)
                    job['timings_ms'][key] = round((time.monotonic()-started)*1000)
                    _pending(job,time.monotonic())
        finally:
            semaphore.release()
    try:
        threading.Thread(target=run, name='mcel-mail-'+lane, daemon=True).start()
    except Exception:
        semaphore.release()
        job['errors'][key] = 'EMAIL_READ_UNAVAILABLE'


_DISCOVERY = 'atomic-discovery'


def _discover_atomic(job, root, owner):
    semaphore = _LANES['discovery']
    if not semaphore.acquire(blocking=False):
        job['errors'][_DISCOVERY] = 'EMAIL_PROVIDER_BUSY'
        return

    trace = job.get("trace")
    source = trace.lane(_DISCOVERY, "discovery") if trace else None
    submitted = time.monotonic()
    def run():
        started = time.monotonic()
        if trace: trace.record(source, "worker.dispatch", submitted, started)
        try:
            with prof.bind(trace, source), prof.span("provider.total"):
                atomic = public.atomic_inventory(root)
            if len(atomic) + 1 > 64:
                raise g.GoferError('EMAIL_TOO_MANY_ACCOUNTS')
            with prof.bind(trace, source), prof.measured_lock(_LOCK, 'worker.publish_lock'):
                if job['closed'] or _DISCOVERY in job['errors']:
                    return
                job['timings_ms'][_DISCOVERY] = round((time.monotonic()-started)*1000)
                job['keys'].remove(_DISCOVERY)
                job['keys'].extend(atomic)
                for aid in atomic:
                    _work(job, aid, 'atomic', lambda aid=aid: _scan(root, aid, job['request'], True, owner))
                _pending(job,time.monotonic())
        except Exception as exc:
            with _LOCK:
                if not job['closed']:
                    job['errors'][_DISCOVERY] = _error(exc)
                    job['timings_ms'][_DISCOVERY] = round((time.monotonic()-started)*1000)
                    _pending(job,time.monotonic())
        finally:
            semaphore.release()

    try:
        threading.Thread(target=run, name='mcel-mail-discovery', daemon=True).start()
    except Exception:
        semaphore.release()
        job['errors'][_DISCOVERY] = 'EMAIL_READ_UNAVAILABLE'


def _pending(job, now):
    pending = set(job['keys']) - job['results'].keys() - job['errors'].keys()
    if pending and now - job['start'] >= MAX_AGE:
        job['errors'].update({k: 'EMAIL_READ_TIMEOUT' for k in pending})
        pending.clear()
    done = not pending
    if done and not job['closed']:
        job['closed'] = now
    return pending


def _snapshot(job):
    pending = _pending(job, time.monotonic())
    done = not pending
    results = job['results']
    data = None
    if job['request']['action'] == 'status':
        senders = {}
        for r in results.values():
            senders.update(r['senders'])
        if senders or (done and not job['errors']):
            data = {'ok': True, 'senders': senders, 'observed_sources': ['atomic','gofer'] if job.get('local_store') else sorted(results)}
    elif results:
        if job['unified']:
            offset = job['request']['offset']
            available = sum(min(public.MAX_UNIFIED, r['available']) for r in results.values())
            rows = sorted((row for r in results.values() for row in r['messages']), key=public.date_key, reverse=True)
            data = {'ok': True, 'messages': rows[offset:min(offset+g.PAGE_SIZE, public.MAX_UNIFIED)],
                    'total': sum(r['total'] for r in results.values()), 'available': min(public.MAX_UNIFIED, available),
                    'offset': offset, 'page_size': g.PAGE_SIZE,
                    'truncated': available > public.MAX_UNIFIED or any(r['truncated'] or r['available'] > public.MAX_UNIFIED for r in results.values())}
        else:
            data = next(iter(results.values()))
    return {'ok': True, 'job': job['id'], 'done': done, 'pending': sorted(pending),
            'errors': dict(job['errors']), 'revision': len(results)+len(job['errors']),
            'elapsed_ms': round(((job['closed'] or time.monotonic())-job['start'])*1000),
            'source_timings_ms': dict(job['timings_ms']), 'result': data}


def _prune():
    now = time.monotonic()
    for token, job in list(_JOBS.items()):
        _pending(job, now)
        if job['closed'] and now-job['closed'] > RETENTION:
            del _JOBS[token]


def operation(root, payload, *, owner=''):
    scope = (str(Path(root).resolve()), owner)
    action = payload.get('action')
    profiling = payload.get('profile') is True
    entered = time.monotonic() if profiling else None
    local_store = action == 'read-start' and g.local_store_mode(root)
    with _LOCK:
        acquired = time.monotonic() if profiling else None
        def snapshot(job):
            before = time.monotonic() if profiling else None
            result = _snapshot(job)
            if profiling:
                result['profile'] = job['trace'].snapshot(job['closed']) if job.get('trace') else {'unavailable': 'coalesced-unprofiled-job'}
                result['profile'].update(lock_wait_ms=prof.ms(acquired-entered), pre_snapshot_ms=prof.ms(before-acquired), snapshot_ms=prof.ms(time.monotonic()-before))
            return result
        _prune()
        if action == 'read-poll':
            token = payload.get('job')
            job = _JOBS.get(token) if isinstance(token, str) else None
            if not job or job['scope'] != scope:
                raise g.GoferError('EMAIL_READ_JOB_EXPIRED')
            return snapshot(job)
        if action != 'read-start':
            raise ValueError('INVALID_EMAIL_ACTION')
        request = payload.get('request')
        if not isinstance(request, dict) or request.get('action') not in ('status', 'list', 'detail', 'attachment'):
            raise ValueError('INVALID_EMAIL_READ')
        if request['action'] == 'status':
            if set(request) != {'action'}:
                raise ValueError('INVALID_EMAIL_READ')
            unified = False
            keys = ['gofer', 'atomic']
        elif request['action'] == 'list':
            if set(request) != {'action','folder','query','account','offset'} or not isinstance(request['folder'],str) or request['folder'] not in g.FOLDERS or not isinstance(request['query'],str) or len(request['query'])>500 or not isinstance(request['account'],str) or len(request['account'])>150 or type(request['offset']) is not int or request['offset']<0:
                raise ValueError('INVALID_MAIL_QUERY')
            account = request['account']
            unified = not account
            # Inventory can entail Windows ACL checks and disk IO. Never do it
            # in job admission or under the global snapshot lock. The selected
            # Atomic operation validates the account again in its worker.
            if account.startswith(public.PREFIX) and not public.USER.fullmatch(account[len(public.PREFIX):]):
                raise g.GoferError('EMAIL_ATOMIC_ACCOUNT_NOT_FOUND')
            keys = ['gofer', _DISCOVERY] if unified else [account]
        else:
            expected={'action','id'} | ({'index'} if request['action']=='attachment' else set())
            if set(request)!=expected or not isinstance(request['id'],str):
                raise ValueError('INVALID_EMAIL_READ')
            if request['action']=='attachment' and (type(request['index']) is not int or request['index']<0):
                raise ValueError('INVALID_ATTACHMENT')
            unified=False
            if request['id'].startswith(public.PREFIX):
                aid,_=public.split_id(request['id']); keys=[aid]
            else:
                g.message_id(request['id']); keys=['gofer']
        if local_store:
            if any(str(request.get(k,'')).startswith(public.PREFIX) for k in ('account','id')):
                raise g.GoferError('EMAIL_ATOMIC_MIGRATED_REFRESH')
            unified = False
            keys = ['gofer']
        for job in _JOBS.values():
            if job['scope']==scope and job['request']==request and bool(job.get('local_store'))==local_store and not job['closed']:
                return snapshot(job)
        if len(_JOBS)>=MAX_JOBS:
            # Retain running jobs, evict oldest completed snapshot first.
            finished = sorted((j['closed'], k) for k,j in _JOBS.items() if j['closed'])
            if not finished:
                raise g.GoferError('EMAIL_READ_CAPACITY')
            del _JOBS[finished[0][1]]
        token = secrets.token_urlsafe(24)
        job = {'id':token,'scope':scope,'request':dict(request),'keys':keys,'unified':unified,
               'local_store':local_store,'results':{},'errors':{},'timings_ms':{},'start':time.monotonic(),'closed':False}
        if profiling: job['trace'] = prof.Trace(job['start'])
        _JOBS[token]=job
        for key in list(keys):
            if local_store:
                _work(job,key,'gofer',lambda: g.operation(root,request,mailbox_only=True,local_only=True))
                continue
            if key == _DISCOVERY:
                _discover_atomic(job, root, owner)
                continue
            if request['action']=='status':
                fn = (lambda: g.operation(root, {'action':'status'})) if key=='gofer' else (lambda: {'senders':public.atomic_inventory(root)})
            elif request['action']=='list':
                aid = '' if unified and key=='gofer' else key
                fn = lambda aid=aid: _scan(root,aid,request,unified,owner)
            else:
                fn = (lambda key=key: public.atomic_operation(root,key,request)) if key.startswith(public.PREFIX) else (lambda: g.operation(root,request))
            lane = 'atomic' if (request['action']=='status' and key=='atomic') or key.startswith(public.PREFIX) else 'gofer'
            _work(job,key,lane,fn)
        return snapshot(job)
