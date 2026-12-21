"""ELF07G: two to four independent 16-bit integer values in one ABI padding word.
Keep ELF07F immutable; expand only its accepted per-partition objects.
"""
from __future__ import annotations
import argparse
import os
from collections import Counter, defaultdict
from pathlib import Path
import re, shutil, tempfile, uuid
from . import elf07f_correlated as f
e=f.e

d,q,m,p,s=e.d,e.q,e.m,e.p,e.s
BASE='runtime/reports/elf07g'
PRIOR='83aeb06550fe435bb30e1fc7b7b8a344'
PRIOR_SHA='7cc08d423f5b1b1fbcd496946055136ad55f4a1bf4b3b74a8c17758115001766'
PRIOR_SIZE=109811792
SCHEMA='py2bend.elf07g.v1'
LINKED='ELF07G_LINKED_NOT_QUALIFIED'
PASS='ELF07G_REQUESTED_GATES_PASS'
POLICY='INDEPENDENT_2_TO_4_POSITIVE_U16_RUNTIME_CONTEXT_V1'
FINAL={'ADMITTED_OBJECT','RETAIN_ELF07F_NO_COMPATIBLE_FAMILIES','RETAIN_ELF07F_NO_ECONOMY','RETAIN_ELF07F_CANDIDATE_REJECTED'}
VALUE=b'elf07g_parameter_'
SAMPLE=(0,18,8,23,56,19,3)
PREFIX=b'elf07g_shared_'


def permitted(base,idx):
    return f.permitted(base,idx)


def columns(vectors,varying):
    """Partition positions by identical complete value vectors, not a sample."""
    distinct={}
    for i in varying:
        col=tuple(v[i] for v in vectors)
        distinct.setdefault(col,[]).append(i)
    return list(distinct.items())


def pack(values):
    q.require(2<=len(values)<=4 and all(type(v) is int and 1<=v<=65535 for v in values),'Independent values outside U16 transport')
    return sum(v<<(16*i) for i,v in enumerate(values))


def unpack(word,count):
    q.require(type(word) is int and 0<=word<1<<64 and 2<=count<=4 and word>>(16*count)==0,'Invalid packed word')
    values=[(word>>(16*i))&65535 for i in range(count)]
    q.require(all(values),'Zero parameter outside admitted range')
    return values


