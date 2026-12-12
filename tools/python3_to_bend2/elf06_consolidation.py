"""ELF06A: read-only native function census and relocation-aware candidate mining.
ELF06B: optional function-section/ICF feasibility probe, not an admitted derivative.
"""
from __future__ import annotations
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
from . import elf04_accounting as q
from . import elf05_metadata as m

BASE='runtime/reports/elf06'
PACK_RUN='fe2e55abebdc4249b4be1ef10a3c6fbe'
PACK_ACCEPT='711484e9b9674f4a8ed72295aa46d0f3'
PACK_SHA='c9db94ff5ba3b0f594e54233757d2d745a33b8a0d6600f69ba550a4e06947c4f'
# x86-64 RELA field widths. Unsupported types exclude the containing function.
WIDTH={1:8,2:4,3:4,4:4,9:4,10:4,11:4,12:2,13:2,14:1,15:1,
       16:8,17:8,18:8,19:4,20:4,21:4,22:4,23:4,24:8,25:8,26:4,41:4,42:4}
PC32={2,4,9,41,42}

class Object(q.ELF):
    def parse(self):
        self.size=len(self.mm)
        q.require(self.mm[:7]==b'\x7fELF\x02\x01\x01','Expected ELF64 little-endian')
        _,kind,machine,version,_,_,off,_,eh,_,pn,sh,n,idx=self.unpack('<16sHHIQQQIHHHHHH',0)
        q.require(kind==1 and machine==62 and version==1 and eh==64 and pn==0 and sh==64 and 0<idx<n<65535,'Unsupported ET_REL layout')
        self.bounds(off,n*64);self.sections=[]
        for i in range(n):
            s=dict(zip(('name_offset','type','flags','addr','offset','size','link','info','align','entsize'),self.unpack('<IIQQQQIIQQ',off+64*i)))
            s['index']=i
            if s['type']!=8:self.bounds(s['offset'],s['size'])
            self.sections.append(s)
        strings=self.sections[idx];q.require(strings['type']==3,'Invalid section strings')
        for s in self.sections:s['name']=self.string(strings,s['name_offset'])
        tables=[s for s in self.sections if s['type']==2]
        q.require(len(tables)==1,'Expected one static symbol table');t=tables[0];self.table=t['index']
        q.require(t['entsize']==24 and t['size']%24==0 and t['link']<n and self.sections[t['link']]['type']==3,'Invalid symbols')
        strings=self.sections[t['link']];self.symbols=[]
        for pos in range(t['offset'],t['offset']+t['size'],24):
            name,info,other,section,value,size=self.unpack('<IBBHQQ',pos)
            self.symbols.append((self.string(strings,name),info&15,info>>4,section,value,size))
        self.relocs=defaultdict(list)
        for s in self.sections:
            if s['type']==9:raise ValueError('Unexpected REL rather than RELA')
            if s['type']!=4:continue
            q.require(s['entsize']==24 and s['size']%24==0 and s['link']==self.table and 0<s['info']<n,'Invalid relocation table')
            for p in range(s['offset'],s['offset']+s['size'],24):
                at,info,add=self.unpack('<QQq',p);sym=info>>32;kind=info&0xffffffff
                q.require(sym<len(self.symbols) and at<self.sections[s['info']]['size'],'Invalid relocation')
                self.relocs[s['info']].append((at,kind,sym,add))
        for rs in self.relocs.values():rs.sort()


