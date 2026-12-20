"""BC04A2: audit retained geometry without regeneration. Uses the recorded image when present; if it was reaped, a rebuilt image under the candidate tag is accepted only when its revision label matches the recorded upstream commit."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile
import uuid
from datetime import datetime, timezone
from tools import bc04_world_bakeoff as b

GUEST=Path(__file__).with_name('bc04_geometry_guest.py')
LABELS=('seed42','repeat42','seed43')

def canonical(records):
    result=[]
    for r in records:
        vs=[tuple(0.0 if x==0 else float(x) for x in v) for v in r['vertices']]
        if not all(len(v)==3 and all(math.isfinite(x) for x in v) for v in vs): raise ValueError('invalid vertex')
        faces=[]
        for f in r['faces']:
            if len(f)<3: raise ValueError('invalid face')
            ring=tuple(vs[i] for i in f)
            # Preserve winding; ignore cyclic start index.
            faces.append(min(ring[i:]+ring[:i] for i in range(len(ring))))
        edges=sorted(tuple(sorted(vs[i] for i in e)) for e in r['edges'])
        result.append((sorted(vs),sorted(faces),edges))
    return sorted(result)

def digest(records):
    return hashlib.sha256(json.dumps(canonical(records),separators=(',',':'),allow_nan=False).encode()).hexdigest()

def compare(a,c):
    import numpy as np
    from scipy.spatial import cKDTree
    x=np.array([v for r in a for v in r['vertices']],dtype=float)
    y=np.array([v for r in c for v in r['vertices']],dtype=float)
    if not len(x) or not len(y): raise ValueError('empty point set')
    d=np.concatenate((cKDTree(y).query(x)[0],cKDTree(x).query(y)[0]))
    scale=float(np.linalg.norm(np.maximum(x.max(0),y.max(0))-np.minimum(x.min(0),y.min(0))))
    exact=digest(a)==digest(c)
    return dict(canonical_exact=exact,vertex_distance_max=float(d.max()),vertex_distance_rms=float(np.sqrt(np.mean(d*d))),vertex_distance_p95=float(np.percentile(d,95)),bbox_diagonal=scale,relative_max=float(d.max()/scale) if scale else None,classification='CANONICAL_EXACT' if exact else 'COINCIDENT_VERTICES_DIFFERENT_CONNECTIVITY_OR_MULTIPLICITY' if d.max()==0 else 'NUMERICAL_OR_SPATIAL_DIFFERENCE')

def resolve_image(name,candidate):
    recorded=candidate['image']['id']
    if b.image(recorded): return recorded,dict(source='recorded',id=recorded)
    tag=b.CANDIDATES[name]['tag']; found=b.image(tag) or b.load_archive(name)
    if not found: raise RuntimeError(f"recorded image reaped and no rebuilt image under {tag}; rerun bc04_world_bakeoff --acquire to rebuild, then audit the new run")
    labels=found.get('labels') or {}
    if labels.get('org.opencontainers.image.revision')!=candidate.get('upstream_commit'):
        raise RuntimeError(f"rebuilt image {tag} revision {labels.get('org.opencontainers.image.revision')} != recorded upstream {candidate.get('upstream_commit')}")
    if labels.get('mc.bc04a.install_contract')!='required-submodules-v1':
        raise RuntimeError(f"rebuilt image {tag} lacks required-submodules-v1 install contract")
    return found['id'],dict(source='rebuilt_tag',tag=tag,id=found['id'],recorded_id=recorded)


def extract(image,scene,folder):
    folder.mkdir(parents=True,exist_ok=True)
    name='mc-bc04a2-'+uuid.uuid4().hex[:20]
    b.checked(['docker','image','inspect',image])
    b.checked(['docker','create','--name',name,'--pull','never','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','8g','--cpus','4','--pids-limit','512','--entrypoint','python',image,'/tmp/audit.py','/tmp/scene.blend','/tmp/geometry.json'])
    try:
        b.checked(['docker','cp',str(GUEST),name+':/tmp/audit.py'])
        b.checked(['docker','cp',str(scene),name+':/tmp/scene.blend'])
        b.logged(['docker','start','-a',name],folder/'docker.log',600)
        b.checked(['docker','cp',name+':/tmp/geometry.json',str(folder/'geometry.json')],300)
        return json.loads((folder/'geometry.json').read_text(encoding='utf-8'))
    finally: b.checked(['docker','rm','-f',name])

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--run',type=Path,required=True); a=p.parse_args(argv)
    source=a.run.resolve(); old=json.loads((source/'report.json').read_text(encoding='utf-8'))
    if old['schema']!='mc.bc04a.bakeoff.v1': raise ValueError('wrong source schema')
    out=b.ROOT/'runtime'/'reports'/'bc04-geometry-audit'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); out.mkdir(parents=True)
    report=dict(schema='mc.bc04a2.geometry.v1',source=str(source),source_report_sha256=b.sha(source/'report.json'),status='INCOMPLETE',production_admitted=False,candidates={}); path=out/'report.json'; b.write(path,report); print('BC04A2 REPORT',path,flush=True)
    try:
        for name in ('infinigen','infinidream'):
            candidate=old['candidates'][name]; target=report['candidates'][name]={}
            image_id,audit_image=resolve_image(name,candidate); target['audit_image']=audit_image
            for fac in b.FACTORIES:
                row=target[fac]={}; print('BC04A2 AUDIT',name,fac,flush=True)
                try:
                    samples=candidate['factories'][fac]['samples']; records=[]
                    if len(samples)!=3 or [s['seed'] for s in samples]!=[42,42,43]: raise ValueError('invalid samples')
                    for label,s in zip(LABELS,samples):
                        root=source/name/fac/label/'native'; scene=b.inside(root,s['scene']); frame=b.inside(root,s['frame'])
                        if s['status']!='RENDERED' or not s['cleanup'] or b.sha(scene)!=s['blend_sha256'] or b.frame_info(frame,old['settings']['resolution'])!=s['pixel_sha256']: raise ValueError('source artifact mismatch')
                        records.append(extract(image_id,scene,out/name/fac/label))
                    row.update(replay=compare(records[0],records[1]),different_seed=compare(records[0],records[2]),pixel_exact=samples[0]['pixel_sha256']==samples[1]['pixel_sha256'])
                    row['status']='PASS' if row['replay']['canonical_exact'] and not row['different_seed']['canonical_exact'] and row['pixel_exact'] else 'FAIL'
                except Exception as e: row.update(status='FAIL',error=str(e))
                b.write(path,report); print('BC04A2',name,fac,row['status'],row.get('replay',row.get('error')),flush=True)
        # Comparison sheet includes repeats, with candidate rows and factory/seed columns.
        from PIL import Image,ImageDraw
        sheet=Image.new('RGB',(9*208,2*240),'#191d23'); draw=ImageDraw.Draw(sheet)
        for i,name in enumerate(('infinigen','infinidream')):
            for j,fac in enumerate(b.FACTORIES):
                for k,(label,s) in enumerate(zip(LABELS,old['candidates'][name]['factories'][fac]['samples'])):
                    x=(j*3+k)*208; y=i*240
                    frame=b.inside(source/name/fac/label/'native',s['frame'])
                    with Image.open(frame) as im:
                        thumb=im.convert('RGB'); thumb.thumbnail((200,200)); sheet.paste(thumb,(x+4,y+36))
                    draw.text((x+4,y+3),f'{name} / {fac}\n{label}',fill='white')
        sheet.save(out/'review.png')
        report['status']='PASS' if all(c[fac]['status']=='PASS' for c in report['candidates'].values() for fac in b.FACTORIES) else 'FAIL'
    except Exception as e: report.update(status='FAIL',error=str(e))
    b.write(path,report); print('BC04A2',report['status'],path,flush=True); return int(report['status']!='PASS')

if __name__=='__main__': raise SystemExit(main())
