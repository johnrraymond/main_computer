"""Deterministic source-complexity sizing, not a native memory prediction.

Keep the V6 ABI/ownership verifier authoritative. Pins reserve exact owners;
pack remaining function closures into separate bins (never entry or pinned
bins). Record irreducible entry/pin/singleton costs instead of pretending that
an advisory weight threshold is a native resource certificate.
"""
from __future__ import annotations

import hashlib
import json
import re
from . import b03v6_partition as part
from . import partition_affinity as affinity
from . import b03v_native_bakeoff as bake
from .docker_guest import atomic_json

# Deliberately source-only features, calibrated by future native measurements.
# 1 per declaration + 1 per 256 bytes + 1 per match arm + 1 per IO bind.
# Byte count includes literals; branch/bind counts use generated line syntax.
WEIGHT_POLICY = 'declaration-byte-branch-bind-v1'
TARGET_COST = 2000
TARGET_DECLARATIONS = 600
# Helpers meeting the mailbox boundary ABI and cloned into at least this many
# method closures are promoted to owned roots instead of cloned per part.
PROMOTE_MIN_PARTS = 5
# Dispatcher generation is a linear choose-chain over owned roots; hundreds of
# promoted owners in one part blow up Bend-to-C term memory despite few bodies.
MAX_OWNERS_PER_PART = 32
# Large Bool+String continuation helpers are closure-splitting seams: Bool is
# encoded as String across the mailbox so an indivisible chain can split.
# Below these sizes cloning beats promoting: a promoted helper costs a
# mailbox hop per call, and SLH init made tens of thousands of hops at
# ~62/s. Measured on SLH emission: cloning promoted helpers under 192
# bytes and seams under 768 cut cross-part callsites 124822 -> 15705 and
# parts 797 -> 370, max part body bytes 520KB -> 705KB (962KB compiled
# under the 12 GiB guard earlier).
SEAM_MIN_BYTES = 768
CLONE_MAX_BYTES = 192
BRANCH = re.compile(r'^\s*case\s', re.M)
BIND = re.compile(r'^\s*\+?[A-Za-z_]\w*\s*:[^\n]*<-', re.M)


def cost(body):
    return 1 + (len(body.encode('utf8')) + 255)//256 + len(BRANCH.findall(body)) + len(BIND.findall(body))


def promoted_helpers(source):
    _, blocks = bake.parse(source)
    graph = bake.graph(blocks)
    for n, deps in graph.items():
        if 'main' in deps and not any(t[0]=='main' for t in bake.TOK.finditer(blocks[n])):
            deps.discard('main')
    baseline, _ = affinity.inventory_from_graph(blocks, graph)
    sharing = {}
    for closure in baseline.values():
        for n in closure:
            sharing[n] = sharing.get(n, 0) + 1
    promoted = set()
    for n, count in sharing.items():
        if count < PROMOTE_MIN_PARTS or part.METHOD.fullmatch(n):
            continue
        if len(blocks[n].encode('utf8')) < CLONE_MAX_BYTES:
            continue
        if re.search(r'IO\.spawn|SOAsync\.poll|Chan\.', blocks[n]):
            continue
        try:
            part.spec(n, blocks[n], 0)
        except ValueError:
            continue
        promoted.add(n)
    for n, b in blocks.items():
        if n in promoted or part.METHOD.fullmatch(n):
            continue
        if b.splitlines()[0].count(':') < 6:
            continue
        if len(b.encode('utf8')) < SEAM_MIN_BYTES:
            continue
        if re.search(r'IO\.spawn|SOAsync\.poll|Chan\.', b):
            continue
        try:
            part.seam_spec(n, b, 0)
        except ValueError:
            continue
        promoted.add(n)
    return promoted


