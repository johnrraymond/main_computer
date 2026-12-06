"""Explicit read-only preview / atomic import of incumbent project registry.
No remote binding, credential, raw shim, patch or working tree migration.
"""
from __future__ import annotations
import argparse, json, os, time, uuid, hashlib
from pathlib import Path
from types import SimpleNamespace
from main_computer.viewport_routes_revision_service import scope_config
from main_computer.revision_service.service import RevisionError, clean_text
from main_computer.revision_service.group_runtime import atomic_json
ROOT=Path(__file__).resolve().parents[1]


def migrate(service,root,apply=False):
    root=Path(root).resolve();paths=[root/'.git/git-tools/projects.json',root/'.main-computer/git-tools-projects.json']
    found=[p for p in paths if p.exists()]
    if len(found)>1:raise RuntimeError('AMBIGUOUS_LEGACY_REGISTRY')
    records=[];raw=b''
    if found:
        if found[0].is_symlink() or found[0].stat().st_size>2*1024*1024:raise RuntimeError('LEGACY_REGISTRY_UNVERIFIED')
        raw=found[0].read_bytes();data=json.loads(raw)
        if not isinstance(data,dict):raise RuntimeError('INVALID_LEGACY_REGISTRY')
        for key in ('projects','archived_projects'):
            vals=data.get(key,[])
            if not isinstance(vals,list):raise RuntimeError('INVALID_LEGACY_REGISTRY')
            for r in vals:
                if not isinstance(r,dict) or not isinstance(r.get('path'),str) or not isinstance(r.get('name'),str):raise RuntimeError('INVALID_LEGACY_RECORD')
                records.append((r['path'],r['name'],bool(r.get('locked')),key=='archived_projects' or bool(r.get('archived'))))
    if len(records)>200:raise RuntimeError('LEGACY_REGISTRY_TOO_LARGE')
    if not any(os.path.normcase(str(Path(p).resolve()))==os.path.normcase(str(root)) for p,_,_,_ in records):records.append((str(root),root.name,True,False))
    checked=[];seen=set();errors=[]
    for path,name,locked,archived in records:
        try:
            p=service.boundary(path);name=clean_text(name,'name',128);key=os.path.normcase(str(p))
            if key in seen:raise RuntimeError('DUPLICATE_LEGACY_PATH')
            seen.add(key)
            if not p.is_dir():raise RuntimeError('MISSING_LEGACY_DIRECTORY')
            checked.append((p,key,name,int(locked),int(archived)))
        except (RevisionError,RuntimeError,ValueError) as e:errors.append({'path':path,'code':getattr(e,'code',str(e))})
    rows=[]
    with service.db(write=True) as db:
        for p,key,name,locked,archived in checked:
            prior=db.execute('SELECT * FROM projects WHERE path_key=?',(key,)).fetchone()
            if prior:
                # Existing revision authority wins; never unlock/unarchive or
                # overwrite a newer user decision. Restrictive legacy flags
                # must be reconciled explicitly rather than silently lost.
                if locked and not prior['locked'] or archived and not prior['archived']:
                    errors.append({'path':str(p),'code':'EXISTING_RESTRICTION_CONFLICT'});continue
                rows.append({'path':str(p),'id':prior['id'],'disposition':'existing','name':prior['name'],'locked':bool(prior['locked']),'archived':bool(prior['archived'])})
            else:
                rows.append({'path':str(p),'id':uuid.uuid4().hex,'disposition':'import','name':name,'locked':bool(locked),'archived':bool(archived)})
        if apply and not errors:
            if found and found[0].read_bytes()!=raw:raise RuntimeError('LEGACY_REGISTRY_CHANGED')
            for row in rows:
                if row['disposition']=='import':db.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?,?)',(row['id'],row['path'],os.path.normcase(row['path']),row['name'],1,int(row['locked']),int(row['archived']),time.time()))
    return {'ok':not errors,'applied':bool(apply and not errors),'source':str(found[0]) if found else None,'source_sha256':hashlib.sha256(raw).hexdigest(),'projects':rows,'errors':errors,'remote_bindings_migrated':False,'legacy_files_changed':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');a=p.parse_args()
    out=ROOT/'runtime/reports/revision-control/REVCTRL-04-migration.json'
    try:r=migrate(scope_config(SimpleNamespace(debug_root=ROOT)),ROOT,a.apply)
    except Exception as e:r={'ok':False,'applied':False,'code':getattr(e,'code',type(e).__name__),'detail':str(e)[:500]}
    r['report']=str(out);atomic_json(out,r);print(json.dumps(r,indent=2));return 0 if r['ok'] else 2
if __name__=='__main__':raise SystemExit(main())
