"""Disposable canonical project-document and bounded geometry authority.

Native Game Editor owns its starter, project paths and atomic document writes.
SQLite retains immutable document versions and receipts. No game scripts execute,
no renderer is started, and no production project is opened or modified.
"""
from __future__ import annotations
import argparse, io, json, math, re, sqlite3, stat, tempfile, uuid, zipfile
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d4 as prior, backend_completeness_bc02d3 as p
ROOT=b.ROOT
AUTH='bc02d5-disposable'
GAME={'P09','P11','P12','P13','P14'}
NEW={
 'P09':('main_computer/viewport_routes_game.py','ViewportGameRoutesMixin._game_starter_project / _game_atomic_write','Native starter document, scoped immutable revisions and receipt.'),
 'P11':('main_computer/viewport_routes_game.py','ViewportGameRoutesMixin._game_require_hash / _game_atomic_write','Bounded name edit; stale revision and external modifications refused.'),
 'P12':('tools/backend_completeness_bc02d5.py','Construction.project_operation','Pinned document-only duplication through native project writer; no asset tree claim.'),
 'P13':('tools/backend_completeness_bc02d5.py','read_bundle / Construction.publish','Strict bounded canonical document bundle import; no arbitrary ZIP extraction.'),
 'P14':('tools/backend_completeness_bc02d5.py','make_bundle','Historical document-only export with manifest and digest; no full asset tree claim.'),
 'E84':('tools/backend_completeness_bc02d5.py','verify_cube','New bounded closed unit-cube verification; not general physical invariant solver.'),
}
SCHEMA='mc.bc02d5.project-document-bundle.v1'
SLUG=re.compile(r'bc5-[a-z0-9]{32}\Z')
VERSION=re.compile(r'v[1-9][0-9]{0,5}\Z')

def name(value):
    b.check(isinstance(value,str) and 0<len(value.strip())<=80 and value==value.strip() and all(ord(x)>=32 and ord(x)!=127 for x in value));return value

def document(raw):
    x=prior.parse_json(raw);b.check(isinstance(x,dict) and type(x.get('version')) is int and x['version']>=1 and isinstance(x.get('id'),str) and isinstance(x.get('name'),str))
    scenes=x.get('scenes');b.check(isinstance(scenes,list) and 0<len(scenes)<=32 and all(isinstance(s,dict) and isinstance(s.get('id'),str) and isinstance(s.get('objects'),list) for s in scenes))
    ids=[s['id'] for s in scenes];b.check(len(set(ids))==len(ids) and x.get('activeSceneId') in ids and isinstance(x.get('settings'),dict));name(x['name']);return x

def encode(x):return (json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
def project_ref(id,v,raw):
    return p.ref(id,'game-project','v'+str(v),sha256=p.sha(raw),name=document(raw)['name'])|{'authority':AUTH}
def document_ref(row):
    return p.ref(row['id']+'-document','game-document','v'+str(row['version']),sha256=row['sha256'],size=len(row['document']),media_type='application/json')|{'authority':AUTH}

def make_bundle(raw,version):
    x=document(raw);b.check(isinstance(version,str) and VERSION.fullmatch(version));manifest={'schema':SCHEMA,'project_id':x['id'],'project_version':version,'files':{'project.json':{'sha256':p.sha(raw),'size':len(raw)}}}
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED) as z:
        # Fixed archive metadata avoids incidental time-based digest variation.
        for n,content in [('manifest.json',p.canonical(manifest).encode()),('project.json',raw)]:
            info=zipfile.ZipInfo(n);info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,content)
    return f.getvalue()

