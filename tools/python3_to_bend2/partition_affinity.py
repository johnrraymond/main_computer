"""Bounded affinity planning for partitioned service builds.

Ownership is the only choice: the existing partitioner emits and verifies all
bodies, imports, bridge ABI and generated assets. Weights are advisory, not
semantic authority. No runtime profile can authorize a missing declaration.
"""
from __future__ import annotations
from collections import defaultdict
import json
from pathlib import Path
from . import b03v6_partition as part

STRATEGIES = ('baseline', 'module', 'static', 'profile')


def inventory(source):
    _, blocks = part.bake.parse(source)
    graph = part.bake.graph(blocks)
    for n, deps in graph.items():
        if 'main' in deps and not any(t[0]=='main' for t in part.bake.TOK.finditer(blocks[n])):
            deps.discard('main')
    return inventory_from_graph(blocks, graph)


def inventory_from_graph(blocks, graph, promoted=None):
    roots = {n for n in blocks if part.METHOD.fullmatch(n)} | set(promoted or ())
    cut = {n: set() if n in roots else deps for n, deps in graph.items()}
    base = {n for n,b in blocks.items() if b.startswith('type ') or 'import "./' in b}
    closures = {n:part.bake.closure(cut, graph[n]|{n})|base for n in roots}
    edges = {(n,m) for n,c in closures.items() for m in c&roots if n!=m}
    return closures, edges


def assignment(source, strategy, *, max_decls, modules=None, weights=None, prepared=None, retained_oversize=None):
    if strategy not in STRATEGIES or max_decls<1:
        raise ValueError('invalid partition strategy or capacity')
    closures, edges = prepared if prepared is not None else inventory(source)
    modules = modules or {}; weights = weights or {}
    if any(edge not in edges or not isinstance(w,int) or w<=0 for edge,w in weights.items()):
        raise ValueError('profile edge must be a positive measured weight on a retained static edge')
    oversized = sorted(n for n,c in closures.items() if len(c)>max_decls)
    # Strict capacity for ordinary experiments. Full retained-program replay may
    # grandfather only exact singleton closures already admitted by the pinned
    # baseline, never a newly enlarged group or increased global capacity.
    allowed = dict(retained_oversize or {})
    if set(oversized)!=set(allowed) or any(len(closures[n])!=size for n,size in allowed.items()):
        raise ValueError('indivisible function exceeds declaration capacity: '+str(oversized))
    if strategy=='baseline':
        _,_,specs,parts=part.plan(source,max_decls=max_decls)
        forced={n:s['owner'] for n,s in specs.items()}
    else:
        # Merge affinity groups first, refusing any oversized union. Then pack
        # remaining groups by closure size, with module affinity as a tie-break.
        owner={n:n for n in closures}; groups={n:{n} for n in closures}
        keeps={n:set(c) for n,c in closures.items()}
        def merge(a,b):
            a,b=owner[a],owner[b]
            if a==b or len(keeps[a]|keeps[b])>max_decls: return False
            a,b=sorted((a,b))
            for n in groups[b]:owner[n]=a
            groups[a].update(groups.pop(b));keeps[a].update(keeps.pop(b));return True
        if strategy=='module':
            by=defaultdict(list)
            for n in sorted(closures):
                if n in modules:by[modules[n]].append(n)
            # Largest-first grouping within each source module, independent of
            # graph or measured weights. Unknown generated functions stay free.
            for members in by.values():
                representatives=[]
                for n in sorted(members,key=lambda n:(-len(closures[n]),n)):
                    fits=[r for r in representatives if len(keeps[owner[r]]|keeps[owner[n]])<=max_decls]
                    if fits:merge(min(fits,key=lambda r:(len(keeps[owner[r]]|keeps[owner[n]]),r)),n)
                    else:representatives.append(n)
        else:
            # Use only static dependency edges; profile weights prioritize hot
            # edges, then the same deterministic static ordering for the rest.
            undirected=defaultdict(int)
            for a,b in edges:
                undirected[tuple(sorted((a,b)))]+=weights.get((a,b),1) if strategy=='profile' else 1
            for (a,b),_ in sorted(undirected.items(),key=lambda x:(-x[1],len(closures[x[0][0]]|closures[x[0][1]]),x[0])):
                merge(a,b)
        bins=[]; bin_keeps=[]; bin_modules=[]
        for key in sorted(groups,key=lambda n:(-len(keeps[n]),n)):
            ms={modules[n] for n in groups[key] if n in modules}
            fits=[(0 if strategy=='module' and ms&bin_modules[i] else 1,len(k|keeps[key]),i) for i,k in enumerate(bin_keeps) if len(k|keeps[key])<=max_decls]
            if fits:i=min(fits)[2]
            else:i=len(bins);bins.append(set());bin_keeps.append(set());bin_modules.append(set())
            bins[i].update(groups[key]);bin_keeps[i].update(keeps[key]);bin_modules[i].update(ms)
        forced={n:i for i,g in enumerate(bins,1) for n in g}
        _,_,specs,parts=part.plan(source,forced=forced,max_decls=max_decls)
    observed = {}
    for p in parts:
        if p['id'] and p['declarations']>max_decls:
            if len(p['owned'])!=1 or allowed.get(p['owned'][0])!=p['declarations']:
                raise ValueError('assignment violates worker declaration capacity')
            observed[p['owned'][0]]=p['declarations']
    if set(forced)!=set(closures) or observed!=allowed:
        raise ValueError('assignment violates ownership or retained singleton capacity')
    cut_edges={e for e in edges if forced[e[0]]!=forced[e[1]]}
    return forced, {'parts':len(parts),'functions':len(forced),'static_edges':len(edges),
        'static_cut_edges':len(cut_edges),'profile_weight_total':sum(weights.values()),
        'profile_weight_cut':sum(w for e,w in weights.items() if e in cut_edges),
        'profile_edges':[{'caller':a,'callee':b,'weight':w,'local':forced[a]==forced[b]} for (a,b),w in sorted(weights.items())],
        'max_worker_declarations':max((p['declarations'] for p in parts if p['id']),default=0),
        'root_declarations':parts[0]['declarations'],'total_declarations':sum(p['declarations'] for p in parts),
        'retained_oversize_singletons':observed}


