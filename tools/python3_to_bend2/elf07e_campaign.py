"""ELF07E: bounded single-slot tagged-term consolidation campaign.
Uses the admitted D2 transformation and operational lab. No production changes.
"""
from __future__ import annotations
import argparse
import os
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid
from . import elf07d_shared as d

q,m,p,s=d.q,d.m,d.p,d.s
BASE='runtime/reports/elf07e'
PILOT='61a37af8ef2b4536882393825fa27e8d'
PILOT_ACCEPT='1b1ce834accf4981bb30af316eebb51e'
PILOT_SHA='5d950434ca6169ef5c206b807573ce01ed18b8cf66ebaa925d246314e46df407'
PILOT_SIZE=118315088
CENSUS='46f6f840421647eab0d66355caf6ba22'
SCHEMA='py2bend.elf07e.v1'
LINKED='ELF07E_LINKED_NOT_QUALIFIED'
PASS='ELF07E_REQUESTED_GATES_PASS'
FINAL={'NO_COMPATIBLE_FAMILIES','REJECTED_NO_ECONOMY','REJECTED_CANDIDATE_COMPILER','REJECTED_CANDIDATE_WITNESS','ADMITTED_OBJECT'}

def sha(data):return hashlib.sha256(data).hexdigest()

def pilot_authority(root,auth):
    folder=root/d.BASE/PILOT;bp=folder/'report.json';ap=folder/'acceptance'/PILOT_ACCEPT/'report.json';b=q.read(bp);a=q.read(ap)
    q.require(d.real_control_admitted(b) and b['authority']==auth and b['candidate']['sha256']==PILOT_SHA and b['candidate']['bytes']==PILOT_SIZE and b['status']=='ELF07D_EXPERIMENT_LINKED_NOT_QUALIFIED','D2 pilot build identity mismatch')
    q.require(a['status']=='ELF07D_EXPERIMENT_REQUESTED_GATES_PASS' and a['sha256']==PILOT_SHA and a['bytes']==PILOT_SIZE and a['build_sha256']==q.digest(bp) and a['production_promotion'] is False and a['publication'] is False,'D2 acceptance mismatch')
    q.require(set(a['gate_comparison'])==q.GATES and all(v=={'candidate':'PASS','reference':'PASS'} for v in a['gate_comparison'].values()),'D2 gate comparison mismatch')
    q.verify(folder/'slh-linux-x86_64',PILOT_SHA,PILOT_SIZE);q.verify(folder/'part.o',b['candidate_object']['sha256'])
    return dict(build_sha256=q.digest(bp),acceptance_sha256=q.digest(ap),sha256=PILOT_SHA,bytes=PILOT_SIZE,object_sha256=b['candidate_object']['sha256'])

def inventory(path):
    """Index only repeated, integer-normalized per-partition families. Never pool partition-local FIDs."""
    partitions=defaultdict(dict);names=defaultdict(set);counts=Counter();total=0
    with path.open(encoding='utf-8') as f:
        for line in f:
            r=json.loads(line);i=r['partition'];name=r['name'];key=r['integer']
            q.require(type(i) is int and 0<=i<61 and name not in names[i] and re.fullmatch('[a-f0-9]{64}',key) and type(r['native_bytes']) is int and r['native_bytes']>0,'Invalid or duplicate census member')
            names[i].add(name);counts[i]+=r['native_bytes'];total+=1;partitions[i].setdefault(key,[]).append(r)
    q.require(total==449198 and sum(counts.values())==79086762 and set(partitions)==set(range(61)),'Full census inventory mismatch')
    return {i:{k:rows for k,rows in groups.items() if len(rows)>=2 and len({r['exact'] for r in rows})>=2} for i,groups in partitions.items()}

def prefix_start(data,start,prefix):
    at=start
    while at and data[at-1:at].isspace():at-=1
    at-=len(prefix);q.require(at>=0 and data[at:at+len(prefix)]==prefix,'Definition prefix mismatch');return at

def token_values(body):return [x.group() for x in d.tokens(body)]

def tagged_slot(base,idx):
    # Restrict initial expansion to the same typed field as D2. Keep all
    # other literal types, operands and generated targets exact. A parameter
    # is legal only as the operand of the explicit u64 cast before << 40.
    return (idx>=5 and base[idx-5:idx]==[b'(',b'(',b'u64',b')',b'('] and base[idx+1:idx+5]==[b')',b'<<',b'40',b')'] and idx>=12 and base[idx-12:idx-5]==[b'(',b'3ull',b')',b'<<',b'56',b')',b'|'])

