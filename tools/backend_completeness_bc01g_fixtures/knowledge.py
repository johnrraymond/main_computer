"""Run against the isolated RDF, property-graph and vector services."""
import sys


def rdf(query):
    return js('rdf',7878,'/query','POST',query,{'Content-Type':'application/sparql-query','Accept':'application/sparql-results+json'})


def update(query):
    http('rdf',7878,'/update','POST',query,{'Content-Type':'application/sparql-update'},(200,204))


def graph(query, params=None):
    r=js('graph',7474,'/db/neo4j/tx/commit','POST',{'statements':[{'statement':query,'parameters':params or {}}]},basic('neo4j',pw))
    assert not r['errors'], 'COMP04_GRAPH_ERROR'
    return [x['row'] for x in r['results'][0]['data']]


def vector(path, method='GET', data=None):
    r=js('vector',6333,'/collections/bc_knowledge'+path,method,data,{'api-key':pw})
    assert r['status']=='ok', 'COMP04_VECTOR_ERROR'
    return r['result']


def resolve():
    rows=rdf('SELECT ?a ?b ?rev WHERE { ?a <urn:bc:related> ?b . ?b <urn:bc:revision> ?rev }')['results']['bindings']
    assert len(rows)==1, 'COMP04_RDF_CARDINALITY'
    a,b,revision=[rows[0][k]['value'] for k in ('a','b','rev')]
    assert graph('MATCH (a:BCEntity)-[:RELATED]->(b:BCEntity) RETURN a.id,b.id,b.revision')==[[a,b,revision]], 'COMP04_GRAPH_DIVERGENCE'
    hits=vector('/points/search','POST',{'vector':[1,0,0],'limit':2,'with_payload':True})
    assert len(hits)==2 and [x['id'] for x in hits]==[1,2], 'COMP04_VECTOR_ORDER'
    assert hits[0]['score']>0.99 and abs(hits[1]['score'])<0.01, 'COMP04_VECTOR_SCORE'
    if hits[0]['payload'] != {'entity':b,'revision':revision}:
        raise ValueError('COMP04_STALE_VECTOR')
    assert hits[1]['payload']=={'entity':other,'revision':nonce}, 'COMP04_DISTRACTOR'
    assert (a,b,revision)==(source,target,nonce), 'COMP04_IDENTITY'


def main():
    if mode=='ready':
        assert rdf('ASK {}')['boolean'] and graph('RETURN 1')==[[1]]
        assert 'collections' in js('vector',6333,'/collections',headers={'api-key':pw})['result']
    elif mode=='seed':
        update(f'INSERT DATA {{ <{source}> <urn:bc:related> <{target}> . <{target}> <urn:bc:revision> "{nonce}" . }}')
        # Consume actual RDF identifiers to build the other representations.
        rows=rdf('SELECT ?a ?b ?rev WHERE { ?a <urn:bc:related> ?b . ?b <urn:bc:revision> ?rev }')['results']['bindings']
        assert len(rows)==1
        a,b,rev=[rows[0][k]['value'] for k in ('a','b','rev')]
        assert (a,b,rev)==(source,target,nonce)
        graph('CREATE (:BCEntity {id:$a})-[:RELATED]->(:BCEntity {id:$b,revision:$rev})',{'a':a,'b':b,'rev':rev})
        assert vector('','PUT',{'vectors':{'size':3,'distance':'Cosine'}}) is True
        vector('/points?wait=true','PUT',{'points':[{'id':1,'vector':[1,0,0],'payload':{'entity':b,'revision':rev}},{'id':2,'vector':[0,1,0],'payload':{'entity':other,'revision':nonce}}]})
    elif mode=='resolve': resolve()
    elif mode=='stale':
        vector('/points/payload?wait=true','POST',{'payload':{'revision':'stale'},'points':[1]})
        try: resolve()
        except ValueError as exc: assert str(exc)=='COMP04_STALE_VECTOR'
        else: raise AssertionError('COMP04_STALE_ACCEPTED')
        vector('/points/payload?wait=true','POST',{'payload':{'revision':nonce},'points':[1]})
        resolve()
    else: raise ValueError('unknown mode')
    print('BC01D_PASS')

mode,pw,nonce=sys.argv[1:]
source,target,other=[f'urn:bc:{nonce}:{s}' for s in ('source','target','other')]
main()