# This is the production build policy, not the historical low-level packer.
BUILD_STRATEGIES = ('baseline', 'static', 'profile')
DEFAULT_BUILD_STRATEGY = 'static'


def load_weights(path, source):
    """Admit a generic profile only for the exact emitted program.

    Caller/callee are emitted SOF symbols, not application-specific names.
    The planner separately checks that every edge exists in its static graph.
    """
    row = json.loads(Path(path).read_bytes())
    if not isinstance(row, dict) or set(row) != {'schema', 'source_sha256', 'edges'} or row['schema'] != 'py2bend.partition-weights.v1' or row['source_sha256'] != part.sha(source):
        raise ValueError('partition profile schema or emitted source identity mismatch')
    if not isinstance(row['edges'], list) or not row['edges']:
        raise ValueError('partition profile requires measured edges')
    weights = {}
    for edge in row['edges']:
        if not isinstance(edge, dict) or set(edge) != {'caller', 'callee', 'weight'}:
            raise ValueError('invalid partition profile edge record')
        a, b, w = edge['caller'], edge['callee'], edge['weight']
        if not isinstance(a, str) or not isinstance(b, str) or not part.METHOD.fullmatch(a) or not part.METHOD.fullmatch(b) or type(w) is not int or w <= 0 or (a,b) in weights:
            raise ValueError('invalid or duplicate partition profile edge')
        weights[a,b] = w
    return weights


