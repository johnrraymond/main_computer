"""BIN06B1: diagnostic-only fingerprint adjudication of the selected SLH lineage.

Uses existing preparation and source-only retained audit authorities. No build,
link, proof execution, preparation cache, Git mutation or release operation.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path, PurePosixPath
import uuid

from main_computer.revision_service import native_preparation as p
from main_computer.revision_service import native_retained_audit as retained
from main_computer.revision_service.binaries import atomic_write, fingerprint

ROOT = Path(__file__).resolve().parents[1]
REPORTS = Path('runtime/reports')
INVENTORY = REPORTS / 'native-distribution/operations/run-aa19d77bfe004617b7fe9a705974a0ae/report.json'
LAW = REPORTS / 'law-slh/run-2cfdb8cc70524b1c/report.json'
BASELINE = (560649752, '77cd9a537fb101d8f0a2cc59ea279311b50ebfa16f861d85bfafd5f6a229a1be')
IMAGE = 'sha256:cea42f19162cf123586fa60ccca12483534f7d7fdd7c39be1d6a0c6b28d26cfa'
F = REPORTS / 'elf07f/83aeb06550fe435bb30e1fc7b7b8a344'
E = REPORTS / 'elf07e/a87ce6d9d94f453fb9967255631eba06'
F_BUILD = 'f47299c78c963b9988e9bee39dfdc603f63cda7b57f3b6df13a5e95c44866bd1'
E_BUILD = 'b72c0cca84426453f019aaab486edaeaef530969b837a0292453dc5d93355761'
F_ACCEPT = F / 'acceptance/bce51ac86d2a4371b380956879dcb892/report.json'
F_ACCEPT_SHA = '41d37bf43bb07292211ab5f6e0f3f8749b70f589191798f79331726135ec3d4f'
SELECTED = (109811792, '7cc08d423f5b1b1fbcd496946055136ad55f4a1bf4b3b74a8c17758115001766')
SEH = (4867328, '6ba2f093a1b00666e88ab26a15ff7a5d8dc5ec135dd603a8ccbeeb254df675ea')
PACKED = 'c9db94ff5ba3b0f594e54233757d2d745a33b8a0d6600f69ba550a4e06947c4f'
GATES = frozenset(('NATIVE_PAIR_OPAQUE_HTTP', 'SLH_CONCURRENT_HTTP', 'SLH_CROSS_HUB_MSK',
                   'SLH_FDB_RESTART_PERSISTENCE', 'SLH_HUB_RESTART_PERSISTENCE',
                   'SLH_NATIVE_START', 'SLH_REAL_FDB', 'SLH_WORKER_SESSION'))
COMPILER = 'tools/python3_to_bend2/'
# Named research stages, not an exclusion list. Earlier campaign tools still
# require their own lineage adjudication. Never exclude arbitrary elf*.py.
RESEARCH_ROLES = {
    'elf01_accounting.py': 'EARLIER_ACCOUNTING_RESEARCH',
    'elf02_expansion.py': 'EARLIER_EXPANSION_RESEARCH',
    'elf02a_provenance.py': 'EARLIER_EXPANSION_PROVENANCE',
    'elf03a_qualification.py': 'EARLIER_SINGLE_PARTITION_QUALIFICATION',
    'elf03b_campaign.py': 'SELECTED_LINEAGE_COMPILATION_TOOL_UNRESOLVED_PIN',
    'elf07g_independent.py': 'SUBSEQUENT_UNSELECTED_RESEARCH',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def relpath(value):
    require(isinstance(value, str) and value and '\\' not in value and ':' not in value
            and not PurePosixPath(value).is_absolute() and '..' not in PurePosixPath(value).parts,
            'Unsafe input path: ' + repr(value))
    require(PurePosixPath(value).as_posix() == value, 'Noncanonical input path: ' + value)
    return value


def read_report(root, path, digest=None):
    path = p.report_path(root, path)
    _, observed = fingerprint(path)
    require(digest is None or observed == digest, 'Receipt hash differs: ' + str(path))
    row = p.json_read(path)
    require(fingerprint(path)[1] == observed, 'Receipt changed while reading: ' + str(path))
    return row, observed


def add_pins(result, source, mapping):
    require(isinstance(mapping, dict), 'Expected pin map: ' + source)
    for rel, digest in mapping.items():
        relpath(rel)
        # Null is an observation of absence, never a fingerprint.
        if digest is None:
            continue
        require(isinstance(digest, str) and p.DIGEST.fullmatch(digest), 'Malformed pin: ' + rel)
        result[rel].append({'receipt_field': source, 'sha256': digest})


def inventory_gaps(row):
    require(row.get('command') == 'inventory' and row.get('status') == 'INVENTORIED'
            and row.get('production_promotion') is False, 'Expected completed inventory receipt')
    matches = [x for x in row['artifacts']['slh']['legacy_candidates'] if x.get('report') == LAW.as_posix()]
    require(len(matches) == 1 and matches[0].get('code') == 'PREPARATION_LEGACY_COVERAGE_INCOMPLETE',
            'Selected governing-law candidate has no missing-fingerprint diagnostic')
    gaps = [relpath(x) for x in matches[0]['missing_fingerprints']]
    require(gaps and len(set(gaps)) == len(gaps), 'Empty or duplicate reported gap inventory')
    return set(gaps)


def original_pins(root):
    """Read the exact receipt fields used by law_artifact; no invented hashes.

    Observations are independent of its early-exit validation, so a stale pin
    does not hide other discrepancies. The incumbent validator still decides
    whether these records are authenticated against the current checkout.
    """
    law, lh = read_report(root, LAW)
    n = law['stages']['native']
    v9, vh = read_report(root, n['report_path'])
    require(v9 == n['details'], 'Original embedded V9 receipt differs')
    native_path = p.report_path(root, v9['full_build_report'])
    native, nh = read_report(root, native_path)
    target = p.report_path(root, v9['target_run'])
    emission, eh = read_report(root, target / 'report.json')
    require(emission == law['stages']['current_source'], 'Original embedded emission differs')
    entry = emission['actual_entry']
    require(native['source_sha256'] == entry['source_sha256'], 'Historical source pin maps disagree')
    old = target / 'actual_hub/program.bend'
    require(fingerprint(old)[1] == entry['bend_sha256'] == v9['target_source_sha256'] == native['input_sha256'],
            'Historical emitted source differs')
    binary = native_path.parent / 'full/linked.bin'
    require(fingerprint(binary) == BASELINE, 'Wrong original SLH executable')
    require(native['stages']['FULL_BINARY']['linked']['sha256'] == BASELINE[1], 'Original link receipt differs')
    pins = defaultdict(list)
    add_pins(pins, 'law.input_sha256', law['input_sha256'])
    add_pins(pins, 'emission.actual_entry.source_sha256', entry['source_sha256'])
    stages = native['stages']
    sl = stages.get('SOURCE_LAWS', {})
    if sl.get('status') == 'B03_SCOPED_SOURCE_LAWS_VERIFIED' and sl.get('stages', {}).get('source_integrity', {}).get('status') == 'PASS':
        sa = sl.get('stages', {}).get('source_audit', {})
        if sa.get('status') == 'STATIC_CLOSURE_INVENTORIED':
            add_pins(pins, 'native.SOURCE_LAWS.source_audit.source_sha256', sa.get('source_sha256', {}))
        add_pins(pins, 'native.SOURCE_LAWS.proof_provenance.input_sha256', sl.get('proof_provenance', {}).get('input_sha256', {}))
    ad = stages.get('ADVERSARIAL_LAWS', {})
    if ad.get('status') == 'LEAN_ADVERSARIAL_LAWS_SCOPED_OK' and ad.get('source_integrity') == 'PASS' and ad.get('kernel_certified') is True:
        add_pins(pins, 'native.ADVERSARIAL_LAWS.inventory.files', ad.get('inventory', {}).get('files', {}))
    fdb = stages.get('FDB_CALLBACK_NATIVE', {})
    if fdb.get('status') == 'PASS' and fdb.get('fixture_sha256'):
        from tools.python3_to_bend2.b03_native_bindings import SDK_FIXTURE
        add_pins(pins, 'native.FDB_CALLBACK_NATIVE.fixture_sha256', {SDK_FIXTURE: fdb['fixture_sha256']})
    return pins, set(entry['source_sha256']), old, native_path, native, {
        'law_sha256': lh, 'v9_sha256': vh, 'native_sha256': nh, 'emission_sha256': eh,
        'baseline_sha256': BASELINE[1], 'baseline_bytes': BASELINE[0], 'bend_sha256': entry['bend_sha256'],
        'scope': 'Observed historical fields; incumbent law validation separately reported.'}


def selected_pins(root):
    """Check exact F/E anchors and F acceptance; not a full lineage admission."""
    f, _ = read_report(root, F / 'report.json', F_BUILD)
    e, _ = read_report(root, E / 'report.json', E_BUILD)
    a, _ = read_report(root, F_ACCEPT, F_ACCEPT_SHA)
    require(f['status'] == 'ELF07F_LINKED_NOT_QUALIFIED' and e['status'] == 'ELF07E_LINKED_NOT_QUALIFIED'
            and f['completed_partitions'] == e['completed_partitions'] == 61
            and f['production_promotion'] is e['production_promotion'] is False, 'Selected build scope differs')
    require(f['identity']['prior']['build_sha256'] == E_BUILD and f['identity']['e_identity'] == e['identity']
            and f['baseline'] == e['candidate'], 'F/E lineage differs')
    require((f['candidate']['bytes'], f['candidate']['sha256']) == SELECTED
            and fingerprint(p.report_path(root, F / 'slh-linux-x86_64')) == SELECTED, 'Selected ELF differs')
    require(a['status'] == 'ELF07F_REQUESTED_GATES_PASS' and a['build_sha256'] == F_BUILD
            and (a['bytes'], a['sha256']) == SELECTED and a['production_promotion'] is a['publication'] is False
            and a['gate_comparison'] == {k: {'candidate': 'PASS', 'reference': 'PASS'} for k in GATES},
            'Selected F acceptance differs')
    for arm, slh in [('candidate', SELECTED[1]), ('reference', PACKED)]:
        record = a['arms'][arm]
        guest = record['gate']['guest']
        require(record['status'] == record['gate']['status'] == guest['status'] == 'PASS'
                and record['assets']['seh-linux-x86_64'] == list(SEH)
                and record['assets']['slh-linux-x86_64'] == [SELECTED[0] if arm == 'candidate' else 118331472, slh]
                and guest['executable_sha256'] == {'seh': SEH[1], 'slh': slh}
                and set(guest['gates']) == GATES and all(x['status'] == 'PASS' for x in guest['gates'].values()),
                'F acceptance arm mismatch: ' + arm)
    pins = defaultdict(list)
    add_pins(pins, 'F.identity.code_sha256', {COMPILER+'elf07f_correlated.py': f['identity']['code_sha256']})
    add_pins(pins, 'F.identity.e_code_sha256', {COMPILER+'elf07e_campaign.py': f['identity']['e_code_sha256']})
    add_pins(pins, 'E.identity.code_sha256', {COMPILER+'elf07e_campaign.py': e['identity']['code_sha256']})
    add_pins(pins, 'E.identity.d2_code_sha256', {COMPILER+'elf07d_shared.py': e['identity']['d2_code_sha256']})
    for name, digest in e['identity']['support_code_sha256'].items():
        require(name.startswith('tools.python3_to_bend2.') and name.count('.') == 2, 'Unexpected support module')
        add_pins(pins, 'E.identity.support_code_sha256', {name.replace('.', '/')+'.py': digest})
    return pins, {'status': 'SELECTED_RECEIPT_AND_PAIR_IDENTITIES_MATCH', 'build_sha256': F_BUILD,
                  'acceptance_sha256': F_ACCEPT_SHA, 'slh_bytes': SELECTED[0], 'slh_sha256': SELECTED[1],
                  'seh_bytes': SEH[0], 'seh_sha256': SEH[1], 'scope': 'F/E receipt anchors and F gate binding only; full lineage and original SEH release admission deferred.'}


def pin_state(pins, current):
    values = {x['sha256'] for x in pins}
    if not values:
        return 'UNRECORDED'
    if len(values) != 1:
        return 'CONFLICTING_PINS'
    if current is None:
        return 'OUTSIDE_CURRENT_TRACKED_SCOPE'
    return 'MATCH' if current in values else 'CHANGED'


def adjudicate(gaps, current, original, lineage, historical_source, current_source, services, proof_groups):
    # All current paths and all historical pins are compared. Include the old
    # diagnostic even if a subsequent change alters the current inventory.
    rows = []
    for rel in sorted(set(gaps) | set(current) | set(original) | set(lineage) | set(historical_source) | set(current_source)):
        now = current.get(rel, {}).get('sha256')
        orig, late = original.get(rel, []), lineage.get(rel, [])
        prior_state, late_state = pin_state(orig, now), pin_state(late, now)
        if rel in historical_source or rel in current_source:
            role = 'SLH_EMITTED_SOURCE_INPUT'
        elif late:
            role = 'SELECTED_LINEAGE_CODE_PIN'
        elif rel in services.get('slh', set()):
            role = 'SLH_DISCOVERED_DEPLOYMENT_INPUT'
        elif rel in services.get('seh', set()):
            role = 'SEH_DISCOVERED_DEPLOYMENT_INPUT'
        elif rel.startswith(COMPILER) and rel[len(COMPILER):] in RESEARCH_ROLES:
            role = RESEARCH_ROLES[rel[len(COMPILER):]]
        elif rel in proof_groups.get('reference_tests', []):
            role = 'REFERENCE_TEST_INPUT'
        elif rel in proof_groups.get('other_proof_or_fixture_inputs', []):
            role = 'PROOF_OR_FIXTURE_INPUT_REVIEW'
        elif rel in proof_groups.get('deployment_or_runtime_configuration', []):
            role = 'DEPLOYMENT_OR_RUNTIME_CONFIGURATION_REVIEW'
        else:
            role = 'SHARED_CAMPAIGN_INPUT_ROLE_UNRESOLVED'
        # Role is diagnostic only. In particular missing original pins and
        # later matching pins do not create historical coverage or exemptions.
        if prior_state in ('CHANGED', 'CONFLICTING_PINS', 'OUTSIDE_CURRENT_TRACKED_SCOPE') or late_state in ('CHANGED', 'CONFLICTING_PINS', 'OUTSIDE_CURRENT_TRACKED_SCOPE'):
            action = 'INVESTIGATE_PIN_DISCREPANCY'
        elif rel in gaps or prior_state == 'UNRECORDED':
            action = 'ADJUDICATE_COVERAGE'
        else:
            action = 'RECORDED_PIN_MATCH'
        rows.append(dict(path=rel, reported_gap=rel in gaps, current_sha256=now,
                         role=role, original_pin_status=prior_state, lineage_pin_status=late_state,
                         original_pins=orig, lineage_pins=late, action=action,
                         historical_emitted_input=rel in historical_source,
                         current_emitted_input=rel in current_source))
    return rows


def run(root, inventory, out):
    root = Path(root).resolve()
    out = p.report_path(root, out)
    out.mkdir(parents=True, exist_ok=False)
    dest = out / 'report.json'
    r = dict(schema='mc.native-distribution.fingerprint-audit.v1', status='RUNNING',
             admission='NOT_ATTEMPTED', production_promotion=False, publication=False,
             native_compilation_executed=False, link_executed=False, proof_gates_executed=False,
             verifier_modified=False, blockers=[])
    def save():
        atomic_write(dest, (json.dumps(r, indent=2, sort_keys=True)+'\n').encode('utf-8'))
    def observe(key, fn):
        try:
            return fn()
        except Exception as exc:
            r['blockers'].append({'check': key, **retained.reason(exc)})
            save()
            return None
    save()
    try:
        inv, ih = read_report(root, inventory)
        gaps = inventory_gaps(inv)
        r.update(inventory_sha256=ih, reported_gap_count=len(gaps), reported_gaps=sorted(gaps),
                 inventory_source_revision=inv['source_revision'], inventory_artifacts=inv['artifacts'])
        # The incumbent snapshot enforces the tracked and clean native scope.
        snapshot, targets = p.source_snapshot(root, details=True)
        r['current_snapshot'] = snapshot
        r['inventory_snapshot_matches'] = all(snapshot[k] == inv[k] for k in ('source_revision','input_sha256','input_count'))
        current = targets['stable-hub']
        toolchain = inv['toolchain']
        require(toolchain['image_id'] == IMAGE, 'Inventory not bound to selected certified image')
        from tools.python3_to_bend2 import coolify
        services = {'slh' if s.name == 'stable_hub' else s.name: set(s.modules)|set(s.required)|set(s.missing)
                    for s in coolify.discover(root) if s.name in ('stable_hub', 'seh')}
        r['discovery'] = {k: sorted(v) for k,v in services.items()}
        oldpins, sourcepins, newpins, current_source = {}, set(), {}, set()
        old = observe('original_receipts', lambda: original_pins(root))
        if old:
            oldpins, sourcepins, old_bend, native_path, native, r['original_receipts'] = old
        selected = observe('selected_receipts', lambda: selected_pins(root))
        if selected:
            newpins, r['selected_receipts'] = selected
        # Reuse the incumbent law and Docker validation; no exemption or
        # adoption is granted even if this returns a valid historical binary.
        slh = next(x for x in p.REGISTRY if x.name == 'stable-hub')
        def validate_original():
            coverage = {}
            binary, evidence = p.law_artifact(root, slh, root/LAW, IMAGE, coverage=coverage)
            require(fingerprint(binary) == BASELINE, 'Incumbent validator returned another ELF')
            docker = p.legacy_docker_receipt(root, slh, root/LAW, IMAGE)
            return {'status':'INCUMBENT_LAW_AND_DOCKER_VALIDATED', 'coverage':coverage,
                    'evidence':evidence, 'docker_sha256':docker}
        valid = observe('incumbent_original_validation', validate_original)
        if valid:
            r['incumbent_original_validation'] = valid
        # Persist the entire fingerprint table BEFORE any source-only emission.
        def update_rows():
            paths = set(gaps)|set(current)|set(oldpins)|set(newpins)|sourcepins|current_source
            groups = retained.classify_gaps(sorted(paths))
            r['rows'] = adjudicate(gaps, current, oldpins, newpins, sourcepins, current_source, services, groups)
            r['pin_evidence_availability'] = {'original': bool(old), 'selected_lineage': bool(selected)}
            for row in r['rows']:
                if not old:
                    row['original_pin_status'] = 'RECEIPT_UNAVAILABLE_OR_UNVERIFIED'
                if not selected:
                    row['lineage_pin_status'] = 'RECEIPT_UNAVAILABLE_OR_UNVERIFIED'
                if not old or not selected:
                    row['action'] = 'RESOLVE_RECEIPT_AVAILABILITY' if row['action'] != 'INVESTIGATE_PIN_DISCREPANCY' else row['action']
            missing = [x for x in r['rows'] if x['reported_gap']]
            r['gap_role_counts'] = dict(Counter(x['role'] for x in missing))
            r['gap_lineage_pin_counts'] = dict(Counter(x['lineage_pin_status'] for x in missing))
            r['pin_discrepancies'] = [x['path'] for x in r['rows'] if x['action']=='INVESTIGATE_PIN_DISCREPANCY']
            r['current_inputs_without_original_pin'] = ([x['path'] for x in r['rows'] if x['current_sha256'] and x['original_pin_status']=='UNRECORDED'] if old else None)
            save()
        update_rows()
        print('BIN06B1 FINGERPRINTS', len(r['rows']), 'REPORTED_GAPS', len(gaps), flush=True)
        print('BIN06B1 SOURCE_ONLY_EMISSION (no native compilation)', flush=True)
        emitted = observe('current_source_only_emission', lambda: retained.emit_current(root, 'stable-hub', out/'slh-emission'))
        if emitted:
            source, entry = emitted
            current_source.update(entry['source_sha256'])
            r['current_emission'] = {'sha256': fingerprint(source)[1], 'source_sha256': entry['source_sha256']}
            if old:
                cmp = observe('emitted_source_comparison', lambda: retained.compare_emission(source, old_bend, r['original_receipts']['bend_sha256']))
                if cmp:
                    r['emitted_source_comparison'] = cmp
                    if cmp['status'] == 'BYTE_IDENTICAL':
                        comp = observe('retained_component_recipes', lambda: retained.check_stable_hub_components(root, native_path, native, source, IMAGE))
                        if comp: r['retained_component_recipes'] = comp
                    else:
                        r['blockers'].append({'check':'emitted_source_comparison','reason':'Current emitted source differs; determine cause before admission.'})
            update_rows()
        # Do not turn incomplete observations into a passing equivalence result.
        require(p.source_snapshot(root, details=True) == (snapshot, targets), 'Source snapshot changed during audit')
        require(read_report(root, inventory)[1] == ih, 'Inventory changed during audit')
        r['status'] = 'BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS'
        r['next_action'] = 'REVIEW_REPORT_BEFORE_VERIFIER_CHANGE'
        r['scope'] = 'Diagnostic only; no source equivalence, qualification, admission or rebuild authorization implied by completion. SEH original release verification remains BIN06D.'
        return r
    except Exception as exc:
        r['status'] = 'BIN06B1_AUDIT_BLOCKED'
        r['blockers'].append({'check':'audit', **retained.reason(exc)})
        return r
    finally:
        save()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory-report', type=Path, default=INVENTORY)
    args = parser.parse_args(argv)
    out = ROOT/REPORTS/'native-distribution/fingerprint-audits'/('run-'+uuid.uuid4().hex)
    print('BIN06B1 REPORT', out/'report.json', flush=True)
    r = run(ROOT, args.inventory_report, out)
    keys = ('status','reported_gap_count','inventory_snapshot_matches','gap_role_counts','gap_lineage_pin_counts',
            'pin_discrepancies','emitted_source_comparison','retained_component_recipes','blockers','next_action')
    print(json.dumps({k:r[k] for k in keys if k in r}, indent=2), flush=True)
    return 0 if r['status']=='BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS' else 2


if __name__ == '__main__':
    raise SystemExit(main())
