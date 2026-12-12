"""ELF04: exact accounting and non-destructive stripping of qualified SLH ELF.
Audit in certified compiler guest; optional accept on Windows host. No production changes.
"""
from __future__ import annotations
import argparse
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
import uuid

ROOT=Path(__file__).resolve().parents[2]
BASE='runtime/reports/elf04'
CAMPAIGN='a5a0d46a24044297a2370a97fcef854d'
COMPARISON='0fb13588baa84da6b3c5db5f7a04681e'
SHA='7b62347c3285886b2f05848036aafc5cb24f7c9ed6009778edc2e7c956c0549e'
BASE_SHA='77cd9a537fb101d8f0a2cc59ea279311b50ebfa16f861d85bfafd5f6a229a1be'
IMAGE='sha256:cea42f19162cf123586fa60ccca12483534f7d7fdd7c39be1d6a0c6b28d26cfa'
GATES={'NATIVE_PAIR_OPAQUE_HTTP','SLH_CONCURRENT_HTTP','SLH_CROSS_HUB_MSK','SLH_FDB_RESTART_PERSISTENCE','SLH_HUB_RESTART_PERSISTENCE','SLH_NATIVE_START','SLH_REAL_FDB','SLH_WORKER_SESSION'}
MODES={'strip_debug':'--strip-debug','strip_all':'--strip-all'}

def require(ok,msg):
    if not ok:raise ValueError(msg)

def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def read(p):return json.loads(Path(p).read_bytes())

def save(p,data):
    p=Path(p);tmp=p.with_name(p.name+'.tmp');tmp.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf-8');tmp.replace(p)

def verify(p,sha,size=None):
    p=Path(p);require(p.is_file() and (size is None or p.stat().st_size==size) and digest(p)==sha,'Artifact identity mismatch: '+str(p));return p

