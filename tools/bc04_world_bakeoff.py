"""BC04A: upstream world construction bakeoff; component tests, not production admission."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
import sys as _sys
try: _sys.stdout.reconfigure(encoding='utf-8',errors='replace')
except Exception: pass
GUEST=Path(__file__).with_name('bc04_world_bakeoff_guest.py')
CANDIDATES={
 'infinigen':dict(repo='https://github.com/princeton-vl/infinigen.git',ref='refs/tags/v1.19.0',scope='native_asset_factory',tag='mc-bc04a-infinigen:local'),
 'infinidream':dict(repo='https://github.com/yichuanH/InfiniDream.git',ref='HEAD',scope='patched_infinigen_factories_only',tag='mc-bc04a-infinidream:local'),
 'scenecraft':dict(repo=None,paper='https://proceedings.mlr.press/v235/hu24g.html',scope='paper_only',blocker='No executable release of Hu et al. Blender-code SceneCraft verified; unrelated layout-guided SceneCraft is not a substitute.'),
 'll3m':dict(repo='https://github.com/threedle/ll3m.git',ref='HEAD',scope='hosted_client',blocker='Released demo requires hosted service login, accepted terms and Blender 4.4 add-on; no local backend verified.'),
 'code2worlds':dict(repo='https://github.com/AIGeeksGroup/Code2Worlds.git',ref='HEAD',scope='native_pipeline_blocked',blocker='Released object agents override provider configuration with blank keys/URLs and fixed models. Local coder/vision adapter and dependency qualification required.'),
 'worldstream':dict(repo='https://github.com/krennic999/WorldStream.git',ref='HEAD',scope='demo_only',blocker='Public repository describes code as coming soon; no executable release verified.'),
}
FACTORIES={'coral':'infinigen.assets.objects.corals.CoralFactory','rock':'infinigen.assets.objects.rocks.BoulderFactory','stair':'infinigen.assets.objects.elements.staircases.SpiralStaircaseFactory'}
BASE_DOCKER='''FROM python:3.11-bookworm
ARG REV
LABEL org.opencontainers.image.revision=$REV
ENV INFINIGEN_MINIMAL_INSTALL=True INFINIGEN_INSTALL_TERRAIN=False INFINIGEN_INSTALL_CUSTOMGT=False PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates libgl1 libegl1 libx11-6 libxext6 libxi6 libxrender1 libxkbcommon0 libsm6 libgomp1 libglib2.0-0 libxxf86vm1 libfontconfig1 libice6 libxfixes3 libxcursor1 libxinerama1 libxrandr2 libdbus-1-3 && rm -rf /var/lib/apt/lists/*
RUN git init /opt/infinigen && cd /opt/infinigen && git remote add origin https://github.com/princeton-vl/infinigen.git && git fetch --depth 1 origin "$REV" && git checkout --detach FETCH_HEAD && test "$(git rev-parse HEAD)" = "$REV"
WORKDIR /opt/infinigen
RUN python -m pip install --no-cache-dir -e . && python -m pip check
# Minimal install deliberately skips upstream's submodule initialization.
RUN git submodule update --init --recursive --depth 1 -- infinigen/infinigen_gpl infinigen/OcMesher && for module in infinigen/infinigen_gpl infinigen/OcMesher; do expected=$(git ls-tree HEAD "$module" | awk '{print $3}'); actual=$(git -C "$module" rev-parse HEAD); test -n "$expected" && test "$actual" = "$expected" || exit 1; done && test -f infinigen/infinigen_gpl/surfaces/snow.py && git submodule status --recursive -- infinigen/infinigen_gpl infinigen/OcMesher
RUN python -m infinigen_examples.generate_individual_assets --help
LABEL mc.bc04a.install_contract=required-submodules-v1
'''
DREAM_DOCKER='''ARG BASE
FROM ${BASE}
ARG REV
ARG BASE_REV
LABEL org.opencontainers.image.revision=$REV mc.bc04a.infinigen_revision=$BASE_REV
RUN git init /opt/infinidream && cd /opt/infinidream && git remote add origin https://github.com/yichuanH/InfiniDream.git && git fetch --depth 1 origin "$REV" && git checkout --detach FETCH_HEAD && test "$(git rev-parse HEAD)" = "$REV"
WORKDIR /opt/infinigen
RUN git apply --check /opt/infinidream/third_party/infinigen.patch && git apply /opt/infinidream/third_party/infinigen.patch && cp -r /opt/infinidream/third_party/infinigen_configs/* infinigen_examples/configs_nature/ && git diff --binary > /opt/bc04a-upstream.patch
RUN python -m infinigen_examples.generate_individual_assets --help
'''

def write(path,obj):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8'); tmp.replace(path)

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def checked(cmd,timeout=120):
    p=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,env={**os.environ,'GIT_TERMINAL_PROMPT':'0'})
    if p.returncode: raise RuntimeError(f'{cmd[0]} exit {p.returncode}: {p.stderr[-2000:]}')
    return p.stdout

def logged(cmd,path,timeout,heartbeat=30):
    # Stream child output to console and log together; a silent multi-minute
    # Docker build is indistinguishable from a hang. Heartbeat covers child
    # phases that print nothing.
    import queue
    start=time.monotonic(); lines=queue.Queue()
    with path.open('w',encoding='utf-8') as out:
        out.write(json.dumps(cmd)+'\n'); out.flush()
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',bufsize=1)
        def reader():
            for line in proc.stdout: lines.put(line)
            lines.put(None)
        threading.Thread(target=reader,daemon=True).start()
        code=None; last=time.monotonic()
        while code is None:
            if time.monotonic()-start>timeout:
                proc.kill(); out.write('\nTIMEOUT\n'); out.flush(); code=-1; break
            try: line=lines.get(timeout=1)
            except queue.Empty:
                if time.monotonic()-last>=heartbeat:
                    print(f'BC04A WAIT {int(time.monotonic()-start)}s elapsed; log {path}',flush=True); last=time.monotonic()
                continue
            if line is None: code=proc.wait(); break
            out.write(line); out.flush(); print(line,end='',flush=True); last=time.monotonic()
    if code: raise RuntimeError(f'command exit {code}; see {path}')
    return round(time.monotonic()-start,3)

def resolve(repo,ref):
    refs=[ref]+([ref+'^{}'] if ref.startswith('refs/tags/') else [])
    raw=checked(['git','ls-remote',repo,*refs]); values={l.split()[1]:l.split()[0] for l in raw.splitlines() if len(l.split())==2}
    commit=values.get(ref+'^{}',values.get(ref,''))
    if not re.fullmatch('[0-9a-f]{40}',commit): raise RuntimeError('unresolved upstream ref '+ref)
    return commit

def image(tag):
    try: raw=checked(['docker','image','inspect',tag])
    except RuntimeError: return None
    d=json.loads(raw)[0]; return dict(id=d['Id'],bytes=d['Size'],labels=d['Config'].get('Labels') or {},os=d['Os'])

def archive_path(name): return ROOT/'runtime'/'docker-images'/f'bc04a-{name}.tar'

def save_archive(name,tag):
    # Docker images get pruned externally; a saved tar under runtime/ is the
    # durable copy. Save once per image id, recorded in a sidecar.
    path=archive_path(name); found=image(tag)
    if not found: return None
    side=path.with_suffix('.json')
    if path.is_file() and side.is_file():
        try:
            if json.loads(side.read_text(encoding='utf-8')).get('id')==found['id']: return path
        except Exception: pass
    path.parent.mkdir(parents=True,exist_ok=True)
    print('BC04A SAVE',name,path,flush=True)
    try: checked(['docker','save','-o',str(path),tag],3600)
    except Exception as e: print('BC04A SAVE FAIL',name,e,flush=True); return None
    if not path.is_file(): return None
    write(side,dict(id=found['id'],tag=tag,bytes=path.stat().st_size,sha256=sha(path)))
    return path

def load_archive(name):
    path=archive_path(name)
    if not path.is_file(): return None
    print('BC04A LOAD',name,path,flush=True)
    try: checked(['docker','load','-i',str(path)],3600)
    except Exception as e: print('BC04A LOAD FAIL',name,e,flush=True); return None
    return image(CANDIDATES[name]['tag'])


def ensure_image(name,folder,a,base=None):
    spec=CANDIDATES[name]; tag=spec['tag']; found=image(tag)
    expected=resolve(spec['repo'],spec['ref']) if a.acquire else None
    def usable(x):
        if not x or x['os']!='linux': return False
        labels=x['labels']; rev=labels.get('org.opencontainers.image.revision','')
        if labels.get('mc.bc04a.install_contract')!='required-submodules-v1': return False
        return bool(re.fullmatch('[0-9a-f]{40}',rev)) and (expected is None or rev==expected) and (base is None or labels.get('mc.bc04a.base_image')==base['id'])
    if usable(found): save_archive(name,tag); return found
    if not found:
        loaded=load_archive(name)
        if usable(loaded): return loaded
    if not a.acquire: raise RuntimeError('compatible local image missing; use --acquire: '+tag)
    folder.mkdir(parents=True,exist_ok=True); print('BC04A BUILD',name,expected,folder/'build.log',flush=True)
    with tempfile.TemporaryDirectory(prefix='bc04a-build-') as tmp:
        context=Path(tmp); dockerfile=BASE_DOCKER if base is None else DREAM_DOCKER.replace('LABEL org.opencontainers.image.revision=$REV mc.bc04a.infinigen_revision=$BASE_REV','ARG BASE_ID\nLABEL org.opencontainers.image.revision=$REV mc.bc04a.infinigen_revision=$BASE_REV mc.bc04a.base_image=$BASE_ID')
        (context/'Dockerfile').write_text(dockerfile,encoding='utf-8')
        cmd=['docker','build','--progress=plain','--build-arg','REV='+expected,'-t',tag]
        if base:
            base_tag=CANDIDATES['infinigen']['tag']; current=image(base_tag)
            if not current or current['id']!=base['id']: raise RuntimeError('base image changed')
            cmd+=['--build-arg','BASE='+base_tag,'--build-arg','BASE_REV='+base['labels']['org.opencontainers.image.revision'],'--build-arg','BASE_ID='+base['id']]
        logged(cmd+[str(context)],folder/'build.log',a.build_timeout)
    found=image(tag)
    if not usable(found): raise RuntimeError('built image provenance mismatch')
    save_archive(name,tag)
    return found

def native_command(factory,seed,a):
    return ['python','-m','infinigen_examples.generate_individual_assets','--output_folder','/tmp/bc04a-output','-f',factory,'-n','1','--seed',str(seed),'--save_blend','--render','image','--resolution',f'{a.resolution}x{a.resolution}','--samples',str(a.samples),'--n_workers','1','--no_ground']

def frame_info(path,resolution):
    from PIL import Image
    with Image.open(path) as im:
        rgba=im.convert('RGBA')
        if rgba.size!=(resolution,resolution): raise RuntimeError('unexpected frame dimensions')
        if rgba.getchannel('A').getextrema()[1]==0 or not any(lo!=hi for lo,hi in rgba.convert('RGB').getextrema()): raise RuntimeError('blank native frame')
        return hashlib.sha256(rgba.tobytes()).hexdigest()

def inside(root,relative):
    p=(root/relative).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file(): raise RuntimeError('invalid artifact path')
    return p

def sample(im,factory,seed,folder,a,row):
    folder.mkdir(parents=True); name='mc-bc04a-'+uuid.uuid4().hex[:20]; row.update(container=name,seed=seed,status='INCOMPLETE')
    command=native_command(factory,seed,a)
    script='import subprocess,sys; subprocess.run('+repr(command)+',check=True); subprocess.run([sys.executable,"/tmp/bc04a-guest.py","/tmp/bc04a-output"],check=True)'
    created=False
    try:
        cmd=['docker','create','--name',name,'--label','mc.bc04a=true','--pull','never','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory',a.memory,'--cpus',str(a.cpus),'--pids-limit','512']
        for var in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'): cmd+=['-e',var+'='+str(a.cpus)]
        checked(cmd+['--entrypoint','python',im['id'],'-u','-c',script]); created=True
        checked(['docker','cp',str(GUEST),name+':/tmp/bc04a-guest.py'])
        try: row['seconds']=logged(['docker','start','-a',name],folder/'docker.log',a.timeout)
        finally: row['state']=json.loads(checked(['docker','inspect','--format','{{json .State}}',name]))
        if row['state'].get('ExitCode')!=0 or row['state'].get('Running'): raise RuntimeError('guest did not exit successfully')
        output=folder/'native'; output.mkdir(); checked(['docker','cp',name+':/tmp/bc04a-output/.',str(output)],timeout=300)
        ev=json.loads((output/'geometry.json').read_text(encoding='utf-8')); frame=inside(output,ev['frame']); blend=inside(output,ev['scene'])
        if ev['faces']<=0 or blend.stat().st_size<100: raise RuntimeError('empty scene')
        row.update(ev,pixel_sha256=frame_info(frame,a.resolution),blend_sha256=sha(blend),artifact_bytes=sum(p.stat().st_size for p in output.rglob('*') if p.is_file()),status='RENDERED')
    except Exception as e:
        row.update(status='FAIL',error=str(e))
        if created and row.get('state',{}).get('Running') is False and not (folder/'native').exists():
            try:
                (folder/'native').mkdir(); checked(['docker','cp',name+':/tmp/bc04a-output/.',str(folder/'native')],timeout=300); row['partial_artifacts_retained']=True
            except Exception as copy_error: row['partial_artifacts_error']=str(copy_error)
    finally:
        if created:
            try: checked(['docker','rm','-f',name]); row['cleanup']=True
            except Exception as e: row.update(cleanup=False,status='FAIL',cleanup_error=str(e))
    print('BC04A',folder.parent.name,folder.name,row['status'],row.get('seconds',''),row.get('error',''),flush=True)

def evaluate(rows):
    if len(rows)!=3 or not all(r.get('status')=='RENDERED' and r.get('cleanup') for r in rows): return dict(complete=False,geometry_exact=False,pixel_exact=False,seed_shape_varies=False)
    a,b,c=rows
    return dict(complete=True,geometry_exact=a['geometry_sha256']==b['geometry_sha256'],pixel_exact=a['pixel_sha256']==b['pixel_sha256'],seed_shape_varies=a['shape_sha256']!=c['shape_sha256'])

def contact(run,report):
    from PIL import Image,ImageDraw
    tiles=[]
    for name,candidate in report['candidates'].items():
        for fac,item in candidate.get('factories',{}).items():
            for label,row in zip(('seed42','repeat42','seed43'),item['samples']):
                if label=='repeat42' or row.get('status')!='RENDERED': continue
                frame=inside(run/name/fac/label/'native',row['frame'])
                with Image.open(frame) as im:
                    thumb=im.convert('RGBA'); thumb.thumbnail((256,256)); tile=Image.new('RGB',(280,294),'#191d23'); tile.paste(thumb,((280-thumb.width)//2,30),thumb)
                ImageDraw.Draw(tile).text((8,8),f'{name} / {fac} / {label}',fill='white'); tiles.append(tile)
    if not tiles: return
    cols=min(4,len(tiles)); out=Image.new('RGB',(280*cols,294*((len(tiles)+cols-1)//cols)),'#101216')
    for i,t in enumerate(tiles): out.paste(t,(280*(i%cols),294*(i//cols)))
    out.save(run/'review.png')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidates',nargs='+',choices=[*CANDIDATES,'all'],default=['all']); p.add_argument('--factories',nargs='+',choices=FACTORIES,default=list(FACTORIES))
    p.add_argument('--acquire',action='store_true',help='Resolve upstream Git refs and build isolated images; downloads dependencies'); p.add_argument('--inventory',action='store_true',help='Report source/release status only')
    p.add_argument('--resolution',type=int,default=384); p.add_argument('--samples',type=int,default=16); p.add_argument('--cpus',type=int,default=4); p.add_argument('--memory',default='8g'); p.add_argument('--timeout',type=int,default=600); p.add_argument('--build-timeout',type=int,default=3600)
    a=p.parse_args(argv)
    if not (64<=a.resolution<=1024 and 1<=a.samples<=128 and 1<=a.cpus<=16 and a.timeout>0 and a.build_timeout>0): p.error('invalid resource limits')
    selected=list(CANDIDATES) if 'all' in a.candidates else list(dict.fromkeys(a.candidates))
    run=ROOT/'runtime'/'reports'/'bc04-world-bakeoff'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); run.mkdir(parents=True)
    report=dict(schema='mc.bc04a.bakeoff.v1',status='INCOMPLETE',production_admitted=False,full_pipeline_qualified=False,settings=vars(a),candidates={}); path=run/'report.json'; print('BC04A REPORT',path,flush=True); write(path,report)
    base=None
    base_error=None
    for name in selected:
        spec=CANDIDATES[name]; row=report['candidates'][name]=dict(spec,status='INCOMPLETE')
        try:
            if a.inventory or 'blocker' in spec:
                if a.acquire and spec.get('repo'): row['upstream_commit']=resolve(spec['repo'],spec['ref'])
                row['status']='BLOCKED' if 'blocker' in spec else 'NOT_RUN'
            else:
                if base_error is not None:
                    row['shared_setup_failure']=True
                    row['shared_build_log']=str(run/'infinigen'/'build.log')
                    raise RuntimeError('shared Infinigen setup already failed: '+base_error)
                if base is None:
                    try:
                        base=ensure_image('infinigen',run/'infinigen',a)
                    except Exception as e:
                        base_error=str(e)
                        row['shared_build_log']=str(run/'infinigen'/'build.log')
                        raise
                im=base if name=='infinigen' else ensure_image(name,run/name,a,base); row.update(image=im,upstream_commit=im['labels']['org.opencontainers.image.revision'],factories={})
                for fac in dict.fromkeys(a.factories):
                    item=row['factories'][fac]=dict(factory=FACTORIES[fac],samples=[])
                    for label,seed in (('seed42',42),('repeat42',42),('seed43',43)):
                        result={}; item['samples'].append(result); print('BC04A START',name,fac,label,flush=True); sample(im,FACTORIES[fac],seed,run/name/fac/label,a,result); write(path,report)
                        if result['status']!='RENDERED': break
                    item['checks']=evaluate(item['samples']); write(path,report)
                row['status']='COMPONENT_PASS' if all(all(f['checks'].values()) for f in row['factories'].values()) else 'COMPONENT_FAIL'
        except Exception as e: row.update(status='SETUP_FAIL',error=str(e))
        print('BC04A',name,row['status'],row.get('blocker',row.get('error','')),flush=True); write(path,report)
    statuses=[r['status'] for r in report['candidates'].values()]
    report['status']='INVENTORY_ONLY' if a.inventory else 'FAIL' if any(s.endswith('FAIL') for s in statuses) else 'PARTIAL' if any(s!='COMPONENT_PASS' for s in statuses) else 'COMPONENT_PASS'
    try: contact(run,report)
    except Exception as e: report['review_error']=str(e)
    write(path,report); print('BC04A',report['status'],path,flush=True)
    return 0 if report['status'] in ('COMPONENT_PASS','INVENTORY_ONLY') else 2 if report['status']=='PARTIAL' else 1

if __name__=='__main__': raise SystemExit(main())
