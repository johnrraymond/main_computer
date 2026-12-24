"""BC03E scene frob: sweep domains, screenshot evidence, framing metrics.

A frob is an executable read-only comparison: run (or reuse) BC03E per domain,
collect initial/revision frames into one contact sheet, and score framing
(foreground coverage, edge cropping) so composition defects are measured,
not eyeballed once. It does not certify visual quality or semantics.
"""
from __future__ import annotations
import argparse, json, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def frame_metrics(path):
    from PIL import Image
    import numpy as np
    im=np.asarray(Image.open(path).convert('RGB'),dtype=float)
    q=(im//16).astype(int); keys=q[:,:,0]*256+q[:,:,1]*16+q[:,:,2]; bg=np.array([np.bincount(keys.ravel()).argmax()//256*16+8,(np.bincount(keys.ravel()).argmax()//16%16)*16+8,(np.bincount(keys.ravel()).argmax()%16)*16+8],dtype=float)
    fg=np.abs(im-bg).max(axis=2)>24
    edge=np.concatenate([fg[0,:],fg[-1,:],fg[:,0],fg[:,-1]])
    # v2: bottom contact is terrain, not cropping. Top/side contact is.
    half=fg.shape[0]//2; side=np.concatenate([fg[0,:],fg[:half,0],fg[:half,-1]])
    ys,xs=np.nonzero(fg)
    bbox=[int(xs.min()),int(ys.min()),int(xs.max()),int(ys.max())] if len(xs) else None
    return dict(coverage=round(float(fg.mean()),4),edge_touch=round(float(edge.mean()),4),
                side_edge=round(float(side.mean()),4),luminance=round(float(im.mean()/255),4),bbox=bbox,
                cropped=bool(bbox and (bbox[0]<=2 or bbox[1]<=2 or bbox[2]>=im.shape[1]-3 or bbox[3]>=im.shape[0]-3)))

def verdict(m):
    if m['coverage']<0.03: return 'EMPTY'
    if m.get('luminance',1)<0.08: return 'DARK'
    if m['coverage']>0.92: return 'OVERFULL'
    if m.get('side_edge',m['edge_touch'])>0.35: return 'CROPPED'
    return 'FRAMED'

def collect(run):
    rows=[]
    for domain in sorted(p.name for p in (run).iterdir() if p.is_dir()):
        for stage in ('initial','revision'):
            frame=run/domain/stage/'reference'/'frame.png'
            if frame.is_file():
                m=frame_metrics(frame); rows.append(dict(domain=domain,stage=stage,frame=str(frame),**m,verdict=verdict(m)))
    return rows

def contact_sheet(rows,out):
    from PIL import Image,ImageDraw
    if not rows: return None
    cols=2; cell=384; label=26
    sheet=Image.new('RGB',(cols*cell,((len(rows)+1)//2)*(cell+label)),(24,24,24)); draw=ImageDraw.Draw(sheet)
    for i,row in enumerate(rows):
        x=(i%cols)*cell; y=(i//cols)*(cell+label)
        with Image.open(row['frame']) as im: sheet.paste(im.convert('RGB').resize((cell,cell)),(x,y+label))
        draw.text((x+8,y+6),f"{row['domain']} {row['stage']} {row['verdict']} cov={row['coverage']} edge={row['edge_touch']}",fill=(240,240,240))
    sheet.save(out); return out

FACTORS={'domain':('craft','surface'),'seed':(42,43),'attempts':(3,5),'resolution':(384,256)}
L8=[(0,0,0,0),(0,0,1,1),(0,1,0,1),(0,1,1,0),(1,0,0,1),(1,0,1,0),(1,1,0,0),(1,1,1,1)]

def taguchi_cells():
    keys=list(FACTORS)
    return [dict(zip(keys,(FACTORS[k][i] for k,i in zip(keys,row)))) for row in L8]

def factor_effects(cells):
    effects={}
    for factor,levels in FACTORS.items():
        effects[factor]={}
        for level in levels:
            rows=[r for r in cells if r['cell'][factor]==level and r.get('rows')]
            if rows:
                effects[factor][str(level)]=dict(
                    mean_edge=round(sum(x['edge_touch'] for r in rows for x in r['rows'])/sum(len(r['rows']) for r in rows),4),
                    mean_coverage=round(sum(x['coverage'] for r in rows for x in r['rows'])/sum(len(r['rows']) for r in rows),4),
                    framed=sum(x['verdict']=='FRAMED' for r in rows for x in r['rows']),
                    frames=sum(len(r['rows']) for r in rows))
    return effects

def run_taguchi(out):
    state_path=out/'taguchi-state.json'
    state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.is_file() else {'cells':[]}
    done={json.dumps(c['cell'],sort_keys=True) for c in state['cells'] if c.get('rows')}
    for cell in taguchi_cells():
        if json.dumps(cell,sort_keys=True) in done:
            print('BC03E FROB TAGUCHI skip completed',cell,flush=True); continue
        print('BC03E FROB TAGUCHI run',cell,flush=True); start=time.monotonic()
        cmd=[sys.executable,'-u','-m','tools.bc03_scene_architect','--domain',cell['domain'],'--seed',str(cell['seed']),
             '--attempts',str(cell['attempts']),'--resolution',str(cell['resolution']),'--pull']
        proc=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
        print(proc.stdout[-1500:],flush=True)
        run=None
        for line in proc.stdout.splitlines():
            if line.startswith('BC03E REPORT '): run=Path(line.split(' ',2)[2]).parent
        rows=collect(run) if run else []
        state['cells']=[c for c in state['cells'] if c['cell']!=cell]+[dict(cell=cell,run=str(run) if run else None,
            seconds=round(time.monotonic()-start,1),exit=proc.returncode,rows=rows)]
        state_path.write_text(json.dumps(state,indent=2),encoding='utf-8')
    rows=[r for c in state['cells'] for r in c.get('rows',[])]
    sheet=contact_sheet(rows,out/'taguchi-contact-sheet.png')
    report=dict(schema='mc.bc03e.frob.taguchi.v1',cells=state['cells'],effects=factor_effects(state['cells']),
                contact_sheet=str(sheet) if sheet else None)
    (out/'taguchi-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    for factor,levels in report['effects'].items(): print('BC03E FROB EFFECT',factor,levels,flush=True)
    print('BC03E FROB TAGUCHI DONE',out/'taguchi-report.json',flush=True)
    return report


def run_confirm(out):
    """Frozen confirmation: craft/surface x seed42/43, attempts=3, res=384.
    No corrective adjustments during the experiment. Per-cell reporting;
    framing, legibility (luminance), semantic and revision fidelity are
    assessed separately by a human from the contact sheet."""
    state_path=out/'confirm-state.json'
    state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.is_file() else {'cells':[]}
    done={(c['domain'],c['seed']) for c in state['cells'] if c.get('rows')}
    for domain in ('craft','surface'):
        for seed in (42,43):
            if (domain,seed) in done:
                print('BC03E CONFIRM skip completed',domain,seed,flush=True); continue
            print('BC03E CONFIRM run',domain,seed,flush=True); start=time.monotonic()
            proc=subprocess.run([sys.executable,'-u','-m','tools.bc03_scene_architect','--domain',domain,
                '--seed',str(seed),'--attempts','3','--resolution','384','--pull'],cwd=ROOT,text=True,capture_output=True)
            print(proc.stdout[-1200:],flush=True)
            run=None
            for line in proc.stdout.splitlines():
                if line.startswith('BC03E REPORT '): run=Path(line.split(' ',2)[2]).parent
            rows=collect(run) if run else []
            state['cells']=[c for c in state['cells'] if (c['domain'],c['seed'])!=(domain,seed)]+[dict(
                domain=domain,seed=seed,run=str(run) if run else None,exit=proc.returncode,
                seconds=round(time.monotonic()-start,1),rows=rows)]
            state_path.write_text(json.dumps(state,indent=2),encoding='utf-8')
    rows=[r for c in state['cells'] for r in c.get('rows',[])]
    sheet=contact_sheet(rows,out/'confirm-contact-sheet.png')
    report=dict(schema='mc.bc03e.frob.confirm.v1',frozen=dict(attempts=3,resolution=384),
                cells=state['cells'],contact_sheet=str(sheet) if sheet else None)
    (out/'confirm-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    for c in state['cells']:
        for r in c.get('rows',[]):
            print('BC03E CONFIRM',c['domain'],c['seed'],r['stage'],r['verdict'],
                  'coverage',r['coverage'],'side_edge',r.get('side_edge'),'luminance',r.get('luminance'),flush=True)
        if not c.get('rows'): print('BC03E CONFIRM',c['domain'],c['seed'],'NO_FRAMES exit',c['exit'],flush=True)
    print('BC03E CONFIRM DONE',out/'confirm-report.json',flush=True)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,help='Existing BC03E run directory to frob without rerunning')
    p.add_argument('--domains',default='space,craft,surface,subsurface')
    p.add_argument('--seed',type=int,default=42); p.add_argument('--taguchi',action='store_true',help='Run resumable L8 Taguchi screening over domain/seed/attempts/resolution'); p.add_argument('--confirm',action='store_true',help='Frozen confirmation: craft/surface x seed42/43, attempts=3, resolution=384, per-cell report')
    a=p.parse_args(argv)
    if a.confirm:
        out=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03E-FROB'; out.mkdir(parents=True,exist_ok=True)
        run_confirm(out); return 0
    if a.taguchi:
        out=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03E-FROB'; out.mkdir(parents=True,exist_ok=True)
        run_taguchi(out); return 0
    runs=[]
    if a.run: runs=[a.run]
    else:
        for domain in a.domains.split(','):
            print('BC03E FROB RUN',domain,flush=True)
            proc=subprocess.run([sys.executable,'-u','-m','tools.bc03_scene_architect','--domain',domain,'--seed',str(a.seed),'--pull'],cwd=ROOT,text=True,capture_output=True)
            print(proc.stdout[-2000:],flush=True)
            for line in proc.stdout.splitlines():
                if line.startswith('BC03E REPORT '): runs.append(Path(line.split(' ',2)[2]).parent)
    rows=[]
    for run in runs: rows+=collect(run)
    out=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03E-FROB'; out.mkdir(parents=True,exist_ok=True)
    sheet=contact_sheet(rows,out/'contact-sheet.png')
    report=dict(schema='mc.bc03e.frob.v1',rows=rows,contact_sheet=str(sheet) if sheet else None,
                verdict='PASS' if rows and all(r['verdict']=='FRAMED' for r in rows) else 'FAIL')
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    for r in rows: print('BC03E FROB',r['domain'],r['stage'],r['verdict'],'coverage',r['coverage'],'edge',r['edge_touch'],flush=True)
    print('BC03E FROB',report['verdict'],out/'report.json',flush=True)
    return 0 if report['verdict']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