class ELF:
    def __init__(self,p):self.path=Path(p);self.f=None;self.mm=None
    def __enter__(self):
        self.f=self.path.open('rb')
        try:
            self.mm=mmap.mmap(self.f.fileno(),0,access=mmap.ACCESS_READ);self.parse();return self
        except BaseException:self.__exit__(None,None,None);raise
    def __exit__(self,*args):
        if self.mm is not None:self.mm.close()
        if self.f is not None:self.f.close()
    def bounds(self,o,n):require(0<=o<=len(self.mm) and 0<=n<=len(self.mm)-o,'ELF range outside file')
    def unpack(self,fmt,o):self.bounds(o,struct.calcsize(fmt));return struct.unpack_from(fmt,self.mm,o)
    def string(self,sec,offset):
        require(0<=offset<sec['size'],'Invalid ELF string offset');start=sec['offset']+offset;end=self.mm.find(b'\0',start,sec['offset']+sec['size']);require(end>=start,'Unterminated ELF string');return self.mm[start:end].decode('utf-8','backslashreplace')
    def hash(self,o,n):
        self.bounds(o,n);h=hashlib.sha256()
        for off in range(o,o+n,1<<20):h.update(self.mm[off:min(o+n,off+(1<<20))])
        return h.hexdigest()
    def parse(self):
        self.size=len(self.mm);require(self.mm[:7]==b'\x7fELF\x02\x01\x01','Expected ELF64 little endian')
        fields=self.unpack('<16sHHIQQQIHHHHHH',0);_,self.kind,machine,version,self.entry,self.phoff,self.shoff,self.flags,self.ehsize,self.phentsize,self.phnum,self.shentsize,self.shnum,self.shstr=fields
        require(machine==62 and version==1 and self.kind in (2,3) and self.ehsize==64 and self.phentsize==56 and self.shentsize==64 and 0<self.phnum<65535 and self.shnum>0 and 0<self.shstr<self.shnum,'Unsupported ELF layout (extended counts refused)')
        self.bounds(self.phoff,self.phnum*56);self.bounds(self.shoff,self.shnum*64)
        self.segments=[]
        for i in range(self.phnum):
            row=dict(zip(('type','flags','offset','vaddr','paddr','filesz','memsz','align'),self.unpack('<IIQQQQQQ',self.phoff+i*56)));self.bounds(row['offset'],row['filesz']);self.segments.append(row)
        self.sections=[]
        for i in range(self.shnum):
            row=dict(zip(('name_offset','type','flags','addr','offset','size','link','info','align','entsize'),self.unpack('<IIQQQQIIQQ',self.shoff+i*64)));row['index']=i
            if row['type']!=8:self.bounds(row['offset'],row['size'])
            self.sections.append(row)
        strings=self.sections[self.shstr];require(strings['type']==3,'Invalid section name table')
        for row in self.sections:row['name']=self.string(strings,row['name_offset'])
    def group(self,s):
        n=s['name'];t=s['type'];alloc=bool(s['flags']&2)
        if n=='.text':return 'text'
        if n in ('.eh_frame','.eh_frame_hdr','.gcc_except_table','.sframe') or n.startswith(('.eh_frame.','.gcc_except_table.')):return 'unwind'
        if t in (4,9,19):return 'runtime_relocations' if alloc else 'nonallocated_relocations'
        if t==2 or any(x['type']==2 and x['link']==s['index'] for x in self.sections):return 'static_symbols_and_strings'
        if t==11 or any(x['type']==11 and x['link']==s['index'] for x in self.sections):return 'dynamic_symbols_and_strings'
        if n.startswith(('.debug','.zdebug','.stab','.gnu_debug')):return 'debug'
        if s['index']==self.shstr:return 'section_names'
        if s['flags']&4:return 'other_executable'
        if alloc:return 'other_allocated'
        return 'other_nonallocated'
    def accounting(self):
        ranges=[(0,self.ehsize,'elf_header'),(self.phoff,self.phoff+self.phnum*56,'program_headers'),(self.shoff,self.shoff+self.shnum*64,'section_headers')];sections=[]
        for s in self.sections:
            row={**s,'category':self.group(s),'file_bytes':0 if s['type']==8 else s['size'],'allocated':bool(s['flags']&2)}
            if row['file_bytes']:
                ranges.append((s['offset'],s['offset']+s['size'],row['category']));row['sha256']=self.hash(s['offset'],s['size'])
            sections.append(row)
        totals=Counter();cursor=0;gaps=[]
        def gap(start,end):
            n=end-start
            if n:
                zero=all(not self.mm[o:min(end,o+(1<<20))].strip(b'\0') for o in range(start,end,1<<20));kind='zero_padding' if zero else 'unassigned_nonzero';totals[kind]+=n;gaps.append(dict(offset=start,bytes=n,category=kind))
        for start,end,kind in sorted(ranges):
            require(start>=cursor,'Overlapping file ownership ranges; refusing additive accounting');gap(cursor,start);totals[kind]+=end-start;cursor=end
        gap(cursor,self.size);require(sum(totals.values())==self.size,'Byte reconciliation failed')
        return dict(bytes=self.size,entry=self.entry,category_bytes=dict(totals),reconciled_bytes=sum(totals.values()),sections=sections,gaps=gaps,segments=self.segments,nonallocated_section_file_bytes=sum(s['file_bytes'] for s in sections if not s['allocated']),nobits_virtual_bytes=sum(s['size'] for s in sections if s['type']==8))
    def functions(self):
        """Raw identical linked function ranges; aliases collapsed, overlaps excluded."""
        ranges=defaultdict(set)
        for tab in self.sections:
            if tab['type']!=2:continue
            require(tab['entsize']==24 and tab['size']%24==0 and tab['link']<len(self.sections),'Invalid static symbol table');strings=self.sections[tab['link']];require(strings['type']==3,'Invalid symbol strings')
            for off in range(tab['offset'],tab['offset']+tab['size'],24):
                name,info,other,idx,value,size=self.unpack('<IBBHQQ',off)
                if info&15!=2 or not size or idx>=len(self.sections):continue
                s=self.sections[idx]
                if s['name']!='.text' or value<s['addr'] or value+size>s['addr']+s['size']:continue
                pos=s['offset']+value-s['addr'];ranges[(pos,pos+size)].add(self.string(strings,name))
        # Conservative: discard every interval participating in any overlap.
        clusters=[];end=-1
        for key in sorted(ranges):
            if not clusters or key[0]>=end:clusters.append([key]);end=key[1]
            else:clusters[-1].append(key);end=max(end,key[1])
        disjoint=[c[0] for c in clusters if len(c)==1];groups=defaultdict(list);names=defaultdict(list)
        for a,b in disjoint:
            key=(b-a,self.hash(a,b-a));groups[key].append((a,b))
            for name in ranges[(a,b)]:names[name].append((a,b))
        repeats=[]
        for (size,h),members in groups.items():
            if len(members)>1:repeats.append(dict(sha256=h,bytes_per_copy=size,instances=len(members),additional_copy_bytes=size*(len(members)-1),examples=[dict(offset=a,names=sorted(ranges[(a,b)])[:3]) for a,b in members[:4]]))
        repeats.sort(key=lambda r:r['additional_copy_bytes'],reverse=True)
        same_names=sorted((dict(name=n,instances=len(m),physical_bytes=sum(b-a for a,b in m)) for n,m in names.items() if len(m)>1),key=lambda x:x['physical_bytes'],reverse=True)
        return dict(scope='Raw linked .text function byte identity; no relocation normalization, semantic equivalence, or removability claim. Aliases collapsed; overlapping intervals excluded. Repeated names are not additive.',unique_ranges=len(ranges),disjoint_ranges=len(disjoint),excluded_overlapping_ranges=len(ranges)-len(disjoint),disjoint_function_bytes=sum(b-a for a,b in disjoint),identical_groups=len(repeats),additional_raw_copy_bytes=sum(r['additional_copy_bytes'] for r in repeats),largest_identical_groups=repeats[:30],largest_repeated_names=same_names[:30])
    def load_witness(self):
        # Strip may modify exactly these non-runtime section-table header fields.
        # Compare all other bytes of each PT_LOAD including the ELF header and padding.
        witnesses=[]
        for p in self.segments:
            if p['type']!=1:continue
            start=p['offset'];end=start+p['filesz'];h=hashlib.sha256();cursor=start
            for a,b in [(40,48),(58,64)]:
                lo=max(start,a);hi=min(end,b)
                if lo<hi:
                    h.update(self.mm[cursor:lo]);h.update(bytes(hi-lo));cursor=hi
            for o in range(cursor,end,1<<20):h.update(self.mm[o:min(end,o+(1<<20))])
            witnesses.append(dict(segment=p,normalized_sha256=h.hexdigest()))
        alloc=sorted((s['name'],s['type'],s['flags'],s['addr'],s['size'],s['align'],None if s['type']==8 else self.hash(s['offset'],s['size'])) for s in self.sections if s['flags']&2)
        return dict(entry=self.entry,kind=self.kind,flags=self.flags,program_headers=self.segments,loaded_bytes=witnesses,allocated_sections=alloc)

