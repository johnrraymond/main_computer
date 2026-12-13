"""BIN06B2: adjudicate the selected retained pair without admitting or rebuilding it.

The ordinary historical law/cache verifier remains strict. This is the scoped
transition from the reviewed BIN06B1 evidence to BIN06C/D, not a new build key
or a substitute qualification authority.
"""
from __future__ import annotations

import json
from pathlib import Path
from collections import Counter

from . import native_preparation as p
from . import native_retained_audit as retained
from .binaries import fingerprint, sha
from tools import native_distribution_fingerprint_audit as audit

AUDIT_REPORT = Path('runtime/reports/native-distribution/fingerprint-audits/run-8dd7fcd93ea049b4861c589419f113f5/report.json')
# Canonical JSON (B1's sorted, indented representation), from the reviewed
# live report. This binds the content even if the operator exported UTF-16.
AUDIT_CONTENT_SHA256 = 'f0565371ec6912a91e7682eac5e5e252aaf292fe72378c93ab1b36f9b1929165'
CONTEXT = frozenset(('deploy/py2bend/Dockerfile', 'deploy/py2bend/requirements-toolchain.txt', 'deploy/py2bend/smoke.sh'))
RESEARCH = frozenset(audit.COMPILER+name for name, role in audit.RESEARCH_ROLES.items()
                     if role != 'SELECTED_LINEAGE_COMPILATION_TOOL_UNRESOLVED_PIN')


def require(ok, message):
    if not ok:
        p.refuse('PREPARATION_RETAINED_REVIEW_REFUSED', message)


def content_digest(report):
    return sha((json.dumps(report, indent=2, sort_keys=True)+'\n').encode('utf-8'))


def classify(report, inputs, coverage, lineage):
    """No missing pin becomes a historical pin. No path pattern grants admission."""
    rows = report['rows']
    require(len(rows) == len(inputs) and len({r['path'] for r in rows}) == len(rows)
            and {r['path'] for r in rows} == set(inputs), 'Audit input membership differs from current tracked inputs.')
    require(set(coverage) <= set(inputs) and set(lineage) <= set(inputs), 'Historical or lineage input outside current scope.')
    out = []
    for row in rows:
        rel = row['path']; current = inputs[rel]['sha256']
        require(row['current_sha256'] == current, 'Current input differs from reviewed audit: '+rel)
        old = coverage.get(rel); late = lineage.get(rel, [])
        late_state = audit.pin_state(late, current)
        require(row['lineage_pin_status'] == late_state and row['lineage_pins'] == late,
                'Lineage pin records differ: '+rel)
        require(late_state in ('MATCH', 'UNRECORDED'), 'Selected lineage pin differs: '+rel)
        require(row['original_pin_status'] == ('MATCH' if old is not None else 'UNRECORDED'),
                'Original pin classification differs: '+rel)
        if old is not None:
            require(old == current and {x['sha256'] for x in row['original_pins']} == {old}, 'Historical pin differs: '+rel)
            disposition = 'ORIGINAL_PIN_MATCH'
        else:
            require(not row['original_pins'], 'Unrecorded input claims historical pins: '+rel)
            # Any emitted dependency has priority over context, research, and
            # test naming. Do not waive an unrecorded executable input.
            if row['historical_emitted_input'] or row['current_emitted_input']:
                p.refuse('PREPARATION_RETAINED_REVIEW_REFUSED', 'Unpinned emitted source input: '+rel)
            if late_state == 'MATCH':
                disposition = 'SELECTED_LINEAGE_PIN_MATCH'
            elif rel in CONTEXT:
                disposition = 'CERTIFIED_CONTEXT_BOUND_NOT_ORIGINAL_PIN'
            elif rel in RESEARCH and row['role'] == audit.RESEARCH_ROLES[rel[len(audit.COMPILER):]]:
                disposition = 'NONSELECTED_RESEARCH_REVIEWED'
            elif row['role'] in ('PROOF_OR_FIXTURE_INPUT_REVIEW','REFERENCE_TEST_INPUT'):
                disposition = 'QUALIFICATION_COVERAGE_REVIEW_REQUIRED'
            elif row['role'] == 'SEH_DISCOVERED_DEPLOYMENT_INPUT':
                disposition = 'SEH_DEPLOYMENT_REVIEW_REQUIRED'
            elif row['role'] == 'DEPLOYMENT_OR_RUNTIME_CONFIGURATION_REVIEW':
                disposition = 'RUNTIME_CONFIGURATION_REVIEW_REQUIRED'
            elif row['role'] == 'SELECTED_LINEAGE_COMPILATION_TOOL_UNRESOLVED_PIN':
                disposition = 'HISTORICAL_COMPILER_PIN_UNRECORDED'
            else:
                disposition = 'SHARED_INPUT_REVIEW_REQUIRED'
        out.append({'path':rel, 'role':row['role'], 'current_sha256':current,
                    'original_pin_status':row['original_pin_status'], 'lineage_pin_status':late_state,
                    'disposition':disposition})
    return out