def plan(data,groups,*,require_preserve_none=True):
    audit=d.pad_audit(data);excluded=Counter();admitted=[]
    if audit['status']!='PAD_FORWARD_ONLY':return [],dict(padding=audit,excluded={'PAD_UNPROVED':len(groups)})
    q.require(VALUE not in data and PREFIX not in data,'Reserved G name collision')
    byname={r['name']:(k,r) for k,rs in groups.items() for r in rs};defs=defaultdict(list);seen=set()
    for kind,name,start,end,parts in s.functions(data):
        name=name.decode()
        if kind!='definition' or name not in byname:continue
        key,r=byname[name];q.require(name not in seen and start==r['preprocessed_offset'] and end==r['preprocessed_end'],'Census definition offset/identity drift');seen.add(name)
        norm=s.normalize(*parts);q.require(norm[0].hex()==r['exact'] and norm[1].hex()==key and norm[2].hex()==r['combined'],'Census token fingerprint drift')
        prefix,args,body=parts;defs[key].append((name,e.prefix_start(data,start,prefix),end,prefix,args,body,r))
    q.require(seen==set(byname),'Incomplete G census mapping')
    for key,rows in sorted(defs.items()):
        first=rows[0];base=e.token_values(first[5]);vectors=[e.token_values(r[5]) for r in rows]
        if any(len(v)!=len(base) for v in vectors):excluded['BODY_LENGTH']+=1;continue
        varying=sorted({i for v in vectors for i,(a,b) in enumerate(zip(base,v)) if a!=b})
        if len(varying)<2:excluded['NOT_REPEATED_PARAMETER']+=1;continue
        contexts=[permitted(base,i) for i in varying]
        if not all(contexts) or set(base)&d.SENSITIVE:excluded['UNPROVED_RUNTIME_CONTEXT']+=1;continue
        cols=columns(vectors,varying)
        if not 2<=len(cols)<=4:excluded['INDEPENDENT_COLUMN_COUNT']+=1;continue
        if not all(re.fullmatch(rb'[1-9][0-9]*',v) and len(v)<=5 and int(v)<=65535 for col,_ in cols for v in col):excluded['UNSUPPORTED_VALUE']+=1;continue
        sig=e.token_values(first[3]+b' '+first[4]);names=d.arg_names(first[4])
        if not all(e.token_values(r[3]+b' '+r[4])==sig and b'static' in r[3] and b'noinline' in r[3] and (not require_preserve_none or b'preserve_none' in r[3]) for r in rows):excluded['ABI_MISMATCH']+=1;continue
        captures=[VALUE+str(j).encode() for j in range(len(cols))]
        pos_to_col={i:j for j,(_,positions) in enumerate(cols) for i in positions}
        body=first[5];ts=d.tokens(body)
        for i in reversed(varying):
            tok=ts[i];body=body[:tok.start()]+b'('+captures[pos_to_col[i]]+b')'+body[tok.end():]
        # Cast before shifting, and mask before converting to int. Capture
        # before the original register-bank declaration can shadow rp.
        head=b'{ '+b''.join(b'const int '+cap+b' = (int)(((u64)rp >> '+str(16*j).encode()+b') & 65535ull); ' for j,cap in enumerate(captures))
        q.require(body.startswith(b'{'),'Malformed body');shared=head+body[1:];helper=PREFIX+key.encode()
        edits=[];members=[]
        for k,(row,v) in enumerate(zip(rows,vectors)):
            name,at,end,prefix,args,original,r=row
            values=[int(col[k]) for col,_ in cols];word=pack(values);decoded=unpack(word,len(values));q.require(decoded==values,'Packed parameter roundtrip mismatch')
            restored=b'{'+shared[len(head):]
            for j,cap in enumerate(captures):
                marker=b'('+cap+b')';q.require(restored.count(marker)==len(cols[j][1]),'Capture occurrence mismatch');restored=restored.replace(marker,str(decoded[j]).encode())
            q.require(e.token_values(restored)==v,'Original body cannot be reconstructed')
            call=b', '.join(b'(Term)'+str(word).encode()+b'ull' if n==b'rp' else n for n in names);wrapper=b'{ __attribute__((musttail)) return '+helper+b'('+call+b'); }'
            q.require(data[end-len(original):end]==original,'Body span drift');edits.append((end-len(original),end,wrapper));members.append(dict(name=name,values=values,packed_word_hex=f'{word:016x}',original_tokens_sha256=s.digest_tokens(v).hex(),original_native_bytes=r['native_bytes']))
        edits.append((first[1],first[1],b'_Static_assert(sizeof(Term)==8 && sizeof(u64)==8 && (Term)-1 > (Term)0 && (u64)-1 > (u64)0, \"ELF07G requires 64-bit transport\");\n'+first[3]+b' '+helper+first[4]+b' '+shared+b'\n'))
        admitted.append(dict(key=key,helper=helper.decode(),edits=edits,members=members,original_native_bytes=sum(x['original_native_bytes'] for x in members),argument_count=len(names),independent_parameters=len(cols),parameter_positions=[positions for _,positions in cols],varying_body_tokens=varying,contexts=contexts))
    return admitted,dict(padding=audit,excluded=dict(excluded))