def authority(root,campaign,comparison):
    base=root/'runtime/reports/elf03b'/campaign;cp=base/'comparisons'/comparison;cr=read(cp/'report.json');br=read(base/'Oz/build.json')
    require(cr['schema']=='py2bend.elf03b.comparison.v1' and cr['status']=='ELF03B_COMPARISON_REQUESTED_GATES_PASS' and cr['rounds']==3 and cr['baseline_sha256']==BASE_SHA and cr['production_promotion'] is False and cr['publication'] is False,'Qualified comparison required')
    oz=cr['variants']['Oz'];require(oz['sha256']==SHA and oz['bytes']==146575888 and br['schema']=='py2bend.elf03b.build.v1' and br['status']=='DERIVATIVE_LINKED_NOT_QUALIFIED' and br['sha256']==SHA and br['bytes']==oz['bytes'] and br['level']=='Oz' and br['baseline_sha256']==BASE_SHA and {r['partition'] for r in br['objects']}==set(range(61)),'Qualified Oz build identity mismatch')
    require(len(cr['samples'])==9 and {(s['level'],s['round']) for s in cr['samples']}=={(l,i) for l in ('baseline','O2','Oz') for i in (1,2,3)},'Comparison sample inventory mismatch')
    for s in cr['samples']:
        require(s['status']=='PASS','Comparison sample failed');p=verify(cp/f'round{s["round"]:02}-{s["level"]}'/'report.json',s['sha256']);r=read(p)
        require(r['status']=='PASS' and r['level']==s['level'] and r['sha256']==cr['variants'][s['level']]['sha256'] and r['baseline_sha256']==BASE_SHA,'Sample identity mismatch')
        gates=r['gates']['combined']['guest']['gates'];require(set(gates)==GATES and all(v['status']=='PASS' for v in gates.values()),'Sample gate mismatch')
    p=verify(base/'Oz/slh-linux-x86_64',SHA,oz['bytes']);return p,dict(comparison_sha256=digest(cp/'report.json'),build_sha256=digest(base/'Oz/build.json'),preferred_policy='-Oz',scope='Preferred for this qualified SLH; no global compiler policy change or production promotion.')