def review(root, snapshot, inputs, toolchain):
    """Revalidate reviewed observations; never compile, link, stage or publish."""
    root = Path(root).resolve()
    report, audit_sha = audit.read_report(root, AUDIT_REPORT)
    require(content_digest(report) == AUDIT_CONTENT_SHA256, 'BIN06B1 report differs from reviewed content.')
    require(report['schema'] == 'mc.native-distribution.fingerprint-audit.v1'
            and report['status'] == 'BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS'
            and report['admission'] == 'NOT_ATTEMPTED' and report['blockers'] == []
            and report['pin_discrepancies'] == [] and report['inventory_snapshot_matches'] is True
            and all(report[k] is False for k in ('native_compilation_executed','link_executed','proof_gates_executed','production_promotion','publication','verifier_modified')),
            'BIN06B1 did not establish reviewed observations.')
    # HEAD may change for an unrelated documentation/host-side change. The
    # complete native scope hash, count and raw per-path bytes may not.
    require(all(snapshot[k] == report['current_snapshot'][k] for k in ('input_sha256','input_count')),
            'Native input snapshot changed; re-adjudicate before admission (not rebuild authorization).')
    inv, ih = audit.read_report(root, audit.INVENTORY)
    require(ih == report['inventory_sha256'] and inv['toolchain'] == toolchain
            and toolchain['image_id'] == audit.IMAGE, 'Inventory or certified toolchain differs.')
    require(p.target_snapshot(snapshot, inputs)['input_sha256'] == inv['artifacts']['slh']['input_sha256'],
            'Stable Hub target input fingerprint differs.')
    oldpins, historical_source, old_bend, native_path, native, orig = audit.original_pins(root)
    require(orig == report['original_receipts'], 'Historical receipt anchors differ.')
    newpins, selected = audit.selected_pins(root)
    require(selected == report['selected_receipts'], 'Selected receipt or pair differs.')
    slh = next(n for n in p.REGISTRY if n.name == 'stable-hub')
    coverage = {}
    binary, evidence = p.law_artifact(root, slh, root/audit.LAW, audit.IMAGE, coverage=coverage)
    docker = p.legacy_docker_receipt(root, slh, root/audit.LAW, audit.IMAGE)
    require(fingerprint(binary) == audit.BASELINE, 'Original executable differs.')
    require(report['incumbent_original_validation'] == {'status':'INCUMBENT_LAW_AND_DOCKER_VALIDATED',
             'coverage':coverage, 'evidence':evidence, 'docker_sha256':docker}, 'Incumbent validation differs from reviewed evidence.')
    current_emission = report['current_emission']['source_sha256']
    for row in report['rows']:
        rel = row['path']
        require(row['original_pins'] == oldpins.get(rel, []) and row['historical_emitted_input'] == (rel in historical_source),
                'Original source evidence differs: '+rel)
        require(row['current_emitted_input'] == (rel in current_emission), 'Current emission dependency differs: '+rel)
    require(set(current_emission) == historical_source and all(rel in inputs and inputs[rel]['sha256'] == digest
            for rel,digest in current_emission.items()), 'Current emission dependencies differ from historical source.')
    rows = classify(report, inputs, coverage, newpins)
    source = p.report_path(root, AUDIT_REPORT.parent/'slh-emission/actual_hub/program.bend')
    cmp = retained.compare_emission(source, old_bend, orig['bend_sha256'])
    require(cmp == report['emitted_source_comparison'] and cmp['status'] == 'BYTE_IDENTICAL', 'Reviewed emitted Bend differs.')
    # The same native structural verifier used in B1 validates every retained
    # partition and the driver; do not promote a cached status string.
    components = retained.check_stable_hub_components(root, native_path, native, source, audit.IMAGE)
    require(components == report['retained_component_recipes'] and components['parts_checked'] == 61
            and components['status'] == 'RETAINED_RECIPES_AND_BYTES_MATCH', 'Retained recipe verification differs.')
    end, targets = p.source_snapshot(root, details=True)
    require(end == snapshot and targets['stable-hub'] == inputs and p.certified_toolchain(root) == toolchain,
            'Source or certified toolchain changed during review.')
    require(audit.read_report(root, AUDIT_REPORT)[1] == audit_sha, 'Audit receipt changed during review.')
    counts = dict(Counter(row['disposition'] for row in rows))
    return {'status':'BIN06B2_COVERAGE_REVIEWED_NOT_ADMITTED', 'audit_report':AUDIT_REPORT.as_posix(),
            'audit_sha256':audit_sha, 'audit_content_sha256':AUDIT_CONTENT_SHA256,
            'source_correspondence':'BYTE_IDENTICAL_BEND_AND_RETAINED_RECIPES',
            'source_revision':snapshot['source_revision'], 'input_sha256':snapshot['input_sha256'],
            'selected_receipts':selected, 'disposition_counts':counts,
            'unrecorded_original_count':len(inputs)-len(coverage),
            'missing_original_pins':[row for row in rows if row['original_pin_status']=='UNRECORDED'],
            'native_compilation_executed':False, 'admission':'NOT_ATTEMPTED',
            'next_action':'BIN06C_FULL_SLH_LINEAGE_AND_BIN06D_SEH_RELEASE_ADMISSION'}
