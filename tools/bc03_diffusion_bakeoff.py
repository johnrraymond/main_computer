"""BC03A: bounded, local texture generation and review evidence."""
from __future__ import annotations
import argparse
import csv
import gc
import hashlib
import itertools
import json
import platform
import statistics
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

AXES = {
    'substance': ('ceramic', 'mineral', 'metal', 'organic composite', 'glass composite'),
    'structure': ('cellular', 'fibrous', 'granular', 'layered', 'crystalline'),
    'pattern': ('radial', 'branching', 'tessellated', 'striated', 'random mottled'),
    'color': ('amber', 'violet', 'blue', 'red', 'green'),
    'finish': ('matte', 'polished', 'etched', 'brushed', 'pitted'),
}
# Order is approximate: published component counts are not directly comparable.
MODELS = {
    'aurora': ('AuroraAI-Research/AuroraIMG2-100M', 'aurora', 256, 50, 4.0),
    'chitra': ('udgamlabs/Chitra-Tiny', 'chitra', 256, 50, 7.0),
    'matfuse': ('gvecchio/MatFuse', 'matfuse', None, 50, 4.0),
    'bk-tiny': ('nota-ai/bk-sdm-tiny-2m', 'sd', 512, 25, 7.5),
    'seg-tiny': ('segmind/tiny-sd', 'sd', 512, 25, 7.5),
    'bk-small': ('nota-ai/bk-sdm-small-2m', 'sd', 512, 25, 7.5),
    'dream': ('dream-textures/texture-diffusion', 'sd', 512, 25, 7.5),
    'janus-pro': ('deepseek-community/Janus-Pro-1B', 'janus', 384, None, None),
}
CUSTOM = {'aurora','chitra','matfuse'}
CAPTION_REPO = 'florence-community/Florence-2-base-ft'
# Skip only known non-inference assets; don't fetch MatFuse's duplicate training checkpoints.
CUSTOM_IGNORE = {
    'aurora': ['assets/*', 'samples/*'],
    'chitra': ['samples/*', 'assets/*'],
    'matfuse': ['checkpoints/*'],
}


def acquire_custom(key, offline):
    """Fetch the selected repository only, into the normal HF cache. No code execution."""
    from huggingface_hub import snapshot_download, model_info
    repo = MODELS[key][0]
    options = dict(repo_id=repo, local_files_only=offline,
                   ignore_patterns=CUSTOM_IGNORE[key])
    if not offline:
        options['revision'] = model_info(repo).sha
    print('BC03A ACQUIRE', key, repo, options.get('revision', 'cached'), flush=True)
    path = Path(snapshot_download(**options))
    revision = options.get('revision') or path.name
    print('BC03A CACHE READY', key, revision, path, flush=True)
    return path, revision


def prepare_custom(key, args, info):
    if key not in CUSTOM or key in args.snapshots:
        return
    path, revision = acquire_custom(key, args.offline)
    info['acquisition'] = dict(repo=MODELS[key][0], revision=revision, snapshot=str(path))
    if not args.allow_custom_code:
        raise RuntimeError('Snapshot downloaded/cached. To run upstream Python code, use '
                           '--allow-custom-code in an isolated research environment or '
                           f'--reviewed-snapshot "{key}={path}" after review.')
    args.snapshots[key] = path
    args.downloaded_revisions[key] = revision


def prompt(values):
    a=dict(zip(AXES,values))
    return (f"Flat seamless material swatch, {a['color']} {a['substance']}, "
            f"{a['structure']} microstructure, {a['pattern']} pattern, {a['finish']} finish. "
            "Even neutral illumination, orthographic close-up, texture only, no objects or text.")

def cases(full=False):
    def row(id, indexes, kind, axis=None):
        values=[v[i] for v,i in zip(AXES.values(),indexes)]
        return dict(id=id, kind=kind, intervention=axis, affixes=dict(zip(AXES,values)), prompt=prompt(values))
    # Shared seed pairs isolate a single intervention at a fixed anchor.
    out=[row('anchor',[0]*5,'anchor')]
    for axis_i,axis in enumerate(AXES):
        for v in (range(1,5) if full else (1,)):
            idx=[0]*5;idx[axis_i]=v
            out.append(row(f'{axis}-{v}',idx,'intervention',axis))
    for domain, idx in [('space',[2,3,3,2,1]),('craft',[0,1,2,0,3]),('surface',[3,0,1,4,0]),('subsurface',[1,4,0,1,2])]:
        r=row('domain-'+domain,idx,'domain');r['domain']=domain;out.append(r)
    if full:
        # Strength-two OA(25,5,5,2) over GF(5). Retain duplicates in the design
        # as separately labeled cases; no claim of physical compatibility.
        for x,y in itertools.product(range(5),repeat=2):
            out.append(row(f'oa-{x}-{y}',[x,y,(x+y)%5,(x+2*y)%5,(x+3*y)%5],'orthogonal'))
    return out

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def write_json(path,obj):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8');tmp.replace(path)

