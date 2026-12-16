"""Legacy manual outbound SEH connector and isolated identity diagnostic.

Retained for historical lab tests and backwards compatibility. The normal
SLH lifecycle must prepare identity during SLH setup and use the resident
managed-gateway connection supervisor. This CLI is not the deploy workflow.

  python -m tools.slh_seh_connector fresh-smoke
  python -m tools.slh_seh_connector identity --state-dir PATH
  python -m tools.slh_seh_connector run --seh-url wss://hub.secure.company.com

The SLH private service key never leaves its own state directory. `identity`
returns ONLY the public key. On a fresh, empty state root it initializes that
key securely and refuses to mix it with an existing SLH authority. `fresh-smoke`
exercises creation/read-back in a disposable directory without SQL or Coolify.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys
import time

from main_computer.slh.seh_transport import SLHSEHConnector
from main_computer.slh.ports import DEFAULT_SLH_MANAGED_PORT
from main_computer.slh.seh_service_identity import service_identity


def default_state():
    from main_computer.slh.storage import slh_state_dir
    return slh_state_dir()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['identity','run','fresh-smoke'])
    p.add_argument('--state-dir',type=Path,default=default_state())
    p.add_argument('--seh-url',help='Public WSS SEH origin')
    p.add_argument('--gateway-port',type=int,default=DEFAULT_SLH_MANAGED_PORT)
    p.add_argument('--retry-seconds',type=float,default=3)
    p.add_argument('--allow-loopback-lab',action='store_true',
                   help='Allow plaintext WS only to localhost/127.0.0.1 for local Coolify lab')
    args=p.parse_args(argv)
    if args.command=='fresh-smoke':
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix='mc-slh-fresh-smoke-') as temporary:
            state = Path(temporary) / 'slh'
            _, first = service_identity(state, create=True)
            _, second = service_identity(state, create=False)
            if first != second or (state / 'organization.sqlite3').exists():
                raise RuntimeError('Fresh SLH identity smoke failed')
        print(json.dumps({'status':'PASS', 'fresh_private_file_acl':'VERIFIED_READABLE',
                          'identity_stable_across_restart':True,
                          'sqlite_used':False, 'persistent_state_modified':False}, indent=2))
        return 0
    if args.command=='identity':
        _,public=service_identity(args.state_dir,create=True)
        print(json.dumps({'schema':'main-computer.seh-slh-identity.v1',
                          'public_key_b64':public,'state_dir':str(args.state_dir),
                          'private_key_exposed':False},indent=2))
        return 0
    if not args.seh_url:
        p.error('run requires --seh-url')
    if args.retry_seconds < 1 or args.retry_seconds > 60:
        p.error('--retry-seconds must be between 1 and 60')
    from main_computer.slh.seh_transport import _endpoint
    _endpoint(args.seh_url, allow_lab=args.allow_loopback_lab)
    private,_=service_identity(args.state_dir)
    print(json.dumps({'event':'seh_connector_starting',
                      'gateway_port':args.gateway_port}),flush=True)
    try:
        while True:
            conn=None
            try:
                conn=SLHSEHConnector(seh_url=args.seh_url,
                                     identity_private_key=private,
                                     gateway_port=args.gateway_port,
                                     allow_lab=args.allow_loopback_lab).connect()
                print(json.dumps({'event':'seh_outbound_authenticated'}),flush=True)
                while conn._running.is_set():
                    time.sleep(.3)
            except (OSError,ValueError,RuntimeError,ConnectionError,TimeoutError) as exc:
                print(json.dumps({'event':'seh_connection_failed','error_type':type(exc).__name__}),file=sys.stderr,flush=True)
            finally:
                if conn:conn.stop()
            time.sleep(args.retry_seconds)
    except KeyboardInterrupt:
        return 0


if __name__=='__main__':raise SystemExit(main())
