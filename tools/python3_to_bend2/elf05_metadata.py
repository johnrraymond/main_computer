"""ELF05A: RELR relink and operational acceptance. ELF05B: unwind audit and isolated probes.
No publication, production changes, or deletion of unwind metadata in an admitted candidate.
"""
from __future__ import annotations
import argparse
from collections import Counter
from bisect import bisect_right
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import uuid
from . import elf04_accounting as q

ROOT=q.ROOT
BASE='runtime/reports/elf05'
ELF04='3f9645fc753e433484a3bdd9ba31995b'
ACCEPT04='3fd67a2d15e14adaae00aabd15d30383'
STRIP_SHA='43973b6a389a2618988bf3fc067212972048fb7e41ec38c3ccf2ac6848d21481'
AUDIT_SHA='98b5a8d7b894fee8893dfe78f6295e394eec0add1b744f6ae78e8cb856839441'
ACCEPTANCE='runtime/reports/native-managed/candidates/531782d00b04423083bf120a945e9a21/acceptance/0f1e82d8ad49472aa6397b109f54670f/report.json'
ORIGINAL_FULL='runtime/reports/python3_to_bend2_b03v6/v9-c9f52bd3fcdd49d5/full'


def reference(root):
    src,auth=q.authority(root,q.CAMPAIGN,q.COMPARISON)
    directory=root/'runtime/reports/elf04'/ELF04
    ar=q.read(q.verify(directory/'report.json',AUDIT_SHA));rpath=directory/'strip_all/acceptance'/ACCEPT04/'report.json';r=q.read(rpath)
    q.require(ar['status']=='ELF04_ACCOUNTED' and ar['authority']==auth and ar['probes']['strip_all']['sha256']==STRIP_SHA and ar['probes']['strip_all']['load_image_identical'],'ELF04 audit mismatch')
    q.require(r['schema']=='py2bend.elf04.operational.v1' and r['status']=='ELF04_STRIPPED_REQUESTED_GATES_PASS' and r['audit_sha256']==AUDIT_SHA and r['sha256']==STRIP_SHA and r['bytes']==129157128 and r['production_promotion'] is False and r['publication'] is False,'ELF04 acceptance mismatch')
    g=r['gates']['combined'];q.require(g['status']=='PASS' and g['guest']['status']=='PASS' and g['guest']['executable_sha256']['slh']==STRIP_SHA and set(g['guest']['gates'])==q.GATES and all(x['status']=='PASS' for x in g['guest']['gates'].values()),'ELF04 gate mismatch')
    stripped=q.verify(directory/'strip_all/slh-linux-x86_64',STRIP_SHA,129157128)
    with q.ELF(src) as a,q.ELF(stripped) as b:q.require(a.load_witness()==b.load_witness(),'ELF04 loaded image mismatch')
    return src,stripped,dict(elf04_audit_sha256=AUDIT_SHA,elf04_acceptance_sha256=q.digest(rpath),oz_sha256=q.SHA,strip_sha256=STRIP_SHA,**auth)


def verified_link(root,src):
    # Only Linux guest; reuse ELF03B's established source and object authority.
    from . import elf03b_campaign as c
    acc=root/ACCEPTANCE;out=root/'runtime/reports/elf03b'/q.CAMPAIGN/'Oz'
    ctx=c.context(root,acc,q.BASE_SHA,'Oz');r,dest=c.validate_build(root,acc,q.BASE_SHA,'Oz',out,ctx)
    q.require(dest==src and r['sha256']==q.SHA,'Optimized object inventory mismatch')
    binary,elf,expected,image,specs=ctx
    q.require(image==q.IMAGE and os.environ.get('PY2BEND_IMAGE_ID')==image,'Certified compiler image required')
    rows,byid=c.inventory(out,specs)
    q.require(rows==r['objects'],'Optimized receipts mismatch')
    return c,ctx,byid


def sections(elf):return {s['name']:s for s in elf.sections}

def relr_addresses(words):
    # ELF64 RELR: an even word is an address; an odd word is a 63-bit bitmap.
    base=None;last=-1
    for word in words:
        if word&1==0:
            q.require(word%8==0 and word>last,'Invalid RELR address');last=word;yield word;base=word+8
        else:
            q.require(base is not None,'RELR bitmap precedes address')
            for i in range(63):
                if word & (1<<(i+1)):
                    addr=base+8*i;q.require(addr>last,'Unsorted RELR address');last=addr;yield addr
            base+=63*8


