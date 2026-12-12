"""Read-only exact ELF file accounting for an operationally accepted B03V6 SLH.
No Bend emission, C compilation, service execution, or promotion. A diagnostic
relink of verified retained objects supplies input-section ownership ONLY if
its output hash equals the admitted ELF. Source identity is not DWARF.
"""
from __future__ import annotations

import argparse
import ast
import bisect
from collections import Counter, defaultdict
import csv
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
SHA = re.compile(r'[0-9a-f]{64}\Z')
DECL = re.compile(r'(?m)^(?:@unsafe )?(?:def ([\w.]+)\(|type ([\w.]+) is Data:)')
BEND_TOK = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\#[^\n]*|(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*''')
LABEL = re.compile(r'(?<![A-Za-z0-9])(?:SOF[._$]+f[0-9a-f]{20}|SOG[._$]+(?:f|loop)[0-9]+)(?![A-Za-z0-9])')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, row):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(row, indent=2, sort_keys=True) + '\n', encoding='utf8')
    tmp.replace(path)


def resolve(root, name):
    # Docker receipt paths use /workspace even when read from Windows.
    name = str(name).replace('\\', '/')
    if name.startswith('/workspace/'):
        name = name[len('/workspace/'):]
    p = (root / name).resolve()
    require(p.is_relative_to(root.resolve()), 'Path outside repository: ' + name)
    return p


def verify(path, sha, size=None):
    require(isinstance(sha, str) and SHA.fullmatch(sha), 'Invalid recorded hash')
    require(path.is_file() and (size is None or path.stat().st_size == size) and digest(path) == sha,
            'Retained artifact missing or changed: ' + str(path))
    return path


def record(root, row):
    return verify(resolve(root, row['path']), row['sha256'], row['size'])


class ELF:
    """Small bounded reader for the actual Linux x86-64 little-endian ELF ABI."""
    def __init__(self, path):
        self.path = path
        self.size = path.stat().st_size
        with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            require(m[:7] == b'\x7fELF\x02\x01\x01', 'Expected ELF64 little-endian')
            h = struct.unpack_from('<16sHHIQQQIHHHHHH', m)
            self.kind = h[1]
            require(h[2] == 62 and self.kind in (1, 2, 3), 'Expected x86-64 ELF object/executable')
            phoff, shoff, ehsize, phentsize, phnum, shentsize, shnum, shstr = h[5], h[6], *h[8:14]
            require(ehsize == 64 and shentsize == 64 and shoff + 64 <= self.size, 'Invalid ELF header')
            zero = struct.unpack_from('<IIQQQQIIQQ', m, shoff)
            shnum = shnum or zero[5]
            shstr = zero[6] if shstr == 0xffff else shstr
            phnum = zero[7] if phnum == 0xffff else phnum
            require(shoff + shnum * 64 <= self.size and shstr < shnum, 'Invalid section table')
            require(not phnum or (phentsize == 56 and phoff + phnum * phentsize <= self.size), 'Invalid program table')
            self.headers = [(0, ehsize, 'ELF header'), (shoff, shoff+shnum*64, 'section header table')]
            if phnum:
                self.headers.append((phoff, phoff+phnum*phentsize, 'program header table'))
            raw = [struct.unpack_from('<IIQQQQIIQQ', m, shoff+i*64) for i in range(shnum)]
            def string(section, offset):
                start, length = section[4:6]
                require(offset < length and start+length <= self.size, 'Invalid ELF string offset')
                end = m.find(b'\0', start+offset, start+length)
                require(end >= 0, 'Unterminated ELF string')
                return m[start+offset:end].decode('utf8', 'replace')
            self.sections = []
            for i, s in enumerate(raw):
                name = string(raw[shstr], s[0]) if i else ''
                sec = dict(index=i, name=name, type=s[1], flags=s[2], address=s[3], offset=s[4], size=s[5], link=s[6], entsize=s[9])
                if i and s[1] != 8:
                    require(s[4]+s[5] <= self.size, 'Section outside ELF: '+name)
                self.sections.append(sec)
            self.symbols = []
            # Prefer the full symbol table; dynsym is only a partial fallback.
            tables = [s for s in self.sections if s['type'] == 2] or [s for s in self.sections if s['type'] == 11]
            self.symbol_table = 'symtab' if tables and tables[0]['type'] == 2 else 'dynsym' if tables else 'missing'
            for t in tables:
                require(t['entsize'] == 24 and t['size'] % 24 == 0 and t['link'] < shnum, 'Invalid symbol table')
                for pos in range(t['offset'], t['offset']+t['size'], 24):
                    n, info, other, idx, val, length = struct.unpack_from('<IBBHQQ', m, pos)
                    if not n or not length or not (0 < idx < shnum) or info & 15 in (3, 4):
                        continue
                    s = self.sections[idx]
                    if s['type'] == 8 or not s['flags'] & 2:
                        continue
                    relative = val if self.kind == 1 else val-s['address']
                    if relative < 0 or relative+length > s['size']:
                        continue
                    self.symbols.append(dict(name=string(raw[t['link']], n), section=idx, offset=s['offset']+relative, relative=relative, address=val, size=length, type=info&15))