def assign(source, pins=None, *, target_cost=TARGET_COST, target_decls=TARGET_DECLARATIONS):
    if type(target_cost) is not int or target_cost < 1 or type(target_decls) is not int or target_decls < 1:
        raise ValueError('invalid SID03 sizing target')
    pins = dict(pins or {})
    _, blocks = bake.parse(source)
    graph = bake.graph(blocks)
    for n, deps in graph.items():
        if 'main' in deps and not any(t[0]=='main' for t in bake.TOK.finditer(blocks[n])):
            deps.discard('main')
    closures, _ = affinity.inventory_from_graph(blocks, graph, promoted_helpers(source))
    if not set(pins) <= closures.keys() or any(type(i) is not int or i < 0 for i in pins.values()):
        raise ValueError('invalid SID03 pinned boundary')
    reserved = set(pins.values()) - {0}
    if reserved != set(range(1, max(reserved, default=0)+1)):
        raise ValueError('SID03 pinned workers must be contiguous')
    weights = {n:cost(b) for n,b in blocks.items()}
    # Closure inventory includes shared runtime types and native declarations.
    # Imports are conservatively charged their original declaration cost.
    def total(c): return sum(weights[n] for n in c)
    sizes = {n:(total(c), len(c)) for n,c in closures.items()}
    bins = []
    assignment = dict(pins)
    offset = max(reserved, default=0)+1
    for n in sorted(closures.keys()-pins.keys(), key=lambda n:(-sizes[n][0],-sizes[n][1],n)):
        c=closures[n]; w,k=sizes[n]
        candidates=[]
        if w<=target_cost and k<=target_decls:
            for i,(keep,used,owners) in enumerate(bins):
                if owners>=MAX_OWNERS_PER_PART: continue
                if used>target_cost or len(keep)>target_decls: continue
                if max(len(keep),k)>target_decls: continue
                delta=c-keep
                if len(keep)+len(delta)>target_decls: continue
                new_cost=used+total(delta)
                if new_cost<=target_cost:
                    candidates.append((new_cost,len(keep)+len(delta),i))
        if candidates:
            new_cost,_,i=min(candidates)
            bins[i][0].update(c);bins[i][1]=new_cost;bins[i][2]+=1
        else:
            i=len(bins);bins.append([set(c),w,1])
        assignment[n]=offset+i
    if set(assignment)!=set(closures) or any(assignment[n]!=i for n,i in pins.items()):
        raise ValueError('SID03 sizing lost an owner or pin')
    return assignment


def verify_sizing(folder, source, manifest, pins=None, *, target_cost=TARGET_COST, target_decls=TARGET_DECLARATIONS, assignment=None):
    pins=dict(pins or {})
    if assignment is None:
        assignment=assign(source,pins,target_cost=target_cost,target_decls=target_decls)
    if {n:s['owner'] for n,s in manifest['specs'].items()} != assignment:
        raise ValueError('SID03 sizing assignment drift')
    _,blocks=bake.parse(source)
    weights={n:cost(b) for n,b in blocks.items()}
    pinned=set(pins.values())
    rows=[]
    for p in manifest['parts']:
        i=p['id']; names=set(p['bodies'])|set(p['imports']); original=sum(weights[n] for n in names)
        code=(folder/f'part{i:03}'/'program.bend').read_bytes()
        if hashlib.sha256(code).hexdigest()!=p['source_sha256']:
            raise ValueError('SID03 sizing source drift')
        _,generated=bake.parse(code.decode('utf8'))
        if len(generated)!=p['generated_declarations']:
            raise ValueError('SID03 sizing count drift')
        oversize=original>target_cost or len(names)>target_decls
        reason=None
        if oversize:
            if i==0:reason='fixed-entry-closure'
            elif i in pinned:reason='required-pinned-group'
            elif len(p['owned'])==1:reason='indivisible-function-closure'
            else:raise ValueError('SID03 multi-owner bin exceeds source sizing target')
        rows.append({'id':i,'owners':len(p['owned']),'original_closure_cost':original,
                     'original_closure_declarations':len(names),'generated_cost':sum(cost(b) for b in generated.values()),
                     'generated_declarations':len(generated),'generated_bytes':len(code),
                     'oversize_reason':reason})
    return {'schema':'py2bend.sid03-sizing.v1','policy':WEIGHT_POLICY,'source_sha256':part.sha(source),
            'target_cost':target_cost,'target_declarations':target_decls,'pinned_owners':pins,
            'assignment_sha256':part.sha(json.dumps(assignment,sort_keys=True,separators=(',',':'))),
            'parts':rows,'max_generated_cost':max(r['generated_cost'] for r in rows),
            'max_generated_declarations':max(r['generated_declarations'] for r in rows),
            'oversize_parts':sum(r['oversize_reason'] is not None for r in rows),
            'scope':'STATIC_SOURCE_HEURISTIC_NOT_MEASURED_NATIVE_MEMORY'}


def plan_files(folder, source, pins=None, *, target_cost=TARGET_COST,target_decls=TARGET_DECLARATIONS):
    from . import b03v6_blocker_smoke as v6
    assignment=assign(source,pins,target_cost=target_cost,target_decls=target_decls)
    manifest=v6.plan_files(folder,source,forced=assignment,max_decls=target_decls,promoted=promoted_helpers(source))
    v6.verify_plan(folder,source,manifest)
    receipt=verify_sizing(folder,source,manifest,pins,target_cost=target_cost,target_decls=target_decls,assignment=assignment)
    atomic_json(folder/'sid03-sizing.json',receipt)
    print('SID03 SIZING',json.dumps({k:v for k,v in receipt.items() if k not in ('parts','pinned_owners')}),flush=True)
    return manifest