def plan(data,groups,*,require_preserve_none=True):
    audit=d.pad_audit(data)
    if audit['status']!='PAD_FORWARD_ONLY':return [],dict(padding=audit,excluded={'PAD_UNPROVED':len(groups)})
    q.require(d.VALUE not in data and d.HELPER not in data and b'elf07e_shared_' not in data,'Reserved name collision')
    byname={r['name']:(key,r) for key,rs in groups.items() for r in rs};defs=defaultdict(list);seen=set();excluded=Counter();admitted=[]
    for kind,name,start,end,parts in s.functions(data):
        name=name.decode()
        if kind!='definition' or name not in byname:continue
        key,r=byname[name];q.require(name not in seen and start==r['preprocessed_offset'] and end==r['preprocessed_end'],'Census definition offset/identity drift');seen.add(name)
        prefix,args,body=parts;norm=s.normalize(*parts)
        q.require(norm[0].hex()==r['exact'] and norm[1].hex()==key and norm[2].hex()==r['combined'],'Census token fingerprint drift')
        defs[key].append((name,prefix_start(data,start,prefix),end,prefix,args,body,r))
    q.require(seen==set(byname),'Incomplete selected census mapping')
    for key,rows in sorted(defs.items()):
        first=rows[0];base=token_values(first[5]);vary=set();valid=True
        for row in rows[1:]:
            ts=token_values(row[5])
            if len(ts)!=len(base):valid=False;break
            vary.update(i for i,(a,b) in enumerate(zip(base,ts)) if a!=b)
            if len(vary)>1:break
        if not valid or len(vary)!=1:excluded['NOT_ONE_VARYING_TOKEN']+=1;continue
        idx=next(iter(vary))
        if not tagged_slot(base,idx):excluded['OUTSIDE_D2_TAGGED_FIELD']+=1;continue
        # Reuse D2's complete rewrite, signature checks, positive int subset,
        # shadowing-safe capture, and mandatory tail-call wrapper generation.
        snippet=b'\n'.join(data[r[1]:r[2]] for r in rows)+b'\n'
        try:
            changed,manifest=d.rewrite(snippet,[r[0] for r in rows],require_preserve_none=require_preserve_none)
        except ValueError:
            excluded['D2_REWRITE_REFUSED']+=1;continue
        q.require(manifest['varying_body_token']==idx,'D2 varying position mismatch')
        if any(v>65535 for v in manifest['parameter_values'].values()):excluded['OUTSIDE_16_BIT_FIELD']+=1;continue
        helper=b'elf07e_shared_'+key.encode();values=manifest['parameter_values'];bodies={}
        for kind,name,st,en,parts in s.functions(changed):
            if kind=='definition':bodies[name.decode()]=parts[2]
        q.require(set(bodies)=={r[0] for r in rows},'D2 wrapper extraction mismatch')
        shared=manifest['shared_body'].encode();head=b'{ const int '+d.VALUE+b' = (int)rp; '
        q.require(shared.startswith(head),'Unexpected D2 parameter capture')
        edits=[];witnesses=[];source_bytes=0
        for name,at,end,prefix,args,body,r in rows:
            if name not in values:continue
            original=token_values(body);value=str(values[name]).encode()
            # Per-member reconstruction: replace exactly the introduced
            # expression and remove the capture, then match original tokens.
            restored=b'{'+shared[len(head):];q.require(restored.count(b'('+d.VALUE+b')')==1,'Nonunique parameter occurrence')
            restored=restored.replace(b'('+d.VALUE+b')',value)
            q.require(token_values(restored)==original,'Original body cannot be reconstructed')
            args_names=d.arg_names(args);call=b', '.join(b'(Term)'+value if n==b'rp' else n for n in args_names)
            wrapper=b'{ __attribute__((musttail)) return '+helper+b'('+call+b'); }'
            q.require(token_values(bodies[name].replace(d.HELPER,helper))==token_values(wrapper),'D2 wrapper mismatch')
            edits.append((end-len(body),end,wrapper));source_bytes+=r['native_bytes'];witnesses.append(dict(name=name,value=values[name],original_tokens_sha256=s.digest_tokens(original).hex(),original_native_bytes=r['native_bytes']))
        q.require(len(witnesses)==manifest['functions'],'Incomplete reconstruction witnesses')
        edits.append((first[1],first[1],first[3]+b' '+helper+first[4]+b' '+shared+b'\n'))
        admitted.append(dict(key=key,helper=helper.decode(),edits=edits,members=witnesses,original_native_bytes=source_bytes,argument_count=manifest['argument_count'],varying_body_token=idx))
    return admitted,dict(padding=audit,excluded=dict(excluded))

