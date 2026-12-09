"""No real model or credentials. Fail closed and prove zero upstream requests."""
import json
import sys
import urllib.error
import urllib.request


def request(host, port, path, body=None, token=None):
    headers={}
    if token is not None: headers['Authorization']='Bearer '+token
    if body is not None: headers['Content-Type']='application/json'
    req=urllib.request.Request(f'http://{host}:{port}{path}',headers=headers,data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req,timeout=15) as r: status,raw=r.status,r.read()
    except urllib.error.HTTPError as e: status,raw=e.code,e.read()
    try: payload=json.loads(raw)
    except (ValueError,UnicodeError): payload=None
    return status,payload


def denial_valid(status,payload):
    if status in (401,403): return True
    # Documented DB-less wrong-key error. Not a general permission to accept 400.
    if status!=400 or not isinstance(payload,dict): return False
    error=payload.get('error')
    return isinstance(error,dict) and error.get('type') in ('no_db_connection','auth_error') and error.get('message','').strip().lower() in ('no connected db.','no connected db','authentication error, no connected db.')


def run(mode,pw,nonce,send=request):
    body={'model':'bc-fixture','messages':[{'role':'user','content':'test'}]}
    def count():
        status,payload=send('upstream',8000,'/count')
        assert status==200 and type(payload['calls']) is int
        return payload['calls']
    def route(token): return send('gateway',4000,'/v1/chat/completions',body,token)
    def allowed():
        before=count(); status,payload=route('sk-'+pw)
        assert status==200 and payload['choices'][0]['message']['content']==nonce
        assert count()==before+1
    if mode=='route': allowed(); return None
    assert mode=='deny'
    allowed(); before=count(); statuses={}
    for name,token in [('missing',None),('wrong','wrong'),('wrong_prefixed','sk-wrong')]:
        status,payload=route(token)
        if not denial_valid(status,payload):
            # Only status code leaves the probe. Never print the response body.
            print(f'BC01_PROBE_FAIL HTTP_STATUS_{status}',flush=True); raise SystemExit(1)
        assert count()==before, 'unauthorized request reached upstream'
        statuses[name]=status
    after=count(); assert after==before
    allowed()
    return {'statuses':statuses,'upstream_calls_during_denial':after-before}


if __name__=='__main__':
    try:
        evidence=run(*sys.argv[1:])
        if evidence is not None: print(json.dumps(evidence))
        print('BC01D_PASS')
    except (AssertionError,KeyError,TypeError,ValueError):
        print('BC01_PROBE_FAIL ASSERTION_FAILED',flush=True); raise SystemExit(1) from None