def sweep(start, end, intervals):
    """Yield disjoint half-open intervals; overlaps are explicit, never double counted."""
    events = defaultdict(lambda: [[], []])
    events[start]; events[end]
    for a,b,key in intervals:
        require(start <= a <= b <= end, 'Out-of-domain interval')
        if a < b:
            events[a][1].append(key); events[b][0].append(key)
    active = Counter(); prev = start
    for at,(remove,add) in sorted(events.items()):
        if at > prev:
            yield prev, at, tuple(sorted(active))
        for k in remove:
            active[k] -= 1
            if not active[k]: del active[k]
        active.update(add); prev = at
    require(not active, 'Unbalanced interval sweep')


def file_ranges(elf):
    spans = list(elf.headers)
    spans += [(s['offset'],s['offset']+s['size'],f"section:{s['index']}:{s['name']}") for s in elf.sections if s['index'] and s['type'] != 8 and s['size']]
    for a,b,owners in sweep(0,elf.size,spans):
        yield a,b,'uncovered_file_bytes' if not owners else 'overlapping_layout' if len(owners)>1 else owners[0],';'.join(owners)


def tsv(path, headers):
    f = path.open('w', encoding='utf8', newline='')
    w = csv.writer(f, delimiter='\t', lineterminator='\n')
    w.writerow(headers)
    return f,w


def accept(root, path, expected):
    a = read(path)
    require(a.get('schema') == 'mc.native-managed.local-candidate-acceptance.v1' and a.get('status') == 'LOCAL_CANDIDATE_REQUESTED_GATES_PASS' and a.get('lane') == 'combined' and not a.get('diagnostic_profile'), 'Normal combined acceptance required')
    g = a['gates']['combined']['guest']
    required = {'NATIVE_PAIR_OPAQUE_HTTP','SLH_CONCURRENT_HTTP','SLH_CROSS_HUB_MSK','SLH_FDB_RESTART_PERSISTENCE','SLH_HUB_RESTART_PERSISTENCE','SLH_NATIVE_START','SLH_REAL_FDB','SLH_WORKER_SESSION'}
    require(set(g['gates']) == required and all(x['status']=='PASS' for x in g['gates'].values()), 'Eight normal gates required')
    require(a['gates']['combined']['status']=='PASS' and g['executable_sha256']['slh']==expected and a['assets']['slh-linux-x86_64'][1]==expected and a['artifact_provenance']['slh_sha256']==expected, 'Acceptance ELF identity mismatch')
    evidence = {k:record(root,v) for k,v in a['full_build_evidence'].items()}
    record(root,a['candidate_build']); record(root,a['compiler_receipt'])
    require(a['artifact_provenance']['full_build_report_sha256']==a['full_build_evidence']['full_report']['sha256'], 'Acceptance build evidence mismatch')
    full = read(evidence['full_report']); binary = full['stages']['FULL_BINARY']
    require(binary['status']=='COMPLETE_ELF_BUILT_NOT_CERTIFIED' and binary['linked']['sha256']==expected, 'Full build ELF mismatch')
    elf = verify(resolve(root,binary['linked']['file']),expected,binary['linked']['bytes'])
    folder = evidence['partition_manifest'].parent
    require(elf==folder/'linked.bin', 'ELF not from retained partition manifest')
    manifest = read(evidence['partition_manifest'])
    require(manifest['schema']=='py2bend.b03v6-partitions.v2' and manifest['source_sha256']==digest(evidence['bend_source']), 'Manifest/source mismatch')
    require(full['stages']['FULL_CLOSURE']['manifest_sha256']==digest(evidence['partition_manifest']) and set(binary['parts'])=={str(p['id']) for p in manifest['parts']}, 'Build/manifest partition mismatch')
    return a,evidence,binary,manifest,elf


