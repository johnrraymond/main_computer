"""Single-dispatch receipt transport for isolated MCEL browser tests only."""
import json
from uuid import uuid4

# Shared isolated browser test transport: separate intent submission from receipt observation. Neither transport
# call awaits the original dispatch evaluation across History API navigation.
# The browser keeps the result of the one invocation under its unique token.
_INTENT_WITNESS_SETUP = """([appId,identity,appOwner]) => {
    if (window.__fixtureIntentWitness) throw Error('INTENT_WITNESS_ALREADY_INSTALLED');
    const app = window[appOwner]?.app;
    if (!app) throw Error('INTENT_WITNESS_APP_MISSING');
    window.__fixtureDocumentIdentity = identity;
    const witness = window.__fixtureIntentWitness = {appId, appOwner, app, invocations: [], operations: [], pending: new Map()};
    document.addEventListener('mcel:parity-operation', event => {
        const {appId, intentId, phase, disposition} = event.detail;
        witness.operations.push({at: performance.now(), appId, intentId, phase, disposition});
    }, true);
}"""
_INTENT_WITNESS_EXECUTE = """([name,args,token,identity,timeOrigin]) => {
    const witness = window.__fixtureIntentWitness;
    if (window.__fixtureDocumentIdentity !== identity || performance.timeOrigin !== timeOrigin)
        throw Error('DOCUMENT_IDENTITY_CHANGED_BEFORE_DISPATCH');
    if (witness.pending.has(token)) throw Error('DUPLICATE_INTENT_TOKEN');
    const app = window[witness.appOwner]?.app;
    if (app !== witness.app) throw Error('INTENT_WITNESS_APP_CHANGED');
    const row = {token, intentId: 'intent:'+name, startedAt: performance.now(),
        callOffset: Array.isArray(window.calls) ? window.calls.length : null, lastReceiptSequence: app.receipts().at(-1)?.sequence ?? 0,
        operationOffset: witness.operations.length, promiseStatus: 'pending'};
    witness.invocations.push(row);
    // Register the token before executing. Never expose the dispatch promise as
    // the transport result; a later read-only observation owns the wait.
    const completion = Promise.resolve().then(() => app.execute(row.intentId,args)).then(receipt => {
        row.promiseStatus = 'fulfilled'; row.receipt = {...receipt}; row.finishedAt = performance.now();
    }, error => {
        row.promiseStatus = 'rejected'; row.error = String(error); row.finishedAt = performance.now();
    });
    witness.pending.set(token, completion);
    return token;
}"""
_INTENT_WITNESS_OBSERVE = """async ([token,timeoutMs]) => {
    const witness = window.__fixtureIntentWitness;
    const row = witness?.invocations.find(entry => entry.token === token);
    const completion = witness?.pending.get(token);
    if (!row || !completion) throw Error('INTENT_DISPATCH_NOT_OBSERVED');
    let timer;
    try {
        // Deadline only: no delay before observing an already completed intent.
        await Promise.race([completion, new Promise((_,reject) => {
            timer = setTimeout(() => reject(Error('INTENT_COMPLETION_TIMEOUT')),timeoutMs);
        })]);
    } finally { clearTimeout(timer); }
    const receipt = row.receipt;
    const app = window[witness.appOwner]?.app;
    if (app !== witness.app) throw Error('INTENT_WITNESS_APP_CHANGED');
    return {identity: window.__fixtureDocumentIdentity, timeOrigin: performance.timeOrigin,
        row, matchingReceipts: app.receipts().filter(r => r.sequence === receipt?.sequence),
        matchingOperations: witness.operations.slice(row.operationOffset).filter(event =>
            event.appId === witness.appId && event.intentId === row.intentId)};
}"""


def _cdp_value(cdp, expression, *, await_promise=False):
    response = cdp.send('Runtime.evaluate', {'expression': expression,
        'returnByValue': True, 'awaitPromise': await_promise})
    assert 'exceptionDetails' not in response, response.get('exceptionDetails')
    assert 'value' in response.get('result', {}), response
    return response['result']['value']


