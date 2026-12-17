"""Qualification of the resident dependency boundary, not a compiler denylist."""
from pathlib import Path

from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.service_dynamic_imports import prelink
from tools.python3_to_bend2.coolify import discover

ROOT = Path(__file__).resolve().parents[1]
ENTRY = 'main_computer/slh/organization_service.py'


def test_shared_market_contract_preserves_legacy_exports():
    from main_computer import stable_hub_worker_sessions as legacy
    from main_computer import worker_market_contract as shared
    from main_computer.slh import public_requests
    for name in ('StableHubWorkerSessionError', 'normalize_price',
                 'normalize_worker_market_profile', 'normalize_request_market_constraints',
                 'stable_partition_key_for_work'):
        assert getattr(legacy, name) is getattr(shared, name)
    assert public_requests.normalize_request_market_constraints is shared.normalize_request_market_constraints


def test_shared_process_registry_preserves_legacy_exports():
    from main_computer.slh import organization_process as controller
    from main_computer.slh import organization_process_state as resident
    assert controller.registered_process is resident.registered_process
    assert controller.read_record is resident.read_record
    assert controller._STOP_IDENTITY_TRACE is resident._STOP_IDENTITY_TRACE
    assert not hasattr(resident, 'stop_recorded_process')
    assert not hasattr(resident, '_force_stop_recorded_pid')


def test_actual_resident_linker_boundary():
    compiler = Compiler((ROOT / ENTRY).read_text(encoding='utf-8-sig'), ENTRY, project_root=ROOT)
    compiler.service_entry = True
    prelink(compiler)
    linked = set(compiler.modules)
    assert {'main_computer.worker_market_contract', 'main_computer.hub_multisession_client',
            'main_computer.slh.organization_process_state'} <= linked
    assert not linked.intersection({
        'main_computer.slh.organization_process',
        'main_computer.stable_hub_worker_sessions',
        'main_computer.hub_cli_live_session', 'main_computer.captain_cli',
        'main_computer.hub', 'main_computer.hub_http_runtime',
        'main_computer.hub_http_legacy_handler', 'main_computer.hub_plex_service',
    })
    # The independent build-source discovery should agree with the new imports.
    source = next(s for s in discover(ROOT) if s.name == 'slh')
    assert not source.missing
    assert {'main_computer/worker_market_contract.py', 'main_computer/hub_multisession_client.py',
            'main_computer/slh/organization_process_state.py'} <= set(source.modules)