def declarations(path):
    text = path.read_text(encoding='utf8')
    matches = list(DECL.finditer(text)); rows = {}
    # Single forward line counter, not quadratic line counts.
    line = 1; last = 0
    for i,m in enumerate(matches):
        line += text.count('\n',last,m.start()); last=m.start()
        stop = matches[i+1].start() if i+1<len(matches) else len(text)
        block = text[m.start():stop]
        n = m[1] or m[2]
        require(n not in rows, 'Duplicate Bend declaration: '+n)
        rows[n] = dict(line=line,end_line=line+block.rstrip().count('\n'),bytes=len(block.encode()),body_sha256=hashlib.sha256(block.strip().encode()).hexdigest(),references={t[0] for t in BEND_TOK.finditer(block) if LABEL.fullmatch(t[0])}-{n})
    return rows


def python_roots(root, source_hashes):
    """Reconstruct only exact hashed module/function identities from original AST.
    Synthetic adapters, transformed callbacks, and missing source remain unknown.
    No claim of statement/instruction debug-line correspondence.
    """
    found = defaultdict(list); gaps=[]
    for rel,sha in sorted(source_hashes.items()):
        p=resolve(root,rel)
        if not p.is_file() or digest(p)!=sha:
            gaps.append(rel); continue
        module=rel.replace('\\','/').removesuffix('.py').replace('/','.').removesuffix('.__init__')
        tree=ast.parse(p.read_text(encoding='utf-8-sig'),filename=rel)
        def emit(name,node):
            label='SOF.f'+hashlib.sha256((module+':'+name).encode()).hexdigest()[:20]
            found[label].append(dict(file=rel,identity=module+':'+name,line=getattr(node,'lineno',1),end_line=getattr(node,'end_lineno',None),source_sha256=sha))
        emit('@init',tree)
        def visit(fn,name,key=None):
            emit(key or name,fn)
            # Match compiler callback spelling; traverse only direct lexical body.
            todo=list(fn.body)
            while todo:
                n=todo.pop()
                if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    sub=name+'.@callback:'+n.name
                    visit(n,sub,sub+':'+str(n.lineno)+':'+str(n.col_offset))
                elif not isinstance(n,(ast.ClassDef,ast.Lambda)):
                    todo.extend(ast.iter_child_nodes(n))
        for n in tree.body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)): visit(n,n.name)
            elif isinstance(n,ast.ClassDef):
                for f in n.body:
                    if not isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)): continue
                    decorators={ast.unparse(d) for d in f.decorator_list}
                    prefix='@classmethod:' if 'classmethod' in decorators else '@property:' if 'property' in decorators else ''
                    visit(f,n.name+'.'+prefix+f.name)
    return found,gaps


def helper_owners(decls, roots):
    # Traverse only compiler continuations; never claim ownership through a
    # call to another source function or generic runtime declaration.
    owners=defaultdict(set)
    for root in roots:
        todo=[root]; seen=set()
        while todo:
            n=todo.pop()
            if n in seen or n not in decls:continue
            seen.add(n);owners[n].add(root)
            todo.extend(x for x in decls[n]['references'] if x.startswith('SOG.'))
    return owners


def inventory(root,folder,manifest,binary,out):
    parts={}; gaps=[]; expected={}
    f,w=tsv(out/'partitions.tsv',['partition','object_bytes','bend_bytes','c_bytes','owned_roots','body_declarations','import_wrappers','verified'])
    with f:
        for p in manifest['parts']:
            i=p['id']; d=folder/f'part{i:03}'; r=binary['parts'][str(i)]
            require(r['status']=='PASS' and r['recipe']['source_sha256']==p['source_sha256'] and r['recipe']['asset_sha256']==p['asset_sha256'], 'Object recipe mismatch')
            expected[d/'part.o']=r['object']['sha256']
            records={'part.o':r['object']['sha256'],'program.c':r['c_sha256'],'program.bend':p['source_sha256'],**p['asset_sha256']}
            missing=[]
            for n,h in records.items():
                q=d/n
                if not q.is_file():missing.append(n);continue
                verify(q,h,r['object']['bytes'] if n=='part.o' else None)
            gaps.extend(str(d/n) for n in missing)
            sizes=[(d/n).stat().st_size if (d/n).is_file() else 0 for n in ('part.o','program.bend','program.c')]
            w.writerow([i,*sizes,len(p['owned']),len(p['bodies']),len(p['imports']),not missing]);parts[i]=(d,p)
    expected[folder/'driver.o']=binary['driver_object']['sha256']
    for name,sha in [('driver.o',binary['driver_object']['sha256']),('driver.c',manifest['driver_sha256']),('b03v6_parts.h',manifest['header_sha256'])]:
        q=folder/name
        if q.is_file():verify(q,sha)
        else:gaps.append(str(q))
    return parts,expected,gaps