def probe(src,dest,mode,strip):
    require(mode in MODES and not dest.exists(),'Invalid strip probe');subprocess.run([strip,MODES[mode],'-o',str(dest),str(src)],check=True,timeout=180)
    with ELF(src) as a,ELF(dest) as b:
        before=a.accounting();after=b.accounting();same=a.load_witness()==b.load_witness()
    return dict(mode=mode,status='LOAD_IMAGE_IDENTICAL_NOT_OPERATIONALLY_QUALIFIED' if same else 'LOAD_IMAGE_CHANGED_NOT_ADMITTED',sha256=digest(dest),bytes=after['bytes'],saved_bytes=before['bytes']-after['bytes'],load_image_identical=same,category_bytes=after['category_bytes'],category_delta_bytes={k:after['category_bytes'].get(k,0)-before['category_bytes'].get(k,0) for k in sorted(set(before['category_bytes'])|set(after['category_bytes']))})

def audit(root,campaign,comparison,out):
    src,auth=authority(root,campaign,comparison);require(os.environ.get('PY2BEND_IMAGE_ID')==IMAGE,'Certified compiler image required');strip=shutil.which('strip');require(strip,'strip unavailable');out.mkdir(parents=True,exist_ok=False)
    r=dict(schema='py2bend.elf04.audit.v1',status='INCOMPLETE',campaign=campaign,comparison=comparison,source_sha256=SHA,authority=auth,strip_tool_sha256=digest(strip),strip_version=subprocess.check_output([strip,'--version'],text=True).splitlines()[0],production_promotion=False,publication=False,probes={})
    try:
        with ELF(src) as a:r['accounting']=a.accounting();r['function_duplication']=a.functions()
        save(out/'report.json',r)
        for mode in MODES:
            print('ELF04 PROBE',mode,flush=True);dest=out/mode/'slh-linux-x86_64';dest.parent.mkdir();r['probes'][mode]=probe(src,dest,mode,strip);verify(src,SHA);save(out/'report.json',r)
        r['status']='ELF04_ACCOUNTED';r['eligible_variants']=[m for m,p in r['probes'].items() if p['load_image_identical'] and p['saved_bytes']>0]
    except (Exception,KeyboardInterrupt) as exc:r.update(status='FAIL',diagnostic=f'{type(exc).__name__}: {exc}')
    finally:save(out/'report.json',r);print('ELF04',r['status'],out/'report.json',flush=True)
    return 0 if r['status']=='ELF04_ACCOUNTED' else 1