def addrsig_report(path):
    """LLVM address-significance table uses symbol indices, not names.
    Localization with GNU objcopy can invalidate the link or reorder indices.
    Do not treat a present section as usable metadata without checking it.
    """
    with Object(path) as e:
        tables=[s for s in e.sections if s['type']==0x6fff4c03 or s['name']=='.llvm_addrsig']
        if not tables:return dict(status='ABSENT')
        if len(tables)!=1:return dict(status='AMBIGUOUS')
        s=tables[0];r=dict(bytes=s['size'],symbol_table_link=s['link'],actual_symbol_table=e.table)
        if s['link']!=e.table:return dict(**r,status='INVALID_SYMBOL_TABLE_LINK')
        values=[];value=shift=0
        for byte in e.mm[s['offset']:s['offset']+s['size']]:
            value|=(byte&127)<<shift
            if byte&128:
                shift+=7
                if shift>63:return dict(**r,status='INVALID_ULEB128')
            else:
                if value>=len(e.symbols):return dict(**r,status='INVALID_SYMBOL_INDEX')
                name,typ,bind,sec,at,size=e.symbols[value]
                values.append((name,typ,e.sections[sec]['name'] if 0<sec<len(e.sections) else sec,at,size));value=shift=0
        if shift:return dict(**r,status='TRUNCATED_ULEB128')
        return dict(**r,status='STRUCTURALLY_VALID_NOT_PROVEN_COMPLETE',entries=len(values),target_witness_sha256=hkey(b'',sorted(values,key=repr)),sample=values[:12])


def family(name):
    for pattern,label in ((r'^WL_FID_', 'WL_FID'),(r'^spin_', 'spin'),(r'^v6_req', 'bridge_request'),(r'^v6_reg','bridge_registration'),(r'^SO[FG]_', 'SOF_SOG')):
        if re.match(pattern,name):return label
    return 'other'


def hkey(data,rels):
    h=hashlib.sha256();h.update(data);h.update(b'\0RELA\0');h.update(json.dumps(rels,separators=(',',':'),ensure_ascii=True).encode());return h.hexdigest()