_INTENT_WITNESS_SNAPSHOT = """(() => ({
    identity: window.__fixtureDocumentIdentity ?? null,
    timeOrigin: performance.timeOrigin, url: location.href,
    invocations: window.__fixtureIntentWitness?.invocations ?? null,
    operations: window.__fixtureIntentWitness?.operations ?? null,
    receipts: window[window.__fixtureIntentWitness?.appOwner ?? "__mcelWorkbench"]?.app?.receipts() ?? null,
    requests: Array.isArray(window.calls) ? window.calls.map(([url, body], index) => ({
        index, url, path: body.path ?? null,
        pageCount: Array.isArray(body.pages) ? body.pages.length : null
    })) : null
}))()"""


def intent_witness_snapshot(page):
    # Independent CDP evaluation of read-only state, not another app.execute().
    # If the transport is unavailable, report uncertainty rather than retrying.
    cdp = None
    try:
        cdp = page.context.new_cdp_session(page)
        response = cdp.send('Runtime.evaluate', {'expression': _INTENT_WITNESS_SNAPSHOT,
            'returnByValue': True})
        if 'exceptionDetails' in response:
            return {'status': 'unavailable', 'details': response['exceptionDetails']}
        value = response.get('result', {}).get('value')
        return {'status': 'observed', 'snapshot': value} if isinstance(value, dict) else {'status': 'unavailable'}
    except Exception as exc:
        return {'status': 'unavailable', 'error': str(exc)}
    finally:
        if cdp is not None:
            try: cdp.detach()
            except Exception: pass


def execute_intent(page, witness, name, args=None, *, success=None):
    token = uuid4().hex
    entry = {'token': token, 'intentId': 'intent:'+name, 'expectedSuccess': success}
    witness['evaluations'].append(entry)
    cdp = None
    try:
        cdp = page.context.new_cdp_session(page)
        dispatch_args = [name,args or {},token,witness['initialIdentity'],witness['initialTimeOrigin']]
        # One submission only. The immediate acknowledgement is not a receipt.
        acknowledged = _cdp_value(cdp, f'({_INTENT_WITNESS_EXECUTE})({json.dumps(dispatch_args)})')
        assert acknowledged == token, 'Intent submission acknowledgement mismatch'
        entry['status'] = 'dispatched'
        observed = _cdp_value(cdp, f'({_INTENT_WITNESS_OBSERVE})({json.dumps([token,30000])})',
                              await_promise=True)
        entry['completionObservation'] = observed
        assert observed['identity'] == witness['initialIdentity'], 'Application document unexpectedly remounted'
        assert observed['timeOrigin'] == witness['initialTimeOrigin'], 'Application execution context changed'
        row = observed['row']
        assert row['token'] == token and row['intentId'] == entry['intentId'], row
        assert row['promiseStatus'] == 'fulfilled', row
        receipt = row['receipt']
        assert receipt['intentId'] == entry['intentId'], receipt
        assert receipt['sequence'] > row['lastReceiptSequence'], receipt
        assert observed['matchingReceipts'] == [receipt], observed
        assert [(op['phase'],op['disposition']) for op in observed['matchingOperations']] == [
            ('dispatch',''),('settled',receipt['disposition'])], observed
        if success is not None:
            assert (receipt['disposition']=='completed')==success, receipt
        entry.update(status='returned', receipt=receipt)
        return receipt
    except Exception as exc:
        entry.update(status='evaluation-error', errorType=type(exc).__name__, error=str(exc),
                     observation=intent_witness_snapshot(page))
        raise
    finally:
        if cdp is not None:
            try: cdp.detach()
            except Exception as exc: entry['detachError'] = str(exc)



def install_intent_witness(page, app_id, test_id, *, app_owner="__mcelWorkbench"):
    """Install once on an already-mounted test page; no application changes."""
    identity = uuid4().hex
    page.evaluate(_INTENT_WITNESS_SETUP, [app_id, identity, app_owner])
    initial = page.evaluate('({identity:window.__fixtureDocumentIdentity,timeOrigin:performance.timeOrigin})')
    assert initial['identity'] == identity, initial
    return {'schema': f'mcel.{app_id}-intent-witness.v1', 'test': test_id,
            'initialIdentity': identity, 'initialTimeOrigin': initial['timeOrigin'],
            'evaluations': [], 'downloads': []}