def prior_authority(root,auth,run):
    folder=root/f.BASE/run;bp=folder/'report.json';b=q.read(bp)
    identity,eb,erows,cr,ip=f.identity_for(root,auth,f.PRIOR)
    q.require(b['schema']==f.SCHEMA and b['status']==f.LINKED and b['identity']==identity and b['completed_partitions']==61 and b['candidate']['sha256']==PRIOR_SHA and b['candidate']['bytes']==PRIOR_SIZE and b['admitted_partitions']==60,'Exact ELF07F build required')
    rh=q.digest(bp);q.verify(folder/'slh-linux-x86_64',PRIOR_SHA,PRIOR_SIZE);q.require(m.measure(folder/'slh-linux-x86_64')==b['candidate'],'F executable accounting drift')
    valid=[]
    for ap in sorted((folder/'acceptance').glob('*/report.json')):
        a=q.read(ap)
        if a.get('status')!=f.PASS:continue
        q.require(a['build_sha256']==rh and a['sha256']==PRIOR_SHA and a['bytes']==PRIOR_SIZE and a['production_promotion'] is False and a['publication'] is False and set(a['gate_comparison'])==q.GATES and all(x=={'candidate':'PASS','reference':'PASS'} for x in a['gate_comparison'].values()),'F acceptance receipt mismatch')
        valid.append(ap)
    q.require(valid,'Run ELF07F accept before ELF07G build');ap=valid[0];rows={};objects={}
    for x in b['partitions']:
        i=x['partition'];part=folder/f'part{i:03}';q.require(i not in rows,'Duplicate F partition');q.verify(part/'report.json',x['report_sha256']);r=f.checkpoint(part,identity,i,erows[i]);q.require(r['status']==x['status'],'G checkpoint status drift')
        # The exact F report admits partitions 1..60 and keeps original 0.
        q.require((r['status']=='ADMITTED_OBJECT')==(i!=0),'Unexpected F partition coverage')
        if i:
            obj=part/'part.o';meta=r['candidate_object'];q.verify(obj,meta['sha256'],meta['bytes'])
        else:
            obj=root/'runtime/reports/elf03b'/q.CAMPAIGN/'Oz/part000/part.o'
        objects[str(i)]=dict(sha256=q.digest(obj),bytes=obj.stat().st_size)
        rows[i]={**r,'e_receipt':erows[i]}
    q.require(set(rows)==set(range(61)) and objects==b['objects'],'F linked object inventory drift')
    witness=dict(run=run,build_sha256=rh,acceptance_run=ap.parent.name,acceptance_sha256=q.digest(ap),sha256=PRIOR_SHA,bytes=PRIOR_SIZE)
    return witness,b,rows,cr,ip


def identity_for(root,auth,run):
    w,b,rows,cr,ip=prior_authority(root,auth,run)
    return dict(authority=auth,prior=w,policy=POLICY,code_sha256=q.digest(Path(__file__)),f_code_sha256=q.digest(Path(f.__file__)),f_identity=b['identity']),b,rows,cr,ip


def prior_objects(root,byid,prior,rows):
    return {i:root/f.BASE/prior/f'part{i:03}'/'part.o' if rows[i]['status']=='ADMITTED_OBJECT' else obj for i,obj in byid.items()}


