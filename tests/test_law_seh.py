import base64
import socket
from pathlib import Path
from tools.python3_to_bend2 import law_seh as law
from tools.python3_to_bend2 import proof_current_seh as current
from tools.python3_to_bend2.seh_bound_probe import reference,auth_json_domain
from main_computer.slh.authenticator import generate_identity

ROOT=Path(__file__).resolve().parents[1]

def test_real_source_and_guard_removal_counterexamples():
    rows,controls=law.witnesses(ROOT)
    assert len(rows)==32 and all(r['matches'] for r in rows)
    assert set(controls)==set(law.MUTANTS)
    assert all(c['status']=='COUNTEREXAMPLE_OBSERVED' and len(c['counterexamples'])==14 for c in controls.values())
    book,names=law.effects.witness_book({'json_domain':rows},controls)
    assert len(names)==60 and 'sorry' not in book


def test_model_inventory_and_open_obligations():
    import re
    assert tuple(re.findall(r'^#print axioms (\S+)$',law.MODEL.read_text(),re.M))==law.THEOREMS
    assert len(law.OBLIGATIONS)==8
    assert all(row[2] for row in law.OBLIGATIONS.values())
    assert 'sorry' not in law.MODEL.read_text()


def test_wire_primary_lab_nonobjects_and_reconnect():
    key,pub=generate_identity();encoded=base64.b64encode(pub.encode()).decode()
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    with reference(port,encoded):rows=auth_json_domain(port,key)
    assert len(rows)==16 and rows['recovery']==503
    assert rows['reconnect']=='{"type":"seh.auth.accepted"}'
    assert all(v==[1008,'SLH_IDENTITY_REJECTED'] for k,v in rows.items() if k not in ('recovery','reconnect'))


def test_current_pin_and_structural_coverage():
    work,meta=current.inventory(ROOT)
    assert len(work)==78
    assert {'auth_json_object_required','tunnel_json_object_required'}<={x['name'] for x in meta['coverage']['decisions']}
    assert meta['policy']['native_evidence_transferred'] is False
