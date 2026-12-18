import argparse
import json
import subprocess
from unittest.mock import patch

from PIL import Image
import pytest
from tools import bc03_janus_blender as c


def evidence(mode):
    linked = mode != 'baseline'
    return dict(mode=mode, device='CPU', seed=42, resolution=64, samples=8, threads=2,
        mesh_count=5, dither_intensity=0.0, geometry_components={n:{'vertices':'a'*64} for n in ('core','ground','rib-0','rib-1','rib-2')}, geometry_sha256='a'*64, camera_transform=[[1,0],[0,1]],
        light_location=[3,4,5] if mode=='relight' else [-3,-4,5], cleanup='PASS',
        pixel_sha256={'baseline':'b','reference':'c','repeat':'c','relight':'d'}[mode]*64,
        materials={key:dict(input_sha256=sha, linked=linked, packed=linked,
            **({'packed_sha256':sha} if linked else {})) for key,sha in manifest().items()})


def manifest():
    return {'shell':'a'*64,'rib':'b'*64}


def test_acceptance_and_independent_mutations():
    rows={m:evidence(m) for m in c.MODES}
    assert all(c.verify(rows).values())
    for mode,key,value,check in [
        ('repeat','geometry_sha256','z','geometry_unchanged'),
        ('repeat','camera_transform',[],'camera_unchanged'),
        ('baseline','pixel_sha256','c'*64,'material_changes_pixels'),
        ('repeat','pixel_sha256','x','repeat_pixel_exact'),
        ('baseline','light_location',[],'reference_light_unchanged'),
        ('relight','pixel_sha256','c'*64,'relight_changes_pixels'),
        ('relight','light_location',[-3,-4,5],'relight_changes_light'),
        ('relight','materials',{},'same_material_assets'),
        ('relight','cleanup','FAIL','cleanup')]:
        rows={m:evidence(m) for m in c.MODES}
        rows[mode][key]=value
        assert not c.verify(rows)[check]


def test_actual_pixel_digest_and_validation(tmp_path):
    args=argparse.Namespace(resolution=64,samples=8,threads=2)
    im=Image.new('RGB',(64,64),'black'); im.paste('orange',(16,16,48,48))
    im.save(tmp_path/'frame.png')
    (tmp_path/'scene.blend').write_bytes(b'x'*200)
    ev=evidence('reference')
    (tmp_path/'evidence.json').write_text(json.dumps(ev))
    r=c.read_frame(tmp_path,'reference',args,manifest())
    assert r['pixel_sha256']==c.pixel_digest(im)
    assert r['pixel_sha256']!=ev['pixel_sha256']
    ev['materials']['rib']['packed_sha256']='wrong'
    (tmp_path/'evidence.json').write_text(json.dumps(ev))
    with pytest.raises(RuntimeError,match='material binding'):
        c.read_frame(tmp_path,'reference',args,manifest())


def test_black_and_dimension_rejection(tmp_path):
    p=tmp_path/'frame.png'
    Image.new('RGB',(64,64),'black').save(p)
    with pytest.raises(RuntimeError,match='blank'):
        c.open_image(p,64)
    with pytest.raises(RuntimeError,match='dimensions'):
        c.open_image(p,384)


def test_container_copy_isolation_and_cleanup(tmp_path):
    calls=[]
    def docker(args,**kwargs):
        calls.append(args)
        if args[0]=='start':
            raise subprocess.TimeoutExpired(args,1)
        return subprocess.CompletedProcess(args,0,'','')
    args=argparse.Namespace(memory='4096m',threads=2,resolution=64,samples=8,timeout=1)
    assets=tmp_path/'assets';assets.mkdir();row={}
    with patch.object(c.blender,'run_docker',side_effect=docker):
        with pytest.raises(subprocess.TimeoutExpired):
            c.render('sha256:abc','reference',tmp_path/'ref',assets,args,manifest(),row)
    assert calls[0][calls[0].index('--network')+1]=='none'
    assert '--mount' not in calls[0] and '-v' not in calls[0]
    assert calls[1]==['cp',str(assets),row['container_name']+':/tmp/bc03c-input']
    assert calls[-1]==['rm','-f',row['container_name']]
    assert row['cleanup']=='PASS'
    assert (tmp_path/'ref'/'docker.log').is_file()