def render(data,plans):
    edits=sorted((e for group in plans for e in group['edits']),key=lambda x:(x[0],x[1]));out=[];pos=0
    for a,b,v in edits:
        q.require(pos<=a<=b<=len(data),'Overlapping transformation spans');out.extend((data[pos:a],v));pos=b
    out.append(data[pos:]);return b''.join(out)

def economics(obj,plans,part):
    rows,_=p.scan(obj,part);native={}
    for r in rows:
        for n in r['names']:
            q.require(n not in native,'Ambiguous native function name');native[n]=r
    results=[]
    for g in plans:
        names=[r['name'] for r in g['members']]+[g['helper']]
        q.require(all(n in native and native[n]['names']==[n] for n in names),'Missing or aliased wrapper/helper')
        size=sum(native[n]['bytes'] for n in names);results.append(dict(key=g['key'],helper=g['helper'],functions=len(names)-1,original_native_bytes=g['original_native_bytes'],replacement_native_bytes=size,saved_native_bytes=g['original_native_bytes']-size))
    return results

def disk_cost(r):return r['text_bytes']+r['eh_frame_bytes']

def process(root,folder,part,groups,w,c,ctx,byid,src,timeout,identity):
    folder.mkdir(parents=True,exist_ok=True);rp=folder/'report.json';r=dict(status='IN_PROGRESS',partition=part,identity=identity,phase='VERIFY',production_promotion=False)
    q.save(rp,r)
    try:
        binary,elf,_,_,specs=ctx;spec=next(x for x in specs if x['partition']==part);retained=elf.parent/f'part{part:03}';cc=Path(binary['stages']['ELF_LINK']['command'][0]);loc=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm')
        q.require(nm and q.digest(cc)==spec['compiler_sha256'] and q.digest(loc)==spec['localizer_sha256'],'Compiler identity mismatch')
        for name,h in spec['inputs'].items():q.verify(retained/name,h)
        q.verify(byid[part],w['object_sha256']);q.require(spec['inputs']['program.c']==w['source_sha256'],'Retained source mismatch')
        r['baseline_object_sha256']=w['object_sha256'];r['baseline_object']=m.object_sections(byid[part]);slots=d.table_slots(byid[part]);exports=c.exports(nm,byid[part]);r['dispatch_slots']=len(slots)
        with tempfile.TemporaryDirectory(prefix='elf07e-') as td:
            work=Path(td);pp=work/'program.c';r['phase']='PREPROCESS';q.save(rp,r);d.execute([str(cc),'-std=c11','-Oz','-fno-lto','-E','-P','program.c','-o',str(pp)],retained,folder/'preprocess.log',timeout);q.verify(pp,w['preprocessed_sha256']);data=pp.read_bytes();r['phase']='PLAN';q.save(rp,r)
            plans,diag=plan(data,groups);r.update(diag);r['planned_families']=len(plans);r['planned_functions']=sum(len(g['members']) for g in plans)
            if not plans:r['status']='NO_COMPATIBLE_FAMILIES';return r
            slot_names=set(slots);q.require(all(member['name'] in slot_names for g in plans for member in g['members']),'Selected family outside dispatch')
            # Unchanged real C control. Exact object hash suffices; if the
            # object differs, require a separate byte-identical packed relink.
            r['phase']='CONTROL_COMPILE';q.save(rp,r);control=folder/'control.o';r['control_object']=d.compile_object(c,cc,loc,nm,part,work,control,exports,timeout);q.require(d.table_slots(control)==slots,'Control dispatch changed')
            if r['control_object']['sha256']==w['object_sha256']:r['control_status']='BYTE_IDENTICAL_OBJECT'
            else:
                r['phase']='CONTROL_LINK';q.save(rp,r);control_elf=work/'control-elf';_,r['control_elf']=d.link_packed(root,src,control_elf,(c,ctx,{**byid,part:control}));q.verify(control_elf,p.PACK_SHA,118331472);shutil.copy2(control_elf.with_name(control_elf.name+'-unstripped').with_suffix('.link.log'),folder/'control.link.log');r['control_status']='BYTE_IDENTICAL_PACKED_EXECUTABLE'
            q.save(rp,r);attempts=[];r['attempts']=attempts
            # First compile all compatible families, then one pruning pass
            # if a family has nonpositive measured native economics.
            for attempt in range(2):
                r['phase']='CANDIDATE_COMPILE';variant=render(data,plans);pp.write_bytes(variant);source_sha=sha(variant);del variant
                obj=folder/f'attempt{attempt}.o';row=dict(attempt=attempt,source_sha256=source_sha,functions=sum(len(g['members']) for g in plans),families=len(plans));attempts.append(row);q.save(rp,r)
                try:row['object']=d.compile_object(c,cc,loc,nm,part,work,obj,exports,timeout)
                except RuntimeError as exc:
                    row['diagnostic']=str(exc);r['status']='REJECTED_CANDIDATE_COMPILER';return r
                r['phase']='CANDIDATE_WITNESS';q.save(rp,r)
                try:
                    q.require(d.table_slots(obj)==slots,'Candidate dispatch changed');econ=economics(obj,plans,part)
                except ValueError as exc:
                    row['diagnostic']=str(exc);r['status']='REJECTED_CANDIDATE_WITNESS';return r
                row['family_economics']=econ;good={x['key'] for x in econ if x['saved_native_bytes']>0};row['local_saved_bytes']=disk_cost(r['control_object'])-disk_cost(row['object']);q.save(rp,r)
                if len(good)==len(plans) and row['local_saved_bytes']>0:
                    final=folder/'part.o';obj.replace(final);r['candidate_object']=row['object'];r['selected_functions']=row['functions'];r['selected_families']=row['families'];r['local_saved_bytes']=row['local_saved_bytes'];r['transformed_source_sha256']=source_sha
                    proof=folder/'transformation.json';q.save(proof,dict(groups=[{k:v for k,v in g.items() if k!='edits'} for g in plans],scope='Per-member exact lexical reconstruction and wrapper witness, not exhaustive semantic equivalence or direct execution.'));r['transformation_sha256']=q.digest(proof);r['status']='ADMITTED_OBJECT';return r
                if not good or len(good)==len(plans) or attempt==1:r['status']='REJECTED_NO_ECONOMY';return r
                plans=[g for g in plans if g['key'] in good]
            raise AssertionError('unreachable')
    except Exception as exc:
        r['status']='FAIL';r['diagnostic']=f'{type(exc).__name__}: {exc}';raise
    finally:q.save(rp,r)

