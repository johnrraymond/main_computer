"""BC03C: real Janus texture generation -> deterministic Blender -> blind Janus inspection."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import shutil
import sys
import time
import traceback
import uuid

from tools import bc03_blender_reactivate as blender
from tools import bc03_diffusion_bakeoff as bakeoff

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).with_name('bc03_janus_blender_scene.py')
MODES = ('baseline', 'reference', 'repeat', 'relight')
REPO = bakeoff.MODELS['janus-pro'][0]
PROMPTS = {
    'shell': 'Flat seamless material swatch, amber organic composite, cellular microstructure, branching interconnected pattern, matte finish. Full-frame texture, even neutral illumination, orthographic close-up, no objects or text.',
    'rib': 'Flat seamless material swatch, blue metal, layered microstructure, striated pattern, brushed finish. Full-frame texture, even neutral illumination, orthographic close-up, no objects or text.',
}
INSPECTION = ('Describe only what is visibly present in this rendered image. Describe the main forms, '
              'colors, surface patterns and visible lighting and shadows. Note any apparent texture or rendering '
              'artifacts if visible. Do not guess hidden properties or purpose.')


def open_image(path, size=None):
    from PIL import Image
    import numpy as np
    with Image.open(path) as im:
        if im.format != 'PNG':
            raise RuntimeError('PNG required: '+str(path))
        rgb = im.convert('RGB')
    if size is not None and rgb.size != (size, size):
        raise RuntimeError('unexpected image dimensions: '+str(path))
    a = np.asarray(rgb, dtype=np.float32)/255
    if a.std() <= .01 or a.max() <= .05 or a.min() >= .95:
        raise RuntimeError('blank or invalid image: '+str(path))
    return rgb


def pixel_digest(img):
    import hashlib
    return hashlib.sha256(img.tobytes()).hexdigest()


class Janus:
    def __init__(self, args, report):
        import torch
        import transformers
        from transformers import JanusForConditionalGeneration, JanusProcessor
        self.torch = torch
        self.device = args.device
        if self.device == 'cuda' and not torch.cuda.is_available():
            raise RuntimeError('CUDA unavailable; use working CUDA PyTorch or --device cpu')
        if self.device == 'cuda':
            torch.backends.cudnn.benchmark = False
        # Prefer the already tested cache revision. First acquisition is automatic.
        try:
            revision = args.revision or bakeoff.resolve(REPO, True)
        except RuntimeError:
            if args.offline:
                raise
            revision = bakeoff.resolve(REPO, False)
        if len(revision) != 40 or any(c not in '0123456789abcdef' for c in revision):
            raise RuntimeError('Janus requires an immutable 40-character revision')
        kw = dict(revision=revision, local_files_only=args.offline)
        dtype = torch.float16 if self.device == 'cuda' else torch.float32
        print('BC03C LOAD', REPO, revision, flush=True)
        self.model = JanusForConditionalGeneration.from_pretrained(REPO, torch_dtype=dtype, **kw).to(self.device).eval()
        self.proc = JanusProcessor.from_pretrained(REPO, **kw)
        report['janus'] = dict(repo=REPO, revision=revision, torch=torch.__version__,
            transformers=transformers.__version__, device=self.device, dtype=str(dtype), **bakeoff.module_count(self.model))

    def generate(self, text, seed):
        from torchvision.transforms.functional import to_pil_image
        self.torch.manual_seed(seed)
        msg = [{'role':'user','content':[{'type':'text','text':text}]}]
        prompt = self.proc.apply_chat_template(msg, add_generation_prompt=True)
        inputs = self.proc(text=prompt, generation_mode='image', return_tensors='pt').to(self.model.device)
        with self.torch.inference_mode():
            ids = self.model.generate(**inputs, generation_mode='image', do_sample=True, use_cache=True, num_return_sequences=1)
            decoded = self.model.decode_image_tokens(ids)
            # Use the postprocessing pathway verified by the operator in BC03A.
            image = self.proc.postprocess(list(decoded.float()), return_tensors='pt')['pixel_values'][0].cpu()
        return to_pil_image(image).convert('RGB')

    def inspect(self, img):
        msg = [{'role':'user','content':[{'type':'image','image':img},{'type':'text','text':INSPECTION}]}]
        inputs = self.proc.apply_chat_template(msg, add_generation_prompt=True, generation_mode='text',
            tokenize=True, return_dict=True, return_tensors='pt').to(self.model.device)
        if 'pixel_values' in inputs:
            inputs['pixel_values'] = inputs['pixel_values'].to(self.model.dtype)
        with self.torch.inference_mode():
            ids = self.model.generate(**inputs, generation_mode='text', max_new_tokens=160, do_sample=False)
        text = self.proc.decode(ids[0,inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        if not text:
            raise RuntimeError('empty Janus scene description')
        return text


def read_frame(folder, mode, args, manifest):
    ev = json.loads((folder/'evidence.json').read_text(encoding='utf-8'))
    expected = dict(mode=mode, device='CPU', seed=42, resolution=args.resolution, samples=args.samples,
                    threads=args.threads, mesh_count=5, dither_intensity=0.0)
    if any(ev.get(k)!=v for k,v in expected.items()):
        raise RuntimeError('render evidence mismatch')
    g = ev.get('geometry_sha256')
    if not isinstance(g,str) or len(g)!=64 or any(c not in '0123456789abcdef' for c in g):
        raise RuntimeError('invalid geometry digest')
    if set(ev.get('geometry_components',{})) != {'core','ground','rib-0','rib-1','rib-2'}:
        raise RuntimeError('missing per-object geometry evidence')
    if set(ev['materials']) != set(manifest):
        raise RuntimeError('material evidence mismatch')
    for key, sha in manifest.items():
        m = ev['materials'][key]
        linked = mode != 'baseline'
        if m['input_sha256'] != sha or m['linked'] is not linked or m['packed'] is not linked or (linked and m['packed_sha256'] != sha):
            raise RuntimeError('material binding mismatch: '+key)
    frame = folder/'frame.png'
    im = open_image(frame, args.resolution)
    ev['png_sha256'] = blender.sha(frame)
    ev['pixel_sha256'] = pixel_digest(im)
    if mode == 'reference':
        blend = folder/'scene.blend'
        if not blend.is_file() or blend.stat().st_size < 100:
            raise RuntimeError('missing packed scene.blend')
        ev['blend_sha256'] = blender.sha(blend)
    return ev


def render(image_id, mode, folder, assets, args, manifest, row):
    folder.mkdir()
    name = 'mc-bc03c-'+uuid.uuid4().hex[:20]
    row['container_name'] = name
    cmd = ['create','--name',name,'--label','mc.bc03c=true','--network','none','--pull','never',
           '--memory',args.memory,'--cpus',str(args.threads),'--pids-limit','256','--cap-drop','ALL',
           '--security-opt','no-new-privileges','--entrypoint','python']
    for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
        cmd += ['-e',var+'='+str(args.threads)]
    cmd += [image_id,'-u','-c',FIXTURE.read_text(encoding='utf-8'),mode,
            str(args.resolution),str(args.samples),str(args.threads)]
    created = False
    try:
        blender.run_docker(cmd)
        created = True
        # Copy only this experiment's two images and manifest into the stopped container.
        blender.run_docker(['cp',str(assets),name+':/tmp/bc03c-input'],timeout=120)
        print('BC03C RENDER START',mode,flush=True)
        start = time.monotonic()
        try:
            p = blender.run_docker(['start','-a',name],timeout=args.timeout,check=False)
        except subprocess.TimeoutExpired as exc:
            (folder/'docker.log').write_text(str(exc.stdout or '')+'\n'+str(exc.stderr or ''),encoding='utf-8')
            raise
        (folder/'docker.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
        state = json.loads(blender.run_docker(['inspect','--format','{{json .State}}',name]).stdout)
        row.update(state=state,elapsed_s=round(time.monotonic()-start,3))
        if p.returncode or state['ExitCode'] or state['Running'] or p.stdout.splitlines().count('BC03C_RENDER_COMPLETE') != 1:
            raise RuntimeError('render failed; inspect '+str(folder/'docker.log'))
        for f in ['frame.png','evidence.json']+(['scene.blend'] if mode=='reference' else []):
            blender.run_docker(['cp',name+':/tmp/bc03c-output/'+f,str(folder/f)],timeout=120)
        row.update(read_frame(folder,mode,args,manifest))
    finally:
        p = blender.run_docker(['rm','-f',name],check=False)
        row['cleanup'] = 'PASS' if p.returncode==0 or (not created and 'no such container' in p.stderr.lower()) else 'FAIL'
        if row['cleanup'] != 'PASS':
            raise RuntimeError('container cleanup failed: '+name+' '+p.stderr.strip())


def verify(rows):
    base, ref, repeat, relight = (rows[m] for m in MODES)
    return dict(geometry_unchanged=len({r['geometry_sha256'] for r in rows.values()})==1,
        camera_unchanged=all(r['camera_transform']==ref['camera_transform'] for r in rows.values()),
        material_changes_pixels=base['pixel_sha256']!=ref['pixel_sha256'],
        repeat_pixel_exact=ref['pixel_sha256']==repeat['pixel_sha256'],
        reference_light_unchanged=base['light_location']==ref['light_location']==repeat['light_location'],
        relight_changes_pixels=ref['pixel_sha256']!=relight['pixel_sha256'],
        relight_changes_light=ref['light_location']!=relight['light_location'],
        same_material_assets=ref['materials']==repeat['materials']==relight['materials'],
        cleanup=all(r['cleanup']=='PASS' for r in rows.values()))


def compare_pixels(left, right):
    import numpy as np
    a=np.asarray(open_image(left),dtype=np.int16)
    b=np.asarray(open_image(right),dtype=np.int16)
    if a.shape != b.shape:
        raise RuntimeError('pixel comparison shape mismatch')
    d=np.abs(a-b)
    return dict(max_channel_delta=int(d.max()), mean_channel_delta=float(d.mean()),
                changed_pixels=int(np.any(d!=0,axis=2).sum()), total_pixels=a.shape[0]*a.shape[1])


def reuse_textures(source, assets, args, report):
    source=Path(source).resolve()
    previous=json.loads((source/'report.json').read_text(encoding='utf-8'))
    if previous.get('schema')!='mc.bc03c.janus_blender.v1':
        raise RuntimeError('incompatible source report')
    if set(previous['textures'])!=set(PROMPTS):
        raise RuntimeError('source texture set mismatch')
    revision=previous['janus']['revision']
    if args.revision and args.revision!=revision:
        raise RuntimeError('source Janus revision differs from requested revision')
    args.revision=revision
    manifest={}
    for i,(key,prompt) in enumerate(PROMPTS.items()):
        ev=previous['textures'][key]
        if ev['prompt']!=prompt or ev['seed']!=args.seed+i:
            raise RuntimeError('source prompt or seed differs: '+key)
        f=source/'assets'/(key+'.png')
        if blender.sha(f)!=ev['sha256']:
            raise RuntimeError('source texture hash mismatch: '+key)
        im=open_image(f,384)
        dest=assets/f.name
        shutil.copyfile(f,dest)
        if blender.sha(dest)!=ev['sha256']:
            raise RuntimeError('copied texture hash mismatch: '+key)
        manifest[key]=ev['sha256']
        report['textures'][key]=dict(ev, reused=True, original_seconds=ev.get('original_seconds',ev['seconds']),seconds=0,metrics=bakeoff.metrics(im))
    report['reused_from']=str(source)
    report['janus']=previous['janus']
    report['asset_generator']=previous.get('asset_generator',previous['janus'])
    return manifest


def make_sheet(folder):
    from PIL import Image, ImageDraw
    names = ['shell','rib',*MODES]
    sheet = Image.new('RGB',(3*260,2*282),'#202020')
    draw = ImageDraw.Draw(sheet)
    for i,name in enumerate(names):
        path = folder/'assets'/(name+'.png') if i<2 else folder/name/'frame.png'
        im = open_image(path)
        im.thumbnail((256,256))
        x,y = i%3*260,i//3*282
        sheet.paste(im,(x,y))
        draw.text((x+3,y+259),name,fill='white')
    sheet.save(folder/'review.png')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pull',action='store_true',help='Authorize incumbent Blender acquisition if missing')
    p.add_argument('--reuse-assets',type=Path,help='Prior BC03C run directory; reuse verified textures, not frames')
    p.add_argument('--image',help='Existing local Blender image tag or ID')
    p.add_argument('--offline',action='store_true',help='Janus model files must already be cached')
    p.add_argument('--revision',help='Explicit immutable Janus checkpoint revision')
    p.add_argument('--device',choices=['cuda','cpu'],default='cuda')
    p.add_argument('--resolution',type=int,default=384)
    p.add_argument('--samples',type=int,default=32)
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--memory',default='4096m')
    p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--seed',type=int,default=42)
    a=p.parse_args(argv)
    if not (64<=a.resolution<=1024 and 1<=a.samples<=256 and 1<=a.threads<=8 and a.timeout>0 and 0<=a.seed<2**32-1):
        p.error('bounded rendering parameters and seed in [0,2^32-2] required')
    rid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    folder=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03C'/rid
    folder.mkdir(parents=True)
    report=dict(schema='mc.bc03c.janus_blender.v1',status='INCOMPLETE',production_admitted=False,
                fixture_sha256=blender.sha(FIXTURE),textures={},rows={},checks={},inspection_prompt=INSPECTION,
                semantic_accuracy_qualified=False,texture_tileability_qualified=False)
    path=folder/'report.json'
    def save():
        bakeoff.write_json(path,report)
    print('BC03C REPORT',path,flush=True);save()
    try:
        blender.run_docker(['info','--format','{{.OSType}}'])
        tag,image=blender.choose_image(a.image)
        if image is None:
            if not a.pull:
                raise RuntimeError('Blender image missing; use --pull to authorize incumbent acquisition')
            tag,image=blender.acquire_image(report)
        if image['Os']!='linux':
            raise RuntimeError('Linux Blender image required')
        report['image']={'tag':tag,'id':image['Id'],'bytes':image['Size']};save()
        janus=None
        assets=folder/'assets';assets.mkdir()
        if a.reuse_assets:
            manifest=reuse_textures(a.reuse_assets,assets,a,report);save()
            print('BC03C REUSED VERIFIED TEXTURES',flush=True)
        else:
            janus=Janus(a,report);save()
            manifest={}
            for i,(key,prompt) in enumerate(PROMPTS.items()):
                print('BC03C GENERATE START',key,flush=True)
                start=time.monotonic()
                img=janus.generate(prompt,a.seed+i)
                f=assets/(key+'.png');img.save(f)
                img=open_image(f,384)
                manifest[key]=blender.sha(f)
                report['textures'][key]=dict(prompt=prompt,seed=a.seed+i,sha256=manifest[key],
                    size=list(img.size),seconds=round(time.monotonic()-start,3),metrics=bakeoff.metrics(img))
                save();print('BC03C GENERATE COMPLETE',key,report['textures'][key]['seconds'],'s',flush=True)
        if len(set(manifest.values()))!=len(manifest):
            raise RuntimeError('texture generation returned duplicate assets')
        (assets/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        for mode in MODES:
            row=report['rows'][mode]={'status':'RUNNING'};save()
            try:
                render(image['Id'],mode,folder/mode,assets,a,manifest,row)
            except Exception:
                row['status']='FAIL';raise
            row['status']='PASS';save()
            print('BC03C RENDER PASS',mode,row['elapsed_s'],'s',flush=True)
        report['checks']=verify(report['rows'])
        report['pixel_comparisons']={mode:compare_pixels(folder/'reference'/'frame.png',folder/mode/'frame.png')
                                    for mode in ('baseline','repeat','relight')}
        ref=report['rows']['reference']['geometry_components']
        report['geometry_differences']={mode:{name:[field for field in ref[name] if ref[name][field]!=report['rows'][mode]['geometry_components'][name].get(field)]
                                             for name in ref} for mode in ('baseline','repeat','relight')}
        save()
        make_sheet(folder)
        # Inspection is independent evidence; it must not override failed rendering checks.
        if janus is None:
            janus=Janus(a,report);save()
        for mode in ('baseline','reference','relight'):
            print('BC03C INSPECT START',mode,flush=True)
            start=time.monotonic()
            text=janus.inspect(open_image(folder/mode/'frame.png',a.resolution))
            report['rows'][mode]['janus_inspection']=dict(text=text,seconds=round(time.monotonic()-start,3),
                inspected_pixel_sha256=report['rows'][mode]['pixel_sha256'])
            save();print('BC03C INSPECT',mode,text,flush=True)
        report['checks']['blind_inspection_completed']=all(report['rows'][m]['janus_inspection']['text'] for m in ('baseline','reference','relight'))
        report['status']='PASS' if all(report['checks'].values()) else 'FAIL'
    except Exception as exc:
        report.update(error=repr(exc),traceback=traceback.format_exc(),status='FAIL' if any(v is False for v in report['checks'].values()) else 'INCOMPLETE')
        traceback.print_exc()
    finally:
        save()
    print('BC03C',report['status'],path,flush=True)
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
