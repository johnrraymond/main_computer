from copy import deepcopy
import hashlib
import json
from unittest.mock import Mock

import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import native_stable_hub_admission as a
from main_computer.revision_service import native_fingerprint_review as r
from main_computer.revision_service import native_preparation as p
from main_computer.revision_service.binaries import fingerprint
from test_native_distribution_bin03a import env, manual, write


def pair(root):
    path=a.audit.F_ACCEPT
    arms={}; peer={'source_revision':'f'*40,'source_and_peer_sha256':{'one':'a'*64}}
    for arm,identity in [('reference',(118331472,a.audit.PACKED)),('candidate',a.audit.SELECTED)]:
        assets={'slh-linux-x86_64':list(identity),'seh-linux-x86_64':list(a.audit.SEH)}
        provenance={'build_sha256':a.audit.F_BUILD,'slh_sha256':identity[1]}
        mp=write(root/path.parent/arm/'inputs/input-manifest.json',dict(peer,release_assets=assets,artifact_provenance=provenance))
        guest=dict(status='PASS',lane='combined',release_assets=assets,artifact_provenance=provenance,
                   executable_sha256={'slh':identity[1],'seh':a.audit.SEH[1]},gates={k:{'status':'PASS'} for k in a.audit.GATES})
        arms[arm]=dict(status='PASS',assets=assets,artifact_provenance=provenance,inputs=dict(source_revision=peer['source_revision'],files=1,input_manifest_sha256=fingerprint(mp)[1]),
                       gate=dict(status='PASS',guest=guest,image='fixture',network='none',cleanup_exit=0,exit=0,report_copy_exit=0))
    receipt=dict(status='PASS',build_sha256=a.audit.F_BUILD,bytes=a.audit.SELECTED[0],sha256=a.audit.SELECTED[1],source_sha256=a.audit.PACKED,
                 image='fixture',production_promotion=False,publication=False,arms=arms,gate_comparison={k:{'candidate':'PASS','reference':'PASS'} for k in a.audit.GATES},
                 peer_witness_sha256=hashlib.sha256(json.dumps(peer,sort_keys=True,separators=(',',':')).encode()).hexdigest())
    return path,receipt


def run_pair(root,path,receipt):
    file=write(root/path,receipt)
    return a.pair_receipt(root,path,fingerprint(file)[1],a.audit.F_BUILD,a.audit.SELECTED,'PASS')


def test_pair_valid(tmp_path):
    path,receipt=pair(tmp_path); result=run_pair(tmp_path,path,receipt); assert len(result['gates'])==8


@pytest.mark.parametrize('field,value',[('network','host'),('cleanup_exit',1),('exit',1),('report_copy_exit',1)])
def test_invalid_arm(tmp_path,field,value):
    path,receipt=pair(tmp_path); receipt['arms']['candidate']['gate'][field]=value
    with pytest.raises(RevisionError,match='native arm'):run_pair(tmp_path,path,receipt)


def test_wrong_seh(tmp_path):
    path,receipt=pair(tmp_path); receipt['arms']['candidate']['gate']['guest']['executable_sha256']['seh']='0'*64
    with pytest.raises(RevisionError,match='native arm'):run_pair(tmp_path,path,receipt)


def test_changed_manifest(tmp_path):
    path,receipt=pair(tmp_path); write(tmp_path/path.parent/'reference/inputs/input-manifest.json',{})
    with pytest.raises(ValueError,match='Receipt hash differs'):run_pair(tmp_path,path,receipt)


def test_object_inventory(tmp_path):
    folder=tmp_path/'runtime/reports/F'; originals={}; rows=[]; expected={}; checkpoints={}
    for i in range(61):
        obj=write(folder/f'old{i}.o',str(i).encode()); originals[i]=obj
        part=folder/f'part{i:03}'; cp=write(part/'report.json',{'part':i}); row={'partition':i,'status':'RETAIN','report_sha256':fingerprint(cp)[1]}; rows.append(row);checkpoints[i]={'status':'RETAIN'}
        expected[str(i)]=dict(zip(('bytes','sha256'),fingerprint(obj)))
    assert a.object_inventory(tmp_path,rows,expected,lambda _,i:checkpoints[i],originals,folder)==originals
    with pytest.raises(RevisionError,match='Duplicate'):a.object_inventory(tmp_path,rows+[rows[0]],expected,lambda _,i:checkpoints[i],originals,folder)
    with pytest.raises(RevisionError,match='Incomplete'):a.object_inventory(tmp_path,rows[:-1],expected,lambda _,i:checkpoints[i],originals,folder)
    originals[0].write_bytes(b'changed')
    with pytest.raises(RevisionError,match='inventory differs'):a.object_inventory(tmp_path,rows,expected,lambda _,i:checkpoints[i],originals,folder)


def test_scope_preserves_unrecorded(tmp_path):
    rows=[dict(path=k,disposition='SHARED_INPUT_REVIEW_REQUIRED') for k in a.SHARED]
    for network in ('dev','mainnet','testnet'):
        rel=f'main_computer/config/{network}_contracts.json'; obj=write(tmp_path/rel,{'hub':'0x'+'1'*40}); rows.append(dict(path=rel,disposition='RUNTIME_CONFIGURATION_REVIEW_REQUIRED',current_sha256=fingerprint(obj)[1]))
    rows.append(dict(path=a.audit.COMPILER+'elf03b_campaign.py',disposition='HISTORICAL_COMPILER_PIN_UNRECORDED',original_pin_status='UNRECORDED'))
    rows.append(dict(path='tests/test_law_slh.py',disposition='QUALIFICATION_COVERAGE_REVIEW_REQUIRED'))
    result=a.scope_review(tmp_path,{'missing_original_pins':rows}); assert result[-2]['original_pin_status']=='UNRECORDED' and result[-2]['adjudication']=='RETAINED_OUTPUT_LINEAGE_ONLY'; assert result[-1]['adjudication']=='NOT_EXECUTABLE_PROVENANCE_SCOPE'
    rows[0]['path']='unexpected.py'
    with pytest.raises(RevisionError,match='Unadjudicated shared'):a.scope_review(tmp_path,{'missing_original_pins':rows})


def test_admission_receipt_requires_complete_identity(env,monkeypatch):
    root,svc,calls=env;manual(svc);write(root/a.audit.F/'report.json',{})
    snapshot=p.source_snapshot(root); result={'status':a.STATUS,'source_revision':snapshot['source_revision'],'executable':{'sha256':a.audit.SELECTED[1]},'remaining':['SEH'],'source_correspondence':'BYTE_IDENTICAL'}
    monkeypatch.setattr(a,'evaluate',Mock(return_value=result))
    report=svc.admit_stable_hub();assert report['status']==a.STATUS
    with pytest.raises(RevisionError,match='No enrolled validator'):svc.inventory()
    assert svc.admit_stable_hub()['receipt_sha256']==report['receipt_sha256']
    with pytest.raises(RevisionError,match='No enrolled validator'):svc.prepare(no_build=True)
    result['remaining']=['changed']
    with pytest.raises(RevisionError,match='evidence differs'):svc.admit_stable_hub()
    assert not calls and not svc.repo.exists()