def read_bundle(raw):
    b.check(len(raw)<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist();b.check(len(infos)==2 and {x.filename for x in infos}=={'manifest.json','project.json'})
            b.check(all(not x.is_dir() and not x.flag_bits&1 and stat.S_IFMT(x.external_attr>>16) in (0,stat.S_IFREG) and x.file_size<=b.MAX_BODY for x in infos),422,'INVALID_SCHEMA')
            b.check(sum(x.file_size for x in infos)<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE')
            m=prior.parse_json(z.read('manifest.json'));content=z.read('project.json')
        x=document(content);b.check(isinstance(m,dict) and set(m)=={'schema','project_id','project_version','files'} and m['schema']==SCHEMA and m['project_id']==x['id'] and isinstance(m['project_version'],str) and VERSION.fullmatch(m['project_version']) and m['files']=={'project.json':{'sha256':p.sha(content),'size':len(content)}})
        return content,m
    except b.Problem:raise
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError,ValueError,KeyError,TypeError,OSError) as exc:raise b.Problem(422,'INVALID_SCHEMA') from exc

# The restricted invariant is a closed, consistently wound axis-aligned unit
# cube, represented by 8 vertices and 12 triangles. No general mesh claim.
def verify_cube(mesh,tolerance):
    b.check(isinstance(tolerance,dict) and set(tolerance)=={'absolute'} and type(tolerance['absolute']) in (int,float) and 0<tolerance['absolute']<=1e-6)
    eps=tolerance['absolute']
    if not isinstance(mesh,dict) or set(mesh)!={'units','vertices','triangles'} or mesh['units']!='m':return False
    vs,fs=mesh['vertices'],mesh['triangles']
    if not isinstance(vs,list) or len(vs)!=8 or not isinstance(fs,list) or len(fs)!=12:return False
    if not all(isinstance(v,list) and len(v)==3 and all(type(q) in (int,float) and abs(q)<=1e6 and math.isfinite(q) for q in v) for v in vs):return False
    lo=[min(v[k] for v in vs) for k in range(3)];hi=[max(v[k] for v in vs) for k in range(3)]
    if any(abs(h-l-1)>eps for l,h in zip(lo,hi)):return False
    corners=[]
    for v in vs:
        if any(min(abs(q-l),abs(q-h))>eps for q,l,h in zip(v,lo,hi)):return False
        corners.append(tuple(int(abs(q-h)<abs(q-l)) for q,l,h in zip(v,lo,hi)))
    if len(set(corners))!=8:return False
    edges=Counter();planes=Counter();volume=0.0
    for f in fs:
        if not isinstance(f,list) or len(f)!=3 or not all(type(q) is int and 0<=q<8 for q in f) or len(set(f))!=3:return False
        a,c,d=(corners[q] for q in f);plane=[(k,a[k]) for k in range(3) if a[k]==c[k]==d[k]]
        if len(plane)!=1:return False
        planes[plane[0]]+=1
        for u,v in zip(f,f[1:]+f[:1]):edges[u,v]+=1
        volume+=a[0]*(c[1]*d[2]-c[2]*d[1])+a[1]*(c[2]*d[0]-c[0]*d[2])+a[2]*(c[0]*d[1]-c[1]*d[0])
    return len(planes)==6 and all(n==2 for n in planes.values()) and all(n==1 and edges[v,u]==1 for (u,v),n in edges.items()) and abs(abs(volume)/6-1)<=eps

class Construction(prior.Intelligence):
    def __init__(self,root,registry):
        super().__init__(root,registry)
        for st in self.stores.values():
            with closing(st.connect()) as c:c.executescript('CREATE TABLE IF NOT EXISTS game_versions(id TEXT NOT NULL,version INTEGER NOT NULL,document BLOB NOT NULL,sha256 TEXT NOT NULL,PRIMARY KEY(id,version));')
    def native_game(self,principal):
        from main_computer.game_web_loader import GameWebLoaderError
        try:return self.game(principal)
        except (GameWebLoaderError,ImportError) as exc:raise b.Problem(503,'DEPENDENCY_UNAVAILABLE') from exc
    def game_root(self,principal,id):
        b.check(isinstance(id,str) and SLUG.fullmatch(id),404,'NOT_FOUND')
        root=self.scope(principal)/'game_projects'/id;p.safe_dir(root);return root
    def row(self,c,id,version=None):
        b.check(isinstance(id,str) and SLUG.fullmatch(id),404,'NOT_FOUND')
        if version is None:row=c.execute('SELECT * FROM game_versions WHERE id=? ORDER BY version DESC LIMIT 1',(id,)).fetchone()
        else:
            b.check(isinstance(version,str) and VERSION.fullmatch(version));row=c.execute('SELECT * FROM game_versions WHERE id=? AND version=?',(id,int(version[1:]))).fetchone()
        b.check(row is not None,404,'NOT_FOUND');b.check(p.sha(row['document'])==row['sha256'],409,'RECONCILIATION_REQUIRED');return row
    def check_head(self,c,principal,id):
        row=self.row(c,id);root=self.game_root(principal,id);f=root/'project.json';p.read_file(f,len(row['document']),row['sha256'])
        # Bounded document-only workspace. Do not silently omit asset files.
        b.check(all(x.resolve()==x.absolute() and (x==f or (x.is_dir() and x.parent==root and x.name in {'assets','scripts','data','builds'})) for x in root.rglob('*')),409,'RECONCILIATION_REQUIRED')
        return row
    def verify_managed(self,c,principal):
        ids={r[0] for r in c.execute('SELECT DISTINCT id FROM game_versions')}
        root=self.scope(principal)/'game_projects';p.safe_dir(root)
        found={f.name for f in root.iterdir() if SLUG.fullmatch(f.name)}
        b.check(found==ids,409,'RECONCILIATION_REQUIRED')
        for id in ids:self.check_head(c,principal,id)
        return ids
    def publish(self,c,principal,id,raw,expected):
        g=self.native_game(principal);root=self.game_root(principal,id);f=root/'project.json'
        b.check(len(raw)<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE');doc=document(raw);b.check(doc['id']==id)
        n,total=c.execute('SELECT count(*),coalesce(sum(length(document)),0) FROM game_versions').fetchone();b.check(n<32 and total+len(raw)<=8*b.MAX_BODY,429,'RESOURCE_LIMIT')
        if expected==0:
            b.check(not root.exists() and c.execute('SELECT 1 FROM game_versions WHERE id=?',(id,)).fetchone() is None,409,'CONFLICT')
            g._game_create_project_dirs(root)
        else:
            old=self.check_head(c,principal,id);b.check(old['version']==expected,409,'STALE_VERSION');g._game_require_hash(f,old['sha256'])
        g._game_atomic_write(f,raw);p.read_file(f,len(raw),p.sha(raw));c.execute('INSERT INTO game_versions VALUES(?,?,?,?)',(id,expected+1,raw,p.sha(raw)))
        return project_ref(id,expected+1,raw)
    def project_operation(self,eid,principal,params,req,key,st,c):
        g=self.native_game(principal);id=params.get('project_id')
        if eid=='P09':
            b.check(req.get('template') is None,501,'CAPABILITY_NOT_IMPLEMENTED');id='bc5-'+uuid.uuid4().hex;raw=encode(g._game_starter_project(id,name(req['name'])));r=self.publish(c,principal,id,raw,0)
        elif eid=='P11':
            row=self.check_head(c,principal,id);b.check(type(req['expected_version']) is int and req['expected_version']==row['version'],409,'STALE_VERSION');edit=prior.parse_json(self.source(st,c,req['changes']));b.check(isinstance(edit,dict) and set(edit)=={'name'});doc=document(row['document']);doc['name']=name(edit['name']);r=self.publish(c,principal,id,encode(doc),row['version'])
        elif eid=='P12':
            self.check_head(c,principal,id);row=self.row(c,id,req['version']);doc=document(row['document']);id='bc5-'+uuid.uuid4().hex;doc.update(id=id,name=name(req['name']));r=self.publish(c,principal,id,encode(doc),0)
        elif eid=='P13':
            raw,m=read_bundle(self.source(st,c,req['artifact']));doc=document(raw)
            # Admit only the canonical starter document, allowing identity and
            # name variations. Arbitrary scripts or modified worlds not admitted.
            b.check(doc==g._game_starter_project(doc['id'],doc['name']),422,'INVALID_SCHEMA');id='bc5-'+uuid.uuid4().hex;doc.update(id=id,name=name(req['name']));r=self.publish(c,principal,id,encode(doc),0);return st.job(c,key,eid,[r])
        else:
            self.check_head(c,principal,id);row=self.row(c,id,req['version']);raw=make_bundle(row['document'],req['version']);art=st.put(c,p.uid('artifact'),0,'artifact','application/zip',raw);return st.job(c,key,eid,[art])
        return {'project':r,'receipt':st.receipt(c,key,eid,[r])}
    def invoke(self,e,principal,params,req,raw,key):
        eid=e['id'];self.scope(principal) if eid in NEW else None
        if eid=='E114':
            self.scope(principal);b.check(req['scope'] in ('backend','all'));return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog_rows(self.registry)]}
        if eid in {'E87','S10'} and re.fullmatch(r'bc5-[a-z0-9]{32}-document',params.get('object_id','')):
            self.scope(principal);st=self.stores[principal];id=params['object_id'].removesuffix('-document')
            with st.transaction() as c:
                self.verify_managed(c,principal);row=self.row(c,id,req['version'])
                return row['document'] if eid=='S10' else {'object':document_ref(row)}
        if eid in {'P08','P10','P15'}:
            # Keep incumbent discovery and native metadata; add versioned
            # identity to our own managed projects, checking actual bytes first.
            st=self.stores[principal] if principal in self.stores else None
            if st:
                with st.transaction() as c:
                    ids=self.verify_managed(c,principal)
                    if eid!='P08' and params['project_id'] in ids:
                        row=self.check_head(c,principal,params['project_id'])
                        if eid=='P10':
                            r=project_ref(row['id'],row['version'],row['document']);return {'project':r,'document':document_ref(row)}
                    result=super().invoke(e,principal,params,req,raw,key)
                    if eid=='P08':
                        result['projects']=[project_ref(x['id'],r['version'],r['document']) if x['id'] in ids and (r:=self.row(c,x['id'])) is not None else x for x in result['projects']]
                    return result
        if eid not in NEW:return super().invoke(e,principal,params,req,raw,key)
        st=self.stores[principal];sig=b.digest({'params':params,'request':req})
        try:
            with st.transaction() as c:
                if eid in GAME:self.verify_managed(c,principal)
                old=c.execute('SELECT fingerprint,result FROM replay WHERE endpoint=? AND intention=?',(eid,key)).fetchone()
                if old:
                    b.check(old[0]==sig,409,'IDEMPOTENCY_CONFLICT');result=json.loads(old[1]);return result
                b.check(c.execute('SELECT count(*) FROM replay').fetchone()[0]<256,429,'RESOURCE_LIMIT')
                if eid=='E84':
                    invariants=prior.parse_json(self.source(st,c,req['invariants']));b.check(invariants=={'kind':'closed-unit-cube'})
                    mesh=prior.parse_json(self.source(st,c,req['object']));valid=verify_cube(mesh,req['tolerance']);id=p.uid('record');r=st.put(c,id,0,'record','application/json',p.canonical({'id':id,'accepted':valid,'object_sha256':req['object']['sha256'],'invariant':'closed-unit-cube'}).encode());out=st.job(c,key,eid,[r])
                else:out=self.project_operation(eid,principal,params,req,key,st,c)
                c.execute('INSERT INTO replay VALUES(?,?,?,?)',(eid,key,sig,p.canonical(out)));return out
        except b.Problem:raise
        except (OSError,sqlite3.Error,RuntimeError):raise b.Problem(409,'RECONCILIATION_REQUIRED')
        except (TypeError,KeyError,ValueError):raise b.Problem(422,'INVALID_SCHEMA')

