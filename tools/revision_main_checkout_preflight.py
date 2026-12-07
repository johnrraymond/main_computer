"""Read-only main checkout, local preservation and publication configuration evidence."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
from urllib.parse import urlsplit
import uuid

from main_computer.revision_service import RevisionError
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_remote import Targets, RemoteError
from main_computer.viewport_routes_revision_service import scope_config

REPO_NAME = re.compile(r'[A-Za-z0-9_.-]+\Z')


def remote_descriptor(value):
    """Never echo raw Git URLs, credentials, query parameters or local paths."""
    try:
        if '://' in value:
            u=urlsplit(value)
            if u.scheme not in ('https','http','ssh','git') or not u.hostname:
                return {'kind':'unsupported_or_local'}
            kind,host,path=u.scheme,u.hostname,u.path
        else:
            match=re.fullmatch(r'[^@:/\s]+@([A-Za-z0-9.-]+):([^\s]+)',value)
            if not match:return {'kind':'unsupported_or_local'}
            kind,host,path='ssh',match[1],match[2]
        parts=path.strip('/').split('/')
        if len(parts)!=2 or any(not REPO_NAME.fullmatch(p) or p in ('.','..') for p in parts):
            return {'kind':kind,'host':host,'repository':'unrecognized_path'}
        return {'kind':kind,'host':host,'repository':'/'.join(parts)}
    except ValueError:
        return {'kind':'unrecognized'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installation-root',type=Path,default=Path.cwd(),help='Actual Viewport working directory, if different from this checkout')
    args=parser.parse_args(argv)
    report=Path.cwd()/'runtime/reports/revision-control'/('REVCTRL-MAIN01-'+uuid.uuid4().hex+'.json')
    result={'tranche':'REVCTRL-MAIN01','report':str(report),'installation_root':str(args.installation_root.resolve()),'network_contacted':False,'repository_mutated':False}
    try:
        service=scope_config(SimpleNamespace(debug_root=args.installation_root, revision_discover_user_checkout=True))
        root=service.checkout_root
        result['checkout_root']=str(root)
        result['local_write_scope_admitted']=service.writable(root)
        result['production_scope_override_present']='MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS' in os.environ
        if (service.state_root/'registry.sqlite3').is_file():
            result['project']=service.list().get('main_project')
        else:result['project']=None
        result['repository']=service.git.probe(root)
        if result['repository'].get('supported'):
            result['head']=service.git.state(root)
            result['origin']={}
            for key in ('remote.origin.url','remote.origin.pushurl'):
                rc,raw=service.git.run(root,'config','--local','--no-includes','--null','--get-all',key,allow=(0,1))
                result['origin'][key]=[] if rc else [remote_descriptor(v.decode('utf-8','replace')) for v in raw.split(b'\0') if v]
            try:
                SelectedRevisions(service).check_repo(root)
                identity=service.git.identity(root)['identity']
                result['preservation_preflight']={'state':'PASS_REPOSITORY_CHECKS','local_identity_configured':all(bool(identity[k]['local']) for k in ('user.name','user.email'))}
            except RevisionError as exc:result['preservation_preflight']={'state':'BLOCKED','code':exc.code,'message':str(exc)}
        else:result['preservation_preflight']={'state':'BLOCKED','code':'REPOSITORY_NOT_PROVEN'}
        try:
            targets=Targets()
            allowed={v.strip() for v in os.environ.get('MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS','').split(',') if v.strip()}
            pins=json.loads(os.environ.get('MAIN_COMPUTER_REVISION_PRODUCTION_GITEA_TARGETS','{}'))
            if not isinstance(pins,dict):raise ValueError('invalid pin map')
            result['publication_configuration']=[{'alias':t['alias'],'kind':t['kind'],'owner':t.get('owner'),'repo':t.get('repo'),
                'write_alias_admitted':t['alias'] in allowed,
                'exact_checkout_pin':isinstance(pins.get(t['alias']),dict) and pins[t['alias']].get('project')==str(root) and type(pins[t['alias']].get('repository_id')) is int}
                for t in targets.inventory()]
        except (RemoteError,ValueError) as exc:result['publication_configuration_error']=getattr(exc,'code','INVALID_PRODUCTION_TARGETS')
        result['publication_verified']=False
        result['state']='OBSERVED' if result['repository'].get('supported') else 'BLOCKED'
    except (RevisionError,OSError,ValueError) as exc:
        result.update(state='BLOCKED',code=getattr(exc,'code',type(exc).__name__))
    report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2));return 0 if result['state']=='OBSERVED' else 2


if __name__=='__main__':raise SystemExit(main())
