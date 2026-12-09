"""Local operator interface to Revision Control binary revisions."""
import argparse
import json
from pathlib import Path
from main_computer.revision_service.binaries import BinaryRevisions
from main_computer.revision_service import RevisionError


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest='command',required=True)
    pub=subs.add_parser('publish');pub.add_argument('name');pub.add_argument('file',type=Path);pub.add_argument('--source-revision',required=True);pub.add_argument('--evidence',type=Path,required=True);pub.add_argument('--platform',choices=['linux-x86_64','linux-aarch64','opaque'],required=True)
    for cmd in ('fetch','select','verify'):
        s=subs.add_parser(cmd);s.add_argument('name');s.add_argument('revision')
    s=subs.add_parser('selected');s.add_argument('name')
    a=p.parse_args(argv)
    root=Path(__file__).resolve().parents[1]
    svc=BinaryRevisions(root/'runtime/revision-service')
    try:
        if a.command=='publish': result=svc.publish(a.name,a.file,a.source_revision,a.evidence,a.platform)
        elif a.command=='selected':result=svc.selected(a.name)
        else:result=getattr(svc,{'verify':'cached'}.get(a.command,a.command))(a.name,a.revision)
    except RevisionError as exc:
        print(json.dumps(exc.payload()));return 2
    except OSError as exc:
        print(json.dumps({'ok':False,'code':'BINARY_IO_FAILURE','message':str(exc)}));return 2
    print(json.dumps({'ok':True,**result},indent=2));return 0

if __name__=='__main__':raise SystemExit(main())
