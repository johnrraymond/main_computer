"""BC03F: local diffusion img2img fill for noisy renders.

Takes an existing frame, denoises/completes it at bounded strength with a
BC03A-qualified SD candidate, writes filled image beside original with a
receipt. Filled output is diffusion-completed, never the render itself.
"""
from __future__ import annotations
import argparse, hashlib, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
try: sys.stdout.reconfigure(encoding='utf-8',errors='replace')
except Exception: pass
MODELS={'bk-tiny':'nota-ai/bk-sdm-tiny-2m','seg-tiny':'segmind/tiny-sd',
        'bk-small':'nota-ai/bk-sdm-small-2m','dream':'dream-textures/texture-diffusion','janus-pro':'deepseek-community/Janus-Pro-1B'}
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def fill(frame,prompt='clean photorealistic render, same scene, same layout',strength=0.35,
         model='seg-tiny',seed=42,steps=25,pipe=None,out=None):
    from PIL import Image
    frame=Path(frame); img=Image.open(frame).convert('RGB')
    side=min(img.size); img=img.resize((512,512))
    if model=='janus-pro' and pipe is None:
        # Janus-Pro is autoregressive: no img2img. Inspect frame, generate from description.
        import argparse as _ap
        from tools.bc03_janus_blender import Janus
        report={};j=Janus(_ap.Namespace(device='cuda',revision=None,offline=False),report)
        desc=j.inspect(img);print('BC03F JANUS DESCRIPTION',desc,flush=True)
        image=j.generate(f"{prompt}. Layout to preserve: {desc}",seed)
        out=Path(out) if out else frame.with_name(frame.stem+'-filled.png');image.save(out)
        receipt=dict(schema='mc.bc03f.img2img.v1',source=str(frame),source_sha256=sha(frame),
            filled=str(out),filled_sha256=sha(out),model=MODELS[model],prompt=prompt,
            description=desc,seed=seed,janus=report.get('janus'),
            diffusion_completed=False,autoregressive_reinterpretation=True,render_evidence=False)
        out.with_suffix('.fill.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        print('BC03F DONE',out,flush=True);return receipt
    if pipe is None:
        import torch
        from diffusers import StableDiffusionImg2ImgPipeline
        dev='cuda' if torch.cuda.is_available() else 'cpu'
        print('BC03F LOAD',MODELS[model],dev,flush=True)
        pipe=StableDiffusionImg2ImgPipeline.from_pretrained(
            MODELS[model],torch_dtype=torch.float16 if dev=='cuda' else torch.float32).to(dev)
        gen=torch.Generator(device=dev).manual_seed(seed)
    else:
        gen=None
    print('BC03F FILL',frame,'strength',strength,'seed',seed,flush=True);start=time.monotonic()
    result=pipe(prompt=prompt,image=img,strength=strength,num_inference_steps=steps,generator=gen)
    out=Path(out) if out else frame.with_name(frame.stem+'-filled.png')
    result.images[0].save(out)
    receipt=dict(schema='mc.bc03f.img2img.v1',source=str(frame),source_sha256=sha(frame),
        filled=str(out),filled_sha256=sha(out),model=MODELS[model],prompt=prompt,
        strength=strength,seed=seed,steps=steps,seconds=round(time.monotonic()-start,1),
        diffusion_completed=True,render_evidence=False)
    out.with_suffix('.fill.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print('BC03F DONE',out,flush=True);return receipt
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('frame');p.add_argument('--prompt',default='clean photorealistic render, same scene, same layout')
    p.add_argument('--strength',type=float,default=0.35);p.add_argument('--model',choices=list(MODELS),default='seg-tiny')
    p.add_argument('--seed',type=int,default=42);p.add_argument('--steps',type=int,default=25)
    a=p.parse_args(argv)
    if not 0.05<=a.strength<=0.9: p.error('strength must be 0.05..0.9')
    fill(a.frame,a.prompt,a.strength,a.model,a.seed,a.steps);return 0
if __name__=='__main__': raise SystemExit(main())
