"""SID03 source/receipt/budget controls. Native campaign is a separate gate."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.python3_to_bend2 import sid03_bounded_native as s
from tools.python3_to_bend2 import docker_toolchain as docker
from tools.python3_to_bend2.service_objects import Compiler


SOURCE = '''import Base

def SOG.f1(+x: String) -> IO(String):
  IO.pure(String,x)

def SOG.f2(+x: String) -> IO(String):
  IO.pure(String,x)

def SOG.f3(+x: String) -> IO(String):
  IO.pure(String,x)

def main() -> IO(Unit):
  do IO<Unit>:
    r : String <- SOG.f1("SOG.f3")
    IO.print(r)
'''


def test_pruning_keeps_runtime_and_literal_targets():
    code, stats = s.closed_candidate(SOURCE, {})
    assert stats['removed_names'] == ['SOG.f2']
    assert stats['original_declarations'] == 4
    assert stats['retained_declarations'] == 3
    assert 'def SOG.f3' in code and 'SOG.f1("SOG.f3")' in code
    assert s.sha(code) == stats['retained_sha256']


def test_rejects_opaque_native_references():
    with pytest.raises(ValueError, match='opaque'):
        s.closed_candidate(SOURCE, {'native.c': b'SOG_f2()'})


def test_rejects_modified_survivor(monkeypatch):
    prune = s.bake.prune
    def altered(*args):
        code, receipt = prune(*args)
        return code.replace('IO.print(r)', 'IO.print("changed")'), receipt
    monkeypatch.setattr(s.bake, 'prune', altered)
    with pytest.raises(ValueError, match='body changed'):
        s.closed_candidate(SOURCE, {})


def test_rejects_dropped_reachable_body(monkeypatch):
    prune = s.bake.prune
    def altered(*args):
        code, receipt = prune(*args)
        return code.replace('def SOG.f3(+x: String) -> IO(String):\n  IO.pure(String,x)\n\n', ''), receipt
    monkeypatch.setattr(s.bake, 'prune', altered)
    with pytest.raises(ValueError, match='exact closed root inventory'):
        s.closed_candidate(SOURCE, {})


def test_generated_capacity_applies_to_entry_and_wrapper_overhead():
    p = {'id': 0, 'generated_declarations': s.MAX_GENERATED,
         'unsafe_annotations_added': ['x']}
    m = {'parts': [p], 'functions': 1, 'original_declarations': 10}
    assert s.plan_metrics(m)['max_generated_declarations'] == s.MAX_GENERATED
    p['generated_declarations'] += 1
    with pytest.raises(ValueError, match='declaration ceiling'):
        s.plan_metrics(m)


def test_docker_keeps_isolation_and_reduces_outer_limit(tmp_path):
    folder = docker.run_folder(tmp_path, 'run')
    args = SimpleNamespace(target='module', memory=None, cpus=4, pids=1024)
    cmd = docker.container_args(tmp_path, folder, 'sha256:'+'1'*64,
                                'sid03_bounded_native', [], args)
    def value(key): return cmd[cmd.index(key)+1]
    assert value('--memory') == value('--memory-swap') == '16g'
    assert value('--network') == 'none' and value('--cap-drop') == 'ALL'
    assert value('--ulimit') == 'stack=67108864:67108864'
    assert any('target=/workspace,readonly' in a for a in cmd)
    assert s.DEFAULT_BUDGET_GIB < 16


def fixture(root):
    entry = 'main_computer/slh/organization_service.py'
    path = root/entry
    path.parent.mkdir(parents=True)
    path.write_text('def answer():\n    return 42\n', encoding='utf8')
    code = Compiler(path.read_text(), 'fixture.py').compile(cases=[('answer', [])])
    run = root/'runtime/reports/python3_to_bend2_b03d/fixture'
    (run/'actual_slh').mkdir(parents=True)
    (run/'actual_slh/program.bend').write_bytes(code.encode('utf8'))
    receipt = {'schema': 'py3-bend2.b03d-compile.v1', 'service': 'slh', 'entry': entry,
               'source_integrity': 'PASS', 'actual_entry': {'entry_abi': 'service-none-return-v1',
               'bend_sha256': s.sha(code), 'source_sha256': {entry: hashlib.sha256(path.read_bytes()).hexdigest()}}}
    (run/'report.json').write_text(json.dumps(receipt), encoding='utf8')
    return run


def test_source_only_real_planner_never_runs_native(tmp_path, monkeypatch):
    previous = fixture(tmp_path)
    out = tmp_path/s.REPORT_DIR/'run-test'
    def forbidden(*args, **kwargs): raise AssertionError('native preconditions must not run')
    monkeypatch.setattr(s, 'native_preconditions', forbidden)
    report = s.run(tmp_path, previous, out, source_only=True)
    assert report['status'] == s.PLANNED, report
    assert report['partition_verification'] == report['source_integrity'] == 'PASS'
    assert report['production_promotion'] is False
    assert report['whole_service_execution'] == 'NOT_RUN'
    assert (out/'full/manifest.json').is_file()
    assert s.split.digest(out/'pruned.bend') == report['pruning']['retained_sha256']


def test_rejects_tampered_retained_source(tmp_path):
    previous = fixture(tmp_path)
    (previous/'actual_slh/program.bend').write_text('tampered', encoding='utf8')
    report = s.run(tmp_path, previous, tmp_path/s.REPORT_DIR/'bad', source_only=True)
    assert report['status'] == 'FAILED'
    assert 'hash mismatch' in report['diagnostic']
    assert 'partition' not in report


def test_rejects_unbounded_budget(tmp_path):
    with pytest.raises(ValueError, match='budget'):
        s.run(tmp_path, tmp_path, tmp_path/'out', budget_gib=13)


def test_native_preconditions_order_and_failure_not_bypassed(tmp_path, monkeypatch):
    names = []
    # The precondition runner delegates all existing probes. Verify it cannot
    # silently move on to the full build after a failed scheduler gate.
    def stage(name, fn, expected='PASS'):
        names.append((name, expected))
        if name == 'CONCURRENT_MAILBOX': raise RuntimeError('failed control')
    with pytest.raises(RuntimeError, match='failed control'):
        s.native_preconditions(tmp_path, {}, '', 'bend', 'clang', {}, 1, None, stage)
    assert names == [('FLOW_CODEC','PASS'), ('SCHEDULER','PASS'), ('CONCURRENT_MAILBOX','PASS')]