def accept(root,campaign,comparison,out,mode):
    from tools.native_managed import candidate as c,run as lab
    src,auth=authority(root,campaign,comparison);report_path=out/'report.json';ar=read(report_path);require(ar['schema']=='py2bend.elf04.audit.v1' and ar['status']=='ELF04_ACCOUNTED' and ar['authority']==auth and ar['source_sha256']==SHA and ar['campaign']==campaign and ar['comparison']==comparison and mode in ar['eligible_variants'],'Stripped variant not admitted')
    p=ar['probes'][mode];require(p['load_image_identical'] and p['saved_bytes']>0,'No eligible reduction');dest=verify(out/mode/'slh-linux-x86_64',p['sha256'],p['bytes'])
    with ELF(src) as a,ELF(dest) as b:require(a.load_witness()==b.load_witness(),'Loaded image changed')
    run=out/mode/'acceptance'/uuid.uuid4().hex;run.mkdir(parents=True);stage=run/'artifacts';attempted=False;audithash=digest(report_path)
    r=dict(schema='py2bend.elf04.operational.v1',status='FAIL',mode=mode,sha256=p['sha256'],bytes=p['bytes'],source_sha256=SHA,audit_sha256=audithash,production_promotion=False,publication=False,gates={})
    try:
        seh=c.pinned_seh(root);assets=c.stage_pair(stage,dest,seh,candidate_name='slh-linux-x86_64');require(assets['slh-linux-x86_64']==(p['bytes'],p['sha256']),'Staged derivative mismatch')
        staged=run/'inputs';r['inputs']=lab.stage_inputs(root,staged,'combined');data=read(staged/'input-manifest.json');prov=dict(kind='LOCAL_UNPUBLISHED_ELF04_STRIPPED_SLH',slh_sha256=p['sha256'],source_sha256=SHA,audit_sha256=audithash,seh_origin=lab.TAG,peer_source_revision=lab.SOURCE);data.update(release_assets=assets,artifact_provenance=prov);lab.save(staged/'input-manifest.json',data)
        r['inputs']['input_manifest_sha256']=digest(staged/'input-manifest.json');r.update(assets=assets,artifact_provenance=prov);require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux required');image=lab.build_image(run);r['image']=image;lab.save(run/'report.json',r)
        attempted=True;result=lab.run_guest(run,image,staged,stage,'combined');r['gates']['combined']=result;require(c.admit_guest('combined',result,assets,prov,diagnostic=False),'Eight-gate acceptance failed');verify(src,SHA);verify(dest,p['sha256'],p['bytes']);verify(report_path,audithash);verify(seh,assets[seh.name][1],assets[seh.name][0]);r['status']='ELF04_STRIPPED_REQUESTED_GATES_PASS'
    except (Exception,KeyboardInterrupt) as exc:r['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:
        if stage.exists() and (not attempted or r['gates'].get('combined',{}).get('cleanup_exit')==0):
            try:shutil.rmtree(stage)
            except OSError as exc:r.update(status='FAIL',cleanup_diagnostic=str(exc))
        lab.save(run/'report.json',r);print('ELF04',r['status'],run/'report.json',flush=True)
    return 0 if r['status']=='ELF04_STRIPPED_REQUESTED_GATES_PASS' else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['audit','accept']);p.add_argument('--run-id',required=True);p.add_argument('--campaign',default=CAMPAIGN);p.add_argument('--comparison',default=COMPARISON);p.add_argument('--mode',choices=MODES,default='strip_all');a=p.parse_args(argv)
    try:
        require(all(re.fullmatch('[a-f0-9]{32}',x) for x in (a.run_id,a.campaign,a.comparison)),'Invalid run IDs');out=(ROOT/BASE/a.run_id).resolve();require(out.is_relative_to(ROOT/BASE),'Invalid report path')
        if a.action=='audit':return audit(ROOT,a.campaign,a.comparison,out)
        return accept(ROOT,a.campaign,a.comparison,out,a.mode)
    except (Exception,KeyboardInterrupt) as exc:print('ELF04 REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