def scan(path,partition):
    with Object(path) as e:
        # Alias collapse; overlapping intervals are excluded, not double counted.
        aliases=defaultdict(list);bysec=defaultdict(list)
        for name,typ,bind,sec,at,size in e.symbols:
            if typ!=2 or not size or not 0<sec<len(e.sections):continue
            s=e.sections[sec]
            if not s['flags']&4:continue
            q.require(s['type']!=8 and at+size<=s['size'],'Function outside executable section')
            aliases[(sec,at,size)].append((name,bind))
        for key in sorted(aliases):bysec[key[0]].append(key)
        kept={};starts={};excluded=0
        for sec,keys in bysec.items():
            groups=[];end=-1
            for k in keys:
                if k[1]>=end:groups.append([k]);end=k[1]+k[2]
                else:groups[-1].append(k);end=max(end,k[1]+k[2])
            kept[sec]=[g[0] for g in groups if len(g)==1];starts[sec]=[k[1] for k in kept[sec]];excluded+=sum(len(g) for g in groups if len(g)>1)
        def containing(sec,at):
            if sec not in starts:return None
            i=bisect_right(starts[sec],at)-1
            if i<0:return None
            k=kept[sec][i];return k if at<k[1]+k[2] else None
        def names(k):return sorted({n for n,b in aliases[k]})
        # Explicit allocated non-code references into function ranges are address-use
        # evidence. Unwind references are metadata, not function identity evidence.
        address=Counter();direct=Counter();unknown=Counter();reltypes=Counter();unresolved=Counter()
        def describe(sym,add,kind):
            name,typ,bind,sec,value,size=e.symbols[sym]
            if sec==0:return ('undefined',name,add),('undefined',name,add),None
            if not 0<sec<len(e.sections):return ('special',sec,name,value,add),('special',sec,name,value,add),None
            s=e.sections[sec];bias=4 if kind in PC32 else 0
            k=containing(sec,value+add+bias) if s['flags']&4 else None
            # Never assume PC32 always has a four-byte instruction-end bias.
            # This resolution is a candidate-name heuristic, not proof.
            if k:
                d=value+add+bias-k[1]
                named=('function',names(k),d,bias)
            elif typ==3:named=('section',s['name'],value+add)
            else:named=('symbol',s['name'],name,add)
            exact=('object',partition,sec,value+add)
            return named,exact,k
        for sec,rs in e.relocs.items():
            s=e.sections[sec]
            for at,kind,sym,add in rs:
                reltypes[str(kind)]+=1
                if not s['flags']&2 or s['name'].startswith(('.eh_frame','.gcc_except_table','.debug')):continue
                named,exact,k=describe(sym,add,kind)
                target=e.symbols[sym]
                if k is None:
                    if 0<target[3]<len(e.sections) and e.sections[target[3]]['flags']&4:unresolved[s['name']]+=1
                    continue
                if not s['flags']&4:address[k]+=1
                elif kind in (2,4) and at>0 and e.mm[s['offset']+at-1] in (0xe8,0xe9):direct[k]+=1
                else:unknown[k]+=1
        rows=[];unsupported=Counter();text=sum(s['size'] for s in e.sections if s['flags']&4 and s['type']!=8)
        for sec,keys in kept.items():
            s=e.sections[sec];rs=e.relocs.get(sec,[]);positions=[r[0] for r in rs]
            for k in keys:
                _,at,size=k;raw=e.mm[s['offset']+at:s['offset']+at+size];data=bytearray(raw);shape=[];named=[];exact=[];valid=True;last=0
                # Include a possible relocation crossing the function start.
                i=bisect_right(positions,at-1)
                if i and rs[i-1][0]+WIDTH.get(rs[i-1][1],8)>at:valid=False;unsupported['cross_start']+=1
                while i<len(rs) and rs[i][0]<at+size:
                    pos,kind,sym,add=rs[i];i+=1;delta=pos-at;w=WIDTH.get(kind)
                    if w is None or delta+w>size or delta<last:
                        valid=False;unsupported[str(kind)]+=1;continue
                    last=delta+w;data[delta:last]=b'\0'*w
                    n,x,_=describe(sym,add,kind)
                    shape.append((delta,kind,w));named.append((delta,kind,n));exact.append((delta,kind,x))
                ns=names(k);row=dict(partition=partition,section=s['name'],section_index=sec,offset=at,bytes=size,names=ns,family=family(ns[0]),raw=hashlib.sha256(raw).hexdigest(),relocations=len(shape),data_address_refs=address[k],possible_code_address_refs=unknown[k],direct_branch_like_refs=direct[k],nonlocal_symbol=any(b!=0 for _,b in aliases[k]))
                if valid:row.update(shape=hkey(data,shape),named=hkey(data,named),object_target=hkey(data,exact))
                rows.append(row)
        return rows,dict(partition=partition,sha256=q.digest(path),object_bytes=e.size,executable_section_bytes=text,physical_function_bytes=sum(r['bytes'] for r in rows),function_ranges=len(rows),overlap_ranges_excluded=excluded,normalized_ranges=sum('shape' in r for r in rows),normalization_exclusions=dict(unsupported),relocation_types=dict(reltypes),unresolved_code_target_refs=dict(unresolved),executable_sections=sum(bool(s['flags']&4 and s['size']) for s in e.sections))


def summarize(rows,field):
    groups=defaultdict(list)
    for r in rows:
        if field in r:groups[(r['bytes'],r[field])].append(r)
    repeats=[];total=0;cross=0;exposed=0;unflagged=0;count=0
    for (size,h),g in groups.items():
        if len(g)<2:continue
        saved=size*(len(g)-1);total+=saved;count+=len(g)-1
        partitions=len({r['partition'] for r in g});cross+=saved if partitions>1 else 0
        flagged=sum(bool(r['data_address_refs'] or r['possible_code_address_refs'] or r['nonlocal_symbol']) for r in g)
        exposed+=saved if flagged else 0;unflagged+=saved if not flagged else 0
        repeats.append(dict(fingerprint=h,bytes_per_range=size,instances=len(g),additional_pattern_bytes=saved,partitions=partitions,flagged_instances=flagged,examples=[{k:r[k] for k in ('partition','section','offset','names','data_address_refs','possible_code_address_refs','nonlocal_symbol')} for r in g[:6]]))
    repeats.sort(key=lambda r:(-r['additional_pattern_bytes'],r['fingerprint']))
    return dict(groups=len(repeats),additional_pattern_bytes=total,additional_ranges=count,cross_partition_group_bytes=cross,groups_with_address_or_visibility_flags_bytes=exposed,groups_without_observed_flags_bytes=unflagged,largest_groups=repeats[:40])