MAP_INPUT = re.compile(r'^\s+(\.[^\s]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(.+?)\s*$')
MAP_WRAP = re.compile(r'^\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(.+?)\s*$')
MAP_FILL = re.compile(r'^\s+\*fill\*\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)(?:\s|$)')


def parse_map(path,elf,folder,known):
    """GNU ld input rows, restricted to the final output-section name and bounds."""
    alloc={s['name']:s for s in elf.sections if s['index'] and s['flags']&2 and s['type']!=8 and s['size']}
    rows=defaultdict(list); output=None; pending=None; started=False
    with path.open(encoding='utf8',errors='replace') as f:
        for line in f:
            if 'Linker script and memory map' in line:started=True;continue
            if not started:continue
            if line and not line[0].isspace():
                output=alloc.get(line.split()[0]) if line.split() else None; pending=None
                continue
            if output is None:continue
            m=MAP_INPUT.match(line); fill=MAP_FILL.match(line); data=None
            if m:data=m.groups();pending=None
            elif fill:data=('*fill*',*fill.groups(),'<linker fill>');pending=None
            elif pending and (m:=MAP_WRAP.match(line)):data=(pending,*m.groups());pending=None
            else:
                t=line.strip();pending=t if re.fullmatch(r'\.[^\s]+',t) else None
            if not data:continue
            sec,addr,size,owner=data; addr=int(addr,16);size=int(size,16)
            if not size or not (output['address']<=addr and addr+size<=output['address']+output['size']):continue
            p=(folder/owner).resolve()
            if owner!='<linker fill>' and p not in known and not (owner.endswith('.o') or '.a(' in owner or owner.endswith('.so')):continue
            # Map input offsets into physical file offsets; do not confuse VMA with file offset.
            off=output['offset']+addr-output['address']
            tag=known.get(p,owner)
            rows[output['index']].append((off,off+size,tag,sec))
    return rows


def replay_link(folder,binary,expected,out,elf_sha,*,timeout=300):
    cmd=list(binary['stages']['ELF_LINK']['command']); require(len(cmd)>4 and cmd.count('-o')==1,'Unexpected link recipe')
    o=cmd.index('-o'); require(o==len(cmd)-2 and Path(cmd[o+1]).resolve()==folder/'linked.bin','Link output drift')
    require(set(Path(x).resolve() for x in cmd[1:o] if x.endswith('.o'))==set(expected),'Link object inventory mismatch')
    require(Path(cmd[0]).name=='clang-19' and cmd[1:o].count('-fno-lto')==1 and all(x in ('-fno-lto','-lpthread','-lm','-ldl') or x.endswith('.o') for x in cmd[1:o]), 'Unexpected link flags')
    require(all(p.is_file() for p in expected),'Retained object unavailable')
    for p,h in expected.items():verify(p,h)
    map_path=out/'link.map'; require(',' not in str(map_path),'Invalid map path')
    with tempfile.TemporaryDirectory(prefix='elf01-link-') as td:
        dest=Path(td)/'diagnostic.elf'; cmd[o+1]=str(dest);cmd.insert(o,'-Wl,-Map,'+str(map_path))
        with (out/'relink.stdout.log').open('wb') as stdout,(out/'relink.stderr.log').open('wb') as stderr:
            result=subprocess.run(cmd,cwd=folder,stdout=stdout,stderr=stderr,timeout=timeout,check=False)
        if result.returncode!=0 or not dest.is_file():return {'status':'LINK_FAILED','exit':result.returncode,'command':cmd}
        h=digest(dest)
        return {'status':'IDENTICAL' if h==elf_sha and map_path.is_file() else 'NOT_IDENTICAL','sha256':h,'bytes':dest.stat().st_size,'command':cmd}


