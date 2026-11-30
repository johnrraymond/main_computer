"""The recertifier must bind the real repaired Python image and reject drift."""
import ast
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from tools import seh_lifetime_certify as c
from tools.python3_to_bend2.proof_system import parse, emit, python_evidence


def test_source_and_contract_inventory():
    assert set(c.reviewed_sources(c.ROOT))==set(c.REVIEWED)
    code,provenance=c.policy_book(c.ROOT);book=parse(code)
    assert len(book.laws)==21
    assert not any(x.name.startswith('native_') for x in book.laws)
    assert {'old_tunnel_cannot_send','foreign_tunnel_cannot_dispatch','python_budget_refuses_over_limit'}<={x.name for x in book.laws}
    assert provenance['scope']=='SOURCE_LINKED_PYTHON_BOOLEAN_GUARDS_ONLY'
    _,rows=python_evidence(code,book)
    assert all(row['nonvacuity_observed'] and not row['counterexamples'] for row in rows)
    assert 'law ' in emit(book)
    assert all('#print axioms '+n in c.allocator_book(c.ROOT) for n in c.ALLOC_THEOREMS)


def copy_inputs(root):
    for rel in c.REVIEWED:
        path=root/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes((c.ROOT/rel).read_bytes())


def test_recert_source_drift_rejected(tmp_path):
    copy_inputs(tmp_path);path=tmp_path/c.RELAY
    path.write_bytes(path.read_bytes().replace(b'_stream_sequence += 1',b'_stream_sequence += 0'))
    with pytest.raises(RuntimeError,match='Reviewed Python SEH source changed'):c.reviewed_sources(tmp_path)
    with pytest.raises(RuntimeError,match='allocator control flow'):c.allocator_book(tmp_path)


def test_crlf_preserves_reviewed_hash_but_not_raw(tmp_path):
    copy_inputs(tmp_path);p=tmp_path/c.RELAY
    old=c.reviewed_sources(tmp_path)[c.RELAY]
    p.write_bytes(c.normal(p.read_bytes()).replace(b'\n',b'\r\n'))
    new=c.reviewed_sources(tmp_path)[c.RELAY]
    assert old['lf_sha256']==new['lf_sha256'] and old['raw_sha256']!=new['raw_sha256']


def test_stage_only_deployment_inputs(tmp_path):
    source=c.reviewed_sources(c.ROOT);context=tmp_path/'context'
    c.stage(c.ROOT,context,source)
    assert {p.relative_to(context).as_posix() for p in context.rglob('*') if p.is_file()}==set(c.IMAGE_INPUTS)
    assert all(c.sha((context/p).read_bytes())==source[p]['raw_sha256'] for p in c.IMAGE_INPUTS)


def fake_lean_output():
    return 'SEH_LEAN_VERSION=Lean (version 4.34.0, release)\n'+'\n'.join(f"'SEHPythonLifetime.{n}' depends on axioms: [propext, Quot.sound]" for n in c.ALLOC_THEOREMS)+'\nSEH_ALLOCATOR_KERNEL_OK\n'


def test_lean_verdict_fail_closed():
    text=fake_lean_output();assert set(c.allocator_verdict(0,text,''))==set(c.ALLOC_THEOREMS)
    for code,stdout,stderr in [(1,text,''),(0,text+'warning: bad',''),(0,text.replace('Quot.sound','sorryAx'),''),(0,text.replace('history_monotone','missing'),''),(0,text,'unexpected stderr')]:
        with pytest.raises(RuntimeError):c.allocator_verdict(code,stdout,stderr)


def fixture_receipt():
    return {'schema':c.SCHEMA,'status':c.SUCCESS,'source':c.reviewed_sources(c.ROOT),
            'checks':{name:{'status':status} for name,status in [('local_regressions','PASS'),('policy','KERNEL_VERIFIED'),('allocator','KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL'),('image_binding','VERIFIED_PYTHON_IMAGE_SOURCE')]},
            'smoke':{name:{'status':'PASS'} for name,_ in c.CASES},'cleanup_errors':[]}


@pytest.mark.parametrize('field',['status','source','smoke','checks','cleanup_errors'])
def test_incomplete_receipt_refused(tmp_path,field):
    report=fixture_receipt();path=tmp_path/'report.json';path.write_text(json.dumps(report));assert c.verified_receipt(c.ROOT,path)==report
    report[field]=['cleanup failed'] if field=='cleanup_errors' else None
    path.write_text(json.dumps(report))
    with pytest.raises((RuntimeError,AttributeError,TypeError)):c.verified_receipt(c.ROOT,path)


