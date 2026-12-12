"""ELF07A-C: retained C dispatch witnesses and lexical specialization census.
Read-only research: no source rewrite, folding, executable generation or promotion.
"""
from __future__ import annotations
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from . import elf04_accounting as q
from . import elf05_metadata as m
from . import elf06_consolidation as prev

BASE='runtime/reports/elf07'
CENSUS='f0562d75e9754c949785672d7a5dc7a8'
INVENTORY_SHA='a0c5270a0b367a50024216da9b500cd26d28f2cc018eb2bc432383f1bcb7376c'
# C preprocessing removes comments, expands macros, and chooses active branches.
# The lexer preserves strings/chars as atomic tokens and never treats their
# contents as code. No equivalence or type-safety claim follows from matching.
LITERAL=rb'"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\])*\''
COMMENT=rb'/\*[\s\S]*?\*/|//[^\n]*'
NAME=rb'WL_FID_[A-Za-z0-9_]+'
WALK=re.compile(rb'(?P<skip>'+LITERAL+rb'|'+COMMENT+rb')|(?P<name>\b'+NAME+rb'\b)')
BRACES=re.compile(rb'(?P<skip>'+LITERAL+rb'|'+COMMENT+rb')|(?P<delim>[{}()])')
SPACE=re.compile(rb'\s*')
TOKENS=re.compile(rb'(?P<skip>\s+|'+COMMENT+rb')|(?P<literal>'+LITERAL+rb')|(?P<number>(?:[0-9]|\.[0-9])(?:[eEpP][+-]|[a-zA-Z0-9_.])*)|(?P<ident>[A-Za-z_][A-Za-z_0-9]*)|(?P<op>\+\+|--|->|<<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\|=|\^=|\.\.\.|##|[^\s])')
INTEGER=re.compile(rb'(0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+)([uUlL]{0,3})\Z')
GENERATED=re.compile(rb'(WL_FID_|FID_|spin_)?(SOG_f[0-9]+|SOG_genloop[0-9]+|SOF_f[0-9a-fA-F]+)(?:_[A-Za-z0-9_]+)?\Z|(?:v6_req|v6_reg)[0-9]+\Z')

def digest_tokens(tokens):
    h=hashlib.sha256()
    for t in tokens:h.update(len(t).to_bytes(4,'little'));h.update(t)
    return h.digest()

def balanced(data,start,opening,closing):
    depth=0
    for match in BRACES.finditer(data,start):
        tok=match.group('delim')
        if tok==opening:depth+=1
        elif tok==closing:
            depth-=1
            if depth==0:return match.end()
    raise ValueError('Unterminated C delimiter at preprocessed offset '+str(start))

def ws(data,pos):return SPACE.match(data,pos).end()

def excerpt(data,pos,span=300):
    return data[max(0,pos-span):min(len(data),pos+span)].decode('utf-8','backslashreplace')

def functions(data):
    """Yield named definitions and non-definition occurrences. Body spans are
    balanced independently so inactive/raw-source braces cannot corrupt them.
    Definition recognition is lexical; reconcile with native census and report gaps.
    """
    pos=0
    while (hit:=WALK.search(data,pos)) is not None:
        pos=hit.end();name=hit.group('name')
        if not name:continue
        start=ws(data,pos)
        if data[start:start+1]!=b'(':
            yield ('reference',name,hit.start(),pos,None);continue
        end=balanced(data,start,b'(',b')');after=ws(data,end)
        if data[after:after+1]!=b'{':
            yield ('declaration_or_call',name,hit.start(),pos,None);continue
        stop=balanced(data,after,b'{',b'}')
        # Preserve the complete declaration prefix back to the prior lexical
        # delimiter/line break (generated definitions are normally one header).
        # Multi-line return types are not proved by this heuristic.
        lower=max(0,hit.start()-4096)
        prefix=max(lower-1,*(data.rfind(x,lower,hit.start()) for x in (b'\n',b';',b'}',b'{')))+1
        prefix=data[prefix:hit.start()].strip()
        yield ('definition',name,hit.start(),stop,(prefix,data[start:after],data[after:stop]))
        pos=stop