def relocation_report(elf):
    types=Counter();relative=set();packed=set();rela_bytes=relr_bytes=0
    targets=sorted((s['addr'],s['addr']+s['size'],s['name']) for s in elf.sections if s['flags']&2 and s['flags']&1 and s['type']!=8 and s['size'])
    starts=[a for a,b,n in targets]
    def target(addr):
        i=bisect_right(starts,addr)-1
        q.require(i>=0 and addr+8<=targets[i][1],'Relative relocation outside writable file-backed section')
        a,b,n=targets[i];return n,addr-a
    for s in elf.sections:
        if not s['flags']&2:continue
        if s['type']==4:
            q.require(s['entsize']==24 and s['size']%24==0,'Invalid RELA table');rela_bytes+=s['size']
            for off in range(s['offset'],s['offset']+s['size'],24):
                addr,info,addend=elf.unpack('<QQq',off);kind=info&0xffffffff;types[kind]+=1
                if kind==8:
                    q.require(info>>32==0 and addr not in relative,'Invalid relative relocation');relative.add(addr)
        elif s['type']==19:
            q.require(s['entsize']==8 and s['size']%8==0,'Invalid RELR table');relr_bytes+=s['size']
            for addr in relr_addresses(elf.unpack('<Q',i)[0] for i in range(s['offset'],s['offset']+s['size'],8)):
                q.require(addr not in packed,'Duplicate packed relocation');packed.add(addr)
    q.require(not relative&packed,'Duplicate relative relocation across tables')
    h=hashlib.sha256()
    for n,off in sorted(target(a) for a in relative|packed):h.update(f'{n}:{off}\n'.encode())
    tags,_=dynamic(elf)
    if packed:
        sec=sections(elf)['.relr.dyn'];q.require(tags.get(36)==sec['addr'] and tags.get(35)==sec['size'] and tags.get(37)==8,'Dynamic RELR tags mismatch')
    return dict(relative_target_layout_sha256=h.hexdigest(),rela_bytes=rela_bytes,relr_bytes=relr_bytes,rela_types={str(k):v for k,v in types.items()},relative_rela=len(relative),relative_relr=len(packed),relative_total=len(relative)+len(packed))


def dynamic(elf):
    s=sections(elf);d=s['.dynamic'];strings=s['.dynstr'];tags={};needed=[]
    for o in range(d['offset'],d['offset']+d['size'],16):
        k,v=elf.unpack('<qQ',o)
        if k==0:break
        if k==1:needed.append(elf.string(strings,v))
        else:tags[k]=v
    return tags,needed


def security(elf):
    tags,needed=dynamic(elf)
    stack=[s for s in elf.segments if s['type']==0x6474e551];relro=[s for s in elf.segments if s['type']==0x6474e552]
    interp=sections(elf)['.interp'];loader=elf.mm[interp['offset']:interp['offset']+interp['size']].decode().rstrip('\0')
    return dict(pie=elf.kind==3 and bool(tags.get(0x6ffffffb,0)&0x08000000),nonexec_stack=len(stack)==1 and not bool(stack[0]['flags']&1),relro=bool(relro),bind_now=bool(24 in tags or tags.get(30,0)&8 or tags.get(0x6ffffffb,0)&1),textrel=22 in tags or bool(tags.get(30,0)&4),needed=needed,interpreter=loader)


def unwind(elf):
    sec=sections(elf);s=sec.get('.eh_frame');hdr=sec.get('.eh_frame_hdr');cie=fde=0;cies={};sizes=Counter()
    if s:
        end=s['offset']+s['size'];o=s['offset']
        while o<end:
            q.require(o+4<=end,'Truncated CFI record');length=elf.unpack('<I',o)[0]
            if length==0:
                q.require(not any(elf.mm[o:end]),'Unexpected data after CFI terminator');break
            width=4;head=4
            if length==0xffffffff:length=elf.unpack('<Q',o+4)[0];width=8;head=12
            nxt=o+head+length;q.require(nxt<=end and length>=width,'Invalid CFI length');pos=o+head;ref=elf.unpack('<Q' if width==8 else '<I',pos)[0]
            if ref==0:cies[o]=True;cie+=1;sizes['cie_bytes']+=head+length
            else:q.require(pos-ref in cies,'CFI record has invalid CIE reference');fde+=1;sizes['fde_bytes']+=head+length
            o=nxt
    index=None
    if hdr:
        version,ptrenc,countenc,tableenc=elf.unpack('<BBBB',hdr['offset']);q.require(version==1,'Unknown unwind index version')
        # GNU x86-64 conventional header: signed 4-byte PC-relative pointer,
        # unsigned 4-byte count, signed 4-byte data-relative pairs.
        if (ptrenc,countenc,tableenc)==(0x1b,0x03,0x3b):
            index=elf.unpack('<I',hdr['offset']+8)[0];q.require(12+index*8<=hdr['size'],'Truncated unwind index')
    return dict(eh_frame_bytes=s['size'] if s else 0,eh_frame_hdr_bytes=hdr['size'] if hdr else 0,cie_count=cie,fde_count=fde,record_bytes=dict(sizes),index_entries=index,gnu_eh_frame_segment=any(p['type']==0x6474e550 for p in elf.segments))