def build_policy(source, strategy=DEFAULT_BUILD_STRATEGY, *, max_decls=2400, weights=None):
    """Preserve the old capacity exceptions exactly; optimize only placement.

    The baseline is derived from the same current source, not an old build.
    No historical proof is transferred by this decision.
    """
    if strategy not in BUILD_STRATEGIES:
        raise ValueError('unsupported build partition strategy: '+str(strategy))
    if strategy == 'profile' and not weights:
        raise ValueError('profile strategy requires a nonempty measured profile')
    if strategy != 'profile' and weights is not None:
        raise ValueError('weights require explicit profile strategy')
    if strategy == 'baseline':
        # Preserve the original manifest representation for historical replay.
        return None, None
    _, _, _, baseline = part.plan(source, max_decls=max_decls)
    allowed = {}
    for p in baseline:
        if p['id'] and p['declarations'] > max_decls:
            if len(p['owned']) != 1:
                raise ValueError('baseline oversized partition is not singleton')
            allowed[p['owned'][0]] = p['declarations']
    if weights and any(type(w) is not int or w <= 0 for w in weights.values()):
        raise ValueError('invalid profile weight')
    forced, metrics = assignment(source, strategy, max_decls=max_decls, weights=weights, retained_oversize=allowed)
    receipt = {'schema':'py2bend.partition-policy.v1','strategy':strategy,
               'capacity':max_decls,'source_sha256':part.sha(source),
               'assignment_sha256':part.sha(json.dumps(forced,sort_keys=True,separators=(',',':'))),
               'metrics':metrics}
    return forced, receipt


def verify_policy(source, manifest, *, prepared=None):
    """Reconcile policy receipt with actual ownership and capacity.

    Existing verifier still checks every emitted body, bridge and companion.
    Historical manifests without policy metadata retain their original rules.
    """
    if 'partition_policy' not in manifest:
        return
    r = manifest['partition_policy']; m = r['metrics']; cap = r['capacity']
    if r['schema'] != 'py2bend.partition-policy.v1' or r['strategy'] not in ('static','profile') or type(cap) is not int or cap < 1 or r['source_sha256'] != part.sha(source):
        raise ValueError('partition policy identity mismatch')
    forced = {n:s['owner'] for n,s in manifest['specs'].items()}
    if part.sha(json.dumps(forced,sort_keys=True,separators=(',',':'))) != r['assignment_sha256']:
        raise ValueError('partition policy ownership mismatch')
    parts=manifest['parts']; oversized={}
    for p in parts:
        count=len(p['bodies'])+len(p['imports'])
        if p['declarations'] != count:
            raise ValueError('partition policy declaration count mismatch')
        if p['id'] and count > cap:
            if len(p['owned']) != 1:
                raise ValueError('partition policy oversized group')
            oversized[p['owned'][0]]=count
    checks={'functions':len(forced),'parts':len(parts),'root_declarations':parts[0]['declarations'],
            'total_declarations':sum(p['declarations'] for p in parts),
            'max_worker_declarations':max((p['declarations'] for p in parts if p['id']),default=0),
            'retained_oversize_singletons':oversized}
    if any(m[k]!=v for k,v in checks.items()):
        raise ValueError('partition policy metrics mismatch')
    if prepared is not None:
        closures,edges=prepared
        expected_oversized={n:len(c) for n,c in closures.items() if len(c)>cap}
        if set(forced)!=set(closures) or oversized!=expected_oversized:
            raise ValueError('partition policy capacity exceptions mismatch')
        if m['static_edges']!=len(edges) or m['static_cut_edges']!=sum(forced[a]!=forced[b] for a,b in edges):
            raise ValueError('partition policy static edge metrics mismatch')
    rows=m['profile_edges']; seen=set(); total=cut=0
    for edge in rows:
        a,b,w=edge['caller'],edge['callee'],edge['weight']
        if a not in forced or b not in forced or (a,b) in seen or type(w) is not int or w<=0 or edge['local'] is not (forced[a]==forced[b]):
            raise ValueError('partition policy profile mismatch')
        if prepared is not None and (a,b) not in edges:
            raise ValueError('partition policy profile edge not in static graph')
        seen.add((a,b));total+=w;cut+=w if not edge['local'] else 0
    if (r['strategy']=='profile')!=bool(rows) or (total,cut)!=(m['profile_weight_total'],m['profile_weight_cut']):
        raise ValueError('partition policy profile metrics mismatch')
