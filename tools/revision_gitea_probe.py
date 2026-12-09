"""Read-only installed Gitea probe; explicit operator-only existing lifecycle control."""
from __future__ import annotations
import argparse,json,os,time,uuid
from pathlib import Path
from main_computer.gitea_lifecycle import ExistingGitea
from main_computer.revision_remote import Gitea,Targets,RemoteError
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--target');p.add_argument('--require-auth',action='store_true');p.add_argument('--action',choices=('start-existing','stop-existing','restart-existing'));p.add_argument('--authorize-shared-service-change',action='store_true');args=p.parse_args()
    out=ROOT/'runtime/reports/revision-control'/('REVCTRL-02D-gitea-'+uuid.uuid4().hex+'.json');out.parent.mkdir(parents=True,exist_ok=True)
    result={'tranche':'REVCTRL-02D','ok':False,'compose_project':'main-computer-gitea','data_volume':os.environ.get('MAIN_COMPUTER_GITEA_DATA_VOLUME','main-computer-applications_gitea-data'),'report':str(out),'steps':[]};lifecycle=ExistingGitea(ROOT)
    try:
        if args.action:
            if not args.authorize_shared_service_change:raise RemoteError('APPROVAL_REQUIRED','Explicit operator authorization required.',403)
            if args.action=='start-existing':r=lifecycle.start_existing()
            else:
                exists=lifecycle._run_docker_compose(['ps','-a','-q','gitea'],allow_failure=True)
                if not lifecycle._compose_service_container_exists(exists):raise RemoteError('EXISTING_GITEA_NOT_FOUND','Existing container not found; no installation attempted.',409)
                r=lifecycle._run_docker_compose([args.action.split('-')[0],'gitea'],allow_failure=True,timeout=90);r={'ok':r['returncode']==0,'returncode':r['returncode'],'installed':False}
            result['steps'].append({'action':args.action,**r})
            if not r['ok']:raise RemoteError('LIFECYCLE_REFUSED','Existing lifecycle action failed.',409)
        status=lifecycle.git_server_status();result['steps'].append({'compose':{k:status.get(k) for k in ('compose_file_exists','docker_available','running','state')}})
        if args.action=='stop-existing':result['ok']=not status['running'] and bool(status['docker_available']) and bool(status['compose_file_exists']) and status.get('ps',{}).get('returncode')==0
        else:
            g=Gitea();result['steps'].append({'health':g.health()})
            if args.require_auth:result['steps'].append({'account':g.identity()})
            if args.target:
                t=Targets().get(args.target)
                if t['kind']!='gitea':raise RemoteError('UNSUPPORTED_TARGET','Probe target must be existing Gitea repository.')
                repo=g.repository(t['owner'],t['repo']);result['steps'].append({'target':args.target,'repository':repo})
                if repo is None:raise RemoteError('REMOTE_NOT_FOUND','Configured repository not found.',404)
                for kind in ('branches','tags','releases','push_mirrors','branch_protections','hooks'):result['steps'].append({kind:g.inventory(t['owner'],t['repo'],kind)})
            result['ok']=True
    except RemoteError as exc:result.update(code=exc.code,message=str(exc))
    except Exception as exc:result.update(code='PROBE_FAILED',exception_type=type(exc).__name__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2));return 0 if result['ok'] else 2
if __name__=='__main__':raise SystemExit(main())
