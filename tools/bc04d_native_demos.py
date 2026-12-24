"""BC04D native demonstration bake-off.

Run existing sophisticated generators with their native demos, not our
elementary reimplementations. Each candidate: native demo command, image
acquisition, contact-sheet frame, mechanism notes. Missing images are
acquired; failures are recorded with evidence, never substituted.
"""
from __future__ import annotations
import argparse, json, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
import sys as _sys
try: _sys.stdout.reconfigure(encoding='utf-8',errors='replace')
except Exception: pass
CANDIDATES={
 'infinigen':dict(licence='BSD-3 (GPL submodule obligation)',
   demo='native factories coral/rock/stair via qualified BC04A images',
   command=[sys.executable,'-u','-m','tools.bc04_world_bakeoff','--acquire','--candidates','infinigen']),
 'infinigen-indoors':dict(licence='BSD-3, Infinigen 1.4+',
   demo='native single-room interior, fast_solve overhead, qualified infinigen image',
   command='indoors'),
 'blenderproc':dict(licence='GPL-3.0; asset licences per source',
   demo='native BlenderProc example scene (pip, own Blender)',
   command=None,pending='image build: blenderproc example at pinned release'),
 'geometry-nodes-assets':dict(licence='per-asset; record provenance',
   demo='existing sophisticated GN procedural asset, native graph',
   command=None,pending='select asset with licence + provenance recorded'),
}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--only',choices=list(CANDIDATES)); a=p.parse_args(argv)
    out=ROOT/'runtime'/'reports'/'bc04d-native-demos';out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for name,c in CANDIDATES.items():
        if a.only and name!=a.only: continue
        if not c['command']:
            print('BC04D PENDING',name,c['pending'],flush=True)
            rows.append(dict(candidate=name,status='PENDING',reason=c['pending'],licence=c['licence'],demo=c['demo']));continue
        print('BC04D RUN',name,c['demo'],flush=True);start=time.monotonic()
        if c['command']=='indoors':
            mount=f"{out}:/out"
            df=out/'indoors.Dockerfile';df.write_text('FROM mc-bc04a-infinigen:local\nRUN python -m pip install --no-cache-dir pyyaml\n',encoding='utf-8')
            subprocess.run(['docker','build','-t','mc-bc04d-indoors:local','-f',str(df),str(out)],cwd=ROOT,timeout=1800)
            base=['docker','run','--rm','--network','none','--memory','8g','--cpus','4','-v',mount,'mc-bc04d-indoors:local','python','-m','infinigen_examples.generate_indoors','--seed','0']
            cmds=[base+['--task','coarse','--output_folder','/out/indoors/coarse','-g','fast_solve.gin','overhead.gin','singleroom.gin','-p','compose_indoors.terrain_enabled=False','restrict_solving.solve_max_rooms=1','compose_indoors.invisible_room_ceilings_enabled=True','compose_indoors.restrict_single_supported_roomtype=True'],
                  ['docker','run','--rm','--network','none','--memory','8g','--cpus','4','-v',mount,'mc-bc04d-indoors:local','python','-c',
                   "import bpy; bpy.ops.wm.open_mainfile(filepath='/out/indoors/coarse/scene.blend'); s=bpy.context.scene; s.render.engine='CYCLES'; s.cycles.samples=32; s.cycles.device='CPU'; s.render.resolution_x=768; s.render.resolution_y=768; s.render.filepath='/out/indoors/frame.png'; bpy.ops.render.render(write_still=True)"]]
            proc=None
            if (out/'indoors'/'coarse'/'scene.blend').exists(): cmds=cmds[1:];print('BC04D RESUME coarse scene.blend exists, render only',flush=True)
            for cmd in cmds:
                print('BC04D CMD',' '.join(cmd[-6:]),flush=True)
                proc=subprocess.run(cmd,cwd=ROOT,text=True,encoding='utf-8',errors='replace',timeout=3600)
                if proc.returncode: break
        else:
            proc=subprocess.run(c['command'],cwd=ROOT,text=True,capture_output=True,encoding='utf-8',errors='replace')
            print((proc.stdout or '')[-2000:],flush=True)
        rows.append(dict(candidate=name,status='PASS' if proc.returncode==0 else 'FAIL',
            exit=proc.returncode,seconds=round(time.monotonic()-start,1),licence=c['licence'],demo=c['demo']))
    (out/'report.json').write_text(json.dumps(dict(schema='mc.bc04d.v1',cells=rows),indent=2),encoding='utf-8')
    print('BC04D DONE',out/'report.json',flush=True);return 0
if __name__=='__main__': raise SystemExit(main())