def measure(path):
    with q.ELF(path) as e:
        a=e.accounting();return dict(bytes=e.size,sha256=q.digest(path),category_bytes=a['category_bytes'],relocations=relocation_report(e),security=security(e),unwind=unwind(e))


def check_packed(before,after):
    a=before['relocations'];b=after['relocations'];q.require(before['security']==after['security'] and all(after['security'][k] for k in ('pie','nonexec_stack','relro')) and not after['security']['textrel'],'ELF security/dependency policy changed')
    q.require(b['relative_relr']>0 and a['relative_total']==b['relative_total'] and a['relative_target_layout_sha256']==b['relative_target_layout_sha256'] and {k:v for k,v in a['rela_types'].items() if k!='8'}=={k:v for k,v in b['rela_types'].items() if k!='8'},'Relocation inventory changed')
    q.require(after['unwind']==before['unwind'],'Unwind metadata inventory changed')
    q.require(after['category_bytes']['text']==before['category_bytes']['text'],'Machine code size changed')
    q.require(after['bytes']<before['bytes'] and b['rela_bytes']+b['relr_bytes']<a['rela_bytes']+a['relr_bytes'],'No relocation reduction')


def link(root,src,out,flags,ctx_info):
    c,ctx,byid=ctx_info;binary,elf,expected,image,specs=ctx
    replacements={elf.parent/f'part{i:03}/part.o':p for i,p in byid.items()}
    cmd=c.link_command(elf.parent,binary,expected,replacements,out)
    cmd=cmd[:-2]+flags+cmd[-2:]
    with out.with_suffix('.link.log').open('wb') as log:subprocess.run(cmd,cwd=elf.parent,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
    return cmd


def packed(root,out):
    src,stripped,auth=reference(root);ctx=verified_link(root,src);out.mkdir(parents=True,exist_ok=False)
    r=dict(schema='py2bend.elf05a.v1',status='FAIL',authority=auth,production_promotion=False,publication=False)
    try:
        r['baseline']=measure(stripped);q.save(out/'report.json',r)
        # Exact reference relink required before changing a linker flag.
        with tempfile.TemporaryDirectory(prefix='elf05-reference-',dir=out) as td:
            reference_elf=Path(td)/'reference';link(root,src,reference_elf,[],ctx);q.verify(reference_elf,q.SHA,146575888)
        r['reference_relink']='BYTE_IDENTICAL';raw=out/'packed-unstripped';r['command']=link(root,src,raw,['-Wl,-z,pack-relative-relocs'],ctx);dest=out/'slh-linux-x86_64';strip=shutil.which('strip');q.require(strip,'strip unavailable')
        r['strip']=q.probe(raw,dest,'strip_all',strip);q.require(r['strip']['load_image_identical'],'Packed stripping changed loaded image')
        r['candidate']=measure(dest);check_packed(r['baseline'],r['candidate']);r['saved_bytes']=r['baseline']['bytes']-r['candidate']['bytes'];reference(root);verified_link(root,src);r['status']='ELF05A_PACKED_NOT_QUALIFIED'
    except (Exception,KeyboardInterrupt) as exc:r['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',r);print('ELF05A',r['status'],out/'report.json',flush=True)
    return 0 if r['status']=='ELF05A_PACKED_NOT_QUALIFIED' else 1


def accept(root,out):
    from tools.native_managed import candidate as c,run as lab
    src,ref,auth=reference(root);p=out/'report.json';r=q.read(p);rh=q.digest(p);q.require(r['schema']=='py2bend.elf05a.v1' and r['status']=='ELF05A_PACKED_NOT_QUALIFIED' and r['authority']==auth and r['reference_relink']=='BYTE_IDENTICAL','Packed candidate not admitted');d=r['candidate'];dest=q.verify(out/'slh-linux-x86_64',d['sha256'],d['bytes']);q.require(measure(ref)==r['baseline'] and measure(dest)==d,'Accounting drift');check_packed(r['baseline'],d)
    run=out/'acceptance'/uuid.uuid4().hex;run.mkdir(parents=True);stage=run/'artifacts';attempted=False
    result=dict(schema='py2bend.elf05a.operational.v1',status='FAIL',sha256=d['sha256'],bytes=d['bytes'],build_sha256=rh,source_sha256=STRIP_SHA,production_promotion=False,publication=False,gates={})
    try:
        seh=c.pinned_seh(root);assets=c.stage_pair(stage,dest,seh,candidate_name='slh-linux-x86_64');q.require(assets['slh-linux-x86_64']==(d['bytes'],d['sha256']),'Staged identity mismatch')
        staged=run/'inputs';result['inputs']=lab.stage_inputs(root,staged,'combined');data=q.read(staged/'input-manifest.json');prov=dict(kind='LOCAL_UNPUBLISHED_ELF05A_PACKED_SLH',slh_sha256=d['sha256'],source_sha256=STRIP_SHA,build_sha256=rh,seh_origin=lab.TAG,peer_source_revision=lab.SOURCE);data.update(release_assets=assets,artifact_provenance=prov);lab.save(staged/'input-manifest.json',data);result['inputs']['input_manifest_sha256']=q.digest(staged/'input-manifest.json');result.update(assets=assets,artifact_provenance=prov)
        q.require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux required');image=lab.build_image(run);result['image']=image;q.save(run/'report.json',result);attempted=True;g=lab.run_guest(run,image,staged,stage,'combined');result['gates']['combined']=g;q.require(c.admit_guest('combined',g,assets,prov,diagnostic=False),'Eight-gate acceptance failed');q.verify(dest,d['sha256'],d['bytes']);q.verify(p,rh);q.verify(seh,assets[seh.name][1],assets[seh.name][0]);reference(root);result['status']='ELF05A_PACKED_REQUESTED_GATES_PASS'
    except (Exception,KeyboardInterrupt) as exc:result['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:
        if stage.exists() and (not attempted or result['gates'].get('combined',{}).get('cleanup_exit')==0):
            try:shutil.rmtree(stage)
            except OSError as exc:result.update(status='FAIL',cleanup_diagnostic=str(exc))
        q.save(run/'report.json',result);print('ELF05A',result['status'],run/'report.json',flush=True)
    return 0 if result['status']=='ELF05A_PACKED_REQUESTED_GATES_PASS' else 1

# Metadata experiments below are deliberately not release candidates.
UNWIND_ARMS={
    'sync_tables':['-fno-asynchronous-unwind-tables','-funwind-tables'],
    'no_tables_frame_pointer':['-fno-asynchronous-unwind-tables','-fno-unwind-tables','-fno-omit-frame-pointer','-mno-omit-leaf-frame-pointer'],
}
UNWIND_APIS=re.compile(rb'\b(?:backtrace(?:_symbols(?:_fd)?)?|_Unwind_[A-Za-z0-9_]+|unw_[A-Za-z0-9_]+|pthread_cancel|pthread_cleanup_(?:push|pop)|setjmp|longjmp|sigsetjmp|siglongjmp|sigaction|signal|dladdr)\b')

def object_sections(path):
    # ET_REL, ELF64 little-endian. Do not use executable-only ELF04 parser.
    data=Path(path).read_bytes();q.require(data[:7]==b'\x7fELF\x02\x01\x01','Expected ELF64 object')
    h=struct.unpack_from('<16sHHIQQQIHHHHHH',data);q.require(h[1]==1 and h[2]==62 and h[11]==64 and 0<h[12]<65535 and 0<h[13]<h[12],'Unsupported relocatable object')
    off,n,idx=h[6],h[12],h[13];q.require(off+64*n<=len(data),'Section table outside file');rows=[struct.unpack_from('<IIQQQQIIQQ',data,off+64*i) for i in range(n)];strings=rows[idx];names=data[strings[4]:strings[4]+strings[5]];out={};text=0
    for row in rows:
        no,t,flags,addr,pos,size,*_=row;end=names.find(b'\0',no);q.require(0<=no<=end,'Invalid section name');name=names[no:end].decode();q.require(t==8 or pos+size<=len(data),'Section outside file')
        if t!=8:
            out[name]=out.get(name,0)+size
            if flags&4:text+=size
    return dict(bytes=len(data),text_bytes=text,eh_frame_bytes=out.get('.eh_frame',0),eh_frame_relocation_bytes=out.get('.rela.eh_frame',0),sections=out)


def source_inventory(full,specs):
    hits=Counter();examples=[];files=0;seen=set()
    for spec in specs:
        i=spec['partition'];folder=full/f'part{i:03}'
        for name,h in spec['inputs'].items():
            if not name.endswith(('.c','.h')) or h in seen:continue
            p=q.verify(folder/name,h);seen.add(h);files+=1
            with p.open('rb') as f:
                for line_no,line in enumerate(f,1):
                    for m in UNWIND_APIS.finditer(line):
                        api=m.group().decode();hits[api]+=1
                        if len(examples)<100:examples.append(dict(partition=i,file=name,line=line_no,api=api))
    return dict(distinct_source_files=files,lexical_occurrences=dict(hits),examples=examples,scope='Lexical occurrences in hash-verified retained C and headers, including declarations/comments; not a proof of absence or dynamic call reachability. Foreign libraries and cancellation may unwind without explicit calls.')


def object_probe(source,spec,cc,localizer,nm,reference_obj,out,timeout):
    from . import elf03b_campaign as c
    q.require(q.digest(cc)==spec['compiler_sha256'] and q.digest(localizer)==spec['localizer_sha256'],'Compiler identity mismatch')
    exports=c.exports(nm,reference_obj);baseline=object_sections(reference_obj);results={}
    for name,flags in UNWIND_ARMS.items():
        d=out/name;d.mkdir();print('ELF05B OBJECT',spec['partition'],name,flush=True)
        with tempfile.TemporaryDirectory(prefix='elf05-unwind-') as td:
            work=Path(td)
            for n,h in spec['inputs'].items():
                if n!='program.bend':shutil.copy2(q.verify(source/n,h),work/n)
            cmd=[str(cc),'-std=c11','-Oz','-fno-lto',*flags,'-c','program.c','-o','part.o']
            with (d/'compile.log').open('wb') as log:subprocess.run(cmd,cwd=work,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=timeout)
            obj=work/'part.o';subprocess.run([str(localizer),'--redefine-sym',f'main=b03v6_part{spec["partition"]}',str(obj)],check=True)
            extra=set(c.exports(nm,obj))-set(exports)
            if extra:
                loc=work/'localize.txt';loc.write_text('\n'.join(sorted(extra))+'\n');subprocess.run([str(localizer),'--localize-symbols='+str(loc),str(obj)],check=True)
            q.require(c.exports(nm,obj)==exports,'Unwind probe export mismatch');result=object_sections(obj);result.update(command=cmd,sha256=q.digest(obj),exports=exports,eh_frame_saved_bytes=baseline['eh_frame_bytes']-result['eh_frame_bytes'],status='DIAGNOSTIC_ONLY');shutil.copyfile(obj,d/'part.o');results[name]=result
    return dict(partition=spec['partition'],baseline=baseline,variants=results,scope='One retained partition only. No full-build savings extrapolation or operational qualification.')


FIXTURE=r'''
#define _GNU_SOURCE
#include <dlfcn.h>
#include <execinfo.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
static volatile sig_atomic_t done=0;
static void *frames[64];
static int nframes=0;
static int contains(const char *name){for(int i=0;i<nframes;i++){Dl_info info;if(dladdr(frames[i],&info)&&info.dli_sname&&!strcmp(info.dli_sname,name))return 1;}return 0;}
__attribute__((noinline)) void diagnostic_leaf(void){nframes=backtrace(frames,64);}
__attribute__((noinline)) void diagnostic_middle(void){diagnostic_leaf();}
static void handler(int sig){(void)sig;nframes=backtrace(frames,64);done=1;}
__attribute__((noinline)) void diagnostic_spin(void){while(!done){__asm__ volatile("" ::: "memory");}}
int main(void){
 diagnostic_middle();int sync=contains("diagnostic_leaf")&&contains("diagnostic_middle")&&contains("main");
 // Controlled isolated fixture only, not a recommendation to call backtrace in production signal handlers.
 struct sigaction sa={0};sa.sa_handler=handler;sigemptyset(&sa.sa_mask);if(sigaction(SIGALRM,&sa,0))return 3;alarm(1);diagnostic_spin();
 int async=contains("diagnostic_spin")&&contains("main");printf("sync=%d interrupted=%d\n",sync,async);return !(sync&&async);
}
'''

def diagnostic_fixture(cc,out):
    out.mkdir();src=out/'fixture.c';src.write_text(FIXTURE.replace('#define _GNU_SOURCE','#define _GNU_SOURCE\n#include <unistd.h>'));variants={'reference':[],**UNWIND_ARMS,'no_header':['-Wl,--no-eh-frame-hdr']};result={}
    for name,flags in variants.items():
        dest=out/name;cmd=[str(cc),'-Oz','-fno-optimize-sibling-calls','-rdynamic',*flags,str(src),'-ldl','-o',str(dest)];subprocess.run(cmd,check=True,timeout=60)
        try:
            proc=subprocess.run([str(dest)],capture_output=True,text=True,timeout=10);result[name]=dict(exit=proc.returncode,stdout=proc.stdout.strip(),stderr=proc.stderr.strip(),status='PASS' if proc.returncode==0 and 'sync=1 interrupted=1' in proc.stdout else 'DIAGNOSTIC_REGRESSION',metadata=measure(dest)['unwind'])
        except subprocess.TimeoutExpired:result[name]=dict(status='DIAGNOSTIC_TIMEOUT')
    q.require(result['reference']['status']=='PASS','Reference stack diagnostic fixture failed')
    return result


def unwind_audit(root,out,part,timeout):
    src,stripped,auth=reference(root);c,ctx,byid=verified_link(root,src);binary,elf,expected,image,specs=ctx;out.mkdir(parents=True,exist_ok=False)
    r=dict(schema='py2bend.elf05b.v1',status='FAIL',authority=auth,production_promotion=False,publication=False,release_candidate=False)
    try:
        with q.ELF(src) as e:
            r['unwind']=unwind(e);s=sections(e);r['text_bytes']=s['.text']['size'];r['dynamic_unwind_symbol_names']=[]
            for t in e.sections:
                if t['type']==11:
                    strings=e.sections[t['link']]
                    for off in range(t['offset'],t['offset']+t['size'],24):
                        n=e.unpack('<I',off)[0];name=e.string(strings,n)
                        if UNWIND_APIS.search(name.encode()):r['dynamic_unwind_symbol_names'].append(name)
        r['source_inventory']=source_inventory(elf.parent,specs);q.save(out/'report.json',r)
        cc=Path(binary['stages']['ELF_LINK']['command'][0]);loc=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');q.require(nm,'nm unavailable')
        r['fixture']=diagnostic_fixture(cc,out/'fixture');q.save(out/'report.json',r)
        spec=next(s for s in specs if s['partition']==part);r['object_probe']=object_probe(elf.parent/f'part{part:03}',spec,cc,loc,nm,byid[part],out,timeout)
        # A header-free link is measured only on the controlled fixture; dropping PT_GNU_EH_FRAME can hide FDEs from the dynamic unwinder.
        r['header_only_upper_bound_bytes']=r['unwind']['eh_frame_hdr_bytes'];r['conclusion']='No unwind reduction admitted. Fixture results and object deltas identify whether a further diagnostic-preserving campaign is warranted; absence of explicit unwind calls is not sufficient.'
        reference(root);verified_link(root,src);r['status']='ELF05B_UNWIND_PROBES_MEASURED'
    except (Exception,KeyboardInterrupt) as exc:r['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:q.save(out/'report.json',r);print('ELF05B',r['status'],out/'report.json',flush=True)
    return 0 if r['status']=='ELF05B_UNWIND_PROBES_MEASURED' else 1


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['pack','accept','unwind']);p.add_argument('--run-id',required=True);p.add_argument('--part',type=int,default=19);p.add_argument('--timeout',type=int,default=1800);a=p.parse_args(argv)
    try:
        q.require(re.fullmatch('[a-f0-9]{32}',a.run_id) and 0<=a.part<61 and a.timeout>0,'Invalid arguments');base=(ROOT/BASE/a.run_id).resolve();q.require(base.is_relative_to(ROOT/BASE),'Invalid output directory')
        if a.action=='pack':return packed(ROOT,base/'A')
        if a.action=='accept':return accept(ROOT,base/'A')
        return unwind_audit(ROOT,base/'B',a.part,a.timeout)
    except (Exception,KeyboardInterrupt) as exc:print('ELF05 REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