def map_ledger(elf, rows, out):
    counts=Counter(); index={}
    f,w=tsv(out/'link_contributions.tsv',['section','file_start','file_end','bytes','owners','input_sections'])
    with f:
        for s in elf.sections:
            if not s['index'] or not s['flags']&2 or s['type']==8 or not s['size']:continue
            spans=rows.get(s['index'],[])
            segments=list(sweep(s['offset'],s['offset']+s['size'],[(a,b,(owner,sec)) for a,b,owner,sec in spans]))
            index[s['index']]=([a for a,_,_ in segments],segments)
            for a,b,owners in segments:
                names=sorted({x[0] for x in owners}); owner=names[0] if len(names)==1 else '<shared map range>' if names else '<unmapped allocated bytes>'
                counts[owner]+=b-a
                w.writerow([s['name'],a,b,b-a,owner,';'.join(f'{x}:{y}' for x,y in owners)])
    return counts,index


def one_segment(index, sym):
    entry=index.get(sym['section'])
    if not entry:return None
    starts,segments=entry; i=bisect.bisect_right(starts,sym['offset'])-1
    if i<0:return None
    a,b,owners=segments[i]
    if a<=sym['offset'] and sym['offset']+sym['size']<=b and len(owners)==1:return owners[0]
    return None


def lexical_c(path,names):
    """Exact C identifier witness, not a DWARF instruction mapping."""
    results={}; pattern=re.compile(r'(?<![\w$])([A-Za-z_$][\w$]*)\s*\(')
    with path.open(encoding='utf8',errors='replace') as f:
        for i,line in enumerate(f,1):
            for m in pattern.finditer(line):
                n=m[1]
                if n in names and n not in results:results[n]=i
    return results


def symbol_label(name,decls):
    found={x.group().replace('_','.').replace('$','.') for x in LABEL.finditer(name)}
    # Multiple mangled separators are accepted only for an exact declaration key.
    found={re.sub(r'\.+','.',x) for x in found}&decls.keys()
    return next(iter(found)) if len(found)==1 else ''


