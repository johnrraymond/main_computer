import json
import zipfile
from pathlib import Path

import pytest
from main_computer import gofer_service as g
from tools import mcel_email_cm05a_source_audit as a


def test_only_inspects_exact_base_image(monkeypatch):
    calls = []
    def docker(*args, **kwargs):
        calls.append((args, kwargs))
        return json.dumps([{'Config': {'Labels': {'org.opencontainers.image.revision': 'a'*40}}}])
    monkeypatch.setattr(g, 'docker', docker)
    assert a.pinned_revision() == 'a'*40
    assert calls == [(('image', 'inspect', g.IMAGE), {'allow_missing': True})]


@pytest.mark.parametrize('raw,code', [(None,'CM05A_PINNED_BASE_IMAGE_NOT_LOCAL'),
    (json.dumps([{'Config': {'Labels': {}}}]), 'CM05A_PINNED_SOURCE_REVISION_UNAVAILABLE'),
    (json.dumps([{'Config': {'Labels': {'org.opencontainers.image.revision': 'master'}}}]), 'CM05A_PINNED_SOURCE_REVISION_UNAVAILABLE')])
def test_no_unpinned_fallback(monkeypatch, raw, code):
    monkeypatch.setattr(g, 'docker', lambda *args, **kwargs: raw)
    with pytest.raises(g.GoferError, match=code):
        a.pinned_revision()


def test_route_scan_does_not_certify_mutation(tmp_path):
    p = tmp_path / 'source.zip'
    with zipfile.ZipFile(p,'w') as z:
        z.writestr('internal/handler/handler.go', 'mux.HandleFunc("POST /api/accounts/{id}/edit", h.handleUpdateAccount)\n')
        z.writestr('internal/config/accounts.go', 'func UpdateAccount() {}\n')
    result = a.scan(p)
    assert result['routes']['update'] == [{'path':'internal/handler/handler.go','line':1}]
    assert not result['routes']['test_changes']
    assert len(result['symbol_locations']) == 2
    assert not result['native_mutation_certified']


def test_revision_mismatch_blocks_export(monkeypatch,tmp_path):
    monkeypatch.setattr(a,'pinned_revision',lambda:'a'*40)
    calls=[]
    def git(source,*args,**kwargs):
        calls.append(args)
        return b'b'*40 if args[0]=='rev-parse' else b''
    monkeypatch.setattr(a,'git',git)
    assert a.audit(tmp_path)==2
    assert not any(x[0]=='archive' for x in calls)
    report=json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert report['error']=='CM05A_PINNED_SOURCE_MISMATCH'


def test_exact_export_report(monkeypatch,tmp_path):
    monkeypatch.setattr(a,'pinned_revision',lambda:'a'*40)
    calls=[]
    def git(source,*args,**kwargs):
        calls.append(args)
        if args[0]=='rev-parse': return b'a'*40
        if args[0]=='archive':
            output=Path(next(x.split('=',1)[1] for x in args if x.startswith('--output=')))
            with zipfile.ZipFile(output,'w') as z:
                z.writestr('internal/handler/handler.go','mux.HandleFunc("POST /api/accounts/{id}/edit", h.handleUpdateAccount)')
        return b''
    monkeypatch.setattr(a,'git',git)
    assert a.audit(tmp_path)==0
    report=json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert report['status']=='SOURCE_EXPORTED_REVIEW_REQUIRED'
    assert not report['native_mutation_certified']
    assert report['live_mutations'] is False
    assert ('fetch','--depth=1',a.UPSTREAM,'a'*40) in calls
    assert len(report['source_sha256'])==64
