import hashlib
from pathlib import Path

import pytest

from tools.mcel_transition_audit import audit, digest, source_facts
from tools.mcel_application_reconciliation import SHELL

TARGET = 'main_computer/web/applications/scripts/mcel-task-manager-semantic-shadow.js'
SOURCE = 'window.McelTaskManagerSemanticShadow = Object.freeze({});\n'
SHELL_TEXT = '<!-- @include applications/scripts/mcel-task-manager-semantic-shadow.js -->\n'
RETIRED = 'main_computer/web/applications/scripts/task-manager.js'


def put(root, relative, source):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    return path


@pytest.fixture
def specimen(tmp_path):
    put(tmp_path, TARGET, SOURCE)
    put(tmp_path, SHELL, SHELL_TEXT)
    ledger = {'schema': 'mcel.application-retirement-ledger.v1', 'completed': ['task-manager'], 'deferred': ['email'],
              'retired': [{'path': RETIRED, 'appId': 'task-manager', 'originalSha256': ['a'*64], 'originalBytes': 1}]}
    review = {'schema': 'mcel.transition-review.v1', 'baseline': 'fixture', 'files': [
        {'path': TARGET, 'reviewedSha256': digest(SOURCE), 'recommendation': 'RELOCATE', 'reason': 'test fixture',
         'anchors': [{'path': SHELL, 'sha256': digest(SHELL_TEXT), 'token': 'mcel-task-manager-semantic-shadow.js'}],
         'symbols': ['McelTaskManagerSemanticShadow'], 'detachTrialCandidate': True}]}
    return tmp_path, ledger, review


def test_readonly_detachment_candidate(specimen):
    root, ledger, review = specimen
    before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == [TARGET]
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['deletionAuthorized'] == []
    assert result['runtimeObservation'] == 'NOT_RUN'
    assert result['suspects'][0]['productionConsumers'] == [SHELL]
    assert before == {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_new_symbol_consumer_blocks_detachment(specimen):
    put(specimen[0], 'main_computer/web/another.js', 'window.McelTaskManagerSemanticShadow.capture();')
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == []
    assert result['suspects'][0]['disposition'] == 'UNRESOLVED'
    assert 'additional production reference' in ' '.join(result['suspects'][0]['reviewDrift'])


def test_test_consumer_does_not_block_trial(specimen):
    put(specimen[0], 'tests/test_shadow.py', '"McelTaskManagerSemanticShadow"')
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == [TARGET]
    assert result['suspects'][0]['referenceCountsByScope']['test-or-fixture'] == 1
    assert result['deletionAuthorized'] == []


def test_changed_source_blocks_trial(specimen):
    put(specimen[0], TARGET, SOURCE + '// changed\n')
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == []
    assert 'source changed since review' in result['suspects'][0]['reviewDrift']


def test_changed_anchor_blocks_trial(specimen):
    put(specimen[0], SHELL, SHELL_TEXT + '<!-- changed -->')
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == []
    assert 'anchor changed' in ' '.join(result['suspects'][0]['reviewDrift'])


def test_new_suspect_requires_review(specimen):
    other = 'main_computer/new_candidate.py'
    put(specimen[0], other, 'def candidate():\n    pass\n')
    result = audit(*specimen)
    assert next(x for x in result['suspects'] if x['path'] == other)['disposition'] == 'UNRESOLVED'


def test_missing_source_not_redundancy_proof(specimen):
    (specimen[0] / TARGET).unlink()
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == []
    assert result['suspects'][0]['present'] is False
    assert result['suspects'][0]['disposition'] == 'UNRESOLVED'


def test_generated_history_ignored(specimen):
    put(specimen[0], 'tools/patching/reports/historical/main_computer/old.js', 'McelTaskManagerSemanticShadow.capture()')
    result = audit(*specimen)
    assert result['detachTrialCandidates'] == [TARGET]
    assert not any('patching/reports' in x['source'] for x in result['suspects'][0]['incomingReferences'])


def test_retired_reference_review_is_hash_bound(specimen):
    root, ledger, review = specimen
    path = 'main_computer/consumer.py'
    source = f'old = "{RETIRED}"\n'
    put(root, path, source)
    review['referenceReviews'] = {path: {'sha256': digest(source), 'recommendation': 'REVIEW_SPECIMEN', 'reason': 'fixture'}}
    assert audit(*specimen)['retiredReferencesForReview'][0]['recommendation'] == 'REVIEW_SPECIMEN'
    put(root, path, source + '# drift\n')
    assert audit(*specimen)['retiredReferencesForReview'][0]['recommendation'] == 'REVIEW_REQUIRED'


def test_source_facts_do_not_execute_imports():
    facts = source_facts('a.py', 'import nonexistent_module\nraise RuntimeError("not executed")\ndef f():\n    pass\n')
    assert facts['imports'][0]['names'] == ['nonexistent_module']
    assert facts['declarations'][0]['name'] == 'f'
