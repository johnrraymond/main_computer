"""Official GitHub release operations; no separate publisher signing key."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from main_computer.revision_service import RevisionError
from main_computer.revision_service.official_binaries import OfficialBinaries, publish_staged
ROOT=Path(__file__).resolve().parents[1]

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('status','pull-latest','history','safe-mode','review','publisher-check'):sub.add_parser(cmd)
    publish=sub.add_parser('publish');publish.add_argument('--approval')
    stage=sub.add_parser('stage-prepared');stage.add_argument('--sequence',type=int);stage.add_argument('--admit-scoped-testing',action='store_true',required=True)
    mode=sub.add_parser('auto-update');mode.add_argument('enabled',choices=['on','off'])
    sel=sub.add_parser('select');sel.add_argument('revision')
    a=p.parse_args(argv);svc=OfficialBinaries(ROOT/'runtime/revision-service')
    try:
        from main_computer.revision_service import binary_publication as bp
        if a.cmd=='stage-prepared':r=bp.Publication(ROOT,policy=svc).stage(a.sequence)
        elif a.cmd=='review':r=bp.Publication(ROOT,policy=svc).review()
        elif a.cmd=='publisher-check':r=bp.Publication(ROOT,policy=svc).publisher_check()
        elif a.cmd=='status':r=bp.observation(ROOT,svc)
        elif a.cmd=='auto-update':r=svc.set_auto(a.enabled=='on')
        elif a.cmd=='select':r=svc.select(a.revision)
        elif a.cmd=='publish':
            if a.approval is None:r=bp.Publication(ROOT,policy=svc).publish()
            else:r=publish_staged(svc,root=ROOT,approval=a.approval)
        elif a.cmd=='history':r={'releases':svc.history()}
        else:r=getattr(svc,a.cmd.replace('-','_'))()
        command=r.pop('commit_push_command',None)
        print(json.dumps({'ok':True,**r},indent=2))
        if command:print('\nBIN03B_GIT_COMMIT_PUSH_COMMAND:\n'+command,flush=True)
        return 0
    except RevisionError as exc:
        result=exc.payload()
        command=result.get('corrective_command')
        if command:
            print(json.dumps({k:v for k,v in result.items() if k not in ('corrective_command','retry_command')},indent=2))
            print('\nBIN03B_GIT_CORRECTIVE_COMMAND:\n'+command,flush=True)
            print('\nBIN03B_RETRY_COMMAND:\n'+result['retry_command'],flush=True)
        elif result.get('next_actions'):
            print(json.dumps({k:v for k,v in result.items() if k!='next_actions'},indent=2))
            print('\nBIN03B_RECOVERY_OPTIONS (choose the applicable path):')
            for option in result['next_actions']:
                print('\n'+option['label']+':')
                for cmd in option['commands']:print(cmd)
        else:print(json.dumps(result))
        return 2
    except (OSError,ValueError,TypeError,KeyError) as exc:print(json.dumps({'ok':False,'code':'OFFICIAL_BINARY_OPERATION_FAILED','message':str(exc)}));return 2

if __name__=='__main__':raise SystemExit(main())