@contextmanager
def surface(root,registry=None):
    r=registry or b.Registry();a=Construction(root,r)
    try:
        with b.isolated_server('incumbent',r,incumbent=a,drain_requests=True) as (s,url):yield a,s,url
    finally:a.close()

def catalog_rows(registry=None):
    rows=prior.catalog_rows(registry)
    gaps={'E69':'Native canonical scene geometry mutation and renderer schema verification outstanding.','E70':'Qualified Blender generation and native mesh import/revision authority outstanding.','E82':'Native Astrometric core integrates null rays, not the required massive-particle circular orbit.','E83':'Native Schwarzschild null-ray solver is not flat-space reference renderer.','E73':'Native SVG fallback has fixed atlas dimensions; 16x16 renderer contract unverified.','P19':'Native GPU Forge 16x16 bake and project binding require actual admitted renderer.','E76':'Game runtime and independent deterministic stepping authority needed.','E77':'Native deterministic tick control not established.','E78':'Native tick input receipt and ordering not established.','E79':'Native independent snapshot authority not established.','E80':'Native runtime save/restore not established.','P23':'Renderer-specific camera admission and scientific-state isolation needed.','P24':'Isolated renderer frame identity needed.','P25':'Isolated renderer stream identity and reconnect needed.','P26':'Disposable renderer lifecycle admission required.'}
    for row in rows:
        eid=row['endpoint_id']
        if eid in NEW:
            f,s,reason=NEW[eid];row.update(status='BOUND_UNVERIFIED',next_requirement=reason+' Production owner reconciliation outstanding.',native_binding={'file':f,'symbol':s,'source_sha256':p.sha((ROOT/f).read_bytes())})
        elif eid in gaps:row['next_requirement']=gaps[eid]
    return rows

