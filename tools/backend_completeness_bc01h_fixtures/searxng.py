import sys,json,urllib.request as u,urllib.parse
mode,nonce=sys.argv[1:]
def get(url):
    with u.urlopen(url,timeout=20) as r: return json.load(r)
def search(q,engine):
    return get('http://search:8080/search?'+urllib.parse.urlencode({'q':q,'format':'json','engines':engine,'language':'en'}))
def calls(): return get('http://source:8000/calls')
def verify(q,r):
    # Upstream observation is required even if a plausible result is returned.
    assert ['search',q] in calls(),'SEARXNG_UPSTREAM_NOT_CALLED'
    results=r['results']
    assert results,'SEARXNG_EMPTY_RESULTS'
    assert any(x.get('title')=='fixture '+nonce and x.get('url')=='http://source:8000/document' and x.get('content')==q for x in results),'SEARXNG_RESULT_MISMATCH'
if mode=='ready':
    assert isinstance(calls(),list),'SEARXNG_SOURCE_NOT_READY'
    # Public configuration endpoint; no query side effects during readiness.
    cfg=get('http://search:8080/config')
    assert {'fixture','failedfixture'} <= {x['name'] for x in cfg['engines']},'SEARXNG_ENGINE_MISSING'
elif mode in ('fixture_query','independent_query'):
    q=mode.replace('_',' ')+' '+nonce
    verify(q,search(q,'fixture'))
elif mode=='upstream_failure':
    q='fail '+nonce; r=search(q,'failedfixture')
    assert ['fail',q] in calls(),'SEARXNG_FAILURE_UPSTREAM_NOT_CALLED'
    assert not r['results'] and r.get('unresponsive_engines'),'SEARXNG_FAILURE_NOT_REPORTED'
elif mode=='network_isolation':
    q='isolation '+nonce; r=search(q,'fixture'); verify(q,r)
    assert all(x['url'].startswith('http://source:8000/') for x in r['results']),'SEARXNG_EXTERNAL_RESULT'
else: raise ValueError(mode)
print('BC01D_PASS')