def checkpoint(folder,identity,part):
    rp=folder/'report.json';r=q.read(rp);q.require(r['identity']==identity and r['partition']==part and r['status'] in FINAL,'Invalid completed checkpoint')
    if r['status']=='ADMITTED_OBJECT':
        q.require(r['control_status'] in ('BYTE_IDENTICAL_OBJECT','BYTE_IDENTICAL_PACKED_EXECUTABLE') and r['local_saved_bytes']>0 and r['selected_functions']>0 and r['selected_families']>0,'Missing positive control economics')
        q.verify(folder/'control.o',r['control_object']['sha256'],r['control_object']['bytes']);q.verify(folder/'part.o',r['candidate_object']['sha256'],r['candidate_object']['bytes']);q.verify(folder/'transformation.json',r['transformation_sha256'])
        last=r['attempts'][-1];econ=last['family_economics'];q.require(last['object']==r['candidate_object'] and len(econ)==r['selected_families'] and sum(x['functions'] for x in econ)==r['selected_functions'] and all(x['saved_native_bytes']>0 for x in econ) and disk_cost(r['control_object'])-disk_cost(r['candidate_object'])==r['local_saved_bytes'],'Checkpoint family economics mismatch')
    return r

def identity_for(root,auth,run):
    cp,cr,ip=d.census(root,run,auth);return dict(authority=auth,pilot=pilot_authority(root,auth),census=dict(run=cp.parent.name,report_sha256=q.digest(cp),inventory_sha256=q.digest(ip)),policy='D2_POSITIVE_INT_TAG40_SINGLE_SLOT_V1',code_sha256=q.digest(Path(__file__)),d2_code_sha256=q.digest(Path(d.__file__)),support_code_sha256={module.__name__:q.digest(Path(module.__file__)) for module in (q,m,p,s)}),cr,ip