def test_fixture_compiles_and_inspection_is_blind():
    compile(c.FIXTURE.read_text(encoding='utf-8'),str(c.FIXTURE),'exec')
    assert not any(prompt in c.INSPECTION for prompt in c.PROMPTS.values())
    assert 'amber' not in c.INSPECTION and 'blue' not in c.INSPECTION


def test_explicit_meshes_have_stable_indices_and_closed_surface():
    from tools import bc03_janus_blender_scene as scene
    from collections import Counter
    import numpy as np
    for fn,nv,nf,closed in [(scene.sphere_mesh,1986,2048,True),(scene.torus_mesh,1600,1600,True),(scene.plane_mesh,4,1,False)]:
        v,f,uv=fn()
        assert (len(v),len(f))==(nv,nf)
        assert scene.json_digest(fn())==scene.json_digest(fn())
        assert len(f)==len(uv)
        edges=Counter()
        volume=0.
        for face,coords in zip(f,uv):
            assert len(face)==len(coords)==len(set(face))
            assert all(0<=i<len(v) for i in face)
            assert all(0<=x<=1 for pair in coords for x in pair)
            for i,j in zip(face,face[1:]+face[:1]): edges[tuple(sorted((i,j)))]+=1
            a=np.array(v[face[0]])
            for j,k in zip(face[1:],face[2:]):
                b,d=np.array(v[j]),np.array(v[k])
                assert np.linalg.norm(np.cross(b-a,d-a))>0
                volume+=np.dot(a,np.cross(b,d))/6
        if closed:
            assert set(edges.values())=={2}
            assert volume>0


def test_pixel_difference_is_measured_not_waived(tmp_path):
    a=Image.new('RGB',(64,64),'black');a.paste('orange',(16,16,48,48));b=a.copy()
    p,q=tmp_path/'a.png',tmp_path/'b.png';a.save(p);b.putpixel((0,0),(1,0,0));b.save(q)
    assert c.compare_pixels(p,p)['changed_pixels']==0
    d=c.compare_pixels(p,q)
    assert d['changed_pixels']==1 and d['max_channel_delta']==1
    rows={m:evidence(m) for m in c.MODES};rows['repeat']['pixel_sha256']=c.pixel_digest(b);rows['reference']['pixel_sha256']=c.pixel_digest(a)
    assert c.verify(rows)['repeat_pixel_exact'] is False


def test_reuse_checks_texture_hash_and_seed(tmp_path):
    src=tmp_path/'previous';assets=src/'assets';assets.mkdir(parents=True)
    dest=tmp_path/'new';dest.mkdir()
    textures={}
    for i,(key,prompt) in enumerate(c.PROMPTS.items()):
        im=Image.new('RGB',(384,384),'black');im.paste(('orange','blue')[i],(30,30,300,300));p=assets/(key+'.png');im.save(p)
        textures[key]=dict(prompt=prompt,seed=42+i,sha256=c.blender.sha(p),seconds=5)
    (src/'report.json').write_text(json.dumps(dict(schema='mc.bc03c.janus_blender.v1',textures=textures,janus={'revision':'a'*40})))
    args=argparse.Namespace(revision=None,seed=42);report={'textures':{}}
    m=c.reuse_textures(src,dest,args,report)
    assert args.revision=='a'*40 and all(report['textures'][k]['reused'] for k in m)
    assert all(c.blender.sha(dest/(k+'.png'))==m[k] for k in m)
    args.seed=7
    with pytest.raises(RuntimeError,match='seed'):
        c.reuse_textures(src,dest,args,{'textures':{}})
    args.seed=42;(assets/'shell.png').write_bytes(b'corrupt')
    with pytest.raises(RuntimeError,match='hash'):
        c.reuse_textures(src,dest,args,{'textures':{}})