def metrics(image):
    import numpy as np
    a=np.asarray(image.convert('RGB'),dtype=np.float32)/255
    x=float(np.abs(a[:,0]-a[:,-1]).mean());y=float(np.abs(a[0]-a[-1]).mean())
    dx=float(np.abs(a[:,1:]-a[:,:-1]).mean());dy=float(np.abs(a[1:]-a[:-1]).mean())
    return dict(width=image.width,height=image.height,mean_rgb=a.mean(axis=(0,1)).tolist(),
                contrast=float(a.std(axis=(0,1)).mean()),seam_x=x,seam_y=y,
                interior_x=dx,interior_y=dy,seam_ratio_x=x/max(dx,1e-6),seam_ratio_y=y/max(dy,1e-6))

def resolve(repo, offline):
    from huggingface_hub import model_info
    if offline:
        from huggingface_hub import try_to_load_from_cache
        x=try_to_load_from_cache(repo,'config.json')
        # Diffusers models need model_index instead of config.
        if not isinstance(x,str): x=try_to_load_from_cache(repo,'model_index.json')
        if not isinstance(x,str): raise RuntimeError(f'No cached config for {repo}')
        return Path(x).parent.name
    return model_info(repo).sha

def module_count(model):
    import torch
    roots = [model] if isinstance(model,torch.nn.Module) else list(getattr(model,'components',{}).values())
    seen=set();n=0;b=0
    for root in roots:
        if isinstance(root,torch.nn.Module):
            for p in root.parameters():
                if id(p) not in seen: seen.add(id(p));n+=p.numel();b+=p.numel()*p.element_size()
    return {'registered_parameters':n or None,'registered_parameter_bytes':b or None}

