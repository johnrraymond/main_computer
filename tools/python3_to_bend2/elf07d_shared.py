"""ELF07D: isolated, identity-preserving one-slot specialization experiment.
ELF07D2 uses the actual retained partition as its compiler control.
No changes to the production emitter, retained inputs, or default compiler.
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess, tempfile, uuid
from collections import Counter
from pathlib import Path
from . import elf04_accounting as q
from . import elf05_metadata as m
from . import elf06_consolidation as p
from . import elf07_specialization as s

BASE='runtime/reports/elf07d'
FAMILY='90252bab479dd9d2e11adf51032411c52ba1a4ee0f6373c092e46f0b4e703d17'
HELPER=b'elf07d_shared_one_slot'
VALUE=b'elf07d_parameter_value'
IDENT=re.compile(rb'[A-Za-z_][A-Za-z0-9_]*\Z')
# Match the complete pad neighborhood, not merely arbitrary uses of rp.
PAD=rb'\brp\b'
SKIP=re.compile(rb'(?P<skip>'+s.LITERAL+rb'|'+s.COMMENT+rb')|(?P<pad>'+PAD+rb')')
DECL_TYPED=re.compile(rb'\bTerm\s+r0\s*,\s*Term\s+r1\s*,\s*Term\s+r2\s*,\s*Term\s+r3\s*,\s*Term\s+r4\s*,\s*Term\s+r5\s*,\s*Term\s+(?P<pad>rp)\s*,\s*Term\s+r6\b')
DECL_BANK=re.compile(rb'\bTerm\s+r0\s*,\s*r1\s*,\s*r2\s*,\s*r3\s*,\s*r4\s*,\s*r5\s*,\s*(?P<pad>rp)\s*,\s*r6\b')
FORWARD=re.compile(rb'(?:\bWL_FID_[A-Za-z0-9_]+|\bwl_tab\s*\[[^;\n]*\])\s*\(\s*e\s*,\s*sp\s*,\s*seq\s*,\s*rn\s*,\s*r0\s*,\s*r1\s*,\s*r2\s*,\s*r3\s*,\s*r4\s*,\s*r5\s*,\s*(?P<pad>rp)\s*,\s*r6\b')
# Reject source-level constant-expression-sensitive constructs in the pilot.
SENSITIVE={b'sizeof',b'_Alignof',b'alignof',b'_Generic',b'__builtin_constant_p',b'__builtin_choose_expr',b'case',b'asm',b'__asm',b'__asm__',b'typeof',b'__typeof__',b'_Static_assert',b'static',b'enum',b'goto',b'__builtin_object_size',b'__builtin_dynamic_object_size'}

def tokens(data):return [x for x in s.TOKENS.finditer(data) if x.lastgroup!='skip']
def pad_audit(data):
    allowed={};counts=Counter()
    for kind,pattern in [('typed_declaration',DECL_TYPED),('register_bank',DECL_BANK),('evaluator_forward',FORWARD)]:
        for hit in pattern.finditer(data):allowed[hit.start('pad')]=kind
    bad=[];total=0
    for hit in SKIP.finditer(data):
        if hit.lastgroup!='pad':continue
        total+=1;kind=allowed.get(hit.start())
        if kind:counts[kind]+=1
        elif len(bad)<12:bad.append(dict(offset=hit.start(),context=s.excerpt(data,hit.start(),120)))
    return dict(total=total,classified=sum(counts.values()),counts=dict(counts),unclassified=total-sum(counts.values()),examples=bad,status='PAD_FORWARD_ONLY' if total and total==sum(counts.values()) else 'PAD_UNPROVED')

def arg_names(args):
    # The actual ABI is an Env, stack pointer, two u32 words, then Term words.
    chunks=args.strip()[1:-1].split(b',');names=[];types=[]
    for ch in chunks:
        match=re.fullmatch(rb'\s*(Env|Term\s*\*|u32|Term)\s*([A-Za-z_][A-Za-z0-9_]*)\s*',ch)
        q.require(match,'Unsupported evaluator argument declaration: '+repr(ch[:80]));types.append(re.sub(rb'\s+',b'',match[1]));names.append(match[2])
    q.require(names[:11]==[b'e',b'sp',b'seq',b'rn',b'r0',b'r1',b'r2',b'r3',b'r4',b'r5',b'rp'] and names[11:]==[f'r{i}'.encode() for i in range(6,len(names)-5)] and types[:4]==[b'Env',b'Term*',b'u32',b'u32'] and all(t==b'Term' for t in types[4:]),'Unexpected evaluator ABI')
    return names

def rewrite(data, selected, *, require_preserve_none=True):
    """Only one varying ordinary positive decimal int; no target variation.
    Preserve every original named function; each becomes a mandatory-tail wrapper.
    The shared function captures the pad before any shadowing by WL_BANK.
    """
    audit=pad_audit(data);q.require(audit['status']=='PAD_FORWARD_ONLY','Unproved padding transport: '+json.dumps(audit))
    q.require(HELPER not in data and VALUE not in data,'Reserved experiment name collision')
    defs=[];seen=set()
    for kind,name,start,end,parts in s.functions(data):
        if kind!='definition' or name.decode() not in selected:continue
        q.require(name not in seen,'Duplicate selected definition');seen.add(name);prefix,args,body=parts
        q.require(b'noinline' in prefix and b'static' in prefix and (not require_preserve_none or b'preserve_none' in prefix),'Unexpected function attributes')
        ts=tokens(body);defs.append((name,start,end,prefix,args,body,ts))
    q.require(len(defs)==len(selected) and len(defs)>=2,'Incomplete or singleton selected family')
    ref=defs[0];names=arg_names(ref[4]);signature=[x.group() for x in tokens(ref[3]+b' '+ref[4])]
    base=[x.group() for x in ref[6]];vary=set()
    for name,start,end,prefix,args,body,ts in defs:
        q.require([x.group() for x in tokens(prefix+b' '+args)]==signature,'Signature mismatch');q.require(len(ts)==len(base),'Body length mismatch')
        vary.update(i for i,(a,b) in enumerate(zip(base,(x.group() for x in ts))) if a!=b)
    q.require(len(vary)==1,'Expected exactly one varying body token');idx=next(iter(vary))
    q.require(not (set(base)&SENSITIVE),'Constant-expression-sensitive construct present')
    q.require(idx>0 and idx+1<len(base),'Invalid varying position')
    # Restrict to ordinary expression contexts; no declaration specifiers,
    # case labels, array declarators, attribute arguments or bare initializers.
    q.require(base[idx-1] in (b'(',b'+',b'-',b'*',b'/',b'%',b'=',b'==',b'!=',b'<',b'>',b'<=',b'>=',b'&',b'|',b'^',b'<<',b'>>',b',') and base[idx+1] in (b')',b'+',b'-',b'*',b'/',b'%',b';',b',',b']',b'&',b'|',b'^',b'<<',b'>>',b'==',b'!=',b'<',b'>',b'<=',b'>='),'Unsupported parameter expression context')
    values={};excluded=[]
    for name,_,_,_,_,_,ts in defs:
        v=ts[idx].group()
        if re.fullmatch(rb'[1-9][0-9]*',v) and int(v)<=2147483647:values[name]=v
        else:excluded.append(name.decode())
    q.require(len(set(values.values()))>=2,'No supported varying positive signed-int subset')
    # The reference supplies the shared shape even if its value is excluded.
    defs=[row for row in defs if row[0] in values]
    a=ref[6][idx];body=ref[5][:a.start()]+b'('+VALUE+b')'+ref[5][a.end():];q.require(body.startswith(b'{'),'Malformed body');body=b'{ const int '+VALUE+b' = (int)rp; '+body[1:]
    shared=ref[3]+b' '+HELPER+ref[4]+b' '+body+b'\n'
    edits=[]
    for name,start,end,prefix,args,original,ts in defs:
        # Name offset points after the prefix: insert shared definition at the
        # original prefix start, never inside the original declaration.
        bs=end-len(original);q.require(data[bs:end]==original,'Body span mismatch')
        call=b', '.join(b'(Term)'+values[name] if n==b'rp' else n for n in names)
        wrapper=b'{ __attribute__((musttail)) return '+HELPER+b'('+call+b'); }'
        edits.append((bs,end,wrapper))
    first=ref[1];prefix_start=first
    while prefix_start and data[prefix_start-1:prefix_start].isspace():prefix_start-=1
    prefix_start-=len(ref[3]);q.require(data[prefix_start:prefix_start+len(ref[3])]==ref[3],'Cannot locate first definition prefix')
    edits.append((prefix_start,prefix_start,shared));result=data
    for a,b,v in sorted(edits,reverse=True):result=result[:a]+v+result[b:]
    manifest=dict(pad_audit=audit,functions=len(defs),excluded_members=excluded,argument_count=len(names),varying_body_token=idx,context=[t.decode('ascii','backslashreplace') for t in base[max(0,idx-12):idx+13]],parameter_values={k.decode():int(v) for k,v in values.items()},helper=HELPER.decode(),reference_body=ref[5].decode('utf-8','backslashreplace'),shared_body=body.decode('utf-8','backslashreplace'))
    return result,manifest

def native_fixture(cc,out,width,timeout,*,preserve=True):
    out.mkdir();regs=[f'r{i}' for i in range(width)];regs.insert(6,'rp');args='Env e, Term* sp, u32 seq, u32 rn, '+', '.join('Term '+r for r in regs);allargs='e, sp, seq, rn, '+', '.join(regs)
    attr='__attribute__((preserve_none)) ' if preserve else ''
    prefix='static __attribute__((noinline)) '+attr+'Term ';ns=['WL_FID_SOG_f1','WL_FID_SOG_f2']
    # Bend's Env occupies two machine words, not one. Both are live here.
    source='typedef unsigned long long Term; typedef unsigned u32; typedef struct {Term* mem; Term* alc;} Env;\n_Static_assert(sizeof(Env)==2*sizeof(void*), \"two-word environment required\");\n'+'\n'.join(prefix+n+'('+args+');' for n in ns)+'\n'
    source+='typedef Term ('+attr+'*WlFn)('+args+');\nstatic WlFn const wl_tab[]={'+', '.join(ns)+'};\n'
    for i,n in enumerate(ns):source+=prefix+n+'('+args+'){ r0 = r0 + ('+str(7+i)+'); if(rn==0) return r0 + e.mem[0] + e.alc[0]; rn--; __attribute__((musttail)) return wl_tab[seq]('+allargs+'); }\n'
    source+='int main(void){ Term mem[1]={11}, alc[1]={13}; Env e={mem,alc}; Term stack[2]={0}; Term* sp=stack; u32 seq=0,rn=100000; static Term '+', '.join(regs)+'; WlFn volatile address0=wl_tab[0], address1=wl_tab[1]; if(address0==address1)return 1; Term a=wl_tab[0]('+allargs+'); seq=1; Term b=wl_tab[1]('+allargs+'); return a!=700031 || b!=800032; }\n'
    data=source.encode();variant,plan=rewrite(data,ns,require_preserve_none=preserve);result={}
    for label,code in [('reference',data),('shared',variant)]:
        f=out/(label+'.c');f.write_bytes(code);exe=out/label;cmd=[str(cc),'-std=c11','-Oz','-Werror=ignored-attributes','-Werror=unknown-attributes',str(f),'-o',str(exe)];execute(cmd,out,out/(label+'.compile.log'),timeout);execute([str(exe)],out,out/(label+'.execute.log'),60);result[label]=dict(status='PASS',sha256=q.digest(exe),bytes=exe.stat().st_size)
    return dict(status='FIXTURE_DIFFERENTIAL_PASS',environment_words=2,register_words=width+1,argument_count=plan['argument_count'],preserve_none=preserve,tail_steps_per_arm=100000,arms=result)

def table_slots(path):
    with p.Object(path) as e:
        tables=[x for x in e.symbols if x[0]=='wl_tab' and x[1]==1 and x[5]>0];q.require(len(tables)==1,'Unique wl_tab required');_,_,_,sec,start,size=tables[0];q.require(size%8==0,'Invalid dispatch table size')
        byaddr={};duplicates=set()
        for n,t,b,sc,at,sz in e.symbols:
            if t==2 and n.startswith('WL_FID_') and sz:
                if (sc,at) in byaddr:duplicates.add((sc,at))
                byaddr[sc,at]=n
        slots={}
        for at,kind,sym,add in e.relocs[sec]:
            if start<=at<start+size:
                n,t,b,sc,value,sz=e.symbols[sym];key=(sc,value+add);q.require(kind==1 and (at-start)%8==0 and key in byaddr and key not in duplicates,'Unresolved or aliased wl_tab slot');slots[(at-start)//8]=byaddr[key]
        q.require(set(slots)==set(range(size//8)),'Incomplete wl_tab relocations');return [slots[i] for i in range(size//8)]

def census(root,run,auth):
    paths=[root/s.BASE/run/'report.json'] if run else sorted((root/s.BASE).glob('*/report.json'));valid=[]
    for path in paths:
        r=q.read(path)
        if r.get('status')=='ELF07_SOURCE_PATTERNS_MEASURED' and r.get('mapping_status')=='ALL_UNAMBIGUOUS_NATIVE_NAMES_MAPPED' and r.get('selected_partitions')==list(range(61)) and r.get('authority')==auth and r.get('coverage',{}).get('matched_native_ranges')==449198 and r.get('coverage',{}).get('matched_native_bytes')==79086762 and not any(r['coverage'].get(k) for k in ('unmatched_native_ranges','unmatched_source_definitions','ambiguous_native_names','duplicate_source_definitions')):valid.append((path,r))
    q.require(len(valid)==1,'Specify --census-run for exactly one completed full ELF07 report');path,r=valid[0];q.require(r['inventory']['path']=='specializations.jsonl' and r['inventory']['rows']==449198,'Unexpected census inventory');ip=q.verify(path.parent/'specializations.jsonl',r['inventory']['sha256']);return path,r,ip

def diagnostic_tail(log, limit=8192):
    if not log.is_file():return ''
    with log.open('rb') as f:
        f.seek(max(0,log.stat().st_size-limit));return f.read().decode('utf-8','replace')

def execute(cmd,cwd,log,timeout):
    try:
        with log.open('wb') as f:subprocess.run(cmd,cwd=cwd,stdout=f,stderr=subprocess.STDOUT,timeout=timeout,check=True)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f'{exc}; log={log}; diagnostic tail:\n{diagnostic_tail(log)}') from exc

def fixture_recheck(root,out,prior,timeout):
    """Recheck the failed fixture without repeating the retained-C census or link."""
    src,auth=p.packed_authority(root);_,ctx,_=m.verified_link(root,src);binary,_,_,_,specs=ctx
    previous=root/BASE/prior;old=q.read(previous/'report.json')
    q.require(old['schema']=='py2bend.elf07d.v1' and old['authority']==auth and old['status']=='FAIL' and 'fixture/reference' in old.get('diagnostic','').replace('\\','/'),'Prior reference-fixture failure required')
    spec=next(x for x in specs if x['partition']==old['partition']);cc=Path(binary['stages']['ELF_LINK']['command'][0]);q.require(q.digest(cc)==spec['compiler_sha256'],'Compiler identity mismatch')
    width=old['transformation']['argument_count']-5;q.require(width>=7,'Unsupported argument width')
    out.mkdir(parents=True,exist_ok=False);log=previous/'fixture/reference.compile.log';r=dict(schema='py2bend.elf07d1.fixture.v1',status='FAIL',authority=auth,prior_run=prior,prior_report_sha256=q.digest(previous/'report.json'),prior_reference_diagnostic=diagnostic_tail(log),prior_reference_log_sha256=q.digest(log) if log.is_file() else None,compiler_sha256=q.digest(cc),argument_count=width+5,production_promotion=False)
    try:
        r['native_fixture']=native_fixture(cc,out/'fixture',width,timeout)
        r['status']='ELF07D1_FIXTURE_PASS'
    except (Exception,KeyboardInterrupt) as exc:r['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',r);print('ELF07D1',r['status'],out/'report.json',flush=True)
    return 0 if r['status']=='ELF07D1_FIXTURE_PASS' else 1

def compile_object(c,cc,loc,nm,part,work,out,exports,timeout):
    cmd=[str(cc),'-std=c11','-Oz','-fno-lto','-x','cpp-output','-c','program.c','-o','part.o'];execute(cmd,work,out.with_suffix('.compile.log'),timeout);obj=work/'part.o'
    subprocess.run([str(loc),'--redefine-sym',f'main=b03v6_part{part}',str(obj)],check=True,timeout=timeout)
    extra=set(c.exports(nm,obj))-set(exports)
    if extra:
        file=work/'localize.txt';file.write_text('\n'.join(sorted(extra))+'\n');subprocess.run([str(loc),'--localize-symbols='+str(file),str(obj)],check=True,timeout=timeout)
    q.require(c.exports(nm,obj)==exports,'Replacement export mismatch');shutil.copy2(obj,out);return dict(command=cmd,sha256=q.digest(out),**m.object_sections(out))

def link_packed(root,src,out,ctx):
    raw=out.with_name(out.name+'-unstripped');cmd=m.link(root,src,raw,['-Wl,-z,pack-relative-relocs'],ctx);receipt=q.probe(raw,out,'strip_all',shutil.which('strip'));q.require(receipt['load_image_identical'],'Strip load image changed');raw.unlink();return cmd,m.measure(out)

# GNU objdump prints one header per disassembled symbol. Keep only selected
# bodies, not the entire multi-megabyte partition listing. A stack-relative
# instruction is evidence of stack traffic, NOT proof of an allocator spill.
DISASM_HEADER=re.compile(r'^\s*[0-9a-fA-F]+ <([^>]+)>:$')
DISASM_INSN=re.compile(r'^\s*[0-9a-fA-F]+:\s+([^\s]+)(?:\s+(.*))?$')
STACK_OPERAND=re.compile(r'(?<![A-Za-z0-9_])%(?:rsp|rbp|esp|ebp)\b')

def disassembly_summary(lines, names, retained):
    wanted=set(names);rows={};current=None
    for line in lines:
        head=DISASM_HEADER.match(line.rstrip())
        if head:
            current=head[1] if head[1] in wanted else None
            if current:
                q.require(current not in rows,'Ambiguous disassembly symbol '+current)
                rows[current]=dict(instructions=0,stack_relative_operands=0,push_pop=0,call=0,jump=0)
                retained.write(line)
            continue
        if current is None:continue
        ins=DISASM_INSN.match(line.rstrip())
        if not ins:continue
        op,operands=ins[1],ins[2] or '';r=rows[current];retained.write(line)
        r['instructions']+=1
        r['stack_relative_operands']+=int(bool(STACK_OPERAND.search(operands)))
        r['push_pop']+=int(op in ('push','pushq','pop','popq','pushl','popl'))
        r['call']+=int(op in ('call','callq','calll'))
        r['jump']+=int(op.startswith('j'))
    q.require(set(rows)==wanted and all(x['instructions'] for x in rows.values()),'Incomplete selected-function disassembly')
    totals={k:sum(x[k] for x in rows.values()) for k in next(iter(rows.values()))}
    return dict(functions=len(rows),totals=totals,scope='Static instruction counts; stack-register operands include address calculations, ABI argument transport, stack/frame adjustment and possible spills. Not dynamic traffic or compiler spill/liveness proof.',per_function=rows)

def native_evidence(path,names,out,timeout):
    """Inspect real compiled native code without changing compilation flags."""
    objdump=shutil.which('objdump');q.require(objdump,'Certified image has no objdump; cannot inspect native code')
    cmd=[objdump,'-d','-w','--no-show-raw-insn','-M','att',str(path)]
    # Use a temporary file to bound memory and avoid retaining unrelated code.
    with tempfile.TemporaryDirectory(prefix='elf07d-disasm-') as td:
        raw=Path(td)/'disassembly.txt';execute(cmd,path.parent,raw,timeout)
        with raw.open(encoding='utf-8',errors='replace') as f, out.open('w',encoding='utf-8',newline='\n') as kept:
            result=disassembly_summary(f,names,kept)
    result.update(tool_sha256=q.digest(Path(objdump)),object_sha256=q.digest(path),disassembly_sha256=q.digest(out),disassembly=out.name,command=cmd)
    return result

def source_evidence(manifest):
    """Record exact body-level call and register-name evidence, not liveness."""
    result={}
    for arm,key in [('reference','reference_body'),('shared','shared_body')]:
        ts=[m.group().decode('ascii','backslashreplace') for m in tokens(manifest[key].encode())]
        counts=Counter(t for t in ts if re.fullmatch(r'r(?:p|[0-9]+|n)',t))
        result[arm]=dict(tokens=len(ts),register_mentions=dict(sorted(counts.items())),musttail_tokens=ts.count('musttail'),dispatch_table_mentions=ts.count('wl_tab'))
    return dict(scope='Lexical body witness; declarations, shadowed variables and forwarding are included. Not a dataflow or register liveness proof.',**result)

def real_control_admitted(r):
    """New admission path does not pretend a synthetic fixture passed."""
    evidence=r.get('actual_source_control',{})
    return (r.get('schema')=='py2bend.elf07d.v2' and
            r.get('control_status')=='BYTE_IDENTICAL_PACKED_EXECUTABLE' and
            evidence.get('status')=='ACTUAL_RETAINED_PARTITION_COMPILED' and
            evidence.get('control_sha256')==p.PACK_SHA and
            evidence.get('reference_dispatch_slots')==r.get('dispatch_slots_preserved') and
            isinstance(evidence.get('reference_dispatch_slots'),int) and evidence['reference_dispatch_slots']>0 and
            r.get('control_elf',{}).get('sha256')==p.PACK_SHA and
            r.get('control_elf',{}).get('bytes')==118331472 and
            r.get('native_comparison',{}).get('status')=='MEASURED' and
            all(re.fullmatch('[a-f0-9]{64}',r.get(k,{}).get('sha256','')) for k in ('control_object','candidate_object')) and
            r.get('native_comparison',{}).get('reference',{}).get('object_sha256')==r.get('control_object',{}).get('sha256') and
            r.get('native_comparison',{}).get('candidate',{}).get('object_sha256')==r.get('candidate_object',{}).get('sha256'))

def pilot(root,out,part,run,timeout):
    src,auth=p.packed_authority(root);c,ctx,byid=m.verified_link(root,src);binary,elf,_,_,specs=ctx;out.mkdir(parents=True,exist_ok=False);report=dict(schema='py2bend.elf07d.v2',status='FAIL',phase='CENSUS_VERIFICATION',authority=auth,partition=part,family=FAMILY,production_promotion=False,publication=False,release_candidate=False)
    try:
        path,cr,ip=census(root,run,auth);report['census']=dict(run=path.parent.name,report_sha256=q.digest(path),inventory_sha256=q.digest(ip));w=next(x for x in cr['partitions'] if x['partition']==part);selected={}
        for line in ip.open(encoding='utf-8'):
            row=json.loads(line)
            if row['partition']==part and row['combined']==FAMILY:
                q.require(row['name'] not in selected,'Duplicate inventory name');selected[row['name']]=row
        q.require(len(selected)>=2,'Selected partition lacks repeated target family');report['selected_native_bytes']=sum(x['native_bytes'] for x in selected.values());report['selected_functions']=len(selected)
        spec=next(x for x in specs if x['partition']==part);folder=elf.parent/f'part{part:03}';cc=Path(binary['stages']['ELF_LINK']['command'][0]);loc=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');q.require(nm and q.digest(cc)==spec['compiler_sha256'] and q.digest(loc)==spec['localizer_sha256'],'Tool identity mismatch')
        for name,h in spec['inputs'].items():q.verify(folder/name,h)
        q.require(q.digest(byid[part])==w['object_sha256'] and spec['inputs']['program.c']==w['source_sha256'],'Census source/object mismatch');base_slots=table_slots(byid[part]);q.require(set(selected)<=set(base_slots),'Selected definition outside dispatch table');report['baseline_object']=m.object_sections(byid[part]);exports=c.exports(nm,byid[part]);q.save(out/'report.json',report)
        with tempfile.TemporaryDirectory(prefix='elf07d-') as td:
            work=Path(td);pp=work/'program.c';report['phase']='PREPROCESS_AND_VERIFY';q.save(out/'report.json',report);execute([str(cc),'-std=c11','-Oz','-fno-lto','-E','-P','program.c','-o',str(pp)],folder,out/'preprocess.log',timeout);q.verify(pp,w['preprocessed_sha256']);data=pp.read_bytes();checked=set()
            for kind,name,start,end,parts in s.functions(data):
                if kind=='definition' and name.decode() in selected:
                    row=selected[name.decode()];q.require(start==row['preprocessed_offset'] and end==row['preprocessed_end'] and s.normalize(*parts)[2].hex()==FAMILY,'Family census mismatch');checked.add(name.decode())
            q.require(checked==set(selected),'Incomplete census verification');report['padding']=pad_audit(data);q.save(out/'report.json',report)
            report['phase']='TRANSFORM_SOURCE';q.save(out/'report.json',report);transformed,manifest=rewrite(data,selected);report['transformation']={k:v for k,v in manifest.items() if k not in ('reference_body','shared_body','parameter_values')};q.save(out/'transformation.json',manifest);report['transformation_sha256']=q.digest(out/'transformation.json');effective=set(manifest['parameter_values']);report['transformed_native_bytes']=sum(selected[n]['native_bytes'] for n in effective);report['transformed_source_sha256']=hashlib.sha256(transformed).hexdigest();q.save(out/'report.json',report)
            report['phase']='ACTUAL_CONTROL_COMPILE';report['source_evidence']=source_evidence(manifest);report['actual_source_control']=dict(status='PENDING',synthetic_fixture='RETIRED_FROM_ADMISSION',reason='Both synthetic reference fixtures failed certified Clang 19 register allocation before SLH compilation');q.save(out/'report.json',report);print('ELF07D2 ACTUAL CONTROL COMPILE',part,flush=True);control=out/'control.o';report['control_object']=compile_object(c,cc,loc,nm,part,work,control,exports,timeout);q.require(table_slots(control)==base_slots,'Control dispatch slots changed');
            # Recompile unchanged preprocessed source first. Require exact packed
            # stripped executable identity, not a merely similar object size.
            report['phase']='ACTUAL_CONTROL_LINK';q.save(out/'report.json',report);control_elf=out/'control-elf';report['control_link'],report['control_elf']=link_packed(root,src,control_elf,(c,ctx,{**byid,part:control}));q.verify(control_elf,p.PACK_SHA,118331472);control_elf.unlink();report['control_status']='BYTE_IDENTICAL_PACKED_EXECUTABLE';report['actual_source_control'].update(status='ACTUAL_RETAINED_PARTITION_COMPILED',control_sha256=p.PACK_SHA,reference_dispatch_slots=len(base_slots));q.save(out/'report.json',report)
            report['phase']='REFERENCE_NATIVE_EVIDENCE';q.save(out/'report.json',report);ref_evidence=native_evidence(control,effective,out/'reference-functions.asm',timeout);report['native_comparison']=dict(status='REFERENCE_MEASURED',reference={k:v for k,v in ref_evidence.items() if k!='per_function'});q.save(out/'report.json',report)
            report['phase']='CANDIDATE_COMPILE';q.save(out/'report.json',report);pp.write_bytes(transformed);del transformed,data;print('ELF07D SHARED COMPILE',part,flush=True);obj=out/'part.o';report['candidate_object']=compile_object(c,cc,loc,nm,part,work,obj,exports,timeout)
            report['phase']='CANDIDATE_NATIVE_EVIDENCE';q.save(out/'report.json',report);q.require(table_slots(obj)==base_slots,'Dispatch order or physical identity changed');rows,_=p.scan(obj,part);native={n:r for r in rows for n in r['names']};q.require(HELPER.decode() in native and all(n in native and native[n]['names']==[n] for n in effective),'Shared implementation or distinct wrappers missing');report['wrapper_and_shared_native_bytes']=sum(native[n]['bytes'] for n in effective)+native[HELPER.decode()]['bytes'];report['dispatch_slots_preserved']=len(base_slots)
            candidate_evidence=native_evidence(obj,effective|{HELPER.decode()},out/'candidate-functions.asm',timeout);q.save(out/'native-comparison.json',dict(reference=ref_evidence,candidate=candidate_evidence));report['native_comparison'].update(status='MEASURED',candidate={k:v for k,v in candidate_evidence.items() if k!='per_function'},detail_sha256=q.digest(out/'native-comparison.json'),reference_minus_candidate={k:v-candidate_evidence['totals'][k] for k,v in ref_evidence['totals'].items()});q.save(out/'report.json',report)
            report['phase']='CANDIDATE_LINK_AND_ACCOUNT';q.save(out/'report.json',report);dest=out/'slh-linux-x86_64';report['candidate_link'],report['candidate']=link_packed(root,src,dest,(c,ctx,{**byid,part:obj}));ref=root/'runtime/reports/elf05'/p.PACK_RUN/'A/slh-linux-x86_64';report['baseline']=m.measure(ref);q.require(report['candidate']['security']==report['baseline']['security'],'Security/dependency change');q.require(report['candidate']['relocations']['relative_total']==report['baseline']['relocations']['relative_total'],'Relative relocation count changed');q.require(report['candidate']['unwind']['gnu_eh_frame_segment'],'Unwind index missing');report['saved_bytes']=report['baseline']['bytes']-report['candidate']['bytes'];report['category_saved_bytes']={k:v-report['candidate']['category_bytes'].get(k,0) for k,v in report['baseline']['category_bytes'].items()};q.require(p.packed_authority(root)[1]==auth,'Reference authority changed');m.verified_link(root,src);q.verify(ip,report['census']['inventory_sha256']);report['phase']='COMPLETE';report['status']='ELF07D_EXPERIMENT_LINKED_NOT_QUALIFIED' if report['saved_bytes']>0 else 'ELF07D_NO_NET_SAVINGS'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',report);print('ELF07D',report['status'],out/'report.json',flush=True)
    return 0 if report['status'] in ('ELF07D_EXPERIMENT_LINKED_NOT_QUALIFIED','ELF07D_NO_NET_SAVINGS') else 1

def accept(root,out):
    src,auth=p.packed_authority(root);rp=out/'report.json';r=q.read(rp);rh=q.digest(rp)
    q.require(r['status']=='ELF07D_EXPERIMENT_LINKED_NOT_QUALIFIED' and r['authority']==auth and r['saved_bytes']>0 and real_control_admitted(r),'Positive-savings D2 build with actual retained-source control required')
    q.verify(out/'control.o',r['control_object']['sha256']);q.verify(out/'native-comparison.json',r['native_comparison']['detail_sha256'])
    for arm in ('reference','candidate'):
        witness=r['native_comparison'][arm];q.require(witness['disassembly']==arm+'-functions.asm','Unexpected disassembly path');q.verify(out/witness['disassembly'],witness['disassembly_sha256'])
    d=r['candidate'];dest=q.verify(out/'slh-linux-x86_64',d['sha256'],d['bytes']);q.require(m.measure(dest)==d,'Candidate accounting drift');q.verify(out/'part.o',r['candidate_object']['sha256']);q.verify(out/'transformation.json',r['transformation_sha256'])
    ref=root/'runtime/reports/elf05'/p.PACK_RUN/'A/slh-linux-x86_64';q.require(m.measure(ref)==r['baseline'] and r['baseline']['bytes']-d['bytes']==r['saved_bytes'] and d['security']==r['baseline']['security'],'Baseline accounting drift')
    return accept_pair(root,out,ref,d,rh,auth, schema='py2bend.elf07d.operational.v2', marker='ELF07D_EXPERIMENT_REQUESTED_GATES_PASS', label='ELF07D2', reference_kind='LOCAL_UNPUBLISHED_ELF07D2_REFERENCE_SLH', candidate_kind='LOCAL_UNPUBLISHED_ELF07D_SHARED_SLH')

def accept_pair(root,out,ref,d,rh,auth,*,schema,marker,label,reference_kind,candidate_kind):
    """Shared, hash-pinned two-arm operational lab; caller admits its build first."""
    from tools.native_managed import candidate as c,run as lab
    rp=out/'report.json';dest=out/'slh-linux-x86_64';output_label=label
    run=out/'acceptance'/uuid.uuid4().hex;run.mkdir(parents=True)
    result=dict(schema=schema,status='FAIL',sha256=d['sha256'],bytes=d['bytes'],build_sha256=rh,source_sha256=p.PACK_SHA,production_promotion=False,publication=False,gates={},arms={},scope='Same pinned independent eight-gate operational suite on the packed reference and transformed executable, with identical source and peer input fingerprints. Not targeted proof of execution of every transformed FID, exhaustive semantic equivalence, or performance qualification.')
    try:
        seh=c.pinned_seh(root);q.require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux required');image=lab.build_image(run);result['image']=image;q.save(run/'report.json',result)
        peer_witness=None;seh_witness=None
        for label,exe,sha,size,kind in [('reference',ref,p.PACK_SHA,118331472,reference_kind),('candidate',dest,d['sha256'],d['bytes'],candidate_kind)]:
            arm=run/label;arm.mkdir();stage=arm/'artifacts';attempted=False;row=dict(status='FAIL');result['arms'][label]=row
            try:
                assets=c.stage_pair(stage,exe,seh,candidate_name='slh-linux-x86_64');q.require(assets['slh-linux-x86_64']==(size,sha),'Staged identity mismatch');row['assets']=assets
                if seh_witness is None:seh_witness=assets[seh.name]
                else:q.require(assets[seh.name]==seh_witness,'Reference/candidate SEH differs')
                staged=arm/'inputs';row['inputs']=lab.stage_inputs(root,staged,'combined');data=q.read(staged/'input-manifest.json');peer=dict(source_revision=data['source_revision'],source_and_peer_sha256=data['source_and_peer_sha256'])
                if peer_witness is None:peer_witness=peer;result['peer_witness_sha256']=hashlib.sha256(json.dumps(peer,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                else:q.require(peer==peer_witness,'Reference/candidate peer inputs differ')
                prov=dict(kind=kind,slh_sha256=sha,source_sha256=p.PACK_SHA,build_sha256=rh,seh_origin=lab.TAG,peer_source_revision=lab.SOURCE);data.update(release_assets=assets,artifact_provenance=prov);lab.save(staged/'input-manifest.json',data);row['inputs']['input_manifest_sha256']=q.digest(staged/'input-manifest.json');row['artifact_provenance']=prov;q.save(run/'report.json',result)
                attempted=True;g=lab.run_guest(arm,image,staged,stage,'combined');row['gate']=g
                if label=='candidate':result['gates']['combined']=g
                q.require(c.admit_guest('combined',g,assets,prov,diagnostic=False),label+' eight-gate acceptance failed');q.verify(exe,sha,size);q.verify(seh,assets[seh.name][1],assets[seh.name][0]);row['status']='PASS'
            finally:
                if stage.exists() and (not attempted or row.get('gate',{}).get('cleanup_exit')==0):
                    shutil.rmtree(stage)
                q.save(run/'report.json',result)
        reference=result['arms']['reference']['gate']['guest']['gates'];candidate=result['arms']['candidate']['gate']['guest']['gates'];q.require(set(reference)==set(candidate)==q.GATES and all(reference[k]['status']==candidate[k]['status']=='PASS' for k in q.GATES),'Differential gate mismatch');result['gate_comparison']={k:dict(reference=reference[k]['status'],candidate=candidate[k]['status']) for k in sorted(q.GATES)}
        q.verify(dest,d['sha256'],d['bytes']);q.verify(rp,rh);q.require(p.packed_authority(root)[1]==auth,'Baseline changed');result['status']=marker
    except (Exception,KeyboardInterrupt) as exc:result['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(run/'report.json',result);print(output_label,result['status'],run/'report.json',flush=True)
    return 0 if result['status']==marker else 1

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('action',choices=['pilot','accept','fixture']);a.add_argument('--run-id',required=True);a.add_argument('--census-run');a.add_argument('--prior-run');a.add_argument('--part',type=int,default=1);a.add_argument('--timeout',type=int,default=1800);args=a.parse_args(argv)
    try:
        if args.action=='fixture':
            q.require(re.fullmatch('[a-f0-9]{32}',args.run_id) and args.prior_run and re.fullmatch('[a-f0-9]{32}',args.prior_run) and args.timeout>0,'Fixture recheck requires --prior-run and new --run-id')
            return fixture_recheck(q.ROOT,q.ROOT/'runtime/reports/elf07d-fixture'/args.run_id,args.prior_run,args.timeout)
        q.require(re.fullmatch('[a-f0-9]{32}',args.run_id) and (args.census_run is None or re.fullmatch('[a-f0-9]{32}',args.census_run)) and 0<=args.part<61 and args.timeout>0,'Invalid arguments');return pilot(q.ROOT,q.ROOT/BASE/args.run_id,args.part,args.census_run,args.timeout) if args.action=='pilot' else accept(q.ROOT,q.ROOT/BASE/args.run_id)
    except (Exception,KeyboardInterrupt) as exc:print('ELF07D REFUSED',type(exc).__name__,str(exc),flush=True);return 2
if __name__=='__main__':raise SystemExit(main())
