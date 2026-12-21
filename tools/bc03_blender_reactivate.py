"""Reactivate the incumbent BC01H Blender image; render independent CPU smoke frames."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).with_name('bc03_blender_scene_fixture.py')
REPOSITORY = 'mc-bc01d-sdk-blender'
HISTORICAL = REPOSITORY + ':e85afc3a270dd1bc'
MODES = ('reference', 'repeat', 'relight')


def run_docker(args, *, timeout=60, check=True):
    p = subprocess.run(['docker', *args], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f'docker {args[0]} exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
    return p


def inspect_image(ref):
    p = run_docker(['image', 'inspect', ref], check=False)
    if p.returncode:
        if 'no such image' in p.stderr.lower() or 'no such object' in p.stderr.lower():
            return None
        raise RuntimeError(p.stderr.strip() or 'image inspection failed')
    return json.loads(p.stdout)[0]


ARCHIVE = ROOT/'runtime'/'docker-images'/'bc03-blender-sdk.tar'

def save_archive(tag):
    try:
        if ARCHIVE.is_file():
            side=ARCHIVE.with_suffix('.json')
            if side.is_file() and json.loads(side.read_text(encoding='utf-8')).get('tag')==tag: return
        ARCHIVE.parent.mkdir(parents=True,exist_ok=True)
        print('BC03B SAVE',tag,ARCHIVE,flush=True)
        run_docker(['save','-o',str(ARCHIVE),tag],timeout=3600)
        ARCHIVE.with_suffix('.json').write_text(json.dumps({'tag':tag,'bytes':ARCHIVE.stat().st_size}),encoding='utf-8')
    except Exception as e: print('BC03B SAVE FAIL',e,flush=True)

def load_archive():
    if not ARCHIVE.is_file(): return None,None
    try:
        print('BC03B LOAD',ARCHIVE,flush=True)
        run_docker(['load','-i',str(ARCHIVE)],timeout=3600)
    except Exception as e:
        print('BC03B LOAD FAIL',e,flush=True); return None,None
    tag=None
    side=ARCHIVE.with_suffix('.json')
    if side.is_file():
        try: tag=json.loads(side.read_text(encoding='utf-8')).get('tag')
        except Exception: pass
    if tag and inspect_image(tag): return tag,inspect_image(tag)
    return None,None


def choose_image(explicit=None):
    if explicit:
        image = inspect_image(explicit)
        if image is None:
            raise RuntimeError('requested local Blender image missing: '+explicit)
        return explicit, image
    image = inspect_image(HISTORICAL)
    if image:
        return HISTORICAL, image
    tags = run_docker(['image','ls','--filter','reference='+REPOSITORY+':*',
                       '--format','{{.Repository}}:{{.Tag}}']).stdout.splitlines()
    tags = sorted(set(t.strip() for t in tags if t.strip() and not t.endswith(':<none>')))
    if len(tags) > 1:
        raise RuntimeError('multiple incumbent images; select --image from '+', '.join(tags))
    if tags:
        return tags[0], inspect_image(tags[0])
    if ARCHIVE.is_file(): return load_archive()
    return None, None


def acquire_image(report):
    # Delegate the rebuild to the exact existing qualification SDK recipe and guards.
    from tools import backend_completeness_bc01d as incumbent
    from tools import backend_completeness as bc
    evidence = {'images': {}}
    lab = incumbent.Lab(evidence, True, 20, 4)
    lab.disk()
    # The historical disk guard uses this small probe image, which may itself have been pruned.
    if inspect_image(bc.PROBE_IMAGE) is None:
        print('BC03B ACQUIRE disk probe', bc.PROBE_IMAGE, flush=True)
        run_docker(['pull', bc.PROBE_IMAGE], timeout=600)
    print('BC03B ACQUIRE incumbent Blender SDK', flush=True)
    try:
        image_id = lab.sdk('blender')
    finally:
        report['incumbent_acquisition'] = evidence
        if lab.probe_failure:
            report['incumbent_acquisition']['diagnostic'] = lab.probe_failure
    image = inspect_image(image_id); tag=evidence['images']['sdk-blender']['tag']; save_archive(tag)
    return tag, image


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_frame(folder, mode, resolution, samples, threads):
    frame = folder/'frame.png'
    with frame.open('rb') as f:
        head = f.read(24)
    if len(head) != 24 or head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR' or struct.unpack('>II',head[16:24]) != (resolution,resolution):
        raise RuntimeError('invalid PNG header/dimensions')
    data = json.loads((folder/'evidence.json').read_text(encoding='utf-8'))
    expected = dict(mode=mode,device='CPU',seed=42,resolution=resolution,samples=samples,threads=threads,mesh_count=5)
    if any(data.get(k)!=v for k,v in expected.items()):
        raise RuntimeError('renderer evidence mismatch')
    for k in ('geometry_sha256','pixel_sha256'):
        if not isinstance(data.get(k),str) or len(data[k])!=64 or any(c not in '0123456789abcdef' for c in data[k]):
            raise RuntimeError('invalid '+k)
    if not (.01 < data['pixel_std'] <= 1 and .05 < data['pixel_max'] <= 1.01):
        raise RuntimeError('blank/invalid frame')
    data['png_sha256'] = sha(frame)
    if mode=='reference':
        blend = folder/'scene.blend'
        if not blend.is_file() or blend.stat().st_size < 100:
            raise RuntimeError('missing Blender scene')
        data['blend_sha256'] = sha(blend)
    return data


def render(image_id, mode, folder, args, row):
    folder.mkdir()
    name = 'mc-bc03b-'+uuid.uuid4().hex[:20]
    row['container_name'] = name
    cmd = ['create','--name',name,'--label','mc.bc03b=true','--network','none',
           '--pull','never','--memory',args.memory,'--cpus',str(args.threads),
           '--pids-limit','256','--cap-drop','ALL','--security-opt','no-new-privileges',
           '--entrypoint','python']
    for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
        cmd += ['-e',var+'='+str(args.threads)]
    cmd += [image_id,'-u','-c',FIXTURE.read_text(encoding='utf-8'),mode,
            str(args.resolution),str(args.samples),str(args.threads)]
    created = False
    try:
        run_docker(cmd)
        created = True
        print('BC03B RENDER START', mode, flush=True)
        start = time.monotonic()
        p = run_docker(['start','-a',name],timeout=args.timeout,check=False)
        (folder/'docker.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
        state = json.loads(run_docker(['inspect','--format','{{json .State}}',name]).stdout)
        row['state'] = state
        row['elapsed_s'] = round(time.monotonic()-start,3)
        if p.returncode or state['ExitCode'] or state['Running'] or p.stdout.splitlines().count('BC03B_RENDER_COMPLETE') != 1:
            raise RuntimeError('render failed; inspect '+str(folder/'docker.log'))
        for file in ['frame.png','evidence.json'] + (['scene.blend'] if mode=='reference' else []):
            run_docker(['cp',name+':/tmp/bc03b/'+file,str(folder/file)],timeout=120)
        row.update(read_frame(folder,mode,args.resolution,args.samples,args.threads))
    finally:
        # Also attempt cleanup after create timeout; name is unique and no shared resources are removed.
        p = run_docker(['rm','-f',name],check=False)
        row['cleanup'] = 'PASS' if p.returncode==0 or (not created and 'no such container' in p.stderr.lower()) else 'FAIL'
        if row['cleanup'] != 'PASS':
            raise RuntimeError('container cleanup failed: '+name+' '+p.stderr.strip())


def verify(rows):
    a,b,c = (rows[x] for x in MODES)
    return {'geometry_unchanged': a['geometry_sha256']==b['geometry_sha256']==c['geometry_sha256'],
            'repeat_pixel_exact': a['pixel_sha256']==b['pixel_sha256'],
            'repeat_light_unchanged': a['light_location']==b['light_location'],
            'relight_changes_pixels': a['pixel_sha256']!=c['pixel_sha256'],
            'relight_changes_light': a['light_location']!=c['light_location'],
            'cleanup': all(x['cleanup']=='PASS' for x in (a,b,c))}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',help='Explicit existing local image tag or ID')
    p.add_argument('--pull',action='store_true',help='Authorize incumbent SDK acquisition only if missing')
    p.add_argument('--resolution',type=int,default=256)
    p.add_argument('--samples',type=int,default=32)
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--memory',default='4096m')
    p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    if not (64<=a.resolution<=1024 and 1<=a.samples<=256 and 1<=a.threads<=8 and a.timeout>0):
        p.error('bounded resolution 64–1024, samples 1–256, threads 1–8, positive timeout required')
    rid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    folder=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03B'/rid
    folder.mkdir(parents=True)
    report={'schema':'mc.bc03b.blender.v1','status':'INCOMPLETE','production_admitted':False,
            'scope':'local incumbent CPU rendering smoke','fixture_sha256':sha(FIXTURE),'rows':{},'checks':{}}
    path=folder/'report.json'
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2),encoding='utf-8'); tmp.replace(path)
    print('BC03B REPORT',path,flush=True); save()
    try:
        run_docker(['info','--format','{{.OSType}}'])
        tag,image=choose_image(a.image)
        if image is None:
            if not a.pull:
                raise RuntimeError('incumbent image missing; rerun with --pull to authorize acquisition')
            tag,image=acquire_image(report)
        if image['Os']!='linux':
            raise RuntimeError('Linux Blender image required')
        report['image']={'tag':tag,'id':image['Id'],'bytes':image['Size']}
        save()
        print('BC03B IMAGE',tag,image['Id'],flush=True)
        for mode in MODES:
            row=report['rows'][mode]={'status':'RUNNING'}; save()
            try:
                render(image['Id'],mode,folder/mode,a,row)
            except Exception:
                row['status']='FAIL'; raise
            row['status']='PASS'; save()
            print('BC03B',mode,'PASS',row['elapsed_s'],'s',flush=True)
        report['checks']=verify(report['rows'])
        report['status']='PASS' if all(report['checks'].values()) else 'FAIL'
    except Exception as e:
        report['error']=repr(e); report['status']='INCOMPLETE'
        print('BC03B ERROR',repr(e),file=sys.stderr,flush=True)
    finally:
        save()
    print('BC03B',report['status'],path,flush=True)
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