def load(key,args,torch):
    repo,kind,size,steps,guidance=MODELS[key]
    dtype=torch.float16 if args.device=='cuda' else torch.float32
    # Aurora upstream uses fp32 weights with bf16 autocast by default.
    if kind=='aurora': dtype=torch.float32
    local=args.snapshots.get(key)
    if key in CUSTOM and not local:
        raise RuntimeError('Custom implementation needs a reviewed local snapshot; see BC03A documentation.')
    revision=args.downloaded_revisions.get(key) if local else resolve(repo,args.offline)
    source=str(local) if local else repo
    kw=dict(local_files_only=args.offline or bool(local),torch_dtype=dtype)
    if revision and not local: kw['revision']=revision
    identity={'repo':repo,'revision':revision,'local_snapshot':str(local) if local else None}
    if local:
        identity['custom_code_authorization']='automatic snapshot, explicit execution opt-in' if key in args.downloaded_revisions else 'operator reviewed snapshot'
        # The hub revision identifies the immutable downloaded snapshot; hash executable Python too.
        files=local.rglob('*.py') if key in args.downloaded_revisions else local.rglob('*')
        identity['local_files_sha256']={str(p.relative_to(local)):sha(p) for p in sorted(files) if p.is_file()}
    if kind=='chitra':
        # Reviewed upstream implementation; helper downloads follow upstream.
        if args.offline: raise RuntimeError('Chitra upstream helper offline behavior not qualified')
        if not (local/'chitra_tiny.py').is_file(): raise RuntimeError(f'Missing upstream chitra_tiny.py in {local}')
        sys.path.insert(0,str(local))
        try:
            from chitra_tiny import ChitraTiny
            model=ChitraTiny.from_pretrained(str(local))
        finally: sys.path.pop(0)
        def generate(text,seed): return {'diffuse':model(text,n=1,guidance=guidance,steps=steps,seed=seed)[0]}
        return model,generate,None,identity
    if kind=='janus':
        from transformers import JanusForConditionalGeneration, JanusProcessor
        model=JanusForConditionalGeneration.from_pretrained(source,**kw).to(args.device).eval()
        proc=JanusProcessor.from_pretrained(source,revision=revision,local_files_only=args.offline or bool(local))
        def generate(text,seed):
            torch.manual_seed(seed)
            msg=[{'role':'user','content':[{'type':'text','text':text}]}]
            text=proc.apply_chat_template(msg,add_generation_prompt=True)
            inputs=proc(text=text,generation_mode='image',return_tensors='pt').to(model.device)
            ids=model.generate(**inputs,generation_mode='image',do_sample=True,use_cache=True,num_return_sequences=1)
            decoded=model.decode_image_tokens(ids)
            img=__import__('torchvision.transforms.functional',fromlist=['to_pil_image']).to_pil_image(proc.postprocess(list(decoded.float()),return_tensors='pt')['pixel_values'][0].cpu())
            return {'diffuse':img}
        def caption(img):
            msg=[{'role':'user','content':[{'type':'image','image':img},{'type':'text','text':'Describe the visible material, color, pattern, microstructure and finish. Do not guess unseen physical properties.'}]}]
            inputs=proc.apply_chat_template(msg,add_generation_prompt=True,generation_mode='text',tokenize=True,return_dict=True,return_tensors='pt').to(model.device)
            ids=model.generate(**inputs,generation_mode='text',max_new_tokens=100,do_sample=False)
            return proc.decode(ids[0,inputs['input_ids'].shape[1]:],skip_special_tokens=True)
        return model,generate,caption,identity
    from diffusers import DiffusionPipeline, StableDiffusionPipeline
    if kind=='sd':
        model=StableDiffusionPipeline.from_pretrained(source,**kw).to(args.device)
    else:
        # Explicit operator-provided, reviewed local custom code only.
        pipeline_file = local/'pipeline_matfuse.py' if kind=='matfuse' else local/'pipeline.py'
        if not pipeline_file.is_file(): raise RuntimeError(f'Expected reviewed pipeline file: {pipeline_file}')
        model=DiffusionPipeline.from_pretrained(source,custom_pipeline=str(pipeline_file),trust_remote_code=True,**kw).to(args.device)
    model.set_progress_bar_config(disable=True)
    def generate(text,seed):
        g=torch.Generator(device=args.device).manual_seed(seed)
        options=dict(num_inference_steps=steps,guidance_scale=guidance,generator=g)
        if kind=='matfuse':
            result=model(text=text,**options)
            return {k:result[k][0] for k in ('diffuse','normal','roughness','specular')}
        if kind=='sd': options.update(height=size,width=size)
        return {'diffuse':model(prompt=text,**options).images[0]}
    return model,generate,None,identity

def caption_all(root,report,args,torch):
    from transformers import AutoProcessor, Florence2ForConditionalGeneration
    print('BC03A CACHE/DOWNLOAD',CAPTION_REPO,flush=True)
    revision=resolve(CAPTION_REPO,args.offline)
    dtype=torch.float16 if args.device=='cuda' else torch.float32
    kw=dict(revision=revision,local_files_only=args.offline)
    model=Florence2ForConditionalGeneration.from_pretrained(CAPTION_REPO,torch_dtype=dtype,**kw).to(args.device).eval()
    proc=AutoProcessor.from_pretrained(CAPTION_REPO,**kw)
    report['caption_model']={'repo':CAPTION_REPO,'revision':revision,**module_count(model)}
    from PIL import Image
    for row in report['rows']:
        if row['status']!='generated': continue
        try:
            with Image.open(root/row['maps']['diffuse']['path']) as source: img=source.convert('RGB')
            task='<MORE_DETAILED_CAPTION>'
            start=time.perf_counter()
            inputs=proc(text=task,images=img,return_tensors='pt').to(args.device)
            if 'pixel_values' in inputs: inputs['pixel_values']=inputs['pixel_values'].to(dtype)
            with torch.inference_mode(): ids=model.generate(**inputs,max_new_tokens=128,do_sample=False,num_beams=3)
            text=proc.batch_decode(ids,skip_special_tokens=False)[0]
            row['independent_caption']=proc.post_process_generation(text,task=task,image_size=img.size)[task]
            row['caption_seconds']=time.perf_counter()-start
        except Exception as e: row['caption_error']=repr(e)
        write_json(root/'report.json',report)

