"""BC03D model discovery, scene compilation, and independent Blender replay."""
from __future__ import annotations
import argparse
import json
from datetime import datetime,timezone
from pathlib import Path
import shutil
import time
import traceback
import uuid
from tools import bc03_scene_registry as registry
from tools import bc03_blender_reactivate as blender
from tools import bc03_janus_blender as incumbent

ROOT=Path(__file__).resolve().parents[1]
GUEST=Path(__file__).with_name('bc03_scene_render_guest.py')


def write(path,obj): path.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')

def render(image,folder,source,spec,assets,a,row):
    folder.mkdir(); name='mc-bc03d-'+uuid.uuid4().hex[:20]; row['container_name']=name
    cmd=['create','--name',name,'--label','mc.bc03d=true','--network','none','--pull','never','--memory',a.memory,'--cpus',str(a.threads),'--pids-limit','256','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python']
    for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'): cmd+=['-e',var+'='+str(a.threads)]
    cmd += [image,'-u','-c',GUEST.read_text(encoding='utf-8'),str(a.resolution),str(a.samples),str(a.threads)]
    created=False
    try:
        blender.run_docker(cmd); created=True
        blender.run_docker(['cp',str(source),name+':/tmp/bc03d-input'],timeout=120)
        start=time.monotonic(); p=blender.run_docker(['start','-a',name],timeout=a.timeout,check=False)
        (folder/'docker.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
        state=json.loads(blender.run_docker(['inspect','--format','{{json .State}}',name]).stdout); row.update(state=state,seconds=round(time.monotonic()-start,3))
        if p.returncode or state['ExitCode'] or state['Running'] or p.stdout.splitlines().count('BC03D_RENDER_COMPLETE')!=1: raise RuntimeError('render failed: '+str(folder))
        for f in ('frame.png','evidence.json','scene.blend'): blender.run_docker(['cp',name+':/tmp/bc03d-output/'+f,str(folder/f)],timeout=120)
        ev=json.loads((folder/'evidence.json').read_text()); expected=dict(compiled_sha256=blender.sha(source/'compiled.json'),counts=spec['counts'],objects=sorted(o['id'] for o in spec['objects']),packed_assets=assets,resolution=a.resolution,samples=a.samples,threads=a.threads)
        if any(ev.get(k)!=v for k,v in expected.items()): raise RuntimeError('render evidence mismatch')
        img=incumbent.open_image(folder/'frame.png',a.resolution); ev['pixel_sha256']=incumbent.pixel_digest(img); ev['blend_sha256']=blender.sha(folder/'scene.blend')
        if (folder/'scene.blend').stat().st_size<100: raise RuntimeError('missing blend file')
        row.update(ev)
    finally:
        if created:
            p=blender.run_docker(['rm','-f',name],check=False); row['cleanup']=p.returncode==0
            if not row['cleanup']: raise RuntimeError('container cleanup failed: '+name)


def checks(rows):
    a,b=rows
    return dict(geometry_exact=a['geometry_sha256']==b['geometry_sha256'],pixel_exact=a['pixel_sha256']==b['pixel_sha256'],camera_exact=a['camera']==b['camera'],light_exact=a['light']==b['light'],assets_exact=a['packed_assets']==b['packed_assets'],cleanup=a['cleanup'] and b['cleanup'])


def reuse_assets(prior,source,spec):
    report=json.loads((prior/'report.json').read_text(encoding='utf-8'))
    if report.get('schema')!='mc.bc03c.janus_blender.v1' or report.get('status')!='PASS': raise RuntimeError('requires passing BC03C report')
    # Explicit fixture-only mapping: never silently bind arbitrary AI material descriptions to old textures.
    result={}
    for k,old in [('amber','shell'),('blue','rib')]:
        if k not in spec['materials']: continue
        if report['textures'][old]['prompt']!=spec['materials'][k].get('texture_prompt'): raise RuntimeError('source texture prompt mismatch')
        f=prior/'assets'/(old+'.png'); sha=blender.sha(f)
        if sha!=report['textures'][old]['sha256']: raise RuntimeError('source texture mismatch')
        incumbent.open_image(f,384); shutil.copyfile(f,source/(k+'.png')); result[k]=sha
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--catalog',action='store_true'); p.add_argument('--example',choices=registry.DOMAINS); p.add_argument('--scene',type=Path); p.add_argument('--domain',choices=(*registry.DOMAINS,'all'),default='all'); p.add_argument('--compile-only',action='store_true')
    p.add_argument('--reuse-assets',type=Path,help='Passing BC03C directory; built-in examples only'); p.add_argument('--image'); p.add_argument('--pull',action='store_true'); p.add_argument('--resolution',type=int,default=384); p.add_argument('--samples',type=int,default=32); p.add_argument('--threads',type=int,default=2); p.add_argument('--memory',default='4096m'); p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    if a.catalog: print(json.dumps(registry.catalog(),indent=2)); return 0
    if a.example: print(json.dumps(registry.example(a.example),indent=2)); return 0
    if a.scene and a.reuse_assets: p.error('reuse-assets is for built-in examples only')
    if not (64<=a.resolution<=1024 and 1<=a.samples<=256 and 1<=a.threads<=8 and a.timeout>0): p.error('render parameters out of bounds')
    run=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03D'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); run.mkdir(parents=True)
    report=dict(schema='mc.bc03d.lab.v1',status='INCOMPLETE',production_admitted=False,ai_authorship_qualified=False,physical_simulation_qualified=False,scene_origin='user_supplied' if a.scene else 'deterministic_fixture',registry_sha256=registry.digest(registry.catalog()),guest_sha256=blender.sha(GUEST),domains={}); path=run/'report.json'
    print('BC03D REPORT',path,flush=True); write(path,report)
    try:
        scenes=[json.loads(a.scene.read_text(encoding='utf-8-sig'))] if a.scene else [registry.example(d) for d in (registry.DOMAINS if a.domain=='all' else (a.domain,))]
        if not a.compile_only:
            tag,image=blender.choose_image(a.image)
            if image is None:
                if not a.pull: raise RuntimeError('Blender image missing; use --pull')
                tag,image=blender.acquire_image(report)
            if image['Os']!='linux': raise RuntimeError('Linux image required')
            report['image']={'tag':tag,'id':image['Id']}
        for s in scenes:
            spec=registry.compile_scene(s); domain=spec['domain']; folder=run/domain; folder.mkdir(); source=folder/'input'; source.mkdir(); write(folder/'scene.json',s); write(source/'compiled.json',spec)
            assets=reuse_assets(a.reuse_assets,source,spec) if a.reuse_assets else {}; write(source/'assets.json',assets)
            row=report['domains'][domain]=dict(counts=spec['counts'],source_sha256=spec['source_sha256'],compiled_sha256=blender.sha(source/'compiled.json'),models=sorted({o['model'] for o in spec['objects']}),texture_requests={k:v['texture_prompt'] for k,v in spec['materials'].items() if 'texture_prompt' in v},assets=assets,renders=[])
            print('BC03D COMPILED',domain,spec['counts'],flush=True); write(path,report)
            if not a.compile_only:
                for mode in ('reference','repeat'):
                    ev={}; row['renders'].append(ev); render(image['Id'],folder/mode,source,spec,assets,a,ev); write(path,report); print('BC03D RENDER',domain,mode,ev['seconds'],'s',flush=True)
                row['checks']=checks(row['renders']); row['pixel_comparison']=incumbent.compare_pixels(folder/'reference'/'frame.png',folder/'repeat'/'frame.png'); write(path,report)
                if not all(row['checks'].values()): raise RuntimeError('deterministic replay failed: '+domain)
        # Distinct model families and topology counts, not labels alone.
        signatures={(tuple(v['models']),v['counts']['vertices'],v['counts']['faces']) for v in report['domains'].values()}
        report['distinct_structure_signatures']=len(signatures)
        if len(signatures)!=len(scenes): raise RuntimeError('fixture structural signatures collide')
        report['status']='COMPILE_PASS' if a.compile_only else 'PASS'
    except Exception as exc:
        report.update(status='FAIL',error=repr(exc),traceback=traceback.format_exc()); traceback.print_exc()
    finally: write(path,report)
    print('BC03D',report['status'],path,flush=True); return 0 if report['status'] in ('PASS','COMPILE_PASS') else 1

if __name__=='__main__': raise SystemExit(main())