def source_and_symbols(root,out,elf,parts,original,root_matches,rows,index):
    roots=helper_owners(original,[n for n in original if n.startswith('SOF.')])
    # Linked symbols are indexed by physical offset and exact name/size. Object
    # attribution is accepted only if the retained object's symbol and map
    # relocation identify that exact linked range.
    final=defaultdict(list)
    for i,s in enumerate(elf.symbols):final[(s['offset'],s['size'],s['name'])].append(i)
    attrs={}; conflicts=set(); partition_decls=Counter(); declaration_copies=Counter()
    f,w=tsv(out/'bend_declarations.tsv',['partition','declaration','role','partition_line','partition_end_line','bend_bytes','original_line','original_end_line','original_body_sha256','source_root_candidates'])
    with f:
        for i,(d,p) in sorted(parts.items()):
            owned,bodies,imports=map(set,(p['owned'],p['bodies'],p['imports']))
            print('ELF01 SOURCE_PART',i,flush=True)
            tag=f'part{i:03}'; decls=declarations(d/'program.bend') if (d/'program.bend').is_file() else {}
            partition_decls.update(decls.keys())
            for n,dd in decls.items():
                orig='main' if n=='Link.original_main' else n; oo=original.get(orig,{})
                role='owned' if n in owned else 'import_wrapper' if n in imports else 'retained_body' if orig in bodies else 'generated_partition_support'
                declaration_copies[(n,role,dd['body_sha256'])]+=1
                w.writerow([i,n,role,dd['line'],dd['end_line'],dd['bytes'],oo.get('line',''),oo.get('end_line',''),oo.get('body_sha256',''),';'.join(sorted(roots.get(n,())))])
            if not (d/'part.o').is_file():continue
            obj=ELF(d/'part.o'); names={s['name'] for s in obj.symbols}; names.add('main')
            c_lines=lexical_c(d/'program.c',names) if (d/'program.c').is_file() else {}
            # Match the input section name only when unique within this object.
            sections=Counter(s['name'] for s in obj.sections)
            map_by_input=defaultdict(list)
            for spans in rows.values():
                for a,b,owner,sec in spans:
                    if owner==tag:map_by_input[sec].append((a,b))
            for sym in obj.symbols:
                sec=obj.sections[sym['section']]; spans=map_by_input[sec['name']]
                if sections[sec['name']]!=1 or len(spans)!=1:continue
                a,b=spans[0]
                # Mergeable data sections need not preserve byte offsets.
                if sec['flags']&0x10 or b-a!=sec['size']:continue
                off=a+sym['relative']; candidates=final.get((off,sym['size'],sym['name']),[])
                if len(candidates)!=1 or off+sym['size']>b:continue
                k=candidates[0]; owner=one_segment(index,elf.symbols[k])
                if owner!=(tag,sec['name']):continue
                n=symbol_label(sym['name'],decls); c_name='main' if sym['name']==f'b03v6_part{i}' else sym['name']
                refs=sorted(roots.get(n,())) if n else []
                # A remote import wrapper is not the local implementation.
                role='import_wrapper' if n in imports else 'body_or_helper' if n else 'unattributed_native_symbol'
                if role=='import_wrapper':refs=[]
                source=[x for r in refs for x in root_matches.get(r,[]) if len(root_matches[r])==1]
                info=dict(partition=tag,c_line=c_lines.get(c_name,''),bend=n,bend_line=decls.get(n,{}).get('line',''),role=role,root_labels=refs,python=source)
                if k in attrs:conflicts.add(k)
                attrs[k]=info
    for k in conflicts:attrs.pop(k,None)
    # File ranges count symbols once, even if aliases overlap. Report every
    # gap explicitly and distinguish unique/shared source candidates.
    f,w=tsv(out/'native_symbols.tsv',['symbol_index','symbol','section','file_start','file_end','bytes','vma','map_owner','verified_object_partition','c_identifier_first_line','bend_declaration_name_match','bend_line','role','source_root_candidates','python_source_candidates'])
    exact=Counter(); code_groups=defaultdict(list); by_section=defaultdict(list); root_bytes=Counter(); shared_bytes=Counter()
    with elf.path.open('rb') as bf, mmap.mmap(bf.fileno(),0,access=mmap.ACCESS_READ) as mm, f:
        for k,s in enumerate(elf.symbols):
            a=s['offset']; b=a+s['size']; sec=elf.sections[s['section']]; x=attrs.get(k,{})
            owner=one_segment(index,s); by_section[s['section']].append((a,b,k))
            w.writerow([k,s['name'],sec['name'],a,b,b-a,hex(s['address']),owner[0] if owner else '',x.get('partition',''),x.get('c_line',''),x.get('bend',''),x.get('bend_line',''),x.get('role',''),';'.join(x.get('root_labels',[])),json.dumps(x.get('python',[]),separators=(',',':'))])
            if x and s['type']==2 and sec['flags']&4 and b>a:
                h=hashlib.sha256(mm[a:b]).hexdigest();code_groups[(b-a,h)].append((x['partition'],a,s['name']))
    f,w=tsv(out/'native_symbol_ranges.tsv',['section','file_start','file_end','bytes','symbol_count','attribution','symbol_indices'])
    with f:
        for sec in elf.sections:
            if not sec['index'] or not sec['flags']&2 or sec['type']==8 or not sec['size']:continue
            for a,b,ids in sweep(sec['offset'],sec['offset']+sec['size'],by_section[sec['index']]):
                if not ids:tag='no_sized_symbol'
                elif len(ids)>1:tag='overlapping_symbols'
                elif ids[0] not in attrs:tag='symbol_only'
                else:
                    x=attrs[ids[0]]
                    tag='object_verified'
                    if x['bend'] and x['c_line']:tag='object_c_bend_name_witness'
                    if tag=='object_c_bend_name_witness' and x['python']:
                        tag='object_c_bend_python_root_candidate'
                        if len(x['root_labels'])==1 and len(x['python'])==1:root_bytes[x['root_labels'][0]]+=b-a
                        else:shared_bytes[tuple(x['root_labels'])]+=b-a
                exact[tag]+=b-a
                w.writerow([sec['name'],a,b,b-a,len(ids),tag,';'.join(str(k) for k in ids)])
    f,w=tsv(out/'identical_native_functions.tsv',['bytes_each','sha256','partitions','distinct_file_offsets','raw_duplicate_bytes_not_proven_removable','symbols'])
    duplicates=0
    with f:
        for (size,h),items in sorted(code_groups.items(),key=lambda x:(-x[0][0]*len(x[1]),x[0][1])):
            offsets={a for _,a,_ in items}; ps={p for p,_,_ in items}
            if len(ps)<2 or len(offsets)<2:continue
            d=size*(len(offsets)-1);duplicates+=d
            w.writerow([size,h,len(ps),len(offsets),d,json.dumps(items,separators=(',',':'))])
    f,w=tsv(out/'source_root_bytes.tsv',['root_label','exclusive_candidate_bytes','file','line','end_line','identity'])
    with f:
        for n,size in root_bytes.most_common():
            x=root_matches[n][0];w.writerow([n,size,x['file'],x['line'],x['end_line'],x['identity']])
    f,w=tsv(out/'shared_source_root_bytes.tsv',['root_labels','shared_candidate_bytes'])
    with f:
        for ns,size in shared_bytes.most_common():w.writerow([';'.join(ns),size])
    f,w=tsv(out/'repeated_bend_declarations.tsv',['declaration','role','identical_body_sha256','copies'])
    with f:
        for (n,role,h),count in declaration_copies.most_common():
            if count>1:w.writerow([n,role,h,count])
    # Duplicate totals can overlap because function symbols can alias/overlap.
    return dict(symbols=len(elf.symbols),verified_object_symbols=len(attrs),symbol_table=elf.symbol_table,allocated_symbol_range_bytes=dict(exact),bend_repeated_declarations=sum(n>1 for n in partition_decls.values()),raw_duplicate_function_group_bytes_nonadditive=duplicates,
                exclusive_source_root_candidate_bytes=sum(root_bytes.values()),shared_source_root_candidate_bytes=sum(shared_bytes.values()),root_candidate_scope='Exclusive among recovered SOF roots only; runtime or unrecognized helper ownership may also exist',largest_source_root_candidates=[dict(label=n,bytes=b,**root_matches[n][0]) for n,b in root_bytes.most_common(30)],
                largest_symbols=[dict(name=s['name'],bytes=s['size'],file_offset=s['offset'],partition=attrs.get(k,{}).get('partition')) for k,s in sorted(enumerate(elf.symbols),key=lambda x:-x[1]['size'])[:30]])