def test_wire_probe_requires_lifetime_format():
    from tools.python3_to_bend2.service_ledger_repair import OLD_WIRE_CHECK, NEW_WIRE_CHECK
    source=c.probe_source();assert OLD_WIRE_CHECK not in source and NEW_WIRE_CHECK in source
    compile(source,'wire_probe.py','exec')


@pytest.mark.parametrize('revision_matches',[True,False])
def test_deploy_plan_refuses_old_pin(tmp_path,monkeypatch,revision_matches,capsys):
    from tools.seh_control import git_deployment as git
    path=tmp_path/'report.json';path.write_text(json.dumps(fixture_receipt()))
    revision='a'*40
    monkeypatch.setattr(git,'git_source',lambda root:{'revision':revision})
    monkeypatch.setattr(git,'redeploy_canonical_runtime',lambda *a,**kw:{'status':'PLAN_ONLY','application_uuid':'existing','git_revision':revision if revision_matches else 'b'*40} if not kw['execute'] else pytest.fail('unexpected mutation'))
    monkeypatch.setattr(c.subprocess,'run',lambda cmd,**kw:SimpleNamespace(stdout=(c.ROOT/cmd[-1].split(':',1)[1]).read_bytes()))
    rc=c.deployment_plan(c.ROOT,SimpleNamespace(receipt=path,network='mainnet'))
    row=json.loads(capsys.readouterr().out)
    assert row['remote_mutation'] is False and row['certified_revision']==revision
    assert row['status']==('READY_FOR_REDEPLOY' if revision_matches else 'CERTIFIED_REVISION_PIN_UPDATE_REQUIRED')
    assert rc==(0 if revision_matches else 2)


def test_history_induction_case_binders():
    # Lean fixes the first History index during induction. Its initial
    # alternative has zero binders, and step has three (b, predecessor, IH).
    book=c.allocator_book(c.ROOT)
    assert '| initial => exact Nat.le_refl _' in book
    assert '| @step b _previous ih => exact Nat.le_trans ih (next_monotone b)' in book
    assert '| initial n =>' not in book
    assert '| @step a b previous ih =>' not in book


def test_actual_allocator_kernel_when_available(tmp_path):
    if not shutil.which('lean'):
        pytest.skip('Lean 4.34.0 unavailable locally')
    version=subprocess.run(['lean','--version'],capture_output=True,text=True,timeout=30)
    if version.returncode or 'version 4.34.0,' not in version.stdout:
        pytest.skip('Pinned Lean 4.34.0 unavailable locally')
    source=c.allocator_book(c.ROOT)
    ev=c.check_allocator(tmp_path,source,SimpleNamespace(wsl=False,timeout=120))
    assert ev['status']=='KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL'
    assert set(ev['theorems'])==set(c.ALLOC_THEOREMS)


def test_certified_upgrade_validates_receipt_and_approved_revision(tmp_path,monkeypatch,capsys):
    from tools.seh_control import git_deployment as git
    path=tmp_path/'report.json';path.write_text(json.dumps(fixture_receipt()))
    revision='a'*40
    monkeypatch.setattr(git,'git_source',lambda root:{'revision':revision})
    monkeypatch.setattr(c.subprocess,'run',lambda cmd,**kw:SimpleNamespace(stdout=(c.ROOT/cmd[-1].split(':',1)[1]).read_bytes()))
    calls=[]
    def deploy(*a,**kw):
        calls.append(kw);return {'status':'SEH_REDEPLOY_HARNESS_COMPLETE'}
    monkeypatch.setattr(git,'redeploy_canonical_runtime',deploy)
    args=SimpleNamespace(receipt=path,network='mainnet',deploy_certified=True,expected_certified_revision='c'*40,
                         expected_application_uuid='existing',expected_previous_revision='b'*40)
    with pytest.raises(RuntimeError,match='Published revision changed'):
        c.deployment_plan(c.ROOT,args)
    assert not calls
    args.expected_certified_revision=revision
    assert c.deployment_plan(c.ROOT,args)==0
    assert calls==[{'execute':True,'certified_revision':revision,'expected_application_uuid':'existing','expected_previous_revision':'b'*40}]
    assert json.loads(capsys.readouterr().out)['status']=='SEH_REDEPLOY_HARNESS_COMPLETE'


def test_certified_upgrade_requires_explicit_approvals():
    with pytest.raises(SystemExit) as exc:
        c.main(['--deploy-certified','--network','mainnet'])
    assert exc.value.code==2