def normalize(prefix,args,body):
    exact=[];ints=[];combined=[];values=[];kinds=[];integer_slots=0
    # Name itself is intentionally excluded, but signature and punctuation are
    # retained. Slots are lexical positions, not proven runtime parameters.
    for match in TOKENS.finditer(prefix+b' '+args+b' '+body):
        if match.lastgroup=='skip':continue
        token=match.group();exact.append(token);number=INTEGER.fullmatch(token) if match.lastgroup=='number' else None
        if number:
            # Keep radix and suffix in the pattern: C literal typing depends on
            # both, and can still differ by magnitude. No coercion is performed.
            n,suffix=number.groups();radix=b'hex' if n[:2].lower()==b'0x' else b'bin' if n[:2].lower()==b'0b' else b'oct' if len(n)>1 and n.startswith(b'0') else b'dec'
            marker=b'\0integer:'+radix+b':'+suffix
            ints.append(marker);combined.append(marker);values.append(token);kinds.append('int');integer_slots+=1
        else:
            ints.append(token)
            if match.lastgroup=='ident' and GENERATED.fullmatch(token):
                combined.append(b'\0generated-target');values.append(token);kinds.append('target')
            else:combined.append(token)
    return digest_tokens(exact),digest_tokens(ints),digest_tokens(combined),tuple(values),tuple(kinds),integer_slots,len(exact)

@dataclass(slots=True)
class Family:
    count:int=0
    matched:int=0
    native_bytes:int=0
    smallest:int=0
    first:tuple=()
    varying:int=0
    integer_mask:int=0
    partition_mask:int=0
    example:tuple=()
    last_example:tuple=()
    sample_changes:tuple=()
    def add(self,values,kinds,partition,name,native,offset):
        if self.count==0:
            self.first=values;self.integer_mask=sum(1<<i for i,k in enumerate(kinds) if k=='int');self.example=(partition,name,offset)
        else:
            q.require(len(self.first)==len(values),'Fingerprint slot count mismatch')
            changes=[]
            for i,(a,b) in enumerate(zip(self.first,values)):
                if a!=b:
                    self.varying|=1<<i
                    if len(changes)<8:changes.append((i,kinds[i],a.decode('ascii'),b.decode('ascii')))
            if changes and not self.sample_changes:self.sample_changes=((partition,name,offset),tuple(changes))
        self.count+=1;self.partition_mask|=1<<partition;self.last_example=(partition,name,offset)
        if native is not None:
            self.matched+=1;self.native_bytes+=native;self.smallest=min(self.smallest,native) if self.matched>1 else native
    def row(self,h):
        return dict(fingerprint=h.hex(),definitions=self.count,matched_native_ranges=self.matched,native_bytes=self.native_bytes,partitions=self.partition_mask.bit_count(),varying_integer_slots=(self.varying&self.integer_mask).bit_count(),varying_target_slots=(self.varying&~self.integer_mask).bit_count(),slots=len(self.first),examples=[dict(partition=p,name=n,preprocessed_offset=o) for p,n,o in (self.example,self.last_example)],first_varying_example=dict(partition=self.sample_changes[0][0],name=self.sample_changes[0][1],preprocessed_offset=self.sample_changes[0][2],changes=[dict(slot=i,kind=k,reference=a,variant=b) for i,k,a,b in self.sample_changes[1]]) if self.sample_changes else None)