def build(root,out,run,timeout,max_parts):
    # Advisory lock releases automatically on container termination; no stale
    # lock deletion or edits to immutable completed campaign receipts.
    src,auth=p.packed_authority(root);c,ctx,byid=m.verified_link(root,src);identity,cr,ip=identity_for(root,auth,run);out.mkdir(parents=True,exist_ok=True)
    with (out/'campaign.lock').open('a+b') as lock:
        lock.seek(0,2)
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        if os.name=='nt':
            import msvcrt;msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl;fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        rp=out/'report.json'
        if rp.exists():
            prior=q.read(rp);q.require(prior['identity']==identity,'Resume authority/policy drift');q.require(prior['status'] not in (LINKED,'ELF07E_NO_NET_SAVINGS'),'Completed build is immutable')
            for row in prior.get('partitions',[]):q.verify(out/f"part{row['partition']:03}"/'report.json',row['report_sha256'])
        r=dict(schema=SCHEMA,status='IN_PROGRESS',identity=identity,production_promotion=False,publication=False,release_candidate=False,partitions=[]);q.save(rp,r)
        try:
            groups=inventory(ip);witness={x['partition']:x for x in cr['partitions']};q.require(set(witness)==set(byid)==set(range(61)),'Partition coverage mismatch');replacements={};processed=0
            for i in range(61):
                folder=out/f'part{i:03}';receipt=folder/'report.json';old=q.read(receipt) if receipt.exists() else None
                if old is not None:q.require(old['identity']==identity and old['partition']==i,'Partial checkpoint authority drift')
                if old is not None and old['status'] in FINAL:row=checkpoint(folder,identity,i)
                elif processed<max_parts:
                    print('ELF07E PART',i,'BEGIN',flush=True);row=process(root,folder,i,groups[i],witness[i],c,ctx,byid,src,timeout,identity);processed+=1;row=checkpoint(folder,identity,i);print('ELF07E PART',i,row['status'],row.get('local_saved_bytes',0),flush=True)
                else:continue
                entry=dict(partition=i,status=row['status'],report_sha256=q.digest(receipt),selected_functions=row.get('selected_functions',0),selected_families=row.get('selected_families',0),local_saved_bytes=row.get('local_saved_bytes',0));r['partitions'].append(entry)
                if row['status']=='ADMITTED_OBJECT':replacements[i]=folder/'part.o'
                q.save(rp,r)
            r['completed_partitions']=len(r['partitions']);r['admitted_partitions']=len(replacements);r['selected_functions']=sum(x['selected_functions'] for x in r['partitions']);r['selected_families']=sum(x['selected_families'] for x in r['partitions']);r['local_saved_bytes']=sum(x['local_saved_bytes'] for x in r['partitions'])
            if len(r['partitions'])!=61:r['status']='ELF07E_CHECKPOINTED';return 0
            # Always retain at least the qualified D2 part if the E part 1
            # is rejected or not economically better than that prior object.
            pilot=root/d.BASE/PILOT/'part.o';pilot_cost=disk_cost(m.object_sections(pilot));chosen=replacements.get(1)
            if chosen is None or disk_cost(m.object_sections(chosen))>=pilot_cost:
                replacements[1]=pilot;r['pilot_object_retained']=True
            else:r['pilot_object_retained']=False
            r['linked_functions']=sum(x['selected_functions'] for x in r['partitions'] if not (x['partition']==1 and r['pilot_object_retained']))+(274 if r['pilot_object_retained'] else 0)
            r['linked_families']=sum(x['selected_families'] for x in r['partitions'] if not (x['partition']==1 and r['pilot_object_retained']))+(1 if r['pilot_object_retained'] else 0)
            r['replacement_objects']={str(i):dict(sha256=q.digest(f),bytes=f.stat().st_size) for i,f in sorted(replacements.items())};r['phase']='FINAL_LINK';q.save(rp,r)
            # The retained original objects and per-partition controls were
            # independently proved against the packed reference. Link exactly
            # once with the verified original driver and packed relocation flags.
            linkdir=out/'link-attempts'/uuid.uuid4().hex;linkdir.mkdir(parents=True);dest=linkdir/'slh-linux-x86_64';r['link'],r['candidate']=d.link_packed(root,src,dest,(c,ctx,{**byid,**replacements}));ref=root/'runtime/reports/elf05'/p.PACK_RUN/'A/slh-linux-x86_64';r['baseline']=m.measure(ref);a,b=r['baseline'],r['candidate'];q.require(a['security']==b['security'] and a['relocations']['relative_total']==b['relocations']['relative_total'] and b['unwind']['gnu_eh_frame_segment'] and a['relocations']['rela_types']==b['relocations']['rela_types'],'Final security/relocation/unwind contract mismatch')
            r['saved_bytes']=a['bytes']-b['bytes'];r['saved_vs_pilot_bytes']=PILOT_SIZE-b['bytes'];r['category_saved_bytes']={k:v-b['category_bytes'].get(k,0) for k,v in a['category_bytes'].items()};q.require(identity_for(root,p.packed_authority(root)[1],run)[0]==identity,'Final authority drift');m.verified_link(root,src);dest.replace(out/'slh-linux-x86_64');r['phase']='COMPLETE';r['status']=LINKED if r['saved_vs_pilot_bytes']>0 else 'ELF07E_NO_NET_SAVINGS';return 0
        except (Exception,KeyboardInterrupt) as exc:r['status']='FAIL';r['diagnostic']=f'{type(exc).__name__}: {exc}';return 1
        finally:q.save(rp,r);print('ELF07E',r['status'],rp,flush=True)

