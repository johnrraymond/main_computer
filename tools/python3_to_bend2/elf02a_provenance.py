"""Read-only provenance refinements for ELF02. No emitter/runtime changes."""
from __future__ import annotations
import bisect
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import re
import subprocess
import tempfile

from . import elf01_accounting as e

MARKER = re.compile(rb'(?m)^#[ \t]+(\d+)[ \t]+"((?:[^"\\]|\\.)*)"[^\n]*$')
SUFFIX = re.compile(r'_(?:c|k)\d+$')


def preprocessed_definitions(cc, directory, names, assets, scanner, *, timeout=180):
    """Preprocess the actual translation unit with its recorded compiler flags.
    Only active branches are scanned. Line markers are compiler-provided source
    witnesses; hashes/sizes describe the expanded definition, not raw source.
    No code generation and no writes into retained build inputs.
    """
    directory=directory.resolve()
    allowed={str((directory/n).resolve()):n for n in ('program.c',*assets)}
    with tempfile.TemporaryDirectory(prefix='elf02a-cpp-') as td:
        f=Path(td)/'preprocessed.c'
        command=[str(cc),'-std=c11','-O0','-fno-lto','-E','program.c']
        with f.open('wb') as stream:
            p=subprocess.run(command,cwd=directory,stdout=stream,stderr=subprocess.PIPE,timeout=timeout)
        e.require(p.returncode==0,'C preprocessing failed: '+p.stderr.decode('utf8','replace')[-4000:])
        data=f.read_bytes();markers=[];line=1;last=0
        for m in MARKER.finditer(data):
            line+=data.count(b'\n',last,m.start());last=m.start()
            raw=m[2].decode('utf8','surrogateescape')
            source=Path(raw)
            if not source.is_absolute():source=directory/source
            # No attribution to unverified system headers or pseudo-files.
            name=allowed.get(str(source.resolve())) if not raw.startswith('<') else None
            markers.append((line+1,int(m[1]),name))
        # Retain physical newline positions, remove only actual linemarkers.
        f.write_bytes(MARKER.sub(lambda m:b' '*len(m[0]),data))
        defs=scanner(f,names);starts=[r[0] for r in markers]
        def locate(n):
            i=bisect.bisect_right(starts,n)-1
            if i<0:return None,None
            start,src,name=markers[i];return name,src+n-start
        found=defaultdict(list);unknown=0
        for n,items in defs.items():
            for r in items:
                file,line=locate(r['line']);endfile,endline=locate(r['end_line'])
                if not file or file!=endfile or endline<line:unknown+=1;continue
                found[n].append(dict(r,file=file,line=line,end_line=endline,
                    definition_scope='PREPROCESSED_DEFINITION_LEXICAL',expanded_line=r['line'],expanded_end_line=r['end_line']))
        return found,dict(preprocessed_bytes=len(data),line_markers=len(markers),unmapped_definitions=unknown,
                          active_definition_names=len(found),command=command)


def exact_bend_witness(name,index):
    """Exact generated spelling, including WL_FID prefix and case/continuation
    suffix. Collisions remain unresolved; no numeric-ID inference."""
    choices={name}
    if name.startswith('WL_FID_'):choices.add(name[len('WL_FID_'):])
    choices|={SUFFIX.sub('',n) for n in tuple(choices)}
    candidates=set().union(*(index.get(n,set()) for n in choices))
    return candidates


def root_reachability(original):
    """All SOG helper kinds, not just f/loop. Does not cross SOF calls.
    Reachability is not exclusive emission ownership."""
    return e.helper_owners(original,[n for n in original if n.startswith('SOF.')])


