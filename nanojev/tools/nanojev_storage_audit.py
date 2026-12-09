"""Read-only inventory of Main Computer / NanoJev storage. No deletion or model loading."""
import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time

GIB = 1024**3
MIB = 1024**2
MODELS = {'.pt', '.pth', '.ckpt', '.safetensors', '.gguf', '.onnx', '.bin'}
ARCHIVES = {'.zip', '.7z', '.tar', '.gz', '.rar'}
REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)


def canonical(p):
    return Path(os.path.abspath(os.path.expanduser(os.path.expandvars(str(p)))))


def key(p):
    return os.path.normcase(str(p))


def within(p, parent):
    try:
        return os.path.commonpath([key(p), key(parent)]) == key(parent)
    except ValueError:
        return False


def stamp(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()


def receipt(path):
    if path.name != 'student.pt':
        return '', ''
    p = path.parent / 'receipt.json'
    try:
        if p.stat().st_size > 4*MIB:
            return '', ''
        r = json.loads(p.read_text(encoding='utf-8'))
        return str(r.get('checkpoint_sha256') or ''), str(r.get('state_sha256') or '')
    except (OSError, ValueError, AttributeError):
        return '', ''


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(8*MIB), b''):
            h.update(block)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--large-mib', type=int, default=16)
    ap.add_argument('--extra-root', action='append', default=[])
    ap.add_argument('--hash-checkpoints', action='store_true', help='Slow: hash all model files with matching sizes; never modifies files')
    a = ap.parse_args(argv)
    if a.days < 1 or a.large_mib < 1: ap.error('days and large-mib must be positive')
    repo = canonical(a.repo); home = canonical(Path.home()); gamer = repo/'runtime'/'reports'/'gamer-v1'
    cache = canonical(os.environ.get('XDG_CACHE_HOME', str(home/'.cache')))
    hf = canonical(os.environ.get('HF_HOME', str(cache/'huggingface')))
    roots = [('repo', repo), ('NanoJev-sibling', repo.parent/'NanoJev'), ('Downloads', home/'Downloads'), ('HuggingFace', hf), ('Torch-cache', cache/'torch'), ('Temp', canonical(tempfile.gettempdir())), ('Ollama-models', canonical(os.environ.get('OLLAMA_MODELS', str(home/'.ollama'/'models'))))]
    if os.environ.get('LOCALAPPDATA'): roots.append(('pip-cache', canonical(os.environ['LOCALAPPDATA'])/'pip'/'Cache'))
    for n in ('HF_HUB_CACHE','HUGGINGFACE_HUB_CACHE','TRANSFORMERS_CACHE','TORCH_HOME','HF_DATASETS_CACHE','PIP_CACHE_DIR'):
        if os.environ.get(n): roots.append((n, canonical(os.environ[n])))
    roots += [('extra-'+str(i), canonical(p)) for i,p in enumerate(a.extra_root,1)]
    roots = [(n,canonical(p)) for n,p in roots]
    # Longest matching root owns each path. Scan outer roots once, without traversing reparse points.
    unique = {}; missing = []; errors=[]; skipped=[]
    for n,p in roots:
        if p.is_dir(): unique.setdefault(key(p),(n,p))
        else: missing.append({'scope':n,'path':str(p)})
    roots = list(unique.values()); outer = [(n,p) for n,p in roots if not any(p!=q and within(p,q) for _,q in roots)]
    owners = sorted(roots, key=lambda x:len(str(x[1])), reverse=True)
    now = time.time(); cutoff = now-a.days*86400
    groups = collections.defaultdict(lambda: {'files':0,'logical_bytes':0,'unique_bytes':0,'recent_modified_bytes':0,'recent_created_bytes':0,'model_bytes':0,'scratch_candidate_bytes':0})
    experiments = collections.defaultdict(lambda: {'files':0,'logical_bytes':0,'unique_bytes':0,'recent_modified_bytes':0,'recent_created_bytes':0,'model_bytes':0,'scratch_candidate_bytes':0})
    seen=set(); large=[]; checkpoints=[]; count=0; root_volumes={}
    def volume(p):
        anchor=p.anchor or str(p)
        if anchor not in root_volumes:
            try:
                u=shutil.disk_usage(anchor); root_volumes[anchor]={'total_bytes':u.total,'used_bytes':u.used,'free_bytes':u.free}
            except OSError as e: errors.append({'path':anchor,'error':str(e)})
        return anchor
    volume(repo)
    for _,p in roots: volume(p)
    for rootname,root in outer:
        print('STORAGE_AUDIT SCAN',rootname,str(root),flush=True)
        stack=[root]
        while stack:
            directory=stack.pop()
            try:
                ds=directory.lstat()
                if stat.S_ISLNK(ds.st_mode) or getattr(ds,'st_file_attributes',0)&REPARSE:
                    skipped.append(str(directory));continue
                with os.scandir(directory) as entries:
                    for entry in entries:
                        p=Path(entry.path)
                        try:
                            s=entry.stat(follow_symlinks=False)
                            if entry.is_symlink() or getattr(s,'st_file_attributes',0)&REPARSE:
                                skipped.append(str(p));continue
                            if stat.S_ISDIR(s.st_mode): stack.append(p);continue
                            if not stat.S_ISREG(s.st_mode):continue
                        except OSError as e: errors.append({'path':str(p),'error':str(e)});continue
                        count+=1
                        owner,base=next((n,b) for n,b in owners if within(p,b))
                        rel=p.relative_to(base); sub=str(rel.parts[0]) if len(rel.parts)>1 else '(root files)'
                        exp=''
                        if within(p,gamer):
                            r=p.relative_to(gamer);exp=r.parts[0] if len(r.parts)>1 else '(gamer-v1 root)'
                        # Files named student.pt and HF extensionless blobs count as model files.
                        model=p.suffix.lower() in MODELS or ('blobs' in rel.parts and owner in {'HuggingFace','HF_HUB_CACHE','HUGGINGFACE_HUB_CACHE'})
                        scratch=p.suffix.lower() in {'.tmp','.partial','.incomplete','.part'} or p.name in {'weights.bin','delta.bin'} or any(x.startswith(('trace-','wobble-')) for x in rel.parts[:-1])
                        category='scratch-review' if scratch else 'checkpoint/model' if model else 'archive' if p.suffix.lower() in ARCHIVES else 'other'
                        protection='REVIEW_REQUIRED_GAMER_EVIDENCE' if exp else 'REVIEW_REQUIRED'
                        if exp and re.search(r'-(013[3-9]|0140)(?:-|$)',exp): protection='PROTECT_0140_LINEAGE'
                        inode=(s.st_dev,s.st_ino) if s.st_ino and s.st_nlink>1 else None
                        duplicate_link=inode is not None and inode in seen
                        if inode is not None:seen.add(inode)
                        size=s.st_size; physical_unique=0 if duplicate_link else size
                        created=getattr(s,'st_birthtime',s.st_ctime if os.name=='nt' else None)
                        for g in [groups[(owner,sub)]]+([experiments[exp]] if exp else []):
                            g['files']+=1;g['logical_bytes']+=size;g['unique_bytes']+=physical_unique
                            if s.st_mtime>=cutoff:g['recent_modified_bytes']+=physical_unique
                            if created is not None and created>=cutoff:g['recent_created_bytes']+=physical_unique
                            if model:g['model_bytes']+=physical_unique
                            if scratch:g['scratch_candidate_bytes']+=physical_unique
                        if size>=a.large_mib*MIB or p.name=='student.pt' or (model and size>=MIB):
                            ch,sh=receipt(p)
                            rec={'path':str(p),'scope':owner,'experiment':exp,'category':category,'protection':protection,'bytes':size,'unique_bytes':physical_unique,'hardlinks':s.st_nlink,'file_id':f'{s.st_dev}:{s.st_ino}' if s.st_ino else '', 'modified_utc':stamp(s.st_mtime),'created_utc':stamp(created) if created is not None else '', 'receipt_checkpoint_sha256':ch,'receipt_state_sha256':sh,'verified_sha256':''}
                            large.append(rec)
                            if model and not scratch:checkpoints.append(rec)
                        if count%25000==0:print('STORAGE_AUDIT files',count,flush=True)
            except OSError as e:errors.append({'path':str(directory),'error':str(e)})
    if a.hash_checkpoints:
        bysize=collections.defaultdict(list)
        for r in checkpoints:bysize[r['bytes']].append(r)
        for rs in bysize.values():
            if len(rs)<2:continue
            cache_hash={}
            for r in rs:
                try:
                    k=r['file_id'] or r['path'];p=Path(r['path'])
                    if k not in cache_hash:
                        pre=p.stat();print('STORAGE_AUDIT HASH',r['path'],flush=True);h=digest(p);post=p.stat()
                        if (pre.st_size,pre.st_mtime_ns)!=(post.st_size,post.st_mtime_ns) or post.st_size!=r['bytes']:raise OSError('file changed during scan/hash')
                        cache_hash[k]=h
                    r['verified_sha256']=cache_hash[k]
                except OSError as e:errors.append({'path':r['path'],'error':str(e)})
    duplicates=[]
    for field,kind in [('receipt_checkpoint_sha256','RECEIPT_ONLY_UNVERIFIED_BYTES'),('receipt_state_sha256','RECEIPT_ONLY_UNVERIFIED_STATE'),('verified_sha256','VERIFIED_IDENTICAL_BYTES')]:
        buckets=collections.defaultdict(list)
        for r in checkpoints:
            if r[field]:buckets[r[field]].append(r)
        for h,rs in buckets.items():
            if len(rs)<2:continue
            distinct={r['file_id'] or r['path']:r for r in rs}
            if len(distinct)<2:continue
            potential=sum(r['bytes'] for r in distinct.values())-max(r['bytes'] for r in distinct.values())
            duplicates.append({'kind':kind,'sha256':h,'paths':[r['path'] for r in rs],'distinct_files':len(distinct),'potential_duplicate_logical_bytes':potential,'safe_to_delete':False})
    summary_groups=[{'scope':n,'directory':sub,**v} for (n,sub),v in groups.items()]
    exp_groups=[{'experiment':n,'final_result_present':(gamer/n/'result.json').is_file(),**v} for n,v in experiments.items()]
    summary_groups.sort(key=lambda r:r['unique_bytes'],reverse=True);exp_groups.sort(key=lambda r:r['unique_bytes'],reverse=True);large.sort(key=lambda r:r['bytes'],reverse=True)
    scope_totals=collections.defaultdict(lambda:collections.Counter())
    for r in summary_groups:scope_totals[r['scope']].update({k:v for k,v in r.items() if isinstance(v,int)})
    out=repo/'runtime'/'reports'/'nanojev_storage_audit'/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
    report={'schema':'nanojev.storage-audit.v1','timestamp_utc':stamp(now),'days':a.days,'scope_roots':[{'scope':n,'path':str(p)} for n,p in roots],'missing_roots':missing,'volume_before_report':root_volumes,'files_scanned':count,'scan_errors':errors,'skipped_reparse_points':skipped,'scope_totals':dict(scope_totals),'directory_totals':summary_groups,'experiments':exp_groups,'duplicate_groups':duplicates,'large_files':large,'limitations':['Logical file sizes, deduplicated by file ID for hardlinks; not NTFS allocated bytes. Volume free space is measured independently.','Recent timestamps are inventory proxies, not historical net drive consumption. Copied files may retain old modification dates.','Reparse points and inaccessible paths are skipped. Unscanned locations and open/deleted files are not included.','No file is declared safe to delete. All Gamer evidence is protected pending dependency review. Receipt hashes are not verified unless separately marked verified. Duplicate categories overlap; do not sum them.','Scan is not atomic; stop training for a consistent inventory. Only audit reports are written.']}
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    for filename,rows in [('large-files.csv',large),('experiments.csv',exp_groups),('directories.csv',summary_groups)]:
        with (out/filename).open('w',newline='',encoding='utf-8-sig') as f:
            if rows:
                w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    def fmt(n):return f'{n/GIB:,.2f} GiB'
    lines=['NANOJEV STORAGE AUDIT — READ ONLY',f'Files scanned: {count:,}; errors: {len(errors)}; reparse points skipped: {len(skipped)}',f'Recent window: {a.days} days','', 'VOLUMES (actual filesystem usage)']
    lines += [f'{p}: used {fmt(v["used_bytes"])} / {fmt(v["total_bytes"])}; free {fmt(v["free_bytes"])}' for p,v in root_volumes.items()]
    lines+=['','SCOPES (unique logical size; recent created / modified are overlapping)']
    lines += [f'{n}: {fmt(v["unique_bytes"])}; created {fmt(v["recent_created_bytes"])}; modified {fmt(v["recent_modified_bytes"])}; models {fmt(v["model_bytes"])}' for n,v in sorted(scope_totals.items(),key=lambda x:x[1]['unique_bytes'],reverse=True)]
    lines+=['','GAMER EXPERIMENTS (largest first)']
    lines += [f'{r["experiment"]}: {fmt(r["unique_bytes"])}; models {fmt(r["model_bytes"])}; scratch review {fmt(r["scratch_candidate_bytes"])}; result present={r["final_result_present"]}' for r in exp_groups]
    lines+=['','LARGEST DIRECTORIES (top 30)']+[f'{fmt(r["unique_bytes"]):>15}  {r["scope"]}/{r["directory"]}' for r in summary_groups[:30]]
    lines+=['','LARGEST FILES (top 30)']+[f'{fmt(r["bytes"]):>15}  {r["category"]}  {r["path"]}' for r in large[:30]]
    lines+=['','DUPLICATE GROUPS (not deletion authorization)',f'Groups: {len(duplicates)}; byte-verified: {sum(d["kind"]=="VERIFIED_IDENTICAL_BYTES" for d in duplicates)}','','LIMITATIONS']+report['limitations']+['',f'Full report: {out}']
    text='\n'.join(lines)+'\n';(out/'summary.txt').write_text(text,encoding='utf-8');print(text,flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