def packed_authority(root):
    src,ref,auth=m.reference(root);base=root/'runtime/reports/elf05'/PACK_RUN/'A';p=base/'report.json';r=q.read(p);rh=q.digest(p);a=base/'acceptance'/PACK_ACCEPT/'report.json';receipt=q.read(a)
    q.require(r['status']=='ELF05A_PACKED_NOT_QUALIFIED' and r['authority']==auth and r['reference_relink']=='BYTE_IDENTICAL','ELF05A build mismatch')
    dest=q.verify(base/'slh-linux-x86_64',PACK_SHA,118331472)
    q.require(r['candidate']==m.measure(dest) and r['baseline']==m.measure(ref),'ELF05A accounting mismatch');m.check_packed(r['baseline'],r['candidate'])
    q.require(receipt['schema']=='py2bend.elf05a.operational.v1' and receipt['status']=='ELF05A_PACKED_REQUESTED_GATES_PASS' and receipt['sha256']==PACK_SHA and receipt['bytes']==118331472 and receipt['build_sha256']==rh and receipt['production_promotion'] is False and receipt['publication'] is False,'ELF05A acceptance mismatch')
    g=receipt['gates']['combined'];guest=g['guest'];q.require(g['status']=='PASS' and guest['status']=='PASS' and guest['executable_sha256']['slh']==PACK_SHA and set(guest['gates'])==q.GATES and all(x['status']=='PASS' for x in guest['gates'].values()),'ELF05A gate mismatch')
    return src,dict(**auth,packed_sha256=PACK_SHA,packed_build_sha256=rh,packed_acceptance_sha256=q.digest(a))


def audit(root,out):
    src,auth=packed_authority(root);c,ctx,byid=m.verified_link(root,src);out.mkdir(parents=True,exist_ok=False)
    report=dict(schema='py2bend.elf06a.v1',status='FAIL',authority=auth,production_promotion=False,publication=False,release_candidate=False,partitions=[])
    try:
        rows=[];inventory=out/'functions.jsonl'
        with inventory.open('w',encoding='utf-8',newline='\n') as f:
            for i,p in sorted(byid.items()):
                a,b=scan(p,i);rows.extend(a);report['partitions'].append(b)
                for r in a:f.write(json.dumps(r,separators=(',',':'))+'\n')
                f.flush();q.save(out/'report.json',report);print('ELF06A PART',i,b['function_ranges'],b['normalized_ranges'],flush=True)
        q.require(len(report['partitions'])==61,'Incomplete object census')
        report['inventory']=dict(path=inventory.name,sha256=q.digest(inventory),rows=len(rows));report['coverage']=dict(function_ranges=len(rows),normalized_ranges=sum('shape' in r for r in rows),function_bytes=sum(r['bytes'] for r in rows),normalized_bytes=sum(r['bytes'] for r in rows if 'shape' in r),executable_section_bytes=sum(r['executable_section_bytes'] for r in report['partitions']),overlap_ranges_excluded=sum(r['overlap_ranges_excluded'] for r in report['partitions']),data_address_referenced_ranges=sum(bool(r['data_address_refs']) for r in rows),possible_code_address_referenced_ranges=sum(bool(r['possible_code_address_refs']) for r in rows))
        report['families']={}
        for f in sorted({r['family'] for r in rows}):
            rr=[r for r in rows if r['family']==f];report['families'][f]=dict(ranges=len(rr),bytes=sum(r['bytes'] for r in rr),data_address_referenced_ranges=sum(bool(r['data_address_refs']) for r in rr),shape=summarize(rr,'shape')['additional_pattern_bytes'])
        report['patterns']={field:summarize(rows,field) for field in ('raw','shape','named','object_target')}
        # Repeated names are a separate source-family lead, not additive savings.
        names=defaultdict(lambda:[0,0,set()])
        for r in rows:
            for n in r['names']:
                a=names[n];a[0]+=1;a[1]+=r['bytes'];a[2].add(r['partition'])
        report['repeated_names']=sorted((dict(name=n,instances=a[0],physical_bytes=a[1],partitions=len(a[2])) for n,a in names.items() if a[0]>1),key=lambda x:(-x['physical_bytes'],x['name']))[:80]
        report['scope']='ET_REL symbol ranges in 61 optimized partition objects, excluding driver and linker-added code. Pattern totals are alternative, non-additive measurements, NOT predicted executable savings. Raw object bytes may hide different relocation targets. Shape masks supported relocation fields; named uses heuristic symbol/section targets; object_target retains local object identity. Assembler-resolved displacements, embedded constants, state, ABI, unwind, indirect uses and pointer identity are not proved equivalent. Absence of reference flags does not imply address insignificance. No functions merged.'
        q.require(packed_authority(root)[1]==auth,'Reference changed');m.verified_link(root,src);report['status']='ELF06A_FUNCTION_PATTERNS_MEASURED'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',report);print('ELF06A',report['status'],out/'report.json',flush=True)
    return 0 if report['status']=='ELF06A_FUNCTION_PATTERNS_MEASURED' else 1