def retention(source, parts, out):
    """Reconstruct the actual complete-body planner's closure, with a witness
    edge for every retained original declaration. No graph optimization.
    The imported planner graph includes conservative text/comment edges;
    those are reported as such, not as proof of dynamic execution.
    """
    from . import b03v_native_bakeoff as bake
    from .b03v6_partition import METHOD
    _,blocks=bake.parse(source.read_text(encoding='utf8'));g=bake.graph(blocks)
    for n,ds in g.items():
        if 'main' in ds and not any(t[0]=='main' for t in bake.TOK.finditer(blocks[n])):ds.discard('main')
    roots={n for n in blocks if METHOD.fullmatch(n)}
    cut={n:set() if n in roots else ds for n,ds in g.items()}
    base={n for n,b in blocks.items() if b.startswith('type ') or 'import "./' in b}
    entry={n for n in blocks if not n.startswith(('SOG.','SOF.'))}|{'main'}|base
    closures={n:bake.closure(cut,g[n]|{n}) for n in roots}
    entry_keep=bake.closure(cut,entry)
    reached=entry_keep.union(*closures.values())
    orphan=set(blocks)-reached
    entry_keep|=bake.closure(cut,orphan)
    assigned={n:i for i,(_,p) in parts.items() for n in p['owned']}
    e.require(set(assigned)==roots and sum(len(p['owned']) for _,p in parts.values())==len(roots),'Root assignment mismatch')
    f,w=e.tsv(out/'partition_retention.tsv',['partition','declaration','manifest_role','reason','seed','predecessor','path_edges','witness_status'])
    per=[];copies=Counter();reasons=Counter();mismatch=0
    with f:
        for i,(_,p) in sorted(parts.items()):
            owned=set(p['owned']);bodies=set(p['bodies']);imports=set(p['imports'])
            expected=set(entry_keep if i==0 else base)
            for n in owned:expected.update(closures[n])
            expected_bodies={n for n in expected if n not in roots or assigned[n]==i}|owned
            expected_imports=(expected&roots)-owned
            # Multi-source witness traversal, never expand a foreign SOF body.
            witness={};q=deque()
            def seed(n,reason):
                if n not in witness:witness[n]=(reason,n,'',0);q.append(n)
            for n in sorted(base if i else base|entry):seed(n,'mandatory_base' if n in base else 'entry_runtime')
            for n in sorted(owned):seed(n,'owned_root')
            if i==0:
                for n in sorted(orphan):seed(n,'unreachable_preservation')
            while q:
                n=q.popleft();reason,start,_,depth=witness[n]
                for dep in sorted(g[n] if n in owned else cut[n]):
                    if dep not in witness:witness[dep]=(reason,start,n,depth+1);q.append(dep)
            missing=(expected_bodies-bodies)|(expected_imports-imports)
            extra=(bodies-expected_bodies)|(imports-expected_imports)
            mismatch+=len(missing)+len(extra);pc=Counter()
            for n in sorted(bodies|imports|missing):
                role='body' if n in bodies else 'import' if n in imports else 'missing'
                reason,start,parent,depth=witness.get(n,('unexplained','','',0))
                ok=n not in missing|extra and n in witness
                if role=='body':copies[n]+=1;reasons[reason]+=1;pc[reason]+=1
                w.writerow([f'part{i:03}',n,role,reason,start,parent,depth,'MATCH' if ok else 'MISMATCH'])
            per.append(dict(partition=f'part{i:03}',expected_bodies=len(expected_bodies),manifest_bodies=len(bodies),expected_imports=len(expected_imports),manifest_imports=len(imports),missing=sorted(missing),extra=sorted(extra),body_reasons=dict(pc)))
    return dict(status='EXACT_MANIFEST_CLOSURE_REPLAY' if mismatch==0 else 'CLOSURE_MISMATCH',mismatched_declarations=mismatch,original_declarations=len(blocks),original_unreachable_preserved=len(orphan),body_instances=sum(copies.values()),additional_body_instances=sum(max(0,c-1) for c in copies.values()),body_reasons=dict(reasons),partitions=per,scope='Planner graph retention witnesses; conservative textual dependency graph, not semantic liveness or removability.')