def process(root,folder,i,groups,w,ctx,byid,prior,old,timeout,identity):
    folder.mkdir(parents=True,exist_ok=True);rp=folder/'report.json';r=dict(identity=identity,partition=i,status='IN_PROGRESS',phase='VERIFY',production_promotion=False,added_functions=0,added_families=0,incremental_local_saved_bytes=0);q.save(rp,r)
    try:
        if old['status']!='ADMITTED_OBJECT':r['status']='RETAIN_ELF07F_NO_COMPATIBLE_FAMILIES';r['reason']='No admitted F control; original object retained';return r
        eo=old['e_receipt'];c,linkctx=ctx;binary,elf,_,_,specs=linkctx;spec=next(x for x in specs if x['partition']==i);retained=elf.parent/f'part{i:03}';cc=Path(binary['stages']['ELF_LINK']['command'][0]);loc=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');q.require(nm and q.digest(cc)==spec['compiler_sha256'] and q.digest(loc)==spec['localizer_sha256'],'Compiler identity drift')
        for name,h in spec['inputs'].items():q.verify(retained/name,h)
        q.verify(byid[i],w['object_sha256']);q.require(spec['inputs']['program.c']==w['source_sha256'],'Retained source drift')
        prior_folder=root/f.BASE/prior/f'part{i:03}';e_folder=root/e.BASE/f.PRIOR/f'part{i:03}';prior_obj=q.verify(prior_folder/'part.o',old['candidate_object']['sha256'],old['candidate_object']['bytes']);q.verify(e_folder/'control.o',eo['control_object']['sha256'],eo['control_object']['bytes']);r['prior_object']=old['candidate_object'];r['prior_control_status']=eo['control_status'];r['prior_control_object']=eo['control_object'];slots=d.table_slots(byid[i]);q.require(d.table_slots(prior_obj)==slots,'F dispatch drift');exports=c.exports(nm,byid[i]);ep=q.read(q.verify(e_folder/'transformation.json',eo['transformation_sha256']));fp=q.read(q.verify(prior_folder/'transformation.json',old['transformation_sha256']));eg,fg=ep['groups'],fp['groups'];ek={x['key'] for x in eg};fk={x['key'] for x in fg};keys=ek|fk;q.require(not ek&fk and len(ek)==eo['selected_families'] and len(fk)==old['added_families'] and keys<=set(groups),'Prior family inventory drift')
        with tempfile.TemporaryDirectory(prefix='elf07g-') as td:
            work=Path(td);pp=work/'program.c';r['phase']='PREPROCESS';q.save(rp,r);d.execute([str(cc),'-std=c11','-Oz','-fno-lto','-E','-P','program.c','-o',str(pp)],retained,folder/'preprocess.log',timeout);q.verify(pp,w['preprocessed_sha256']);data=pp.read_bytes()
            # Reconstruct both prior admitted transformations exactly.
            ep2,_=e.plan(data,{k:groups[k] for k in ek});fp2,_=f.plan(data,{k:groups[k] for k in fk})
            q.require([{k:v for k,v in g.items() if k!='edits'} for g in ep2]==eg and [{k:v for k,v in g.items() if k!='edits'} for g in fp2]==fg,'E/F transformation witness drift');q.require(e.sha(e.render(data,ep2))==eo['transformed_source_sha256'],'E source reproduction mismatch');original=ep2+fp2;q.require(e.sha(e.render(data,original))==old['transformed_source_sha256'],'F source reproduction mismatch')
            plans,diag=plan(data,{k:v for k,v in groups.items() if k not in keys});r.update(diag);r['planned_families']=len(plans);r['planned_functions']=sum(len(g['members']) for g in plans);r['planned_parameter_counts']=dict(Counter(g['independent_parameters'] for g in plans))
            if not plans:r['status']='RETAIN_ELF07F_NO_COMPATIBLE_FAMILIES';return r
            slot_names=set(slots);q.require(all(x['name'] in slot_names for g in plans for x in g['members']),'G member outside dispatch');r['attempts']=[]
            for attempt in range(2):
                r['phase']='CANDIDATE_COMPILE';variant=e.render(data,original+plans);pp.write_bytes(variant);source_sha=e.sha(variant);del variant;obj=folder/f'attempt{attempt}.o';row=dict(source_sha256=source_sha,added_families=len(plans),added_functions=sum(len(g['members']) for g in plans));r['attempts'].append(row);q.save(rp,r)
                try:
                    row['object']=d.compile_object(c,cc,loc,nm,i,work,obj,exports,timeout);q.require(d.table_slots(obj)==slots,'Candidate dispatch changed');econ=e.economics(obj,original+plans,i)
                except (RuntimeError,ValueError) as exc:row['diagnostic']=str(exc);r['status']='RETAIN_ELF07F_CANDIDATE_REJECTED';return r
                row['family_economics']=econ;row['incremental_local_saved_bytes']=e.disk_cost(old['candidate_object'])-e.disk_cost(row['object']);good={x['key'] for x in econ if x['saved_native_bytes']>0};q.save(rp,r)
                if not keys<=good:r['status']='RETAIN_ELF07F_CANDIDATE_REJECTED';r['reason']='Existing E/F family lost positive native economics';return r
                if len(good)==len(original)+len(plans) and row['incremental_local_saved_bytes']>0:
                    obj.replace(folder/'part.o');r['candidate_object']=row['object'];r['added_families']=row['added_families'];r['added_functions']=row['added_functions'];r['incremental_local_saved_bytes']=row['incremental_local_saved_bytes'];r['transformed_source_sha256']=source_sha;q.save(folder/'transformation.json',dict(groups=[{k:v for k,v in g.items() if k!='edits'} for g in plans],prior_transformation_sha256=old['transformation_sha256'],scope='Exact per-member lexical reconstruction; not exhaustive runtime equivalence.'));r['transformation_sha256']=q.digest(folder/'transformation.json');r['status']='ADMITTED_OBJECT';return r
                new=[g for g in plans if g['key'] in good]
                if not new or len(new)==len(plans) or attempt==1:r['status']='RETAIN_ELF07F_NO_ECONOMY';return r
                plans=new
    except Exception as exc:r['status']='FAIL';r['diagnostic']=f'{type(exc).__name__}: {exc}';raise
    finally:q.save(rp,r)


