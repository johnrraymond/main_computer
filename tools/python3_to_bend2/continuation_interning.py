"""Conservative structural sharing of compiler-generated Bend continuations.

Run on ordered, GC-instrumented output. No call is evaluated or removed;
only identical definitions (modulo locally bound fresh names and previously
interned callees) share a definition. Named ABI, loop and unsafe definitions
are never candidates. Not a proof of native semantic equivalence.
"""
from __future__ import annotations
import re
from .declaration_order import _HEADER, reorder_bend_declarations

_HELPER = re.compile(r'SOG\.f[0-9]+\Z')
_FRESH = re.compile(r'[a-z][A-Za-z_]*[0-9]+\Z')
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\#[^\n]*|(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*')
_HANDLE = re.compile(r'(?<![\w.])SOG\.f[0-9]+(?![\w.])')
_PARAM = re.compile(r'(?:^|,\s*)\+?([A-Za-z_]\w*)\s*:')
_BIND = re.compile(r'(?m)^( +)\+?([A-Za-z_]\w*)\s*:[^\n]*?<-')


def _key(name, block, aliases):
    """Canonicalize only unambiguously local binders; preserve all types,
    ownership annotations, literal bytes, branch order and effect calls."""
    head, _, body = block.partition('\n')
    params = head[head.index('(')+1:head.index(') ->')]
    locals_ = {m[1] for m in _PARAM.finditer(params) if _FRESH.fullmatch(m[1])}
    binds = {}; ambiguous = set()
    for m in _BIND.finditer(body):
        v = m[2]
        if not _FRESH.fullmatch(v): continue
        if v in binds or v in locals_: ambiguous.add(v)
        binds[v] = m
    offset = 0; line_ranges = []
    for line in body.splitlines(keepends=True):
        line_ranges.append((offset, len(line)-len(line.lstrip(' ')), line))
        offset += len(line)
    occurrences = {}
    for m in _TOKEN.finditer(body):
        if _FRESH.fullmatch(m[0]): occurrences.setdefault(m[0], []).append(m.start())
    for v, m in binds.items():
        if v in ambiguous: continue
        line_end = body.find('\n', m.end())
        if line_end < 0: line_end = len(body)
        end = len(body)
        for start, indent, line in line_ranges:
            if start > line_end and line.strip() and indent < len(m[1]):
                end = start; break
        if all(p == m.start(2) or line_end < p < end for p in occurrences.get(v, ())):
            locals_.add(v)
    # Do not rename names appearing in a pattern binding or ambiguous scope.
    for _, _, line in line_ranges:
        if line.lstrip().startswith('case '):
            locals_.difference_update(t[0] for t in _TOKEN.finditer(line))
    locals_.difference_update(ambiguous)
    mapping = {}
    def canon(m):
        token=m[0]
        if token in locals_:
            return '\x00L'+str(mapping.setdefault(token,len(mapping)))+'\x00'
        return aliases.get(token,token)
    return _TOKEN.sub(canon,block.replace('def '+name+'(', 'def \x00SELF\x00(',1))


def intern(source: str) -> tuple[str,dict]:
    """Return shared code and an auditable source-structure receipt."""
    if '\x00' in source: raise ValueError('unexpected NUL in emitted Bend')
    matches=list(_HEADER.finditer(source))
    if not matches: raise ValueError('no emitted declarations')
    blocks={}
    for i,m in enumerate(matches):
        n=m[2] or m[3]
        if n in blocks: raise ValueError('duplicate declaration '+n)
        blocks[n]=source[m.start():matches[i+1].start() if i+1<len(matches) else len(source)].strip()
    stats={'declarations_before':len(blocks),'bytes_before':len(source.encode()),'removed_helpers':0,
           'declarations_after':len(blocks),'bytes_after':len(source.encode()),'alias_body_checks':0,
           'scope':'ORDERED_GC_PRESERVING_STRUCTURAL_SHARING_NOT_NATIVE_CERTIFICATION'}
    candidates={n for n,b in blocks.items() if _HELPER.fullmatch(n) and b.startswith('def ')}
    # Preserve any helper named in non-code text. Never rewrite strings/comments.
    pinned=set()
    for m in _TOKEN.finditer(source):
        t=m[0]
        if t.startswith(('"','#')): pinned.update(_HANDLE.findall(t))
    aliases={}; seen={}; processed=set()
    for n,b in blocks.items():
        if n not in candidates: continue
        if n in pinned: processed.add(n); continue
        _,_,body=b.partition('\n')
        refs={m[0] for m in _TOKEN.finditer(body) if _HELPER.fullmatch(m[0])}
        # Only share acyclic backward-resolved generated continuations.
        if n in refs or ((refs & candidates) - processed):
            processed.add(n); continue
        k=_key(n,b,aliases)
        representative=seen.setdefault(k,n)
        if representative!=n: aliases[n]=representative
        processed.add(n)
    if not aliases:return source,stats
    # Validate every alias under the final substitution map before deletion.
    for n,r in aliases.items():
        if r in aliases or _key(n,blocks[n],aliases)!=_key(r,blocks[r],aliases):
            raise ValueError('invalid continuation alias '+n+' -> '+r)
    def rewrite(b):return _TOKEN.sub(lambda m:aliases.get(m[0],m[0]),b)
    prefix=source[:matches[0].start()].rstrip()
    kept={n:rewrite(b) for n,b in blocks.items() if n not in aliases}
    result=prefix+'\n\n'+'\n\n'.join(kept.values())+'\n'
    dangling={m[0] for m in _TOKEN.finditer(result) if _HELPER.fullmatch(m[0]) and m[0] not in kept}
    if dangling:raise ValueError('dangling generated helpers: '+str(sorted(dangling)[:10]))
    result=reorder_bend_declarations(result)
    stats.update(removed_helpers=len(aliases),declarations_after=len(kept),bytes_after=len(result.encode()),
                 alias_body_checks=len(aliases),pinned_helpers=len(pinned & candidates))
    return result,stats
