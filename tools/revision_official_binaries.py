"""Official release operations using the same Revision Control authority as the UI.
Private signing key is read only by this local operator command, never by HTTP.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from main_computer.revision_service import RevisionError
from main_computer.revision_service.official_binaries import (
    OfficialBinaries, publish_staged, SCHEMA, REPOSITORY, PLATFORM, NAMES,
    manifest, raw_manifest, fingerprint, verify_blob, atomic_write, FILES,
    MAX_ASSET, MAX_EVIDENCE,
)
from main_computer.revision_service.service import fail

ROOT=Path(__file__).resolve().parents[1]


def prepare(svc, sequence, inputs, signing_key):
    """Sign a reviewed pair. This is publisher admission, not a proof checker."""
    with svc.transaction() as db:
        svc.manual(db)
        key=serialization.load_pem_private_key(Path(signing_key).read_bytes(),password=None)
        if not isinstance(key,Ed25519PrivateKey):fail('INVALID_PUBLISHER_KEY','Expected Ed25519 private key.')
        if key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)!=svc.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw):fail('PUBLISHER_KEY_MISMATCH','Private key does not match the source-enrolled public key.',403)
        stage=svc.root/'publish-staging'
        # Unique local staging snapshot; refuse overwriting a previous prepared release.
        if stage.exists():fail('PUBLISH_STAGING_EXISTS','Inspect and archive the previous publish-staging directory before preparing a new release.',409)
        with tempfile.TemporaryDirectory(dir=svc.root,prefix='prepare-') as temp:
            folder=Path(temp)/'release';folder.mkdir()
            m={'schema':SCHEMA,'repository':REPOSITORY,'channel':'safe-mode','sequence':sequence,'tag':'safe-'+str(sequence),'artifacts':{}}
            for name in NAMES:
                binary,evidence,revision=inputs[name]
                blob=folder/(name+'-linux-x86_64');report=folder/(name+'-verification.json')
                # Bound input before copying, and derive identity from the actual staged bytes.
                if not 0<Path(binary).stat().st_size<=MAX_ASSET or not 0<Path(evidence).stat().st_size<=MAX_EVIDENCE:fail('INVALID_BINARY_SIZE','Staging input outside release size limits.')
                shutil.copyfile(binary,blob);shutil.copyfile(evidence,report)
                size,h=fingerprint(blob);es,eh=fingerprint(report)
                # Require actual JSON evidence, not an arbitrary text label.
                receipt=json.loads(report.read_bytes())
                if not isinstance(receipt,dict) or not receipt.get('status') or receipt.get('production_promotion') is not False:fail('INVALID_BUILD_EVIDENCE','Expected scoped build verification report with no production promotion.')
                if name=='slh' and receipt['status'] not in ('LAW_SLH_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN','FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'):fail('INVALID_BUILD_EVIDENCE','SLH requires successful full-ELF scoped evidence.')
                if name=='seh' and receipt['status'] not in ('LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN','B01_B02_SCOPED_NATIVE_PASS'):fail('INVALID_BUILD_EVIDENCE','SEH requires successful native scoped evidence.')
                # Bind the precise executable, not merely any successful campaign.
                if name=='seh':
                    native=receipt['stages']['native'] if receipt['status']=='LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN' else receipt
                    expected=native['stages']['actual_seh_service_entry']['binary_sha256']
                else:
                    # Use the full-build receipt rather than the outer LAW-SLH
                    # summary (which only points to the full-build receipt).
                    expected=receipt.get('stages',{}).get('FULL_BINARY',{}).get('linked',{}).get('sha256')
                    if expected is None:fail('INVALID_BUILD_EVIDENCE','Use the SLH full build report containing stages.FULL_BINARY.linked.sha256.')
                if expected!=h:fail('BINARY_EVIDENCE_MISMATCH','Executable SHA-256 differs from its native build receipt.',409)
                row={'source_revision':revision,'blob_sha256':h,'size':size,'platform':PLATFORM,'evidence_sha256':eh,'evidence_size':es,'admission':'scoped-native-testing-only'}
                verify_blob(blob,row);m['artifacts'][name]=row
            raw=raw_manifest(m);sig=key.sign(raw);manifest(raw,sig,svc.public_key())
            atomic_write(folder/'manifest.json',raw);atomic_write(folder/'manifest.sig',sig)
            folder.rename(stage)
        return {'status':'SIGNED_SCOPED_RELEASE_STAGED','tag':m['tag'],'path':str(stage),'manifest':m}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('status','pull-latest','history','safe-mode','review'):sub.add_parser(cmd)
    publish=sub.add_parser('publish');publish.add_argument('--approval',required=True)
    acceptance=sub.add_parser('accept-receiver');acceptance.add_argument('--approval',required=True)
    signed=sub.add_parser('stage-prepared');signed.add_argument('--sequence',type=int,required=True);signed.add_argument('--signing-key',type=Path,required=True);signed.add_argument('--admit-scoped-testing',action='store_true',required=True)
    enroll=sub.add_parser('enroll-key');enroll.add_argument('signing_key',type=Path)
    gen=sub.add_parser('generate-key');gen.add_argument('signing_key',type=Path)
    public=sub.add_parser('public-key');public.add_argument('signing_key',type=Path)
    mode=sub.add_parser('auto-update');mode.add_argument('enabled',choices=['on','off'])
    sel=sub.add_parser('select');sel.add_argument('revision')
    st=sub.add_parser('prepare');st.add_argument('--sequence',type=int,required=True);st.add_argument('--signing-key',type=Path,required=True);st.add_argument('--admit-scoped-testing',action='store_true',required=True)
    for name in NAMES:
        st.add_argument('--'+name,type=Path,required=True);st.add_argument('--'+name+'-evidence',type=Path,required=True);st.add_argument('--'+name+'-source-revision',required=True)
    a=p.parse_args(argv);svc=OfficialBinaries(ROOT/'runtime/revision-service')
    try:
        from main_computer.revision_service import binary_publication as bp
        if a.cmd=='generate-key':
            path=a.signing_key.expanduser().absolute()
            if any(path==parent or parent in path.parents for parent in (ROOT,ROOT.parent/'mc_binaries')) or path.parent.resolve()!=path.parent:
                fail('PUBLISHER_KEY_LOCATION_REFUSED','Private key must be outside both repositories, in a protected existing directory.',403)
            key=Ed25519PrivateKey.generate()
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));stream.flush();os.fsync(stream.fileno())
            r={'status':'PRIVATE_KEY_CREATED','ed25519_public_key':bp.pubhex(key.public_key())}
        elif a.cmd=='enroll-key':
            key=bp.private_key(ROOT,a.signing_key);trust=ROOT/bp.TRUST_REL
            prior=json.loads(bp.read_small(trust));public=bp.pubhex(key.public_key())
            if prior not in ({'ed25519_public_key':None},{'ed25519_public_key':public}):fail('PUBLISHER_KEY_ROTATION_REFUSED','Key rotation requires a separate trust migration.',409)
            if prior['ed25519_public_key'] is None:atomic_write(trust,raw_manifest({'ed25519_public_key':public}))
            r={'status':'PUBLIC_KEY_ENROLLED_LOCALLY','ed25519_public_key':public}
            if not bp.committed(ROOT,bp.TRUST_REL,trust.read_bytes()):r['commit_push_command']=bp.command_for(ROOT,[bp.TRUST_REL],'Enroll official binary publisher public key')
        elif a.cmd=='stage-prepared':r=bp.Publication(ROOT,policy=svc).stage(a.sequence,a.signing_key)
        elif a.cmd=='review':r=bp.Publication(ROOT,policy=svc).review()
        elif a.cmd=='accept-receiver':r=bp.Publication(ROOT,policy=svc).accept_receiver(a.approval)
        elif a.cmd=='status':r=bp.observation(ROOT,svc)
        elif a.cmd=='public-key':
            k=serialization.load_pem_private_key(a.signing_key.read_bytes(),password=None)
            if not isinstance(k,Ed25519PrivateKey):fail('INVALID_PUBLISHER_KEY','Expected Ed25519 key.')
            r={'ed25519_public_key':k.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()}
        elif a.cmd=='prepare':r=prepare(svc,a.sequence,{n:(getattr(a,n),getattr(a,n+'_evidence'),getattr(a,n+'_source_revision')) for n in NAMES},a.signing_key)
        elif a.cmd=='auto-update':r=svc.set_auto(a.enabled=='on')
        elif a.cmd=='select':r=svc.select(a.revision)
        elif a.cmd=='publish':r=publish_staged(svc,root=ROOT,approval=a.approval)
        elif a.cmd=='history':r={'releases':svc.history()}
        else:r=getattr(svc,a.cmd.replace('-','_'))()
        command=r.pop('commit_push_command',None)
        print(json.dumps({'ok':True,**r},indent=2))
        if command:print('\nBIN03B_GIT_COMMIT_PUSH_COMMAND:\n'+command,flush=True)
        return 0
    except RevisionError as exc:print(json.dumps(exc.payload()));return 2
    except (OSError,ValueError,TypeError,KeyError) as exc:print(json.dumps({'ok':False,'code':'OFFICIAL_BINARY_OPERATION_FAILED','message':str(exc)}));return 2

if __name__=='__main__':raise SystemExit(main())
