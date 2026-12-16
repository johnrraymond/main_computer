import json
from collections import defaultdict
from pathlib import Path
from unittest.mock import Mock

import pytest
from tools import native_distribution_fingerprint_audit as a

H = 'a'*64
J = 'b'*64


def inv(gaps):
    return {'command':'inventory','status':'INVENTORIED','production_promotion':False,
            'source_revision':'c'*40,'input_sha256':H,'input_count':1,
            'toolchain':{'image_id':a.IMAGE},'artifacts':{'slh':{'legacy_candidates':[
                {'report':a.LAW.as_posix(),'code':'PREPARATION_LEGACY_COVERAGE_INCOMPLETE','missing_fingerprints':gaps}]},'seh':{}}}


def test_exact_selected_inventory():
    assert a.inventory_gaps(inv(['a.py','b.py'])) == {'a.py','b.py'}
    for gaps in ([],['a.py','a.py'],['../a.py'],['C:/a.py'],['a\\b.py']):
        with pytest.raises(ValueError): a.inventory_gaps(inv(gaps))


def test_no_current_hash_fabrication():
    rows=a.adjudicate({'a.py'}, {'a.py':{'sha256':H}}, {}, {}, set(),set(),{}, {})
    assert rows[0]['original_pin_status']=='UNRECORDED'
    assert rows[0]['action']=='ADJUDICATE_COVERAGE'
    assert rows[0]['original_pins']==[]


def test_late_pin_never_backfills_original():
    rel=a.COMPILER+'elf07f_correlated.py'
    late=defaultdict(list);a.add_pins(late,'F',{rel:H})
    row=a.adjudicate({rel},{rel:{'sha256':H}}, {},late,set(),set(),{}, {})[0]
    assert row['role']=='SELECTED_LINEAGE_CODE_PIN'
    assert row['original_pin_status']=='UNRECORDED'
    assert row['lineage_pin_status']=='MATCH'
    assert row['action']=='ADJUDICATE_COVERAGE'


def test_application_source_has_priority_over_filename():
    rel=a.COMPILER+'elf07g_independent.py'
    row=a.adjudicate({rel},{rel:{'sha256':H}}, {},{},set(),{rel},{}, {})[0]
    assert row['role']=='SLH_EMITTED_SOURCE_INPUT'


def test_unknown_and_research_are_not_exempt():
    for rel in (a.COMPILER+'elf07g_independent.py',a.COMPILER+'elf99_future.py'):
        row=a.adjudicate({rel},{rel:{'sha256':H}}, {},{},set(),set(),{}, {})[0]
        assert row['action']=='ADJUDICATE_COVERAGE'
    assert row['role']=='SHARED_CAMPAIGN_INPUT_ROLE_UNRESOLVED'


def test_changed_conflicting_removed_and_new_source_pins():
    original=defaultdict(list)
    a.add_pins(original,'law',{'changed.py':H,'conflict.py':H,'removed.py':H})
    a.add_pins(original,'emitted',{'conflict.py':J})
    current={k:{'sha256':J} for k in ('changed.py','conflict.py','new.py')}
    rows={x['path']:x for x in a.adjudicate(set(),current,original,{}, {'changed.py','removed.py'},{'new.py'}, {},{})}
    assert rows['changed.py']['original_pin_status']=='CHANGED'
    assert rows['conflict.py']['original_pin_status']=='CONFLICTING_PINS'
    assert rows['removed.py']['original_pin_status']=='OUTSIDE_CURRENT_TRACKED_SCOPE'
    assert rows['new.py']['role']=='SLH_EMITTED_SOURCE_INPUT'
    assert rows['new.py']['action']=='ADJUDICATE_COVERAGE'


def test_null_and_malformed_pin():
    pins=defaultdict(list);a.add_pins(pins,'law',{'absent.py':None})
    assert not pins
    with pytest.raises(ValueError):a.add_pins(pins,'law',{'x.py':'not-a-hash'})


def test_report_hash_refuses_tampering(tmp_path):
    f=tmp_path/'runtime/reports/x.json';f.parent.mkdir(parents=True);f.write_text('{}')
    assert a.read_report(tmp_path,f)[0]=={}
    with pytest.raises(ValueError):a.read_report(tmp_path,f,H)