def catalog(qualify=False):
    from tools.backend_completeness_bc02d5_driver import Driver
    rows=catalog_rows();driver=Driver()
    for row in rows:
        eid=row['endpoint_id']
        if qualify and eid in driver.supported:
            try:
                result=driver.run_case(driver.registry.endpoints[eid],driver.registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':row['acceptance_reason']=result.get('reason')
                else:
                    bc.evaluate(driver.registry.endpoints[eid],driver.registry.cases[eid],result,'live');row['evidence_refs']=bc.retained_evidence(result,ROOT);row['status']='BOUND_ACCEPTED_ISOLATED';row['acceptance_status']='LIVE_PASS'
                    if eid=='E43':row['verification_scope']='NATIVE_TRANSPORT_FIXTURE_NOT_MODEL_WEIGHTS'
                    elif eid in GAME:row['verification_scope']='DISPOSABLE_CANONICAL_PROJECT_DOCUMENT_ONLY'
                    elif eid=='E84':row['verification_scope']='DISPOSABLE_UNIT_CUBE_INVARIANT_ONLY'
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=type(exc).__name__+':'+str(exc)[:240]
            print('BC02D5',eid,row['acceptance_status'],row.get('acceptance_reason',''),flush=True)
    summary={'endpoints':len(rows),'bindings_defined':sum(bool(x['native_binding']) for x in rows),'production_bound':0,'statuses':{},'acceptance':{}}
    for field,k in [('status','statuses'),('acceptance_status','acceptance')]:summary[k]={v:sum(r[field]==v for r in rows) for v in sorted({r[field] for r in rows})}
    summary['all_mandatory_accepted']=False;summary['isolated_live_accepted']=summary['acceptance'].get('LIVE_PASS',0)
    out=ROOT/'runtime/reports/backend-discovery/BC02D5'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps({'schema':'mc.backend-completeness.bc02d5.v1','summary':summary,'endpoints':rows,'production_admission_authorized':False},indent=2),encoding='utf-8');print('BC02D5 CATALOG',out);print(json.dumps(summary,indent=2));return int(summary['acceptance'].get('FAIL',0)>0)

