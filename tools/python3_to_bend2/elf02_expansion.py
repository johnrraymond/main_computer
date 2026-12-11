"""ELF02: retained-input expansion accounting, not an optimization or certification.
Replay the accepted link exactly; inventory actual C definitions and ELF function
ranges, keeping lexical Bend witnesses distinct from proven ownership. Optional
isolated C optimization probes never replace accepted artifacts.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time
import uuid

from . import elf01_accounting as e
from . import elf02a_provenance as a2

# x86-64 ELF RELA field widths. Unknown relocation types are deliberately not
# normalized; no assumption about instruction boundaries or equivalence.
WIDTH = {1:8, 2:4, 4:4, 9:4, 10:4, 11:4, 12:2, 13:2, 14:1, 15:1,
         24:8, 41:4, 42:4}
MASK = re.compile(rb'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\])*\'|(?m:^[ \t]*\#(?:[^\n\\]|\\[\s\S])*\n?)|[{};]')
IDENT_CALL = re.compile(rb'(?<![\w$])([A-Za-z_$][\w$]*)\s*\(')
FAMILY = re.compile(r'[0-9a-f]{12,}|\d+')


def c_definitions(path, names):
    """Conservative lexical definition witness; excludes calls, prototypes,
    comments, literals and preprocessor directives. Not a C AST/DWARF map.
    Return all matches, never silently choose among duplicate definitions.
    """
    data = path.read_bytes()
    found = defaultdict(list)
    depth = 0; boundary = 0; body = None; line = 1; last = 0
    # Track line numbers by monotonically advancing through matched tokens.
    for m in MASK.finditer(data):
        tok = m[0]; pos = m.start()
        line += data.count(b'\n', last, pos); last = pos
        if tok == b'{':
            if depth == 0:
                # A top-level declaration segment precedes a function body.
                # Mask literals/comments/preprocessor text before checking names.
                prefix = data[boundary:pos]
                clean = MASK.sub(lambda x: x[0] if x[0] in (b'{',b'}',b';') else b' '*len(x[0]), prefix)
                matches = []
                for candidate in IDENT_CALL.finditer(clean):
                    name = candidate[1].decode('ascii')
                    if name not in names: continue
                    before = clean[:candidate.start()]
                    if b'=' in before or b'{' in before: continue
                    # Parenthesized argument list must close, followed only by
                    # whitespace or a GNU attribute, not arbitrary expressions.
                    k = candidate.end(); nesting = 1
                    while k < len(clean) and nesting:
                        if clean[k] == 40: nesting += 1
                        elif clean[k] == 41: nesting -= 1
                        k += 1
                    tail = clean[k:].strip()
                    if nesting or (tail and not re.fullmatch(rb'__attribute__\s*\(\([\s\S]*\)\)', tail)): continue
                    matches.append((name, boundary+candidate.start()))
                if len(matches) == 1:
                    name,start=matches[0]
                    body=(name,start,line-data.count(b'\n',start,pos))
                else: body=None
            depth += 1
        elif tok == b'}':
            depth -= 1
            e.require(depth >= 0, 'Unbalanced lexical C braces: '+str(path))
            if depth == 0:
                if body:
                    name,start,first=body
                    found[name].append(dict(file=path.name,line=first,end_line=line,bytes=m.end()-start,
                                             sha256=hashlib.sha256(data[start:m.end()]).hexdigest()))
                body=None; boundary=m.end()
        elif tok == b';' and depth == 0: boundary=m.end()
        elif tok.lstrip().startswith(b'#') and depth == 0: boundary=m.end()
    # Generated C can contain conditional branches with unmatched lexical
    # braces. In that case no claim is made for this file by caller.
    e.require(depth == 0, 'Unbalanced lexical C braces: '+str(path))
    return found


def bend_index(decls):
    index=defaultdict(set)
    for n in decls:
        for spelling in (n,n.replace('.','_'),n.replace('.','$')):index[spelling].add(n)
    return index


def bend_witness(name,decls,index):
    candidates=a2.exact_bend_witness(name,index)
    label=e.symbol_label(name,decls)
    if label:candidates.add(label)
    # Report exact name witness or existing ELF01 SOF/SOG match. Do not infer
    # numbered native IDs from declaration order.
    return next(iter(candidates)) if len(candidates)==1 else ''


def relocations(obj, mm):
    """Read all RELA entries for executable sections, including local/section
    targets omitted from ELF01's sized-symbol inventory. REL unsupported.
    """
    result=defaultdict(list); unsupported=set()
    def cstr(sec,off):
        if off>=sec['size']:raise ValueError('bad relocation symbol string')
        start=sec['offset']+off;end=mm.find(b'\0',start,sec['offset']+sec['size'])
        e.require(end>=0,'unterminated relocation symbol string')
        return mm[start:end].decode('utf8','replace')
    # sh_info isn't exposed by ELF01. Read original section header.
    shoff=struct.unpack_from('<Q',mm,40)[0]
    for sec in obj.sections:
        if sec['type'] not in (4,9):continue
        target=struct.unpack_from('<I',mm,shoff+64*sec['index']+44)[0]
        if target>=len(obj.sections) or not obj.sections[target]['flags']&4:continue
        if sec['type']!=4:unsupported.add(target);continue
        e.require(sec['entsize']==24 and sec['size']%24==0,'bad RELA table')
        symtab=obj.sections[sec['link']];strings=obj.sections[symtab['link']]
        e.require(symtab['type']==2 and symtab['entsize']==24,'bad RELA symtab')
        for pos in range(sec['offset'],sec['offset']+sec['size'],24):
            offset,info,addend=struct.unpack_from('<QQq',mm,pos);idx=info>>32;kind=info&0xffffffff
            e.require(idx*24<symtab['size'],'bad RELA symbol index')
            n,bind,other,shndx,value,size=struct.unpack_from('<IBBHQQ',mm,symtab['offset']+idx*24)
            target_name=cstr(strings,n) if n else ''
            section_name=obj.sections[shndx]['name'] if shndx<len(obj.sections) else str(shndx)
            # Retain local target value, section and addend. Global names are
            # also retained. This is conservative symbolic identity, NOT proof
            # that same-named local targets have identical semantics.
            identity=(target_name,bind,other,section_name,value if shndx else 0,addend)
            result[target].append((offset,kind,identity))
    return {k:sorted(v) for k,v in result.items()},unsupported


def normalized(body,start,rows,positions):
    """Two fingerprints: symbolic relocation descriptors and field-only shape.
    Neither is an equivalence or a safe identical-code-folding decision.
    """
    end=start+len(body);i=bisect.bisect_left(positions,start)
    if i and rows[i-1][0]+WIDTH.get(rows[i-1][1],8)>start:return None
    b=bytearray(body);desc=[];shape=[];previous=0
    while i<len(rows) and rows[i][0]<end:
        off,typ,target=rows[i];relative=off-start;size=WIDTH.get(typ)
        if size is None or relative<previous or relative+size>len(b):return None
        b[relative:relative+size]=b'\0'*size;previous=relative+size
        desc.append((relative,typ,target));shape.append((relative,typ));i+=1
    def key(xs):return hashlib.sha256(b+json.dumps(xs,separators=(',',':')).encode()).hexdigest()
    return key(desc),key(shape),len(desc)


def definition_roles(p,decls):
    owned,bodies,imports=map(set,(p['owned'],p['bodies'],p['imports']))
    return {n:'owned' if n in owned else 'import_wrapper' if n in imports else 'retained_body' if ('main' if n=='Link.original_main' else n) in bodies else 'partition_support' for n in decls}


def summarize_groups(groups, out, filename):
    f,w=e.tsv(out/filename,['bytes_each','fingerprint','copies','partitions','additional_copy_bytes_nonadditive','members'])
    total=0;count=0;largest=[]
    with f:
        for (size,h),members in sorted(groups.items(),key=lambda x:(-x[0][0]*len(x[1]),x[0][1])):
            distinct={(p,off) for p,off,n in members};ps={p for p,off,n in members}
            if len(distinct)<2 or len(ps)<2:continue
            d=size*(len(distinct)-1);total+=d;count+=1
            w.writerow([size,h,len(distinct),len(ps),d,json.dumps(members,separators=(',',':'))])
            if len(largest)<15:largest.append(dict(bytes_each=size,copies=len(distinct),partitions=len(ps),additional_copy_bytes_nonadditive=d,examples=members[:4]))
    return dict(groups=count,additional_copy_bytes_nonadditive=total,largest=largest)


def account(root,acceptance,sha,out):
    a,ev,binary,manifest,path=e.accept(root,acceptance,sha);elf=e.ELF(path)
    parts,objects,gaps=e.inventory(root,path.parent,manifest,binary,out)
    e.require(not gaps,'Missing retained inputs: '+str(gaps))
    cc=Path(binary['stages']['ELF_LINK']['command'][0]);hashes={v['recipe']['cc'] for v in binary['parts'].values()}
    e.require(len(hashes)==1 and e.digest(cc)==next(iter(hashes)),'Compiler drift')
    receipt=e.read(e.resolve(root,a['compiler_receipt']['path']))
    e.require(os.environ.get('PY2BEND_IMAGE_ID')==receipt['image_id'],'Build image drift')
    relink=e.replay_link(path.parent,binary,objects,out,sha)
    e.require(relink['status']=='IDENTICAL','Exact link replay failed: '+str(relink))
    known={d/'part.o':f'part{i:03}' for i,(d,_) in parts.items()};known[path.parent/'driver.o']='driver'
    rows=e.parse_map(out/'link.map',elf,path.parent,known);counts,index=e.map_ledger(elf,rows,out)
    original=e.declarations(ev['bend_source'])
    # Extend the original lexical reference extraction to every SOG family.
    # Graph ownership is still reachability, not historical emission identity.
    source_text=ev['bend_source'].read_text(encoding='utf8');matches=list(e.DECL.finditer(source_text))
    for j,m in enumerate(matches):
        n=m[1] or m[2];block=source_text[m.start():matches[j+1].start() if j+1<len(matches) else len(source_text)]
        original[n]['references'].update(t[0] for t in e.BEND_TOK.finditer(block) if t[0].startswith('SOG.') and t[0] in original and t[0]!=n)
    owners=a2.root_reachability(original)
    del source_text,matches
    closure=a2.retention(ev['bend_source'],parts,out) if manifest.get('parts') else {'status':'FIXTURE_NO_MANIFEST'}
    original_families=Counter(n.split('.')[0] for n in original)
    original_root_helpers=Counter(r for n,rs in owners.items() if n.startswith('SOG.') for r in rs)
    root_part_instances=Counter()
    roots,source_gaps=e.python_roots(root,e.read(ev['source_report'])['actual_entry']['source_sha256'])
    final=defaultdict(list)
    for s in elf.symbols:
        if s['type']==2 and elf.sections[s['section']]['flags']&4:final[(s['offset'],s['size'],s['name'])].append(s)
    text=next(s for s in elf.sections if s['name']=='.text')
    per=[];class_bytes=Counter();family_bytes=Counter();family_count=Counter();family_examples={};role_bytes=Counter();root_bytes=Counter();shared_root_bytes=0
    symbolic=defaultdict(list);shapes=defaultdict(list);declcopies=defaultdict(list);decl_totals=defaultdict(Counter);ranges=[];largest=[];unresolved=[];c_gaps=[];normal_bytes=0;normal_count=0;preprocessing=[];physical_decl_bytes=Counter();physical_decl_unresolved=0
    ff,fw=e.tsv(out/'native_expansion.tsv',['partition','symbol','object_section','object_relative','elf_file_start','native_bytes','c_file','c_line','c_end_line','c_definition_bytes','c_definition_sha256','bend_declaration','bend_line','bend_role','original_bend_line','python_root_candidates','symbolic_relocation_hash','relocation_shape_hash','relocations','attribution'])
    df,dw=e.tsv(out/'declaration_expansion.tsv',['partition','declaration','role','bend_line','bend_end_line','bend_bytes','body_sha256','original_line','original_body_sha256','native_function_symbols','native_symbol_bytes_nonadditive','source_root_candidates'])
    with ff,df:
        for i,(d,p) in sorted(parts.items()):
            tag=f'part{i:03}';decls=e.declarations(d/'program.bend');roles=definition_roles(p,decls);di=bend_index(decls)
            obj=e.ELF(d/'part.o');funcs=[s for s in obj.symbols if s['type']==2 and obj.sections[s['section']]['flags']&4]
            names={s['name'] for s in funcs};names.add('main');defs=defaultdict(list)
            try:
                defs,cpp=a2.preprocessed_definitions(cc,d,names,p['asset_sha256'],c_definitions)
                preprocessing.append(dict(partition=tag,status='PASS',**cpp))
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                c_gaps.append(f'{tag}: {exc}');preprocessing.append(dict(partition=tag,status='FAIL',diagnostic=str(exc)))
            section_counts=Counter(s['name'] for s in obj.sections);maps=defaultdict(list)
            for spans in rows.values():
                for x,y,owner,sec in spans:
                    if owner==tag:maps[sec].append((x,y))
            pc=Counter();part_families=Counter();part_roles=Counter();dc=defaultdict(Counter);local_ranges=[];local_spans=defaultdict(list);unique_groups={}
            with (d/'part.o').open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
                rr,bad=relocations(obj,mm);positions={k:[x[0] for x in v] for k,v in rr.items()}
                for s in funcs:
                    sec=obj.sections[s['section']];spans=maps[sec['name']];n=s['name'];cn='main' if n==f'b03v6_part{i}' else n
                    size=s['size'];off=None
                    if section_counts[sec['name']]==1 and len(spans)==1 and spans[0][1]-spans[0][0]==sec['size'] and not sec['flags']&0x10:
                        candidate=spans[0][0]+s['relative'];fs=final.get((candidate,size,n),[])
                        if len(fs)==1 and e.one_segment(index,fs[0])==(tag,sec['name']):off=candidate
                    c=defs.get(cn,[]);cw=c[0] if len(c)==1 else {};bn=bend_witness(n,decls,di);role=roles.get(bn,'unknown')
                    pc['functions_with_unique_c_definition' if cw else 'functions_without_unique_c_definition']+=1
                    rootnames=sorted(owners.get(bn,())) if role!='import_wrapper' else []
                    known_roots=[x for x in rootnames if len(roots.get(x,[]))==1]
                    attribution=('c_and_bend_name_witness' if cw and bn else 'c_definition_only' if cw else 'bend_name_only' if bn else 'unresolved')
                    if off is None:attribution='unverified_link_range'
                    norm=None
                    if off is not None and s['section'] not in bad:
                        norm=normalized(mm[s['offset']:s['offset']+size],s['relative'],rr.get(s['section'],[]),positions.get(s['section'],[]))
                        if norm:
                            # Alias symbols must not inflate identical-copy count.
                            key=(off,size);unique_groups.setdefault(key,(norm,n));normal_count+=1
                    if bn:
                        dc[bn]['symbols']+=1;dc[bn]['bytes']+=size
                    fw.writerow([tag,n,sec['name'],s['relative'],'' if off is None else off,size,cw.get('file',''),cw.get('line',''),cw.get('end_line',''),cw.get('bytes',''),cw.get('sha256',''),bn,decls.get(bn,{}).get('line',''),role,original.get(bn,{}).get('line',''),';'.join(known_roots),norm[0] if norm else '',norm[1] if norm else '',norm[2] if norm else '',attribution])
                    if off is not None and text['offset']<=off and off+size<=text['offset']+text['size']:
                        # Store attribution key per interval; exact shared aliases
                        # accounted separately, not silently assigned to a root.
                        fam=FAMILY.sub('#',n);key=(attribution,role,fam,tuple(known_roots),bn)
                        local_ranges.append((off,off+size,key));ranges.append((off,off+size,tag))
                        family_count[fam]+=1;family_examples.setdefault(fam,n)
                        rec=dict(partition=tag,symbol=n,bytes=size,elf_offset=off,c=cw,bend=bn,role=role,roots=known_roots)
                        if len(largest)<40 or size>largest[-1]['bytes']:
                            largest.append(rec);largest.sort(key=lambda x:-x['bytes']);del largest[40:]
                        if not bn and (len(unresolved)<25 or size>unresolved[-1]['bytes']):
                            unresolved.append(rec);unresolved.sort(key=lambda x:-x['bytes']);del unresolved[25:]
                for (off,size),(norm,n) in unique_groups.items():
                    symbolic[(size,norm[0])].append((tag,off,n));shapes[(size,norm[1])].append((tag,off,n))
                normal_bytes+=sum(y-x for x,y,ks in e.sweep(text['offset'],text['offset']+text['size'],[(off,off+size,'normalized') for off,size in unique_groups if text['offset']<=off and off+size<=text['offset']+text['size']]) if ks)
            for x,y,keys in e.sweep(text['offset'],text['offset']+text['size'],local_ranges):
                if not keys:continue
                size=y-x;pc['verified_text_function_bytes']+=size
                if len(keys)!=1:class_bytes['shared_symbol_attribution']+=size;pc['shared_symbol_attribution']+=size;physical_decl_unresolved+=size;continue
                attr,role,fam,rs,bn=keys[0];class_bytes[attr]+=size;pc[attr]+=size;role_bytes[role]+=size;family_bytes[fam]+=size;part_families[fam]+=size;part_roles[role]+=size
                if bn:physical_decl_bytes[(tag,bn)]+=size
                else:physical_decl_unresolved+=size
                if len(rs)==1 and attr=='c_and_bend_name_witness':root_bytes[rs[0]]+=size
                elif len(rs)>1 and attr=='c_and_bend_name_witness':shared_root_bytes+=size
            for n,dd in decls.items():
                role=roles[n];oo=original.get('main' if n=='Link.original_main' else n,{})
                if n.startswith('SOG.') and role!='import_wrapper':root_part_instances.update(owners.get(n,()))
                declcopies[(n,role,dd['body_sha256'])].append((tag,dd['bytes'],dc[n]['bytes']))
                decl_totals[role].update(declarations=1,bend_bytes=dd['bytes'],native_symbol_bytes_nonadditive=dc[n]['bytes'])
                dw.writerow([tag,n,role,dd['line'],dd['end_line'],dd['bytes'],dd['body_sha256'],oo.get('line',''),oo.get('body_sha256',''),dc[n]['symbols'],dc[n]['bytes'],';'.join(sorted(owners.get(n,()))) if role!='import_wrapper' else ''])
            text_contribution=sum(y-x for x,y,ks in e.sweep(text['offset'],text['offset']+text['size'],[(x,y,owner) for x,y,owner,sec in rows.get(text['index'],[]) if owner==tag]) if ks)
            rec=dict(partition=tag,object_bytes=(d/'part.o').stat().st_size,c_bytes=(d/'program.c').stat().st_size,bend_bytes=(d/'program.bend').stat().st_size,owned=len(p['owned']),imports=len(p['imports']),declarations=len(decls),function_symbols=len(funcs),unique_c_definition_names=sum(len(v)==1 for v in defs.values()),linked_text_contribution_bytes=text_contribution,largest_lexical_symbol_families=part_families.most_common(20),verified_text_role_bytes=dict(part_roles),**pc)
            per.append(rec);print('ELF02 PART',json.dumps(rec),flush=True)
    covered=sum(y-x for x,y,ks in e.sweep(text['offset'],text['offset']+text['size'],ranges) if ks)
    e.require(sum(class_bytes.values())==covered,'Text range accounting failed (overlapping partition ownership?)')
    class_bytes['text_not_verified_partition_function']=text['size']-covered
    e.require(sum(class_bytes.values())==text['size'],'Text conservation failed')
    f,w=e.tsv(out/'repeated_declaration_expansion.tsv',['declaration','role','body_sha256','copies','bend_bytes_total','native_symbol_bytes_nonadditive','members'])
    repeated=0
    with f:
        for (n,role,h),items in sorted(declcopies.items(),key=lambda x:-sum(v[2] for v in x[1])):
            if len(items)<2:continue
            repeated+=1;w.writerow([n,role,h,len(items),sum(v[1] for v in items),sum(v[2] for v in items),json.dumps(items,separators=(',',':'))])
    # The new ledger uses only disjoint, verified linked text ranges, unlike
    # the earlier nonadditive sized-symbol totals. Lexical attribution remains
    # a name witness, not an instruction-level or removability claim.
    f,w=e.tsv(out/'retained_declaration_physical_bytes.tsv',['declaration','role','body_sha256','manifest_instances','attributed_text_bytes','members_partition_and_bytes'])
    repeat_bytes=0;repeated_physical=[];attributed=0
    with f:
        for (n,role,h),items in declcopies.items():
            members=[(tag,physical_decl_bytes[(tag,n)]) for tag,_,_ in items]
            total=sum(b for _,b in members);attributed+=total
            w.writerow([n,role,h,len(items),total,json.dumps(members,separators=(',',':'))])
            if role=='retained_body' and len(items)>1:
                repeat_bytes+=total
                repeated_physical.append(dict(declaration=n,body_sha256=h,instances=len(items),attributed_text_bytes=total,examples=members[:4]))
    e.require(attributed+physical_decl_unresolved==covered,'Physical declaration accounting failed')
    f,w=e.tsv(out/'native_symbol_families.tsv',['lexical_family','verified_text_bytes','symbol_count','example'])
    with f:
        for n,b in family_bytes.most_common():w.writerow([n,b,family_count[n],family_examples[n]])
    f,w=e.tsv(out/'python_root_expansion.tsv',['root_label','file','identity','line','end_line','original_reachable_continuation_count_nonadditive','partition_continuation_instances_nonadditive','exclusive_candidate_text_bytes'])
    with f:
        for n in sorted(k for k in original if k.startswith('SOF.')):
            matches=roots.get(n,[]);r=matches[0] if len(matches)==1 else {}
            w.writerow([n,r.get('file',''),r.get('identity',''),r.get('line',''),r.get('end_line',''),original_root_helpers[n],root_part_instances[n],root_bytes[n]])
    sy=summarize_groups(symbolic,out,'relocation_symbolic_groups.tsv');sh=summarize_groups(shapes,out,'relocation_shape_groups.tsv')
    e.verify(path,sha,elf.size)
    return dict(schema='py2bend.elf02a.expansion.v1',status='ELF02_ACCOUNTED' if not c_gaps and closure['status'] in ('EXACT_MANIFEST_CLOSURE_REPLAY','FIXTURE_NO_MANIFEST') else 'ELF02A_ATTRIBUTION_INCOMPLETE',preprocessing=preprocessing,closure_replay=closure,physical_declaration_attribution=dict(attributed_text_bytes=attributed,unresolved_verified_text_bytes=physical_decl_unresolved,repeated_retained_body_text_bytes=repeat_bytes,largest_repeated_retained_bodies=sorted(repeated_physical,key=lambda x:-x['attributed_text_bytes'])[:30],scope='Disjoint verified linked text ranges with lexical declaration name witnesses; not removable bytes.'),c_definition_scope='Preprocessed lexical definitions mapped through compiler line markers; definition bytes/hash are expanded C, not raw source.',production_promotion=False,publication=False,service_execution=False,code_compilation_invocations=0,sha256=sha,elf_bytes=elf.size,acceptance_sha256=e.digest(acceptance),relink=relink,text_bytes=text['size'],text_bytes_reconciled=sum(class_bytes.values()),text_attribution_bytes=dict(class_bytes),text_role_bytes=dict(role_bytes),verified_partition_function_text_bytes=covered,normalized_text_bytes=normal_bytes,normalized_function_symbols=normal_count,original_bend_declarations=len(original),original_declaration_families=dict(original_families),largest_original_continuation_roots=[dict(label=n,original_reachable_continuations_nonadditive=b,partition_continuation_instances_nonadditive=root_part_instances[n],python=roots.get(n,[])) for n,b in original_root_helpers.most_common(20)],partition_declaration_instances=sum(x['declarations'] for x in per),declaration_roles={k:dict(v) for k,v in decl_totals.items()},identical_bend_body_role_groups_repeated=repeated,partitions=sorted(per,key=lambda x:-x['linked_text_contribution_bytes']),largest_native_text_symbols=largest,largest_native_symbols_without_bend_name_witness=unresolved,largest_lexical_symbol_families=[dict(family=n,bytes=b,symbols=family_count[n],example=family_examples[n]) for n,b in family_bytes.most_common(30)],symbolic_relocation_groups=sy,relocation_shape_groups=sh,exclusive_python_root_candidate_bytes=sum(root_bytes.values()),shared_python_root_candidate_bytes=shared_root_bytes,largest_python_root_candidates=[dict(bytes=b,label=n,**roots[n][0]) for n,b in root_bytes.most_common(25)],source_hash_gaps=source_gaps,c_lexical_gaps=c_gaps,source_attribution_complete=False,line_level_machine_provenance='NOT_ESTABLISHED: compiler-preprocessed definition witnesses and dependency reachability, not statement/instruction mapping',duplication_scope='Object RELA fields masked; symbolic target descriptors retained or ignored in separate shape comparison. Nonadditive, not proven removable or semantically equivalent.')


def probe(root,acceptance,sha,out,part_ids,levels,timeout,*,retain=False):
    """Compile retained C only in temporary directories; compare actual object
    section sizes. Same tool, image, sources, ABI-localizer and flags except -O.
    No whole-service relink or acceptance here; no promotion.
    """
    a,ev,binary,manifest,path=e.accept(root,acceptance,sha)
    cc=Path(binary['stages']['ELF_LINK']['command'][0]);receipt=e.read(e.resolve(root,a['compiler_receipt']['path']))
    e.require(os.environ.get('PY2BEND_IMAGE_ID')==receipt['image_id'],'Build image drift')
    localizer=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');e.require(nm,'nm unavailable')
    def exports(obj):
        return {line.split()[0] for line in subprocess.check_output([nm,'-g','--defined-only','--format=posix',str(obj)],text=True).splitlines() if line.strip()}
    def sizes(obj):
        x=e.ELF(obj)
        return dict(object_bytes=x.size,text_bytes=sum(s['size'] for s in x.sections if s['type']!=8 and s['flags']&4),allocated_file_bytes=sum(s['size'] for s in x.sections if s['type']!=8 and s['flags']&2),function_symbols=sum(s['type']==2 for s in x.symbols))
    per=[];invocations=0;byid={p['id']:p for p in manifest['parts']}
    levels=list(dict.fromkeys(levels));levels=(['-O0']+[v for v in levels if v!='-O0']) if '-O0' in levels else levels
    for i in part_ids:
        p=byid[i];row=binary['parts'][str(i)];recipe=row['recipe'];d=path.parent/f'part{i:03}'
        e.require(recipe['flags']==['-std=c11','-O0','-fno-lto','-c'] and recipe['cc']==e.digest(cc) and recipe['localizer']==e.digest(localizer),'Compiler or localizer recipe drift')
        e.require(recipe['source_sha256']==p['source_sha256'] and recipe['asset_sha256']==p['asset_sha256'],'Part recipe drift')
        for name,h in {'program.c':row['c_sha256'],'program.bend':p['source_sha256'],**p['asset_sha256']}.items():e.verify(d/name,h)
        baseline=e.verify(d/'part.o',row['object']['sha256'],row['object']['bytes']);expected=exports(baseline);base=sizes(baseline)
        item=dict(partition=f'part{i:03}',baseline=base,baseline_sha256=e.digest(baseline),variants=[]);per.append(item)
        for level in levels:
            r=dict(level=level,status='INCOMPLETE');item['variants'].append(r)
            if any(v['level']=='-O0' and v['status']=='FAILED_OR_TIMEOUT' for v in item['variants']):
                r.update(status='SKIPPED_BASELINE_NOT_REPRODUCED');continue
            with tempfile.TemporaryDirectory(prefix='elf02-probe-') as td:
                tmp=Path(td)
                for name in ('program.c',*p['asset_sha256']):shutil.copy2(d/name,tmp/name)
                cmd=[str(cc),'-std=c11',level,'-fno-lto','-c','program.c','-o','part.o'];r['command']=cmd;invocations+=1;started=time.monotonic()
                try:
                    with (out/f'part{i:03}-{level[1:]}.stdout.log').open('wb') as stdout,(out/f'part{i:03}-{level[1:]}.stderr.log').open('wb') as stderr:
                        proc=subprocess.run(cmd,cwd=tmp,stdout=stdout,stderr=stderr,timeout=timeout)
                    if proc.returncode:raise ValueError('Compiler exit '+str(proc.returncode))
                    obj=tmp/'part.o';subprocess.run([str(localizer),'--redefine-sym',f'main=b03v6_part{i}',str(obj)],check=True)
                    rest=exports(obj)-expected
                    if rest:
                        spec=tmp/'localize.txt';spec.write_text('\n'.join(sorted(rest))+'\n');subprocess.run([str(localizer),'--localize-symbols='+str(spec),str(obj)],check=True)
                    e.require(exports(obj)==expected,'Export ABI changed')
                    v=sizes(obj);e.require(level!='-O0' or e.digest(obj)==e.digest(baseline),'O0 reproduction differs from retained object');r.update(status='SIZE_MEASURED_NOT_QUALIFIED',**v,sha256=e.digest(obj),text_delta_bytes=v['text_bytes']-base['text_bytes'],allocated_delta_bytes=v['allocated_file_bytes']-base['allocated_file_bytes'],exports=sorted(expected),o0_byte_identical=(e.digest(obj)==e.digest(baseline)) if level=='-O0' else None)
                    if retain:
                        dest=out/f'part{i:03}-{level[1:]}.o'
                        e.require(not dest.exists(),'Retained probe object already exists')
                        shutil.copyfile(obj,dest);e.verify(dest,r['sha256'],r['object_bytes'])
                except (ValueError,OSError,subprocess.SubprocessError) as exc:r.update(status='FAILED_OR_TIMEOUT',diagnostic=str(exc))
                r['seconds']=round(time.monotonic()-started,3);print('ELF02 PROBE',json.dumps({'part':i,**r}),flush=True)
        e.verify(baseline,row['object']['sha256'],row['object']['bytes'])
    e.verify(path,sha);return dict(schema='py2bend.elf02.size_probe.v1',status='ELF02_PROBES_MEASURED' if all(v['status']=='SIZE_MEASURED_NOT_QUALIFIED' for p in per for v in p['variants']) else 'ELF02_PROBES_INCOMPLETE',sha256=sha,production_promotion=False,publication=False,service_execution=False,code_compilation_invocations=invocations,partitions=per,scope='Object-size measurements only; no linked ELF-size prediction or semantic acceptance.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--acceptance',required=True);p.add_argument('--sha256',required=True);p.add_argument('--probe-part',type=int,action='append');p.add_argument('--levels',nargs='+',choices=['O0','O1','O2','Os','Oz'],default=['Os','Oz']);p.add_argument('--timeout',type=int,default=900);args=p.parse_args(argv)
    root=e.ROOT;out=root/'runtime/reports/elf02a'/uuid.uuid4().hex;out.mkdir(parents=True,exist_ok=False)
    try:
        e.require(e.SHA.fullmatch(args.sha256),'Invalid ELF hash');acceptance=e.resolve(root,args.acceptance)
        e.require(acceptance.is_relative_to(root/'runtime/reports/native-managed/candidates') and acceptance.name=='report.json','Invalid acceptance path')
        if args.probe_part:
            e.require(args.timeout>0 and all(i>=0 for i in args.probe_part),'Invalid probe bounds');r=probe(root,acceptance,args.sha256,out,list(dict.fromkeys(args.probe_part)),['-'+x for x in args.levels],args.timeout)
        else:r=account(root,acceptance,args.sha256,out)
        e.save(out/'report.json',r)
        print('ELF02 SUMMARY',json.dumps({k:v for k,v in r.items() if k in ('status','text_bytes','text_bytes_reconciled','text_attribution_bytes','partition_declaration_instances','original_bend_declarations','normalized_text_bytes','code_compilation_invocations')}),flush=True)
        return 0 if r['status'] in ('ELF02_ACCOUNTED','ELF02_PROBES_MEASURED') else 2
    except (Exception,KeyboardInterrupt) as exc:
        e.save(out/'report.json',dict(status='FAIL',diagnostic=f'{type(exc).__name__}: {exc}',production_promotion=False));print('ELF02 FAIL',type(exc).__name__,str(exc),flush=True);return 2
    finally:print('ELF02 REPORT',out/'report.json',flush=True)


if __name__=='__main__':raise SystemExit(main())