def test_run_reports_incomplete_evidence_without_admission(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import coolify
    report=tmp_path/'runtime/reports/inventory.json';report.parent.mkdir(parents=True);report.write_text(json.dumps(inv(['x.py'])))
    snap={'source_revision':'c'*40,'input_sha256':H,'input_count':1}
    monkeypatch.setattr(a.p,'source_snapshot',lambda *args,**kwargs:(snap,{'stable-hub':{'x.py':{'sha256':H}},'seh':{}}))
    monkeypatch.setattr(coolify,'discover',lambda root:[])
    monkeypatch.setattr(a.retained,'classify_gaps',lambda paths:{})
    def blocked(*args,**kwargs):raise ValueError('fixture missing')
    monkeypatch.setattr(a,'original_pins',blocked);monkeypatch.setattr(a,'selected_pins',blocked)
    monkeypatch.setattr(a.p,'law_artifact',blocked);monkeypatch.setattr(a.retained,'emit_current',blocked)
    out=tmp_path/'runtime/reports/audit'
    r=a.run(tmp_path,report,out)
    assert r['status']=='BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS'
    assert len(r['blockers'])==4
    assert r['admission']=='NOT_ATTEMPTED' and not r['native_compilation_executed']
    assert r['reported_gap_count']==1 and r['rows'][0]['original_pin_status']=='RECEIPT_UNAVAILABLE_OR_UNVERIFIED'
    assert json.loads((out/'report.json').read_text())==r
    assert report.read_text()==json.dumps(inv(['x.py']))


def test_moving_snapshot_blocks(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import coolify
    report=tmp_path/'runtime/reports/inventory.json';report.parent.mkdir(parents=True);report.write_text(json.dumps(inv(['x.py'])))
    snap={'source_revision':'c'*40,'input_sha256':H,'input_count':1};targets={'stable-hub':{},'seh':{}}
    monkeypatch.setattr(a.p,'source_snapshot',Mock(side_effect=[(snap,targets),({**snap,'source_revision':'d'*40},targets)]))
    monkeypatch.setattr(coolify,'discover',lambda root:[])
    monkeypatch.setattr(a.retained,'classify_gaps',lambda paths:{})
    def blocked(*args,**kwargs):raise ValueError('fixture missing')
    monkeypatch.setattr(a,'original_pins',blocked);monkeypatch.setattr(a,'selected_pins',blocked)
    monkeypatch.setattr(a.p,'law_artifact',blocked);monkeypatch.setattr(a.retained,'emit_current',blocked)
    r=a.run(tmp_path,report,tmp_path/'runtime/reports/audit')
    assert r['status']=='BIN06B1_AUDIT_BLOCKED'
    assert 'Source snapshot changed' in r['blockers'][-1]['reason']


def test_current_emission_input_outside_inventory_is_visible():
    rows=a.adjudicate(set(),{}, {},{},set(),{'new.py'},{},{})
    assert rows[0]['path']=='new.py' and rows[0]['role']=='SLH_EMITTED_SOURCE_INPUT'
    assert rows[0]['action']=='ADJUDICATE_COVERAGE'


def test_selected_receipts_bind_both_gate_arms(tmp_path,monkeypatch):
    ei={'code_sha256':H,'d2_code_sha256':H,'support_code_sha256':{'tools.python3_to_bend2.elf04_accounting':J}}
    e={'status':'ELF07E_LINKED_NOT_QUALIFIED','completed_partitions':61,'production_promotion':False,'identity':ei,'candidate':{'bytes':10,'sha256':H}}
    f={'status':'ELF07F_LINKED_NOT_QUALIFIED','completed_partitions':61,'production_promotion':False,
       'identity':{'prior':{'build_sha256':a.E_BUILD},'e_identity':ei,'code_sha256':H,'e_code_sha256':H},
       'baseline':e['candidate'],'candidate':{'bytes':a.SELECTED[0],'sha256':a.SELECTED[1]}}
    arms={}
    for arm,slh,size in [('candidate',a.SELECTED[1],a.SELECTED[0]),('reference',a.PACKED,118331472)]:
        arms[arm]={'status':'PASS','assets':{'seh-linux-x86_64':list(a.SEH),'slh-linux-x86_64':[size,slh]},
                   'gate':{'status':'PASS','guest':{'status':'PASS','executable_sha256':{'seh':a.SEH[1],'slh':slh},
                   'gates':{k:{'status':'PASS'} for k in a.GATES}}}}
    receipt={'status':'ELF07F_REQUESTED_GATES_PASS','build_sha256':a.F_BUILD,'bytes':a.SELECTED[0],
             'sha256':a.SELECTED[1],'production_promotion':False,'publication':False,
             'gate_comparison':{k:{'candidate':'PASS','reference':'PASS'} for k in a.GATES},'arms':arms}
    docs={a.F/'report.json':f,a.E/'report.json':e,a.F_ACCEPT:receipt}
    monkeypatch.setattr(a,'read_report',lambda root,path,digest:(docs[path],digest))
    monkeypatch.setattr(a,'fingerprint',lambda path:a.SELECTED)
    pins,result=a.selected_pins(tmp_path)
    assert result['status']=='SELECTED_RECEIPT_AND_PAIR_IDENTITIES_MATCH'
    assert len(pins[a.COMPILER+'elf07e_campaign.py'])==2
    assert pins[a.COMPILER+'elf04_accounting.py'][0]['sha256']==J
    receipt['arms']['reference']['gate']['guest']['gates']['SLH_REAL_FDB']['status']='FAIL'
    with pytest.raises(ValueError,match='arm mismatch'):a.selected_pins(tmp_path)
