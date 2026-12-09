"""Summarize B03 closure evidence into a cross-module dependency map.
Paths in this graph are possible compiler-observed reference chains, not
runtime reachability or proof that an absent edge is dead code.
"""
from collections import Counter, defaultdict, deque
import argparse
import hashlib
import json
from pathlib import Path


def build_map(report,source,observations):
    modules={m['name']:m['path'] for m in report['linked_modules']}
    reverse={p:m for m,p in modules.items()}
    declared=set(report['declared_modules'])
    rows={p:{'module':reverse.get(p),'path':p,'enrolled':p in reverse,'source_calls':0,'matched_calls':0,'compiler_calls':0,'rejected_units':0,'imports':Counter(),'outgoing_modules':Counter(),'incoming_modules':Counter(),'native_commands':Counter()} for p in declared|set(reverse)}
    def row(path):
        return rows.setdefault(path,{'module':reverse.get(path),'path':path,'enrolled':path in reverse,'source_calls':0,'matched_calls':0,'compiler_calls':0,'rejected_units':0,'imports':Counter(),'outgoing_modules':Counter(),'incoming_modules':Counter(),'native_commands':Counter()})
    for s in source['calls']:
        r=row(s['path']);r['source_calls']+=1;r['matched_calls']+=s.get('compiler_observation')=='OBSERVED_AT_SAME_SOURCE_SITE'
    for s in source['imports']:row(s['path'])['imports'][s['target']]+=1
    for s in observations['calls']:row(s['path'])['compiler_calls']+=1
    for s in observations['units']:
        if s['status']=='REJECTED':row(s['path'])['rejected_units']+=1
    adjacency=defaultdict(set);cross=defaultdict(set)
    def normalize(u):return u.removesuffix(':@init')+':@module' if u.endswith(':@init') else u
    for e in observations['edges']:
        a,b=normalize(e['caller']),normalize(e['target']);am=a.partition(':')[0];bm=b.partition(':')[0]
        if e['kind']=='NATIVE_COMMAND':
            if am in modules:row(modules[am])['native_commands'][e['target']]+=1
            continue
        adjacency[a].add(b)
        if am in modules and bm in modules and am!=bm:
            cross[(am,bm)].add((a,b,e['kind']))
    for (a,b),w in cross.items():
        row(modules[a])['outgoing_modules'][b]=len(w);row(modules[b])['incoming_modules'][a]=len(w)
    entry=report['entry'].removesuffix('.py').replace('/','.')
    roots=[entry+':@module',entry+':main'];parents={x:None for x in roots};queue=deque(roots)
    while queue:
        a=queue.popleft()
        for b in sorted(adjacency[a]):
            if b not in parents:parents[b]=a;queue.append(b)
    return {'schema':'py3-bend2.closure-map.v1','production_promotion':False,'scope':'OBSERVED_GENERATED_REFERENCE_GRAPH_NOT_RUNTIME_REACHABILITY',
            'roots':roots,'rooted_reference_witnesses':parents,'rooted_module_names':sorted({x.partition(':')[0] for x in parents if x.partition(':')[0] in modules}),
            'module_summary':sorted(rows.values(),key=lambda x:x['path']),
            'cross_module_edges':[{'caller_module':a,'target_module':b,'references':[{'caller':x,'target':y,'kind':k} for x,y,k in sorted(w)]} for (a,b),w in sorted(cross.items())],
            'limitations':['Observed edges can come from rejected units and may never execute.','Callbacks, dynamic dispatch, transformed code and unprobed sites can introduce additional edges.','Absence of a rooted path is not evidence of unreachability.','Native command counts are distinct caller-command references, not invocation frequencies.']}


def prior_evidence(path):
    raw=Path(path).read_bytes();r=json.loads(raw);rows=[]
    gates=r.get('gates',r.get('stages',{}))
    for name,g in gates.items():
        if not isinstance(g,dict):continue
        v=g.get('result',g);status=v.get('status',g.get('status','UNKNOWN'));kind='OTHER_OR_UNCLASSIFIED'
        if isinstance(v.get('actual'),list) and isinstance(v.get('oracle'),list) and 'binary_sha256' in v:
            if v['actual']!=v['oracle'] or v.get('exit')!=0 or v.get('stderr'):kind='RUNTIME_DIFFERENTIAL_FAILURE'
            else:kind='RUNTIME_DIFFERENTIAL_MATCH'
        elif 'native compiler exit' in str(v.get('diagnostic',v.get('error',''))):kind='NATIVE_COMPILER_FAILURE'
        rows.append({'gate':name,'status':status,'evidence_kind':kind,'source_sha256':v.get('source_sha256'),'compiler_sha256':v.get('compiler_sha256'),'binary_sha256':v.get('binary_sha256')})
    return {'report_path':str(path),'report_sha256':hashlib.sha256(raw).hexdigest(),'scope':'HISTORICAL_EVIDENCE_NOT_REVALIDATED_AGAINST_CURRENT_SOURCE','gates':rows}


def write_map(folder,prior=()):
    folder=Path(folder)
    def load(name):return json.loads((folder/name).read_text(encoding='utf8'))
    result=build_map(load('report.json'),load('source-census.json'),load('compiler-observations.json'))
    result['historical_gate_evidence']=[prior_evidence(x) for x in prior]
    path=folder/'dependency-map.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf8');tmp.replace(path)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('report_folder',type=Path);p.add_argument('--prior-report',action='append',type=Path,default=[]);a=p.parse_args(argv)
    r=write_map(a.report_folder,a.prior_report);print('MAP',a.report_folder/'dependency-map.json');print('ROOTED_MODULE_CANDIDATES',len(r['rooted_module_names']));return 0

if __name__=='__main__':raise SystemExit(main())
