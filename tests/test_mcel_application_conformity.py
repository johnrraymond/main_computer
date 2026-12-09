"""MCA12G audit decision laws: missing evidence never means pass."""
import copy
from tools import mcel_application_conformity as audit, mcel_mount_inventory


def good(app='task-manager'):
    return dict(mount=dict(appId=app,status='mounted'),owner=app,presentation='applied',diagnostic='pass',marker=app,form=True,chrome=True,mouse=True,nativeReady=False)


def released():
    return dict(mount=None,owner=None,presentation=None,diagnostic=None,marker=None,form=False,chrome=False,mouse=False,nativeReady=False)


def test_operational_good_and_missing_exit():
    mounted=good()
    assert audit.deviations('task-manager','operational',mounted,copy.deepcopy(mounted),released())==[]
    assert audit.deviations('task-manager','operational',mounted,mounted,mounted)==['OPERATIONAL_OWNER_SURVIVES_EXIT','PRESENTATION_RESOURCES_SURVIVE_EXIT']
    assert audit.deviations('task-manager','operational',None,None,None)==['ROOT_MISSING']


def test_wrong_ownership_and_bfcache():
    mounted=good('wrong')
    assert audit.deviations('task-manager','operational',mounted,released(),released())==['OPERATIONAL_OWNER_MISSING_OR_WRONG','PRESENTATION_OWNER_MISSING_OR_WRONG','PERSISTED_EXIT_OWNERSHIP_NOT_PRESERVED']


def test_native_is_not_an_operational_mount():
    mounted=good('chat-console');mounted.update(mount=None,marker=None,nativeReady=True)
    assert audit.deviations('chat-console','native',mounted,mounted,released())==[]
    mounted['nativeReady']=False
    assert 'NATIVE_LAYOUT_NOT_READY' in audit.deviations('chat-console','native',mounted,mounted,released())


def test_all_semantic_registry_members_are_enrolled():
    inventory=mcel_mount_inventory.inventory(audit.ROOT)
    assert not inventory['errors']
    assert not audit.adapter_problems(inventory)
    inventory['applications'].append(dict(appId='unmapped',classification='semantic'))
    assert audit.adapter_problems(inventory)==['Missing adapter: unmapped']


def test_static_only_report_never_certifies_runtime(tmp_path,monkeypatch):
    inv=mcel_mount_inventory.inventory(audit.ROOT)
    monkeypatch.setattr(audit.mcel_mount_inventory,'inventory',lambda repo:inv)
    report=audit.run(tmp_path,True)
    assert report['status']=='STATIC_ONLY_NO_RUNTIME_CERTIFICATION'
    assert len(report['applications'])==len(inv['applications'])
    assert all(row['evidence'] is None for row in report['applications'])
    assert len(list(tmp_path.glob('runtime/reports/mcel_application_conformity/*/report.json')))==1
