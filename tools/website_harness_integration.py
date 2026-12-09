"""Generate a small, repository-relative Web Studio integration ZIP from the
installed WS09D3 source. No source edits, no remote access, no other applications.
Refuse an unexpected source shape instead of replacing newer code with old bytes.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
API='main_computer/web_studio_coolify.py'
PUB='main_computer/web_studio_publishing.py'
TEST='tests/test_mcel_web_studio_ws09d3.py'
FILES=(API,PUB,TEST)


def one(source,old,new):
    if source.count(old)!=1:raise ValueError('Expected exact WS09D3 source fragment missing or ambiguous')
    return source.replace(old,new,1)


def node_span(source,node):
    lines=source.splitlines(keepends=True)
    return sum(map(len,lines[:node.lineno-1])),sum(map(len,lines[:node.end_lineno]))


def integrate_api(source):
    tree=ast.parse(source)
    nodes=[n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module in ('main_computer.mcel_email_coolify','main_computer.mcel_email_rfc')]
    expected={'main_computer.mcel_email_coolify':{'registered_controller','inventory','select','verify_project','verify_server','environments'},'main_computer.mcel_email_rfc':{'Coolify','UUID'}}
    if len(nodes)!=2 or any({x.name for x in n.names}!=expected[n.module] or any(x.asname for x in n.names) for n in nodes):raise ValueError('Unexpected WS09D3 controller import boundary')
    funcs={n.name for n in tree.body if isinstance(n,ast.FunctionDef)}
    if not {'context','target','spec','payload','owned','verify','observed_spec'}<=funcs:raise ValueError('Unexpected canonical website API shape')
    for node in sorted(nodes,key=lambda n:n.lineno,reverse=True):
        a,b=node_span(source,node);source=source[:a]+'from main_computer.website_coolify_harness import '+', '.join(x.name for x in node.names)+'\n'+source[b:]
    # Distinguish a confirmed exited runtime from ordinary pending HTTPS.
    old="    require(observed_spec(item)==receipt['compose_digest'],'Saved Compose declaration differs from admitted release')"
    new=old+"\n    if str(item.get('status','')).lower().split(':')[0] in ('exited','stopped','dead'):\n        raise ValueError('Website container exited before verification')"
    return one(source,old,new)


def integrate_publisher(source):
    tree=ast.parse(source);fn=next((n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_observe_remote'),None)
    if fn is None:raise ValueError('Canonical remote receipt authority not found')
    a,b=node_span(source,fn);part=source[a:b]
    if 'api.verify(client,target,receipt)' not in part or '_save_receipt(root,receipt)' not in part or "remote_state='complete'" not in part:raise ValueError('Unexpected canonical receipt shape')
    part=one(part,'    except Exception:\n        refused=',"    except Exception as exc:\n        from main_computer.website_coolify_harness import failure_evidence\n        receipt['verification_error']=failure_evidence(exc)\n        refused=")
    part=one(part,"        receipt.update(verified=True,command_completed=True,remote_state='complete'", "        receipt.pop('verification_error',None)\n        receipt.update(verified=True,command_completed=True,remote_state='complete'")
    # Preserve all existing admission, journal, and mutation code verbatim.
    return source[:a]+part+source[b:]


def integrate_test(source):
    source=one(source,'from tools.web_studio_ws09d2a import target_for, selection, wait','from main_computer.website_coolify_harness import wait')
    old="            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt'];return v if v['verified'] else None"
    new="            nonlocal exited_since\n            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt']\n            print('WS09D3 OBSERVE',v.get('remote_state'),v.get('verification_error'),flush=True)\n            if v.get('verification_error',{}).get('code')=='CONTAINER_EXITED':\n                if exited_since is None: exited_since=time.monotonic()\n                elif time.monotonic()-exited_since>=30:\n                    raise AssertionError('Website runtime persistently exited; inspect exact receipt through website harness')\n            else: exited_since=None\n            return v if v['verified'] else None"
    source=one(source,'        def observe():','        exited_since=None\n        def observe():')
    return one(source,old,new)


def build(root,destination):
    root=root.resolve();changes={};hashes={}
    for rel,transform in zip(FILES,(integrate_api,integrate_publisher,integrate_test)):
        p=root/rel
        if p.resolve()!=p.absolute() or not p.is_file() or any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in [p,*[root.joinpath(*Path(rel).parts[:i]) for i in range(1,len(Path(rel).parts))]]):raise ValueError('Missing or linked WS09D3 source: '+rel)
        raw=p.read_bytes();source=raw.decode('utf-8').replace('\r\n','\n');new=transform(source)
        compile(new,rel,'exec');changes[rel]=new.encode('utf-8');hashes[rel]={'baseline':hashlib.sha256(raw).hexdigest(),'target':hashlib.sha256(changes[rel]).hexdigest()}
    # Do not mutate checkout or write a patch until every source check passes.
    destination.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(destination,'x',ZIP_DEFLATED) as z:
        for rel,data in changes.items():z.writestr(rel,data)
    with ZipFile(destination) as z:
        if z.testzip() is not None:raise ValueError('ZIP verification failed')
    return hashes


def check(root,destination):
    manifest=destination.with_suffix('.source.json')
    expected=json.loads(manifest.read_text(encoding='utf-8'))
    if set(expected)!=set(FILES):raise ValueError('Unexpected integration manifest scope')
    with ZipFile(destination) as z:
        if set(z.namelist())!=set(FILES) or len(z.namelist())!=len(FILES) or z.testzip() is not None:raise ValueError('Integration archive mismatch')
        for rel in FILES:
            p=root/rel
            if p.resolve()!=p.absolute() or not p.is_file():raise ValueError('Missing or linked source: '+rel)
            if hashlib.sha256(p.read_bytes()).hexdigest()!=expected[rel]['baseline'] or hashlib.sha256(z.read(rel)).hexdigest()!=expected[rel]['target']:raise ValueError('Source or integration ZIP changed: '+rel)
    return expected


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--output',type=Path,required=True);p.add_argument('--check',action='store_true');a=p.parse_args(argv)
    dest=a.output.expanduser().absolute()
    try:
        if a.check:result=check(ROOT,dest)
        else:
            manifest=dest.with_suffix('.source.json')
            if manifest.exists():raise ValueError('Integration manifest already exists; choose a new output name')
            result=build(ROOT,dest)
            with manifest.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
            check(ROOT,dest)
    except (ValueError,OSError,SyntaxError) as exc:print('REFUSED:',str(exc));return 1
    print(json.dumps(result,indent=2));print('SAFE: integration ZIP source verified:',a.output);return 0


if __name__=='__main__':raise SystemExit(main())
