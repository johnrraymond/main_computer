"""Native service identities must never stand in for one another."""
from dataclasses import replace
import json
from pathlib import Path
import pytest
from main_computer.revision_service import official_binaries as o, native_preparation as p
from main_computer.revision_service import RevisionError
from main_computer.revision_service.binaries import sha,raw_manifest
from main_computer.revision_service.native_retained_audit import emit_current
from tools.native_managed import run
from test_revision_official_binaries import Remote


def test_three_distinct_entries():
    assert o.SERVICE_ENTRIES=={'slh':'main_computer/slh/organization_service.py','stable-hub':'main_computer/stable_hub.py','seh':'main_computer/seh/relay.py'}
    assert set(o.NAMES)=={'seh','stable-hub'} and o.UNIMPLEMENTED==('slh',)
    assert {n.name:n.entry for n in p.REGISTRY}=={n:o.SERVICE_ENTRIES[n] for n in o.NAMES}
    hub=next(n for n in p.REGISTRY if n.name=='stable-hub')
    with pytest.raises(RevisionError):p.require_native_target(replace(hub,name='slh'))
    with pytest.raises(RevisionError):p.require_native_target(replace(hub,entry=o.SERVICE_ENTRIES['slh']))
    with pytest.raises(RuntimeError,match='No managed native lane'):run.expected_gates('slh')
    assert all(n.startswith('STABLE_HUB_') for n in run.expected_gates('stable-hub'))


def test_local_slh_cannot_fall_through_to_other_emitter(tmp_path):
    with pytest.raises(ValueError,match='No native source-emission adapter'):emit_current(tmp_path,'slh',tmp_path/'out')


def test_old_misnamed_manifest_refused(tmp_path):
    remote=Remote();remote.release(2);m=json.loads(remote.objects[remote.tag,'manifest.json'])
    m['schema']='mc.revision.official-binaries.v2';m['artifacts']['slh']=m['artifacts'].pop('stable-hub')
    remote.objects[remote.tag,'manifest.json']=raw_manifest(m)
    receiver=o.OfficialBinaries(tmp_path,remote)
    with pytest.raises(RevisionError):receiver.pull_latest()
    assert not receiver.status()['active']


def test_wrong_entry_refused_even_with_valid_manifest_bytes():
    remote=Remote();remote.release(3);m=json.loads(remote.objects[remote.tag,'manifest.json'])
    m['artifacts']['stable-hub']['entry']=o.SERVICE_ENTRIES['slh']
    with pytest.raises(RevisionError):o.manifest(raw_manifest(m))


def test_cross_service_evidence_refused_even_with_matching_checksum(tmp_path):
    remote=Remote();remote.release(3);tag=remote.tag;m=json.loads(remote.objects[tag,'manifest.json'])
    evidence=remote.objects[tag,'seh-verification.json'];remote.objects[tag,'stable-hub-verification.json']=evidence
    m['artifacts']['stable-hub'].update(evidence_sha256=sha(evidence),evidence_size=len(evidence))
    remote.objects[tag,'manifest.json']=raw_manifest(m)
    receiver=o.OfficialBinaries(tmp_path,remote)
    with pytest.raises(RevisionError,match='exact service entry'):receiver.pull_latest()
    assert not receiver.status()['active']