def probe_native():
    """Actual local scientific/atlas kernels, NOT acceptance of E82/E83/P19."""
    import xml.etree.ElementTree as ET
    from main_computer.astrometric_core import trace_ray
    from main_computer.game_gpu_forge_service import GameGpuForgeService
    with tempfile.TemporaryDirectory(prefix='bc02d5-native-') as td:
        center=trace_ray(impact_rs=0,start_radius_rs=24,step_rs=.03,max_steps=1800)
        plus=trace_ray(impact_rs=12,start_radius_rs=36,step_rs=.04,max_steps=2400)
        minus=trace_ray(impact_rs=-12,start_radius_rs=36,step_rs=.04,max_steps=2400)
        err=max(abs(plus.closest_rs-minus.closest_rs),abs(plus.deflection_deg+minus.deflection_deg)) if plus.deflection_deg is not None and minus.deflection_deg is not None else 1e100
        forge=GameGpuForgeService(Path(td));svg,meta=forge._local_svg_atlas({'motion':'spell-bolt','color':'#7dd3fc','selected_effect':{'label':'fixture'}});root=ET.fromstring(svg);frames=[n for n in root.iter() if 'data-frame' in n.attrib];dims=[int(root.attrib['width']),int(root.attrib['height'])]
        good=center.status=='captured' and plus.status==minus.status=='escaped' and err<=1e-6 and len(frames)==meta['frame_count'] and dims==[meta['frame_count']*meta['frame_width'],meta['frame_height']]
        report={'status':'NATIVE_KERNEL_PASS' if good else 'FAIL','scope':'native CPU null-ray and explicit local SVG generation only','ray':{'center':center.status,'positive':plus.status,'negative':minus.status,'mirror_error':err},'atlas':{'backend':meta['backend'],'dimensions':dims,'frames':len(frames),'sha256':p.sha(svg.encode())},'production_admission_authorized':False,'accepted_endpoint_ids':[]}
    report['cleanup_verified']=not Path(td).exists();out=ROOT/'runtime/reports/backend-discovery/BC02D5'/uuid.uuid4().hex/'native-kernels.json';out.parent.mkdir(parents=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8');print('BC02D5 NATIVE KERNELS',out);print(json.dumps(report,indent=2));return int(not good)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify','probe-native']);parser.add_argument('--admit-disposable',action='store_true');args=parser.parse_args()
    if args.command!='catalog' and not args.admit_disposable:parser.error('explicit disposable admission required')
    raise SystemExit(probe_native() if args.command=='probe-native' else catalog(args.command=='qualify'))
