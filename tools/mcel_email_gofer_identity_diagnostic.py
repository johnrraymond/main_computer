"""Inspect migrated Atomic JMAP sending identities; never submit or retry mail."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_gofer_functional import migrated_pair, safe_error
from tools.mcel_email_gofer_migrate import require_blob_image, renew_blob_token
from tools.mcel_email_gofer_delivery_diagnostic import validate_report, remote, auth_blocked, capture

PREFIX='MCEL_EMAIL_IDENTITY_DIAGNOSTIC'

def witness(record, entry, email, *, authorize_session_probe=False):
    args=(record,entry,email,email,email,'')
    first=remote(*args,identity_only=True)
    if not auth_blocked(first) or not authorize_session_probe:
        return {'initial':first}
    token=renew_blob_token(g.container_name(record),entry['slot'],email)
    if not token:return {'initial':first,'renewed':{'error':'ISOLATED_SESSION_RENEWAL_NOT_VERIFIED'}}
    return {'initial':first,'renewed':remote(*args,token=token,identity_only=True)}

def run(root,run_id,*,authorize_session_probe=False):
    path=validate_report(root,run_id)
    state,record=g.state(root);require_blob_image(record)
    client=g.authenticated(root,record,state)
    pair=migrated_pair(migration.load(migration.journal_path(root)),client.sending_accounts())
    result={}
    for n,(_,email,entry) in enumerate(pair,1):
        key=f'account-{n}'
        result[key]=capture(lambda:witness(record,entry,email,authorize_session_probe=authorize_session_probe))
        print(PREFIX,key,json.dumps(result[key],sort_keys=True),flush=True)
    out=path.with_name('identity-diagnostic.json');out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('REPORT',out,flush=True)
    effective=[r.get('renewed',r.get('initial',r)) for r in result.values()]
    return 0 if all('identities' in r and 'mailbox_roles' in r for r in effective) else 2

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-id',required=True);p.add_argument('--authorize-session-probe',action='store_true');a=p.parse_args()
    try:return run(Path.cwd().resolve(),a.run_id,authorize_session_probe=a.authorize_session_probe)
    except Exception as exc:print(PREFIX,'BLOCKED',safe_error(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