FIXTURE=r'''
#include <stdio.h>
__attribute__((noinline)) static int a(int x){return x*7+3;}
__attribute__((noinline)) static int b(int x){return x*7+3;}
__attribute__((noinline)) int c(int x){return x*9+5;}
__attribute__((noinline)) int d(int x){return x*9+5;}
static int (*volatile pa)(int)=a, (*volatile pb)(int)=b;
int main(int argc,char **argv){(void)argv; int distinct=pa!=pb; int value=pa(argc)+pb(argc)+c(argc)+d(argc);printf("distinct=%d value=%d\n",distinct,value);return !(distinct&&value==48);}
'''


def fixture(cc,out):
    out.mkdir();s=out/'fixture.c';s.write_text(FIXTURE);result={}
    # Do not provision new linkers or alter the certified image.
    for backend in ('lld','gold'):
        exe=shutil.which('ld.'+backend)
        if not exe:result[backend]=dict(status='LINKER_UNAVAILABLE');continue
        d=out/backend;d.mkdir();obj=d/'fixture.o'
        subprocess.run([str(cc),'-Oz','-ffunction-sections','-fdata-sections','-c',str(s),'-o',str(obj)],check=True,timeout=60)
        arms={}
        for arm in ('none','safe','all'):
            dest=d/arm;cmd=[str(cc),'-fuse-ld='+backend,str(obj),'-Wl,--icf='+arm,'-Wl,--print-icf-sections','-o',str(dest)]
            p=subprocess.run(cmd,capture_output=True,text=True,timeout=60);(d/(arm+'.link.log')).write_text(p.stdout+p.stderr)
            if p.returncode:arms[arm]=dict(status='LINK_FAILED',exit=p.returncode);continue
            proc=subprocess.run([str(dest)],capture_output=True,text=True,timeout=10)
            with q.ELF(dest) as e:account=e.accounting();u=m.unwind(e)
            arms[arm]=dict(status='PASS' if proc.returncode==0 else 'IDENTITY_OR_VALUE_REGRESSION',stdout=proc.stdout.strip(),exit=proc.returncode,bytes=dest.stat().st_size,text_bytes=account['category_bytes'].get('text',0),unwind=u)
        localized=d/'localized.o';shutil.copy2(obj,localized)
        localizer=shutil.which('objcopy');localization={'status':'LOCALIZER_UNAVAILABLE'}
        if localizer:
            p=subprocess.run([localizer,'--localize-symbol=c',str(localized)],capture_output=True,text=True,timeout=60)
            localization=dict(status='MEASURED' if not p.returncode else 'FAILED',before=addrsig_report(obj),stderr=p.stderr)
            if not p.returncode:localization['after']=addrsig_report(localized)
        result[backend]=dict(status='MEASURED',linker_sha256=q.digest(exe),arms=arms,localization=localization)
    return result