def accept(root,out):
    _,auth=p.packed_authority(root);rp=out/'report.json';r=q.read(rp);rh=q.digest(rp);identity,_,_=identity_for(root,auth,r['identity']['census']['run']);q.require(r['schema']==SCHEMA and r['status']==LINKED and r['identity']==identity and r['completed_partitions']==61 and {x['partition'] for x in r['partitions']}==set(range(61)),'Complete E build required')
    expected={}
    for x in r['partitions']:
        i=x['partition'];folder=out/f'part{i:03}';q.verify(folder/'report.json',x['report_sha256']);row=checkpoint(folder,identity,i);q.require(row['status']==x['status'],'Checkpoint status mismatch')
        if row['status']=='ADMITTED_OBJECT':expected[str(i)]={k:row['candidate_object'][k] for k in ('sha256','bytes')}
    if r['pilot_object_retained']:
        file=root/d.BASE/PILOT/'part.o';expected['1']=dict(sha256=identity['pilot']['object_sha256'],bytes=file.stat().st_size)
    q.require(r['replacement_objects']==expected,'Replacement inventory drift')
    for i,x in r['replacement_objects'].items():
        file=root/d.BASE/PILOT/'part.o' if i=='1' and r['pilot_object_retained'] else out/f'part{int(i):03}'/'part.o';q.verify(file,x['sha256'],x['bytes'])
    a,b=r['baseline'],r['candidate'];ref=root/'runtime/reports/elf05'/p.PACK_RUN/'A/slh-linux-x86_64';dest=q.verify(out/'slh-linux-x86_64',b['sha256'],b['bytes']);q.require(m.measure(ref)==a and m.measure(dest)==b and a['bytes']-b['bytes']==r['saved_bytes'] and PILOT_SIZE-b['bytes']==r['saved_vs_pilot_bytes']>0 and a['security']==b['security'] and a['relocations']['relative_total']==b['relocations']['relative_total'] and a['relocations']['rela_types']==b['relocations']['rela_types'] and b['unwind']['gnu_eh_frame_segment'],'Final accounting mismatch')
    return d.accept_pair(root,out,ref,b,rh,auth,schema='py2bend.elf07e.operational.v1',marker=PASS,label='ELF07E',reference_kind='LOCAL_UNPUBLISHED_ELF07E_REFERENCE_SLH',candidate_kind='LOCAL_UNPUBLISHED_ELF07E_SHARED_SLH')

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('action',choices=['build','accept']);a.add_argument('--run-id',required=True);a.add_argument('--census-run',default=CENSUS);a.add_argument('--timeout',type=int,default=1800);a.add_argument('--max-parts',type=int,default=61);args=a.parse_args(argv)
    try:
        q.require(re.fullmatch('[a-f0-9]{32}',args.run_id) and re.fullmatch('[a-f0-9]{32}',args.census_run) and 1<=args.max_parts<=61 and args.timeout>0,'Invalid arguments');out=q.ROOT/BASE/args.run_id;return build(q.ROOT,out,args.census_run,args.timeout,args.max_parts) if args.action=='build' else accept(q.ROOT,out)
    except (Exception,KeyboardInterrupt) as exc:print('ELF07E REFUSED',type(exc).__name__,str(exc),flush=True);return 2
if __name__=='__main__':raise SystemExit(main())
