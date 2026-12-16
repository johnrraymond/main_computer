"""Binaries Publish Preparation. Local only; publication belongs to BIN03B."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid
from main_computer.revision_service.native_preparation import Preparation
from main_computer.revision_service.binaries import atomic_write,raw_manifest
from main_computer.revision_service import RevisionError

ROOT=Path(__file__).resolve().parents[1]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('inventory','audit-retained','admit-stable-hub','prepare','verify','compile'));p.add_argument('target',nargs='?',choices=('all','slh','stable-hub','seh'));p.add_argument('--no-build',action='store_true',help='Prepare only from verified retained artifacts; never compile or provision');p.add_argument('--allow-stable-hub-rebuild',action='store_true',help='Explicitly authorize a Stable Hub full-build campaign only if retained ELF equivalence is refused')
    for name in ('stable-hub','seh'):
        group=p.add_mutually_exclusive_group()
        group.add_argument('--'+name+'-admission');group.add_argument('--'+name+'-release');group.add_argument('--'+name+'-build',action='store_true',help='Select ordinary build/cache policy for this service instead of automatic retained/published discovery')
        p.add_argument('--'+name+'-release-digest')
    a=p.parse_args(argv)
    selections={}
    for name in ('stable-hub','seh'):
        dest=name.replace('-','_')
        receipt=getattr(a,dest+'_admission');tag=getattr(a,dest+'_release');digest=getattr(a,dest+'_release_digest')
        if digest and not tag:p.error('Release digest requires release tag')
        if getattr(a,dest+'_build'):selections[name]={'origin':'build'}
        if receipt:selections[name]={'origin':'retained','receipt':receipt}
        if tag:selections[name]={'origin':'published','tag':tag,**({'manifest_sha256':digest} if digest else {})}
    if selections and a.command not in ('inventory','prepare'):p.error('Artifact selection applies only to inventory and prepare')
    if a.target and a.command!='compile':p.error('Target applies only to compile')
    if a.no_build and a.command!='prepare':p.error('--no-build applies only to prepare')
    if a.allow_stable_hub_rebuild and a.command not in ('prepare','compile'):p.error('Rebuild option applies only to prepare or compile')
    if a.no_build and a.allow_stable_hub_rebuild:p.error('Conflicting build options')
    folder=ROOT/'runtime/reports/native-distribution/operations'/('run-'+uuid.uuid4().hex)
    folder.mkdir(parents=True,exist_ok=False);path=folder/'report.json'
    atomic_write(path,raw_manifest({'command':a.command,'status':'RUNNING','production_promotion':False}))
    print('BIN03A REPORT',path,flush=True)
    code=2
    try:
        options={'no_build':True} if a.no_build else {'allow_stable_hub_rebuild':True} if a.allow_stable_hub_rebuild else {}
        if selections:options['selections']=selections
        if a.command=='compile':options['target']=a.target or 'all'
        result=getattr(Preparation(ROOT),a.command.replace('-','_'))(**options)
        code=2 if result['status'] in ('TOOLCHAIN_NOT_READY','BLOCKED') else 0
    except KeyboardInterrupt:result={'status':'CANCELLED','message':'Interrupted by operator.'}
    except RevisionError as exc:
        result={'status':'BLOCKED',**exc.payload()}
        if exc.code=='PREPARATION_NATIVE_TARGET_REQUIRED':
            result['next_actions']=[{'label':'Attempt actual local SLH compilation','commands':['python -m tools.native_distribution compile slh']},{'label':'Attempt all three service targets','commands':['python -m tools.native_distribution compile all']},{'label':'Inspect available artifacts and outstanding qualification','commands':['python -m tools.native_distribution inventory']}]
        command=result.get('commit_push_command')
        if command:
            from tools.hub_control.common.deployment import _powershell_single_quote
            retry='python -m tools.native_distribution '+a.command+(' --no-build' if a.no_build else ' --allow-stable-hub-rebuild' if a.allow_stable_hub_rebuild else '')
            for name,selection in selections.items():
                if selection['origin']=='build':retry+=' --'+name+'-build'
                for key,option in (('receipt','admission'),('tag','release'),('manifest_sha256','release-digest')):
                    if key in selection:retry+=' --'+name+'-'+option+' '+_powershell_single_quote(selection[key])
            result['retry_command']=retry
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.SubprocessError) as exc:
        result={'status':'BLOCKED','ok':False,'code':'PREPARATION_FAILED','message':str(exc)}
    result={'command':a.command,'production_promotion':False,**result,'report':str(path)}
    atomic_write(path,raw_manifest(result))
    command=result.get('commit_push_command')
    if command:
        # The durable JSON retains every path and the exact command. Avoid
        # dumping that command twice or burying the copyable block in JSON.
        print(f"BIN03A {result['status']} {result['code']}: {len(result['dirty_paths'])} uncommitted source paths.",file=sys.stderr,flush=True)
        print(f"Full diagnostic report: {path}",file=sys.stderr,flush=True)
        print('Review the paths in the command. After successful push, rerun: '+result['retry_command'],file=sys.stderr,flush=True)
        print('\nBIN03A_GIT_COMMIT_PUSH_COMMAND:',file=sys.stderr,flush=True)
        print(command,file=sys.stderr,flush=True)
    elif a.command=='inventory' and result.get('status')=='INVENTORIED':
        summary={k:result[k] for k in ('command','status','planned_campaigns','planned_compiler_attempts','qualification_pending','report')}
        summary['artifacts']={}
        for name,row in result['artifacts'].items():
            item={k:row[k] for k in ('state','entry','deployment','action','size','discovery_notes','compile_command') if k in row}
            if row.get('selection',{}).get('origin')=='published':item['release']=row['selection']['tag']
            item['historical_candidates']=len(row.get('legacy_candidates',[]))
            summary['artifacts'][name]=item
        print(json.dumps(summary,indent=2),flush=True)
    elif a.command=='audit-retained' and result.get('status')=='RETAINED_AUDIT_COMPLETE':
        # Keep the complete receipts and source fingerprints in the durable
        # report; a short transcript is sufficient for the next decision.
        summary={k:result[k] for k in ('command','status','source_revision','audit_report','native_compilation_executed','link_executed','proof_gates_executed','report')}
        summary['artifacts']={}
        for name,entry in result['artifacts'].items():
            row={k:entry[k] for k in ('admission','next_action') if k in entry}
            row['historical_adoption']=[{k:d[k] for k in ('report','status','code') if k in d}|{'missing_fingerprint_count':len(d.get('missing_fingerprints',[]))} for d in entry['historical_adoption']]
            if 'source_only' in entry:row['source_only']={k:v for k,v in entry['source_only'].items() if k!='source_sha256'}
            for group in ('candidates','standalone_native_candidates'):
                row[group]=[]
                for c in entry[group]:
                    item={k:c[k] for k in ('report','law_status','native_status','not_executed','emission','reason') if k in c}
                    item['stages']={k:v.get('status') for k,v in c.get('stages',{}).items()}
                    if 'components' in c:item['components']={k:v for k,v in c['components'].items() if k not in ('recorded_stock_tools','recorded_emitter_recipes')}
                    if 'docker_receipt' in c:item['docker_receipt']=c['docker_receipt']
                    row[group].append(item)
            summary['artifacts'][name]=row
        print(json.dumps(summary,indent=2),flush=True)
    else:
        print(json.dumps(result,indent=2),file=sys.stdout if code==0 else sys.stderr,flush=True)
    return code

if __name__=='__main__':raise SystemExit(main())
