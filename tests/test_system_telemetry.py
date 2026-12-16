import threading
import time
from unittest.mock import Mock

from main_computer.system_telemetry import SystemTelemetry
from main_computer.task_manager import TaskManagerService


def wait_for(predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    assert predicate()


def test_cold_read_is_nonblocking_and_collection_is_single_owner():
    entered, release = threading.Event(), threading.Event()
    def collect():
        entered.set()
        assert release.wait(2)
        return [1]
    producer = Mock(side_effect=collect)
    cache = SystemTelemetry({'processes': (60, producer)})
    try:
        cache.start()
        cache.start()
        assert entered.wait(1)
        for _ in range(20):
            values, meta = cache.read()
            assert values['processes'] is None
            assert meta['processes']['status'] == 'pending'
        assert producer.call_count == 1
        release.set()
        wait_for(lambda: cache.read()[0]['processes'] == [1])
        assert cache.read()[1]['processes']['status'] == 'current'
    finally:
        release.set()
        cache.stop()


def test_failure_keeps_previous_observation_and_timestamp():
    producer = Mock(side_effect=[['last good'], RuntimeError('failure')])
    cache = SystemTelemetry({'gpu': (.1, producer)})
    try:
        cache.start()
        wait_for(lambda: cache.read()[0]['gpu'] is not None)
        at = cache.read()[1]['gpu']['collected_at']
        wait_for(lambda: cache.read()[1]['gpu']['status'] == 'stale')
        values, meta = cache.read()
        assert values['gpu'] == ['last good']
        assert meta['gpu']['collected_at'] == at
        assert meta['gpu']['error'] is not None
    finally:
        cache.stop()


def test_task_manager_filters_complete_inventory_without_collecting_on_read(tmp_path):
    service = TaskManagerService(tmp_path)
    def inventory(**kwargs):
        assert kwargs['include_all'] and kwargs['limit'] > 100
        kwargs['diagnostic'].update(status='ok', sourceKind='test')
        return [{'pid': i, 'name': 'python' if i == 150 else 'other',
                 'cmdline': '', 'is_main_computer': False} for i in range(1, 151)]
    service._process_rows = Mock(side_effect=inventory)
    service._connection_rows = Mock(return_value=[])
    service._cpu_summary = Mock(return_value={'available': True, 'overall_percent': 12})
    service._gpu_summary = Mock(return_value={'available': True, 'overall_percent': 5})
    service._server_summary = Mock(return_value={'running': True})
    try:
        service.start_telemetry()
        wait_for(lambda: all(v['status'] == 'current' for v in service.telemetry.read()[1].values()))
        for _ in range(20):
            snap = service.snapshot(query='python', include_all=True, process_diagnostics=True)
            assert [r['pid'] for r in snap['processes']] == [150]
            assert snap['freshness']['processes']['age_seconds'] >= 0
            assert snap['hardware']['cpu']['overall_percent'] == 12
            assert snap['_mcel_task_process_producer']['status'] == 'ok'
        assert service._process_rows.call_count == 1
        assert service._connection_rows.call_count == 1
        assert service._cpu_summary.call_count == 1
        assert service._gpu_summary.call_count == 1
    finally:
        service.stop_telemetry()
