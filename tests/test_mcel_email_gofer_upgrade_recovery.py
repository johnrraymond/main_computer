"""Recovery of an image-store reference lost while its container still exists."""
import json
from contextlib import nullcontext
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t

OLD='sha256:'+'a'*64
NEW='sha256:'+'b'*64
REC={'installation':'x','image':OLD,'port':18090}


def container():
    return {'Image':OLD,'Config':{'Image':OLD,'Labels':{g.LABEL:'x','com.main-computer.gofer.base':g.IMAGE,'com.main-computer.gofer.atomic-sdk':'1.2.3'},'Env':[]},'State':{'Running':True}}


def test_missing_image_recovers_labels_from_exact_container(monkeypatch):
    monkeypatch.setattr(g,'docker',lambda *a,**k:None)
    assert t.previous_image_labels(REC,container())['com.main-computer.gofer.atomic-sdk']=='1.2.3'


@pytest.mark.parametrize('change', ['id','reference','installation','base'])
def test_missing_image_rejects_unverified_provenance(monkeypatch,change):
    monkeypatch.setattr(g,'docker',lambda *a,**k:None)
    obj=container()
    if change=='id': obj['Image']=NEW
    if change=='reference': obj['Config']['Image']=NEW
    if change=='installation': obj['Config']['Labels'][g.LABEL]='other'
    if change=='base': obj['Config']['Labels']['com.main-computer.gofer.base']='unrelated'
    with pytest.raises(g.GoferError,match='PROVENANCE_UNVERIFIED'):
        t.previous_image_labels(REC,obj)


def test_engine_failure_never_uses_container_fallback(monkeypatch):
    def fail(*a,**k): raise g.GoferError('GOFER_DOCKER_UNAVAILABLE')
    monkeypatch.setattr(g,'docker',fail)
    with pytest.raises(g.GoferError,match='GOFER_DOCKER_UNAVAILABLE'):
        t.previous_image_labels(REC,container())


def test_upgrade_missing_old_image_backups_before_activation(monkeypatch,tmp_path):
    calls=[]
    path=tmp_path/'service.json'
    monkeypatch.setattr(g,'_lifecycle_lock',lambda root:nullcontext())
    monkeypatch.setattr(g,'state',lambda root:(path,REC))
    monkeypatch.setattr(g,'inspect',lambda record:container())
    monkeypatch.setattr(t,'require_local_image',lambda r:calls.append('verify-candidate'))
    monkeypatch.setattr(t,'pinned_base_image',lambda:calls.append('base-ready'))
    monkeypatch.setattr(t,'retain_image',lambda *a:calls.append('retain'))
    monkeypatch.setattr(g,'_stop',lambda root:calls.append('stop'))
    monkeypatch.setattr(g,'_start',lambda root:calls.append('start'))
    monkeypatch.setattr(t,'_replace_private',lambda p,b:(calls.append('write'),p.write_bytes(b)))
    def docker(*a,**k):
        calls.append(a)
        return None if a[1]=='inspect' else ''
    monkeypatch.setattr(g,'docker',docker)
    t.activate(tmp_path,NEW)
    assert json.loads(path.read_text())['image']==NEW
    copy=next(a for a in calls if isinstance(a,tuple) and a[0]=='run')
    assert 'type=volume,source=mc-gofer-x-data,target=/data,readonly' in copy
    assert calls.index('retain')<calls.index('stop')<calls.index(copy)<calls.index('write')<calls.index('start')
    assert not any(isinstance(a,tuple) and a[0] in ('rm','rmi') for a in calls)


def test_retained_tag_is_generation_specific(monkeypatch,tmp_path):
    calls=[]
    def docker(*a,**k):
        calls.append(a)
        return json.dumps([{'Id':NEW}]) if a[1]=='inspect' else ''
    monkeypatch.setattr(g,'docker',docker)
    t.retain_image(tmp_path,NEW)
    assert calls[0]==('image','tag',NEW,'mc-gofer-atomic-'+g.installation(tmp_path)+':'+NEW[7:])
    assert calls[1]==('image','inspect',calls[0][3])