def pilot(root,out,part,timeout):
    src,auth=packed_authority(root);c,ctx,byid=m.verified_link(root,src);binary,elf,expected,image,specs=ctx;out.mkdir(parents=True,exist_ok=False)
    report=dict(schema='py2bend.elf06b.v1',status='FAIL',authority=auth,production_promotion=False,publication=False,release_candidate=False,partition=part)
    try:
        cc=Path(binary['stages']['ELF_LINK']['command'][0]);loc=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');spec=next(s for s in specs if s['partition']==part)
        q.require(q.digest(cc)==spec['compiler_sha256'] and q.digest(loc)==spec['localizer_sha256'] and nm,'Tool identity mismatch')
        report['fixture']=fixture(cc,out/'fixture');q.save(out/'report.json',report)
        original=byid[part];exports=c.exports(nm,original);_,report['baseline']=scan(original,part);report['baseline_sections']=m.object_sections(original);report['baseline_addrsig']=addrsig_report(original)
        with tempfile.TemporaryDirectory(prefix='elf06-sections-') as td:
            work=Path(td);source=elf.parent/f'part{part:03}'
            for n,h in spec['inputs'].items():
                if n!='program.bend':shutil.copy2(q.verify(source/n,h),work/n)
            cmd=[str(cc),'-std=c11','-Oz','-fno-lto','-ffunction-sections','-fdata-sections','-c','program.c','-o','part.o']
            report['command']=cmd;print('ELF06B COMPILE',part,flush=True)
            with (out/'compile.log').open('wb') as log:subprocess.run(cmd,cwd=work,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=timeout)
            obj=work/'part.o';report['before_localization_addrsig']=addrsig_report(obj);subprocess.run([str(loc),'--redefine-sym',f'main=b03v6_part{part}',str(obj)],check=True)
            extra=set(c.exports(nm,obj))-set(exports)
            if extra:
                file=work/'localize.txt';file.write_text('\n'.join(sorted(extra))+'\n');subprocess.run([str(loc),'--localize-symbols='+str(file),str(obj)],check=True)
            q.require(c.exports(nm,obj)==exports,'Function-section export mismatch')
            report['after_localization_addrsig']=addrsig_report(obj);rows,report['candidate']=scan(obj,part);report['candidate_patterns']={f:summarize(rows,f) for f in ('raw','shape','named','object_target')};sections=m.object_sections(obj);report['candidate_sections_summary']=dict(eh_frame_bytes=sections['eh_frame_bytes'],text_bytes=sections['text_bytes']);shutil.copy2(obj,out/'part.o')
        report['scope']='One partition recompiled into individual sections. Linker fixture only; actual SLH objects not folded or linked. No image change if linker unavailable. No address-safety or executable savings claim.'
        q.require(packed_authority(root)[1]==auth,'Reference changed');m.verified_link(root,src);report['status']='ELF06B_SECTION_PROBE_MEASURED'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',report);print('ELF06B',report['status'],out/'report.json',flush=True)
    return 0 if report['status']=='ELF06B_SECTION_PROBE_MEASURED' else 1


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['audit','pilot']);p.add_argument('--run-id',required=True);p.add_argument('--part',type=int,default=19);p.add_argument('--timeout',type=int,default=1800);a=p.parse_args(argv)
    try:
        q.require(re.fullmatch('[a-f0-9]{32}',a.run_id) and 0<=a.part<61 and a.timeout>0,'Invalid arguments');base=(q.ROOT/BASE/a.run_id).resolve();q.require(base.is_relative_to(q.ROOT/BASE),'Invalid output directory')
        return audit(q.ROOT,base/'A') if a.action=='audit' else pilot(q.ROOT,base/'B',a.part,a.timeout)
    except (Exception,KeyboardInterrupt) as exc:print('ELF06 REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
