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
   command='blenderproc'),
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
        print('BC04D RUN',name,c['demo'],flush=True);start=time.monotonic();start_wall=time.time()
        if c['command']=='blenderproc':
            mount=f"{out}:/out"
            df=out/'blenderproc.Dockerfile';df.write_text('FROM python:3.11-slim-bookworm\nRUN apt-get update && apt-get install -y --no-install-recommends libgl1 libx11-6 libxi6 libxkbcommon0 libxrender1 libxext6 libxfixes3 libsm6 libice6 libglib2.0-0 git wget xz-utils && rm -rf /var/lib/apt/lists/* && python -m pip install --no-cache-dir blenderproc==2.7.1 imageio h5py && wget -q --header="User-Agent: Mozilla/5.0" https://mirrors.ocf.berkeley.edu/blender/release/Blender3.5/blender-3.5.1-linux-x64.tar.xz -O /tmp/blender.tar.xz && tar -xf /tmp/blender.tar.xz -C /opt && rm /tmp/blender.tar.xz && git clone --depth 1 --branch v2.7.1 https://github.com/DLR-RM/BlenderProc.git /opt/BlenderProc && test -f /opt/BlenderProc/examples/resources/camera_positions && test -f /opt/BlenderProc/examples/resources/scene.obj && blenderproc run --custom-blender-path=/opt/blender-3.5.1-linux-x64 /opt/BlenderProc/examples/basics/basic/main.py /opt/BlenderProc/examples/resources/camera_positions /opt/BlenderProc/examples/resources/scene.obj /tmp/bproc-qualify\n',encoding='utf-8')
            script=out/'blenderproc_example.py';script.write_text(
"import blenderproc as bproc, numpy as np\n"
"bproc.init()\n"
"objs=[]\n"
"for i,kind in enumerate(['MONKEY','CUBE','SPHERE','CONE','CYLINDER']):\n"
"    o=bproc.object.create_primitive(kind);o.set_location([i*2.2-4.4,0,1.0]);o.enable_rigidbody(active=True);objs.append(o)\n"
"ground=bproc.object.create_primitive('PLANE',scale=[8,8,1]);ground.enable_rigidbody(active=False)\n"
"bproc.object.simulate_physics_and_fix_final_poses(min_simulation_time=2,max_simulation_time=4,check_object_interval=1)\n"
"light=bproc.types.Light();light.set_type('POINT');light.set_location([5,-5,8]);light.set_energy(800)\n"
"bproc.camera.set_resolution(768,768)\n"
"cam=bproc.math.build_transformation_mat([0,-11,6],[1.05,0,0])\n"
"bproc.camera.add_camera_pose(cam)\n"
"bproc.renderer.set_render_devices(use_only_cpu=True)\n"
"bproc.renderer.set_max_amount_of_samples(32)\n"
"data=bproc.renderer.render()\n"
"import imageio.v2 as imageio;imageio.imwrite('/out/blenderproc/frame.png',data['colors'][0])\n"
"print('BLENDERPROC EXAMPLE DONE',len(objs))\n",encoding='utf-8')
            (out/'blenderproc').mkdir(exist_ok=True)
            build=subprocess.run(['docker','build','-t','mc-bc04d-blenderproc:local','-f',str(df),str(out)],cwd=ROOT,timeout=1800)
            assert build.returncode==0,'blenderproc image build failed'
            proc=subprocess.run(['docker','run','--rm','--network','none','--memory','8g','--cpus','4','-v',mount,'mc-bc04d-blenderproc:local','bash','-c','blenderproc run --custom-blender-path=/opt/blender-3.5.1-linux-x64 /opt/BlenderProc/examples/basics/basic/main.py /opt/BlenderProc/examples/resources/camera_positions /opt/BlenderProc/examples/resources/scene.obj /out/blenderproc/output && python -c "import h5py,imageio.v2 as i,glob; f=sorted(glob.glob(\'/out/blenderproc/output/*.hdf5\'))[0]; i.imwrite(\'/out/blenderproc/frame.png\',h5py.File(f)[\'colors\'][:])"'],cwd=ROOT,text=True,encoding='utf-8',errors='replace',timeout=3600)
        elif c['command']=='indoors':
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
        frame=out/name/'frame.png'; fresh=frame.exists() and frame.stat().st_mtime>=start_wall
        ok=proc.returncode==0 and (name!='blenderproc' or fresh)
        rows.append(dict(candidate=name,status='PASS' if ok else 'FAIL',
            exit=proc.returncode,seconds=round(time.monotonic()-start,1),licence=c['licence'],demo=c['demo']))
    (out/'report.json').write_text(json.dumps(dict(schema='mc.bc04d.v1',cells=rows),indent=2),encoding='utf-8')
    print('BC04D DONE',out/'report.json',flush=True);return 0 if all(r['status']=='PASS' for r in rows) else 1
if __name__=='__main__': raise SystemExit(main())