def review_files(root,report):
    from PIL import Image,ImageDraw
    # Same cases appear in a single sheet per model, in the same order.
    for key in report['models']:
        rows=[r for r in report['rows'] if r['model']==key and r['status']=='generated']
        for page in range(0,len(rows),24):
            batch=rows[page:page+24];sheet=Image.new('RGB',(4*196,((len(batch)+3)//4)*218),'#222222');d=ImageDraw.Draw(sheet)
            for i,r in enumerate(batch):
                with Image.open(root/r['maps']['diffuse']['path']) as src:
                    img=src.convert('RGB');img.thumbnail((192,192))
                x=(i%4)*196;y=(i//4)*218;sheet.paste(img,(x,y));d.text((x+2,y+194),f"{r['case']} / {r['seed']}",fill='white')
            sheet.save(root/f'{key}-sheet-{page//24:02}.png')
    with (root/'review.csv').open('w',newline='',encoding='utf-8') as f:
        fields=['model','case','seed','image','prompt',*AXES,'tileable','flat_material','overall_accept','notes']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in report['rows']:
            if r['status']=='generated': w.writerow(dict(model=r['model'],case=r['case'],seed=r['seed'],image=r['maps']['diffuse']['path'],prompt=r['prompt']))

def record_generation_error(row, exc):
    row['error'] = repr(exc)
    row['error_type'] = type(exc).__name__
    row['traceback'] = traceback.format_exc()
    print('BC03A GENERATION ERROR', row['model'], row['case'], row['error_type'], row['error'], flush=True)
    print(row['traceback'], file=sys.stderr, flush=True)


def run(args):
    import torch
    from PIL import Image
    if args.device=='cuda' and not torch.cuda.is_available(): raise SystemExit('CUDA not available; use a CUDA-enabled Torch installation or explicitly --device cpu')
    if args.device=='cuda': torch.backends.cudnn.benchmark=False
    now=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    root=Path(args.output)/f'run-{now}-{uuid.uuid4().hex[:8]}';root.mkdir(parents=True)
    report=dict(schema='BC03A.v1',status='RUNNING',models=args.models,device=args.device,torch=torch.__version__,platform=platform.platform(),
                gpu=torch.cuda.get_device_name() if args.device=='cuda' else None,cases=cases(args.full),seeds=args.seeds,rows=[],model_runs={})
    print('BC03A REPORT',root/'report.json',flush=True)
    write_json(root/'report.json',report)
    for key in args.models:
        model=generate=caption=None
        info=report['model_runs'][key]={'status':'loading'}
        try:
            print('BC03A LOAD',key,flush=True);start=time.perf_counter()
            prepare_custom(key,args,info)
            write_json(root/'report.json',report)
            if key not in CUSTOM:
                print('BC03A CACHE/DOWNLOAD',MODELS[key][0],flush=True)
            if args.device=='cuda': torch.cuda.reset_peak_memory_stats()
            model,generate,caption,identity=load(key,args,torch)
            info.update(identity=identity,**module_count(model),load_seconds=time.perf_counter()-start,status='loaded')
            for case in report['cases']:
                for seed in args.seeds:
                    row=dict(model=key,case=case['id'],prompt=case['prompt'],affixes=case['affixes'],seed=seed,status='error')
                    report['rows'].append(row)
                    try:
                        if args.device=='cuda': torch.cuda.synchronize();torch.cuda.reset_peak_memory_stats()
                        start=time.perf_counter()
                        with torch.inference_mode(): maps=generate(case['prompt'],seed)
                        if args.device=='cuda': torch.cuda.synchronize()
                        row['generation_seconds']=time.perf_counter()-start
                        if args.device=='cuda': row['peak_allocated_bytes']=torch.cuda.max_memory_allocated();row['peak_reserved_bytes']=torch.cuda.max_memory_reserved()
                        folder=root/key/case['id']/str(seed);folder.mkdir(parents=True)
                        row['maps']={}
                        for channel,image in maps.items():
                            if not isinstance(image,Image.Image): raise TypeError(f'Expected PIL map: {channel}')
                            path=folder/f'{channel}.png';image.save(path);row['maps'][channel]={'path':path.relative_to(root).as_posix(),'sha256':sha(path),'size':list(image.size)}
                        row['metrics']=metrics(maps['diffuse']);row['status']='generated'
                        if caption:
                            try:
                                start=time.perf_counter()
                                with torch.inference_mode(): row['self_caption']=caption(maps['diffuse'])
                                row['self_caption_seconds']=time.perf_counter()-start
                            except Exception as e: row['self_caption_error']=repr(e)
                    except Exception as e: record_generation_error(row,e)
                    print('BC03A',key,case['id'],seed,row['status'],row.get('generation_seconds',''),flush=True)
                    write_json(root/'report.json',report)
                    if args.fail_fast and row['status']=='error': break
                if args.fail_fast and row['status']=='error': break
            ok=[r for r in report['rows'] if r['model']==key and r['status']=='generated']
            info.update(status='generated' if len(ok)==len(report['cases'])*len(args.seeds) else 'incomplete',generated=len(ok),
                        median_seconds=statistics.median(r['generation_seconds'] for r in ok) if ok else None)
        except Exception as e:
            info.update(status='blocked',error=repr(e));traceback.print_exc()
        finally:
            del model,generate,caption;gc.collect()
            if args.device=='cuda': torch.cuda.empty_cache()
            write_json(root/'report.json',report)
    if args.caption and any(r['status']=='generated' for r in report['rows']):
        try: caption_all(root,report,args,torch)
        except Exception as e: report['caption_error']=repr(e);traceback.print_exc()
    # Same-seed contrasts are descriptive pixel statistics, not semantic adherence scores.
    report['intervention_contrasts']=[]
    lookup={(r['model'],r['case'],r['seed']):r for r in report['rows'] if r['status']=='generated'}
    for r in lookup.values():
        base=lookup.get((r['model'],'anchor',r['seed']))
        case=next(c for c in report['cases'] if c['id']==r['case'])
        if base and case['kind']=='intervention':
            import numpy as np
            report['intervention_contrasts'].append(dict(model=r['model'],case=r['case'],seed=r['seed'],axis=case['intervention'],mean_rgb_delta=(np.array(r['metrics']['mean_rgb'])-np.array(base['metrics']['mean_rgb'])).tolist(),contrast_delta=r['metrics']['contrast']-base['metrics']['contrast']))
    review_files(root,report)
    complete=all(x.get('status')=='generated' for x in report['model_runs'].values())
    captions_ok=not args.caption or ('caption_error' not in report and all('independent_caption' in r for r in report['rows'] if r['status']=='generated'))
    self_captions_ok=all('self_caption' in r for r in report['rows'] if r['status']=='generated' and r['model']=='janus-pro')
    complete=complete and self_captions_ok
    report['status']='GENERATED_REVIEW_REQUIRED' if complete and captions_ok else 'INCOMPLETE'
    write_json(root/'report.json',report);print('BC03A',report['status'],root,flush=True)
    return 0 if complete and captions_ok else 2

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--models',nargs='+',choices=MODELS,default=['bk-tiny'])
    p.add_argument('--fail-fast',action='store_true',help='Stop the current candidate after the first failed generation; retain diagnostics and continue other candidates')
    p.add_argument('--full',action='store_true');p.add_argument('--seeds',nargs='+',type=int,default=[42]);p.add_argument('--plan',action='store_true')
    p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--caption',action='store_true');p.add_argument('--offline',action='store_true')
    p.add_argument('--allow-custom-code',action='store_true',help='Authorize loading downloaded upstream Python implementations; use only in an isolated research environment')
    p.add_argument('--reviewed-snapshot',action='append',default=[],metavar='MODEL=PATH',help='Explicitly authorize execution of reviewed local custom model code; do not point to unreviewed code')
    p.add_argument('--output',default='runtime/reports/bc03-diffusion/BC03A')
    a=p.parse_args(argv)
    if len(set(a.models))!=len(a.models) or len(set(a.seeds))!=len(a.seeds) or any(s<0 or s>=2**32 for s in a.seeds): p.error('unique models and seeds in [0,2^32) required')
    a.snapshots={}
    a.downloaded_revisions={}
    for entry in a.reviewed_snapshot:
        key,sep,path=entry.partition('=')
        if not sep or key not in CUSTOM or key in a.snapshots or not Path(path).is_dir(): p.error('reviewed snapshot requires custom MODEL=existing directory')
        a.snapshots[key]=Path(path).resolve()
    if a.plan:
        print(json.dumps({'models':{k:MODELS[k] for k in a.models},'cases':cases(a.full),'seeds':a.seeds,'generation_calls':len(a.models)*len(cases(a.full))*len(a.seeds)},indent=2));return 0
    return run(a)

if __name__=='__main__': raise SystemExit(main())