def checkpoint(folder,identity,i,old):
    r=q.read(folder/'report.json');q.require(r['identity']==identity and r['partition']==i and r['status'] in FINAL,'G checkpoint identity mismatch')
    if r['status']=='ADMITTED_OBJECT':
        q.require(r['prior_object']==old['candidate_object'] and r['prior_control_object']==old['e_receipt']['control_object'] and r['prior_control_status']==old['e_receipt']['control_status'],'G control drift');b=r['candidate_object'];q.verify(folder/'part.o',b['sha256'],b['bytes']);q.verify(folder/'transformation.json',r['transformation_sha256']);proof=q.read(folder/'transformation.json');last=r['attempts'][-1]
        q.require(all(2<=g['independent_parameters']<=4 and all(unpack(int(x['packed_word_hex'],16),g['independent_parameters'])==x['values'] for x in g['members']) for g in proof['groups']),'G packed transport witness mismatch')
        q.require(proof['prior_transformation_sha256']==old['transformation_sha256'] and len(proof['groups'])==r['added_families']>0 and sum(len(g['members']) for g in proof['groups'])==r['added_functions']>0 and last['object']==b and all(x['saved_native_bytes']>0 for x in last['family_economics']) and e.disk_cost(old['candidate_object'])-e.disk_cost(b)==r['incremental_local_saved_bytes']>0,'G economics/witness mismatch')
    else:q.require(not any(r[k] for k in ('added_families','added_functions','incremental_local_saved_bytes')),'Rejected G checkpoint claims gains')
    return r