class Groups:
    def __init__(self):self.families={};self.exact={};self.integer={}
    def add(self,norm,partition,name,native,offset):
        exact,ints,combined,values,kinds,_,_=norm
        for table,key in ((self.exact,exact),(self.integer,ints)):
            row=table.setdefault(key,[0,0,0]);row[0]+=1;row[1]+=native is not None;row[2]+=native or 0
        group=self.families.get(combined)
        if group is None:group=self.families[combined]=Family()
        group.add(values,kinds,partition,name,native,offset)
    def summarize(self):
        def counts(table):
            r=[v for v in table.values() if v[0]>1]
            return dict(groups=len(table),repeated_groups=len(r),definitions_in_repeated_groups=sum(v[0] for v in r),matched_ranges_in_repeated_groups=sum(v[1] for v in r),native_bytes_in_repeated_groups=sum(v[2] for v in r))
        groups=self.families;repeated=[(h,g) for h,g in groups.items() if g.count>1];varying=[(h,g) for h,g in repeated if g.varying]
        def top(items):return [g.row(h) for h,g in sorted(items,key=lambda x:(-x[1].native_bytes,x[0]))[:30]]
        return dict(exact_tokens=counts(self.exact),integer_masked_tokens=counts(self.integer),integer_and_target_masked_tokens=dict(groups=len(groups),repeated_groups=len(repeated),definitions_in_repeated_groups=sum(g.count for _,g in repeated),matched_ranges_in_repeated_groups=sum(g.matched for _,g in repeated),native_bytes_in_repeated_groups=sum(g.native_bytes for _,g in repeated),varying_groups=len(varying),definitions_in_varying_groups=sum(g.count for _,g in varying),matched_ranges_in_varying_groups=sum(g.matched for _,g in varying),native_bytes_in_varying_groups=sum(g.native_bytes for _,g in varying),largest_varying_groups=top(varying),largest_repeated_groups=top(repeated)))


def native_lookup(rows):
    names={};ambiguous=set()
    for row in rows:
        # Only WL_FID native ranges. Never allocate the same physical range to
        # multiple source definitions when a range has aliases.
        ns=[n for n in row['names'] if n.startswith('WL_FID_')]
        if len(ns)!=1 or len(row['names'])!=1:
            ambiguous.update(ns);continue
        n=ns[0]
        if n in names:ambiguous.add(n)
        names[n]=row
    for n in ambiguous:names.pop(n,None)
    return names,ambiguous


def table_witness(path):
    """Map explicit absolute data relocations to WL_FID function ranges and
    their containing data object. Unwind sections are excluded. No call graph
    or identity significance inference from the relocation alone.
    """
    with prev.Object(path) as e:
        funcs=defaultdict(dict);data_symbols=defaultdict(list)
        for name,typ,bind,sec,off,size in e.symbols:
            if not 0<sec<len(e.sections) or not size:continue
            flags=e.sections[sec]['flags']
            if typ==2 and name.startswith('WL_FID_') and flags&4:funcs[sec][off]=(size,name)
            if typ==1 and flags&2 and not flags&4:data_symbols[sec].append((off,off+size,name))
        ds={s:sorted(v) for s,v in data_symbols.items()};ds_starts={s:[v[0] for v in vv] for s,vv in ds.items()}
        tables=Counter();examples=defaultdict(list);unresolved=0;names=set()
        for sec,rels in e.relocs.items():
            s=e.sections[sec]
            if not s['flags']&2 or s['flags']&4 or s['name'].startswith(('.eh_frame','.gcc_except_table','.debug')):continue
            for off,kind,sym,add in rels:
                if kind!=1:continue
                _,_,_,target,at,_=e.symbols[sym]
                if target not in funcs:continue
                f=funcs[target].get(at+add)
                if f is None:continue
                _,name=f;names.add(name)
                i=bisect_right(ds_starts.get(sec,[]),off)-1;owner=None
                if i>=0:
                    a,b,n=ds[sec][i]
                    if a<=off and off+8<=b:owner=n
                if owner is None:unresolved+=1
                key=(s['name'],owner or '<unresolved-owner>');tables[key]+=1
                if len(examples[key])<3:examples[key].append(dict(offset=off,function=name))
        return dict(explicit_absolute_data_refs=sum(tables.values()),distinct_named_targets=len(names),unresolved_owner_refs=unresolved,tables=[dict(section=s,symbol=n,references=k,examples=examples[(s,n)]) for (s,n),k in tables.most_common(25)])


