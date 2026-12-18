import argparse
import json
import struct
import subprocess
from pathlib import Path
from unittest.mock import patch
import pytest
from tools import bc03_blender_reactivate as b


def test_incumbent_reuse():
    image={'Id':'sha256:abc'}
    with patch.object(b,'inspect_image',return_value=image) as inspect, patch.object(b,'run_docker') as docker:
        assert b.choose_image()==(b.HISTORICAL,image)
        inspect.assert_called_once_with(b.HISTORICAL)
        docker.assert_not_called()


def test_alternate_single_local_image():
    tag=b.REPOSITORY+':new'
    image={'Id':'sha256:abc'}
    with patch.object(b,'inspect_image',side_effect=[None,image]), patch.object(b,'run_docker',return_value=subprocess.CompletedProcess([],0,tag+'\n','')):
        assert b.choose_image()==(tag,image)


def test_ambiguous_images_block():
    with patch.object(b,'inspect_image',return_value=None), patch.object(b,'run_docker',return_value=subprocess.CompletedProcess([],0,b.REPOSITORY+':one\n'+b.REPOSITORY+':two\n','')):
        with pytest.raises(RuntimeError,match='multiple'):
            b.choose_image()


def fake_evidence(mode):
    return dict(mode=mode,device='CPU',seed=42,resolution=256,samples=32,threads=2,mesh_count=5,
        geometry_sha256='a'*64,pixel_sha256=('c' if mode=='relight' else 'b')*64,
        pixel_std=.1,pixel_max=.9,light_location=[3,4,5] if mode=='relight' else [-3,-4,5],cleanup='PASS')


def test_acceptance_detects_false_replay_and_false_relight():
    rows={m:fake_evidence(m) for m in b.MODES}
    assert all(b.verify(rows).values())
    rows['repeat']['pixel_sha256']='d'*64
    assert not b.verify(rows)['repeat_pixel_exact']
    rows['relight']['pixel_sha256']=rows['reference']['pixel_sha256']
    assert not b.verify(rows)['relight_changes_pixels']
    rows['relight']['geometry_sha256']='e'*64
    assert not b.verify(rows)['geometry_unchanged']
    rows['relight']['cleanup']='FAIL'
    assert not b.verify(rows)['cleanup']


def test_frame_validation(tmp_path):
    # Synthetic header and evidence test only, not a Blender rendering qualification.
    (tmp_path/'frame.png').write_bytes(b'\x89PNG\r\n\x1a\n'+struct.pack('>I',13)+b'IHDR'+struct.pack('>II',256,256))
    evidence=fake_evidence('reference')
    (tmp_path/'evidence.json').write_text(json.dumps(evidence))
    (tmp_path/'scene.blend').write_bytes(b'x'*200)
    assert len(b.read_frame(tmp_path,'reference',256,32,2)['png_sha256'])==64
    evidence['pixel_std']=0
    (tmp_path/'evidence.json').write_text(json.dumps(evidence))
    with pytest.raises(RuntimeError,match='blank'):
        b.read_frame(tmp_path,'reference',256,32,2)


def test_container_isolated_and_removed_on_error(tmp_path):
    calls=[]
    def docker(args,**kw):
        calls.append(args)
        if args[0]=='start':
            raise subprocess.TimeoutExpired(args, 1)
        return subprocess.CompletedProcess(args,0,'','')
    args=argparse.Namespace(memory='4096m',threads=2,resolution=256,samples=32,timeout=1)
    row={}
    with patch.object(b,'run_docker',side_effect=docker):
        with pytest.raises(subprocess.TimeoutExpired):
            b.render('sha256:abc','reference',tmp_path/'render',args,row)
    assert calls[0][0]=='create'
    assert calls[0][calls[0].index('--network')+1]=='none'
    assert '--mount' not in calls[0] and '-v' not in calls[0]
    assert calls[-1]==['rm','-f',row['container_name']]
    assert row['cleanup']=='PASS'


def test_fixture_compiles():
    compile(b.FIXTURE.read_text(encoding='utf-8'), str(b.FIXTURE), 'exec')