def run(root,acceptance,expected,out,*,skip_relink=False):
    a,evidence,binary,manifest,path=accept(root,acceptance,expected)
    elf=ELF(path); require(elf.kind in (2,3),'Expected linked executable')
    r={'schema':'py2bend.elf01.accounting.v1','status':'INCOMPLETE','production_promotion':False,'publication':False,'service_execution':False,'code_compilation_invocations':0,'acceptance':str(acceptance),'acceptance_sha256':digest(acceptance),'elf':str(path),'sha256':expected,'bytes':elf.size,'scope':'Exact file offsets; relink map only when byte-identical; lexical source identity witnesses, not line-level debug proof'}
    counts=Counter();f,w=tsv(out/'file_bytes.tsv',['file_start','file_end','bytes','classification','claims'])
    with f:
        for x,y,tag,claims in file_ranges(elf):counts[tag]+=y-x;w.writerow([x,y,y-x,tag,claims])
    require(sum(counts.values())==elf.size,'File size conservation failed')
    r['file_layout_bytes']=dict(counts);r['largest_file_ranges_by_class']=counts.most_common(20);r['file_bytes_reconciled']=sum(counts.values());r['nobits_memory_bytes']=sum(s['size'] for s in elf.sections if s['type']==8)
    f,w=tsv(out/'sections.tsv',['index','name','file_offset','file_bytes','memory_size','vma','flags','type'])
    with f:
        for s in elf.sections:w.writerow([s['index'],s['name'],s['offset'],0 if s['type']==8 or not s['index'] else s['size'],s['size'],hex(s['address']),hex(s['flags']),s['type']])
    save(out/'report.json',r);print('ELF01 FILE_BYTES',json.dumps({'bytes':elf.size,'reconciled':r['file_bytes_reconciled']}),flush=True)
    folder=path.parent;parts,objects,gaps=inventory(root,folder,manifest,binary,out)
    r['missing_artifacts']=gaps;r['partitions']=len(parts);r['relink']={'status':'SKIPPED' if skip_relink else 'MISSING_OBJECTS'}
    if not skip_relink and all(p.is_file() for p in objects):
        try:
            # Preserve the recorded C tool identity; no alternate compiler.
            cmd=binary['stages']['ELF_LINK']['command']; cc=Path(cmd[0]); hashes={p['recipe']['cc'] for p in binary['parts'].values()}
            require(len(hashes)==1 and digest(cc)==next(iter(hashes)), 'Retained link compiler identity mismatch')
            compiler_receipt=read(resolve(root,a['compiler_receipt']['path']))
            require(os.environ.get('PY2BEND_IMAGE_ID')==compiler_receipt['image_id'], 'Link image differs from accepted build')
            r['relink']=replay_link(folder,binary,objects,out,expected)
        except (OSError,ValueError,subprocess.TimeoutExpired) as exc:r['relink']={'status':'UNAVAILABLE','diagnostic':str(exc)}
    print('ELF01 RELINK',json.dumps(r['relink']),flush=True)
    known={d/'part.o':f'part{i:03}' for i,(d,_) in parts.items()};known[folder/'driver.o']='driver'
    rows=parse_map(out/'link.map',elf,folder,known) if r['relink']['status']=='IDENTICAL' else {}
    counts,index=map_ledger(elf,rows,out);r['allocated_link_contribution_bytes']=dict(counts);r['link_contribution_scope']='Map-reported input contributions; linker-generated and merged sections may be reported under an input object, not necessarily original object bytes.'
    r['allocated_file_bytes']=sum(s['size'] for s in elf.sections if s['index'] and s['flags']&2 and s['type']!=8)
    require(sum(counts.values())==r['allocated_file_bytes'],'Allocated section conservation failed')
    original=declarations(evidence['bend_source']);source=read(evidence['source_report'])['actual_entry'];matches,missing=python_roots(root,source['source_sha256']);r['source_hash_gaps']=missing
    f,w=tsv(out/'python_roots.tsv',['bend_label','file','identity','line','end_line','sha256','label_matches_original_bend','ambiguous'])
    with f:
        for n,items in sorted(matches.items()):
            for x in items:w.writerow([n,x['file'],x['identity'],x['line'],x['end_line'],x['source_sha256'],n in original,len(items)!=1])
    r['original_bend_declarations']=len(original);r['source_root_labels_matched']=sum(n in original and len(v)==1 for n,v in matches.items())
    r.update(source_and_symbols(root,out,elf,parts,original,matches,rows,index))
    require(sum(r['allocated_symbol_range_bytes'].values())==r['allocated_file_bytes'],'Symbol coverage conservation failed')
    verify(path,expected,elf.size)
    r['status']='ELF01_ACCOUNTED_WITH_MAP' if r['relink']['status']=='IDENTICAL' else 'ELF01_ACCOUNTED_WITHOUT_MAP'
    r['source_attribution_complete']=False
    r['line_level_machine_provenance']='NOT_ESTABLISHED: recorded objects use -O0 without -g; compiler-generated helper attribution is a lexical candidate, not a statement/instruction mapping'
    save(out/'report.json',r)
    print('ELF01 SUMMARY',json.dumps({k:r[k] for k in ('status','bytes','file_bytes_reconciled','allocated_file_bytes','allocated_symbol_range_bytes','verified_object_symbols','source_root_labels_matched','missing_artifacts','source_hash_gaps')}),flush=True)
    print('ELF01 LARGEST FILE CLASSES',json.dumps(r['largest_file_ranges_by_class']),flush=True)
    print('ELF01 LARGEST LINK CONTRIBUTORS',json.dumps(counts.most_common(20)),flush=True)
    return r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--acceptance',required=True);p.add_argument('--sha256',required=True);p.add_argument('--skip-relink',action='store_true');a=p.parse_args(argv)
    out=ROOT/'runtime/reports/elf01'/uuid.uuid4().hex;out.mkdir(parents=True,exist_ok=False)
    try:
        require(SHA.fullmatch(a.sha256),'Invalid ELF hash');acceptance=resolve(ROOT,a.acceptance)
        require(acceptance.is_relative_to(ROOT/'runtime/reports/native-managed/candidates') and acceptance.name=='report.json','Invalid acceptance path')
        run(ROOT,acceptance,a.sha256,out,skip_relink=a.skip_relink);return 0
    except (Exception,KeyboardInterrupt) as exc:
        r=read(out/'report.json') if (out/'report.json').is_file() else {'schema':'py2bend.elf01.accounting.v1'};r.update(status='FAIL',diagnostic=f'{type(exc).__name__}: {exc}',production_promotion=False);save(out/'report.json',r);print('ELF01 FAIL',r['diagnostic'],flush=True);return 2
    finally:print('ELF01 REPORT',out/'report.json',flush=True)


if __name__=='__main__':raise SystemExit(main())