def bounded_hits(data,terms,limit=12):
    if not terms:return []
    regex=re.compile(rb'\b(?:'+b'|'.join(re.escape(t.encode()) for t in sorted(set(terms)))+rb')\b')
    from collections import deque
    first=[];last=deque(maxlen=limit//2)
    for hit in regex.finditer(data):
        item=(hit.group(),hit.start())
        if len(first)<limit-limit//2:first.append(item)
        else:last.append(item)
    return [dict(token=t.decode(),offset=pos,context=excerpt(data,pos,300)) for t,pos in [*first,*last]]


def compiler_witness(root):
    # Existing staged upstream source only. Do not fetch or mutate toolchain.
    cache=root/'runtime/reports/python3_to_bend2_b03v7/tool-source';receipt=cache/'receipt.json'
    if not receipt.is_file():return dict(status='STAGED_SOURCE_UNAVAILABLE')
    r=q.read(receipt);q.require(r['tag']=='v2.0.40' and isinstance(r.get('files'),dict),'Unexpected staged Bend receipt')
    terms=re.compile(r'WL_FID|WL_\$|\bWL_|\bFID_|work_loop|unit_emit|\bdispatch\b|\bcontinuation\b',re.I)
    files=[]
    for n,h in sorted(r['files'].items()):
        if not n.startswith('bend2/') or not n.endswith('.ts'):continue
        p=(cache/n).resolve();q.require(p.is_relative_to(cache.resolve()),'Invalid staged source path');q.verify(p,h)
        lines=p.read_text(encoding='utf-8').splitlines();hits=[];direct=[];count=0
        for i,line in enumerate(lines):
            if terms.search(line):
                count+=1
                if len(hits)<24:hits.append(i)
                if re.search(r'WL_|FID_|work_loop',line) and len(direct)<64:direct.append(i)
        if count:files.append(dict(file=n,sha256=h,lexical_hits=count,examples=[dict(line=i+1,context='\n'.join(lines[max(0,i-2):i+3])[:1800]) for i in sorted(set(hits+direct))]))
    return dict(status='STAGED_SOURCE_WITNESSES',tag=r['tag'],commit=r.get('commit'),receipt_sha256=q.digest(receipt),files=files,scope='Staged upstream source, not proof that a specific installed/modified emitter path executed. Exact generated C is the build witness.')


def inspect(data,partition,rows,groups,stream,tables):
    lookup,ambiguous=native_lookup(rows);seen=set();matched=set();duplicates=set();unknown=0;references=Counter();witnesses=[];counts=Counter();signatures=Counter()
    # Repeated source definitions are not double-counted; refuse a complete
    # mapping rather than assigning the same native range twice.
    for kind,rawname,start,end,parts in functions(data):
        name=rawname.decode('ascii')
        if kind!='definition':
            references[kind]+=1
            if len(witnesses)<12:witnesses.append(dict(kind=kind,name=name,offset=start,context=excerpt(data,start,180)))
            continue
        if name in seen:duplicates.add(name);continue
        seen.add(name);prefix,args,body=parts;norm=normalize(prefix,args,body)
        row=lookup.get(name);native=row['bytes'] if row else None
        if row:matched.add(name)
        else:unknown+=1
        groups.add(norm,partition,name,native,start)
        counts['definitions']+=1;counts['matched_native_ranges']+=row is not None;counts['matched_native_bytes']+=native or 0;counts['integer_slots']+=norm[5];counts['generated_target_slots']+=len(norm[3])-norm[5];counts['tokens']+=norm[6]
        sig=(prefix+b' '+args).decode('utf-8','backslashreplace');signatures[sig[:300]]+=1
        if len(witnesses)<24 and sum(w['kind']=='definition' for w in witnesses)<8:witnesses.append(dict(kind=kind,name=name,offset=start,signature=sig[:500],context=data[start:min(end,start+1200)].decode('utf-8','backslashreplace')))
        if stream:stream.write(json.dumps(dict(partition=partition,name=name,preprocessed_offset=start,preprocessed_end=end,native_bytes=native,exact=norm[0].hex(),integer=norm[1].hex(),combined=norm[2].hex(),integer_slots=norm[5],target_slots=len(norm[3])-norm[5]),separators=(',',':'))+'\n')
    counts['native_ranges_expected']=len(lookup);counts['native_bytes_expected']=sum(r['bytes'] for r in lookup.values());counts['unmatched_native_ranges']=len(lookup)-len(matched);counts['unmatched_source_definitions']=unknown;counts['ambiguous_native_names']=len(ambiguous);counts['duplicate_source_definitions']=len(duplicates)
    owners=[r['symbol'] for r in tables['tables'] if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',r['symbol'])]
    return dict(coverage=dict(counts),signatures=[dict(signature=s,count=n) for s,n in signatures.most_common(12)],outside_definition_occurrences=dict(references),source_witnesses=witnesses,dispatch_data=tables,dispatch_symbol_witnesses=bounded_hits(data,owners),runtime_witnesses=bounded_hits(data,['work_loop'],8),unmatched_native_examples=sorted(set(lookup)-matched)[:20],duplicate_source_examples=sorted(duplicates)[:20],ambiguous_native_examples=sorted(ambiguous)[:20])


def run(root,out,selected,timeout):
    src,auth=prev.packed_authority(root);_,ctx,byid=m.verified_link(root,src);binary,elf,_,image,specs=ctx
    base=root/'runtime/reports/elf06'/CENSUS/'A';rp=base/'report.json';census=q.read(rp)
    q.require(census['status']=='ELF06A_FUNCTION_PATTERNS_MEASURED' and census['authority']==auth and census['inventory']['sha256']==INVENTORY_SHA,'ELF06A authority mismatch')
    ip=q.verify(base/'functions.jsonl',INVENTORY_SHA);q.require(census['coverage']['function_ranges']==463476,'Unexpected ELF06A population')
    q.require({r['partition']:r['sha256'] for r in census['partitions']}=={i:q.digest(p) for i,p in byid.items()},'ELF06A object inventory mismatch')
    out.mkdir(parents=True,exist_ok=False);groups=Groups();report=dict(schema='py2bend.elf07.v1',status='FAIL',authority=auth,census_sha256=q.digest(rp),census_inventory_sha256=INVENTORY_SHA,production_promotion=False,publication=False,release_candidate=False,selected_partitions=selected,partitions=[])
    try:
        report['compiler_source']=compiler_witness(root);cc=Path(binary['stages']['ELF_LINK']['command'][0]);specs={s['partition']:s for s in specs};totals=Counter();processed=[];allrows=0
        inv=out/'specializations.jsonl'
        with ip.open(encoding='utf-8') as f,inv.open('w',encoding='utf-8',newline='\n') as stream:
            for part,items in groupby((json.loads(line) for line in f),key=lambda x:x['partition']):
                rows=list(items);allrows+=len(rows)
                if part not in selected:continue
                q.require(part not in processed,'Non-contiguous census partition');spec=specs[part];q.require(q.digest(cc)==spec['compiler_sha256'],'Compiler identity mismatch');folder=elf.parent/f'part{part:03}'
                for n,h in spec['inputs'].items():q.verify(folder/n,h)
                q.require('program.c' in spec['inputs'] and 'program.bend' in spec['inputs'],'Missing source authority')
                with tempfile.TemporaryDirectory(prefix='elf07-c-') as td:
                    # Use verified retained includes, original C dialect, and no
                    # optimization-altering definitions. -Oz matters to macros.
                    pp=Path(td)/'program.i';log=out/f'part{part:03}-preprocess.log';cmd=[str(cc),'-std=c11','-Oz','-fno-lto','-E','-P','program.c','-o',str(pp)]
                    with log.open('wb') as err:subprocess.run(cmd,cwd=folder,stdout=err,stderr=subprocess.STDOUT,timeout=timeout,check=True)
                    data=pp.read_bytes();tables=table_witness(byid[part]);r=inspect(data,part,rows,groups,stream,tables);r.update(partition=part,source_sha256=spec['inputs']['program.c'],bend_sha256=spec['inputs']['program.bend'],object_sha256=q.digest(byid[part]),preprocessed_sha256=hashlib.sha256(data).hexdigest(),preprocessed_bytes=len(data),preprocess_flags=cmd[:6]);del data
                totals.update(r['coverage']);report['partitions'].append(r);processed.append(part);stream.flush();q.save(out/'report.json',report);print('ELF07 PART',part,json.dumps(r['coverage'],sort_keys=True),flush=True)
        q.require(allrows==census['inventory']['rows'] and sorted(processed)==selected,'Incomplete selected inventory')
        report['coverage']=dict(totals);report['patterns']=groups.summarize();report['dispatch_summary']=dict(explicit_absolute_data_refs=sum(r['dispatch_data']['explicit_absolute_data_refs'] for r in report['partitions']),distinct_named_targets_across_partitions=sum(r['dispatch_data']['distinct_named_targets'] for r in report['partitions']),unresolved_owner_refs=sum(r['dispatch_data']['unresolved_owner_refs'] for r in report['partitions']),table_names=dict(Counter(t['symbol'] for r in report['partitions'] for t in r['dispatch_data']['tables']).most_common(30)));report['inventory']=dict(path=inv.name,sha256=q.digest(inv),rows=totals['definitions'])
        report['scope']='Preprocessed C lexical pattern census, not proof of operation equivalence, address identity, type-safe parameterization, reachability, or executable savings. Integer and generated-target slots are hypotheses; immediates may encode types, bounds, labels, control flow or identities. Exact tokens exclude the definition name only; header prefix is lexical. Physical native bytes are matched by unique name per partition. Groups are alternative non-additive inventories including original implementations. No dispatch changes, function merging or candidate build.'
        complete=not any(totals[k] for k in ('unmatched_native_ranges','ambiguous_native_names','duplicate_source_definitions'))
        report['mapping_status']='ALL_UNAMBIGUOUS_NATIVE_NAMES_MAPPED' if complete else 'PARTIAL_NAME_MAPPING_REVIEW_REQUIRED'
        # Recheck input integrity after preprocessing and analysis.
        q.require(prev.packed_authority(root)[1]==auth,'Reference changed');m.verified_link(root,src);q.verify(ip,INVENTORY_SHA)
        report['status']='ELF07_SOURCE_PATTERNS_MEASURED'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',report);print('ELF07',report['status'],out/'report.json',flush=True)
    return 0 if report['status']=='ELF07_SOURCE_PATTERNS_MEASURED' else 1


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['audit']);p.add_argument('--run-id',required=True);p.add_argument('--part',type=int,action='append');p.add_argument('--timeout',type=int,default=1200);a=p.parse_args(argv)
    try:
        selected=sorted(set(a.part if a.part is not None else range(61)));q.require(re.fullmatch('[a-f0-9]{32}',a.run_id) and selected and all(0<=i<61 for i in selected) and a.timeout>0,'Invalid arguments');out=(q.ROOT/BASE/a.run_id).resolve();q.require(out.is_relative_to((q.ROOT/BASE).resolve()),'Invalid output directory');return run(q.ROOT,out,selected,a.timeout)
    except (Exception,KeyboardInterrupt) as exc:print('ELF07 REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