def build(root,out,prior,timeout,max_parts):
    src,auth=p.packed_authority(root);c,ctx,byid=m.verified_link(root,src);identity,b,old,cr,ip=identity_for(root,auth,prior);out.mkdir(parents=True,exist_ok=True)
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
            prev=q.read(rp);q.require(prev['identity']==identity and prev['status'] not in (LINKED,'ELF07G_NO_NET_SAVINGS'),'G resume drift or completed immutable build')
            for x in prev.get('partitions',[]):q.verify(out/f"part{x['partition']:03}"/'report.json',x['report_sha256'])
        r=dict(schema=SCHEMA,identity=identity,status='IN_PROGRESS',partitions=[],production_promotion=False,publication=False,release_candidate=False);q.save(rp,r)
        try:
            groups=e.inventory(ip);witness={x['partition']:x for x in cr['partitions']};q.require(set(witness)==set(byid)==set(range(61)),'Incomplete source inventory');chosen=prior_objects(root,byid,prior,old);processed=0
            for i in (*SAMPLE,*(j for j in range(61) if j not in SAMPLE)):
                folder=out/f'part{i:03}';receipt=folder/'report.json';previous=q.read(receipt) if receipt.exists() else None
                if previous is not None:q.require(previous['identity']==identity and previous['partition']==i,'G partial checkpoint drift')
                if previous is not None and previous['status'] in FINAL:row=checkpoint(folder,identity,i,old[i])
                elif processed<max_parts:
                    print('ELF07G PART',i,'BEGIN',flush=True);process(root,folder,i,groups[i],witness[i],(c,ctx),byid,prior,old[i],timeout,identity);row=checkpoint(folder,identity,i,old[i]);processed+=1;print('ELF07G PART',i,row['status'],row['incremental_local_saved_bytes'],flush=True)
                else:continue
                r['partitions'].append(dict(partition=i,status=row['status'],report_sha256=q.digest(receipt),added_families=row['added_families'],added_functions=row['added_functions'],incremental_local_saved_bytes=row['incremental_local_saved_bytes']));q.save(rp,r)
                if row['status']=='ADMITTED_OBJECT':chosen[i]=folder/'part.o'
            r['completed_partitions']=len(r['partitions']);r['admitted_partitions']=sum(x['status']=='ADMITTED_OBJECT' for x in r['partitions']);r['added_families']=sum(x['added_families'] for x in r['partitions']);r['added_functions']=sum(x['added_functions'] for x in r['partitions']);r['incremental_local_saved_bytes']=sum(x['incremental_local_saved_bytes'] for x in r['partitions'])
            r['sample']={'partitions':list(SAMPLE),'eligible_partitions':len(SAMPLE)-1,'completed':all(any(x['partition']==i for x in r['partitions']) for i in SAMPLE)}
            if r['sample']['completed']:
                sample_rows=[x for x in r['partitions'] if x['partition'] in SAMPLE and x['partition']!=0];values=[x['incremental_local_saved_bytes'] for x in sample_rows];r['sample'].update(local_saved_bytes=sum(values),admitted=sum(x['status']=='ADMITTED_OBJECT' for x in sample_rows),illustrative_linear_projection_bytes=sum(values)*60//len(values),scope='Purposive diverse sample, not statistical estimate or linked savings')
            if r['completed_partitions']!=61:
                if r['completed_partitions']==len(SAMPLE) and r['sample']['completed']:
                    # Actual mixed executable with only sample objects changed.
                    # No deployment or operational qualification from this link.
                    r['phase']='SAMPLE_LINK';q.save(rp,r);linkdir=out/'sample-links'/uuid.uuid4().hex;linkdir.mkdir(parents=True);dest=linkdir/'slh-linux-x86_64';cmd,z=d.link_packed(root,src,dest,(c,ctx,chosen));a=b['candidate'];q.require(a['security']==z['security'] and a['relocations']['relative_total']==z['relocations']['relative_total'] and a['relocations']['rela_types']==z['relocations']['rela_types'] and a['relocations']['relative_target_layout_sha256']==z['relocations']['relative_target_layout_sha256'] and z['unwind']['gnu_eh_frame_segment'] and z['unwind']['index_entries']==z['unwind']['fde_count'],'Sample ELF contract mismatch');r['sample'].update(linked_saved_bytes=a['bytes']-z['bytes'],linked_bytes=z['bytes'],linked_sha256=z['sha256'],linked_path=str(dest.relative_to(out)),illustrative_linked_projection_bytes=(a['bytes']-z['bytes'])*60//(len(SAMPLE)-1),link=cmd);q.save(linkdir/'report.json',dict(identity=identity,partitions=r['partitions'],sample=r['sample'],baseline=a,candidate=z,production_promotion=False));print('ELF07G SAMPLE LINK',r['sample']['linked_saved_bytes'],'bytes saved; illustrative full projection',r['sample']['illustrative_linked_projection_bytes'],flush=True)
                r['status']='ELF07G_CHECKPOINTED';return 0
            r['objects']={str(i):dict(sha256=q.digest(obj),bytes=obj.stat().st_size) for i,obj in chosen.items()};r['phase']='FINAL_LINK';q.save(rp,r);ref=root/f.BASE/prior/'slh-linux-x86_64';r['baseline']=b['candidate'];q.require(m.measure(ref)==r['baseline'],'Prior accounting drift')
            linkdir=out/'link-attempts'/uuid.uuid4().hex;linkdir.mkdir(parents=True);dest=linkdir/'slh-linux-x86_64';r['link'],r['candidate']=d.link_packed(root,src,dest,(c,ctx,chosen));a,z=r['baseline'],r['candidate'];q.require(a['security']==z['security'] and a['relocations']['relative_total']==z['relocations']['relative_total'] and a['relocations']['rela_types']==z['relocations']['rela_types'] and a['relocations']['relative_target_layout_sha256']==z['relocations']['relative_target_layout_sha256'] and z['unwind']['gnu_eh_frame_segment'] and z['unwind']['index_entries']==z['unwind']['fde_count'],'Final ELF contract mismatch');r['saved_bytes']=a['bytes']-z['bytes'];r['category_saved_bytes']={k:v-z['category_bytes'].get(k,0) for k,v in a['category_bytes'].items()};q.require(identity_for(root,p.packed_authority(root)[1],prior)[0]==identity,'Final authority drift');m.verified_link(root,src);dest.replace(out/'slh-linux-x86_64');r['phase']='COMPLETE';r['status']=LINKED if r['saved_bytes']>0 and r['added_functions']>0 else 'ELF07G_NO_NET_SAVINGS';return 0
        except (Exception,KeyboardInterrupt) as exc:r['status']='FAIL';r['diagnostic']=f'{type(exc).__name__}: {exc}';return 1
        finally:q.save(rp,r);print('ELF07G',r['status'],rp,flush=True)


def accept(root,out):
    src,auth=p.packed_authority(root);rp=out/'report.json';r=q.read(rp);rh=q.digest(rp);prior=r['identity']['prior']['run'];identity,b,old,cr,_=identity_for(root,auth,prior);q.require(r['schema']==SCHEMA and r['status']==LINKED and r['identity']==identity and r['completed_partitions']==61 and {x['partition'] for x in r['partitions']}==set(range(61)),'Complete G build required');byid={x['partition']:q.verify(root/'runtime/reports/elf03b'/q.CAMPAIGN/'Oz'/f"part{x['partition']:03}"/'part.o',x['object_sha256']) for x in cr['partitions']};chosen=prior_objects(root,byid,prior,old)
    for x in r['partitions']:
        i=x['partition'];folder=out/f'part{i:03}';q.verify(folder/'report.json',x['report_sha256']);row=checkpoint(folder,identity,i,old[i]);q.require(row['status']==x['status'],'G checkpoint drift')
        if row['status']=='ADMITTED_OBJECT':chosen[i]=folder/'part.o'
    q.require(r['objects']=={str(i):dict(sha256=q.digest(obj),bytes=obj.stat().st_size) for i,obj in chosen.items()},'G linked object inventory mismatch');a,z=r['baseline'],r['candidate'];dest=q.verify(out/'slh-linux-x86_64',z['sha256'],z['bytes']);q.require(a==b['candidate'] and m.measure(dest)==z and a['bytes']-z['bytes']==r['saved_bytes']>0 and a['security']==z['security'] and a['relocations']['relative_total']==z['relocations']['relative_total'] and a['relocations']['rela_types']==z['relocations']['rela_types'] and a['relocations']['relative_target_layout_sha256']==z['relocations']['relative_target_layout_sha256'] and z['unwind']['gnu_eh_frame_segment'] and z['unwind']['index_entries']==z['unwind']['fde_count'],'G accounting mismatch')
    # Reuse the unchanged two-arm lab against the common packed reference;
    # F already passed the same suite and is independently pinned above.
    ref=root/'runtime/reports/elf05'/p.PACK_RUN/'A/slh-linux-x86_64'
    return d.accept_pair(root,out,ref,z,rh,auth,schema='py2bend.elf07g.operational.v1',marker=PASS,label='ELF07G',reference_kind='LOCAL_UNPUBLISHED_ELF07G_REFERENCE_SLH',candidate_kind='LOCAL_UNPUBLISHED_ELF07G_SHARED_SLH')


def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('action',choices=['build','accept']);a.add_argument('--run-id',required=True);a.add_argument('--prior-run',default=PRIOR);a.add_argument('--timeout',type=int,default=1800);a.add_argument('--max-parts',type=int,default=61);x=a.parse_args(argv)
    try:
        q.require(re.fullmatch('[a-f0-9]{32}',x.run_id) and re.fullmatch('[a-f0-9]{32}',x.prior_run) and 1<=x.max_parts<=61 and x.timeout>0,'Invalid G arguments');out=q.ROOT/BASE/x.run_id;return build(q.ROOT,out,x.prior_run,x.timeout,x.max_parts) if x.action=='build' else accept(q.ROOT,out)
    except (Exception,KeyboardInterrupt) as exc:print('ELF07G REFUSED',type(exc).__name__,str(exc),flush=True);return 2
if __name__=='__main__':raise SystemExit(main())
