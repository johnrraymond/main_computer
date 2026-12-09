"""BC02D5 real HTTP qualification, archive denial and immutable project checks."""
import io,json,zipfile
from copy import deepcopy
import pytest
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d5 as d
from tools.backend_completeness_bc02d5_driver import Driver,cube,create,edit,art,project_file,path,query,data,inventory,export
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(d.NEW))
def test_native_scenario(eid):
    result=Driver().run_case(R.endpoints[eid],R.cases[eid],'live')
    if result.get('driver_status')=='BLOCKED':pytest.skip(result['reason'])
    assert bc.evaluate(R.endpoints[eid],R.cases[eid],result,'live')
    assert bc.retained_evidence(result,b.ROOT)

def create_or_skip(c):
    x=create(c)
    if x['status']==503:pytest.skip('native Game Editor dependency unavailable')
    return data(x)

def test_project_reopen_and_stale_replay(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);r=create_or_skip(c);p=r['project'];editref=art(c,{'name':'Renamed'});req={'changes':editref,'expected_version':1};route=path(c,'P11',project_id=p['id']);x=data(c.invoke('P11',req,route,key='change'))
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);assert data(create(c))==r;assert data(c.invoke('P11',req,route,key='change'))==x
        assert c.invoke('P11',req,route,key='another')['status']==409
        assert c.invoke('P09',{'name':'Different'},key='create')['problem']['code']=='IDEMPOTENCY_CONFLICT'
        view=data(c.invoke('P10',{},path(c,'P10',project_id=p['id'])));assert view['project']==x['project']
        from tools.backend_completeness_bc02d3_driver import read
        old=read(c,view['document']|{'version':'v1'});assert json.loads(old['binary'])['name']=='BC02D5 fixture';assert json.loads(read(c,view['document'])['binary'])['name']=='Renamed'
        assert data(c.invoke('P08',{'limit':10}))['projects']==[x['project']]
        assert data(b.Client(s,u,'bob').invoke('P08',{'limit':10}))['projects']==[]
        assert query(a.stores['alice'].db,'SELECT count(*) FROM game_versions')==[(2,)]

def test_file_divergence_and_orphan_fail_closed(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);p=create_or_skip(c)['project'];f=project_file(a,p);original=f.read_bytes();f.write_bytes(original+b' ')
        for eid,req,route,key in [('P09',{'name':'BC02D5 fixture'},None,'create'),('P10',{},path(c,'P10',project_id=p['id']),None),('P14',{'version':'v1'},path(c,'P14',project_id=p['id']),None)]:
            assert c.invoke(eid,req,route,key=key)['problem']['code']=='RECONCILIATION_REQUIRED'
        assert f.read_bytes()==original+b' ';f.write_bytes(original)
        orphan=f.parent.parent/('bc5-'+'a'*32);orphan.mkdir();(orphan/'project.json').write_bytes(original)
        assert c.invoke('P08',{'limit':10})['status']==409;assert create(c,key='new')['status']==409
        assert (orphan/'project.json').read_bytes()==original

def test_no_untracked_project_files(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);p=create_or_skip(c)['project'];asset=project_file(a,p).parent/'assets'/'untracked.bin';asset.write_bytes(b'keep');assert export(c,p)['status']==409;assert asset.read_bytes()==b'keep'

def sample_document():
    return d.encode({'version':1,'id':'fixture','name':'Fixture','activeSceneId':'scene','settings':{},'scenes':[{'id':'scene','objects':[]}]})

def test_bundle_roundtrip_and_invalid_manifests():
    raw=sample_document();z=d.make_bundle(raw,'v1');assert d.read_bundle(z)[0]==raw;assert z==d.make_bundle(raw,'v1')
    def changed(filename,content):
        f=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(z)) as src,zipfile.ZipFile(f,'w') as dst:
            for n in src.namelist():dst.writestr(n,content if n==filename else src.read(n))
            if filename not in src.namelist():dst.writestr(filename,content)
        return f.getvalue()
    for malicious in (b'bad zip',changed('../outside',b'x'),changed('project.json',raw+b' '),changed('manifest.json',b'{}'),changed('scripts/evil.js',b'alert(1)'),changed('project.json',b'x'*(b.MAX_BODY+1))):
        with pytest.raises(b.Problem):d.read_bundle(malicious)

def test_bundle_rejects_symlink_duplicate_and_absolute():
    raw=sample_document();z=d.make_bundle(raw,'v1')
    for filename in ('/project.json','C:/project.json','project.json'):
        f=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(z)) as src,zipfile.ZipFile(f,'w') as dst:
            dst.writestr('manifest.json',src.read('manifest.json'));info=zipfile.ZipInfo(filename);info.create_system=3;info.external_attr=0o120777<<16;dst.writestr(info,raw)
        with pytest.raises(b.Problem):d.read_bundle(f.getvalue())

def test_cube_invariants():
    m=cube();t={'absolute':1e-8};assert d.verify_cube(m,t)
    translated=deepcopy(m);translated['vertices']=[[x+3,y-10,z+100] for x,y,z in m['vertices']];assert d.verify_cube(translated,t)
    for broken in (m|{'units':'cm'},m|{'vertices':m['vertices'][:-1]+[m['vertices'][0]]},m|{'triangles':m['triangles'][:-1]+[m['triangles'][0]]},m|{'triangles':[list(reversed(m['triangles'][0]))]+m['triangles'][1:]}):assert not d.verify_cube(broken,t)
    with pytest.raises(b.Problem):d.verify_cube(m,{'absolute':1})

def test_catalog_never_admits_unexercised_gpu_or_renderer():
    rows=d.catalog_rows(R);assert len(rows)==192 and sum(bool(x['native_binding']) for x in rows)==50
    for r in rows:
        assert r['production_status']=='NOT_MOUNTED' and r['admission_status']=='NOT_ADMITTED'
        if r['endpoint_id'] in {'E82','E83','E73','P19','E76','P26'}:assert not r['native_binding']
