"""BC03D: bounded, renderer-neutral mathematical scene language (data, not code)."""
from __future__ import annotations
import hashlib
import json
import math
import re
from tools.bc03_janus_blender_scene import sphere_mesh, torus_mesh

SCHEMA = 'mc.bc03d.scene.v1'
DOMAINS = ('space', 'craft', 'surface', 'subsurface')
# Each numeric parameter is [minimum, maximum, default, integer?]. Units are local scene units.
MODELS = {
    'ellipsoid': dict(description='Closed smooth body; scale per axis for planets, hulls, organisms.', params={'segments':[8,96,32,True], 'rings':[4,48,16,True]}, topology='closed body'),
    'torus': dict(description='Closed ring; annular habitats, collars, circulation loops.', params={'major':[8,96,40,True],'minor':[6,32,12,True],'radius':[.1,30,1.2,False],'tube':[.01,10,.15,False]}, topology='closed ring'),
    'box': dict(description='Closed six-faced solid; panels, blocks, faceted machinery.', params={}, topology='closed solid'),
    'terrain': dict(description='Open sinusoidal height field; ground, ridges, stratified surfaces.', params={'steps':[4,64,24,True],'amplitude':[0,5,.4,False],'frequency':[.1,12,2,False],'phase':[-20,20,0,False]}, topology='open sheet'),
    'tube': dict(description='Open swept cylindrical wall; curved passage, conduit, branch segment. Local axis Z; bend along X; reverse normals for interior.', params={'segments':[8,64,24,True],'rings':[2,48,16,True],'radius':[.05,10,1,False],'length':[.1,40,4,False],'bend':[-10,10,0,False],'taper':[.2,2,1,False],'inward':[0,1,0,True]}, topology='open tube'),
    'crystal': dict(description='Closed faceted prism with pointed ends; mineral growth or engineered structures.', params={'sides':[3,16,6,True],'radius':[.05,10,.5,False],'length':[.1,20,2,False]}, topology='closed faceted solid'),
}

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def catalog():
    return {'schema':SCHEMA,'domains':list(DOMAINS),'units':'local scene units; rotation radians; color linear RGB [0,1]',
            'models':MODELS,'parameter_encoding':'[min,max,default,integer_required]',
            'scene_fields':{'required':['schema','domain','description','materials','objects','camera','light'],'optional':['world'],'object_required':['id','model','material','role'],'object_optional':['params','position','rotation','scale','radial'],'camera':['position','target','lens'],'light':['position','target','energy','size']},
            'composition':{'radial': 'repeat a model around local/world Z; count 2..24, radius >0; rotates instances about Z', 'transform':'position, Euler XYZ rotation, positive scale'},
            'materials':'named color, metallic, roughness, optional texture_prompt (Janus request, not yet executed)',
            'limits':{'nodes':64,'expanded_objects':128,'vertices':180000,'faces':180000,'materials':32},
            'relations':'unique names; explicit material references; semantic role is descriptive, not simulated physics',
            'example':example('space')}

def check(ok,msg):
    if not ok: raise ValueError(msg)

def fields(d, required, optional=()):
    check(type(d) is dict,'expected object')
    check(set(required)<=set(d) and set(d)<=set(required)|set(optional),'invalid fields: '+str(sorted(d)))

def num(v,lo,hi,integer=False):
    check(type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi and (not integer or type(v) is int),f'invalid number {v!r} in [{lo},{hi}]')
    return int(v) if integer else float(v)

def vec(v,lo=-100,hi=100):
    check(type(v) in (list,tuple) and len(v)==3,'expected 3-vector')
    return [num(x,lo,hi) for x in v]

def name(v):
    check(type(v) is str and re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',v) is not None,'invalid identifier')
    return v

def text(v,limit=300):
    check(type(v) is str and 0<len(v.strip())<=limit,'invalid description')
    return v.strip()

def mesh_for(kind,p):
    if kind=='ellipsoid': return sphere_mesh(p['segments'],p['rings'])
    if kind=='torus': return torus_mesh(p['major'],p['minor'],p['radius'],p['tube'])
    if kind=='box':
        v=[(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]
        f=[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        return v,f,[((0,0),(1,0),(1,1),(0,1))]*6
    v,f,uv=[],[],[]
    if kind=='terrain':
        n=p['steps']; a=p['amplitude']; w=p['frequency']; ph=p['phase']
        for i in range(n+1):
            for j in range(n+1):
                x,y=2*i/n-1,2*j/n-1
                v.append((x,y,a*(math.sin(w*x+ph)*math.cos(w*y)+.25*math.sin(2*w*(x+y)+ph))))
        for i in range(n):
            for j in range(n):
                f.append((i*(n+1)+j,(i+1)*(n+1)+j,(i+1)*(n+1)+j+1,i*(n+1)+j+1))
                uv.append(((i/n,j/n),((i+1)/n,j/n),((i+1)/n,(j+1)/n),(i/n,(j+1)/n)))
    elif kind=='tube':
        n,m=p['rings'],p['segments']
        for i in range(n+1):
            t=i/n; r=p['radius']*(1+t*(p['taper']-1)); slope=2*p['bend']*t/p['length']; norm=math.hypot(1,slope)
            for j in range(m):
                q=2*math.pi*j/m; c=r*math.cos(q)/norm
                v.append((p['bend']*t*t+c,r*math.sin(q),p['length']*t-slope*c))
        for i in range(n):
            for j in range(m):
                k=(j+1)%m; face=(i*m+j,i*m+k,(i+1)*m+k,(i+1)*m+j); coords=((j/m,i/n),((j+1)/m,i/n),((j+1)/m,(i+1)/n),(j/m,(i+1)/n))
                f.append(face[::-1] if p['inward'] else face); uv.append(coords[::-1] if p['inward'] else coords)
    elif kind=='crystal':
        n=p['sides']; r=p['radius']; l=p['length']
        for z in (.2*l,.8*l):
            for j in range(n):
                q=2*math.pi*j/n; v.append((r*math.cos(q),r*math.sin(q),z))
        v.extend([(0,0,0),(0,0,l)])
        for j in range(n):
            k=(j+1)%n; f.extend([(j,k,n+k,n+j),(2*n,k,j),(2*n+1,n+j,n+k)])
            u,w=j/n,(j+1)/n; uv.extend([((u,.2),(w,.2),(w,.8),(u,.8)),(((u+w)/2,0),(w,.2),(u,.2)),(((u+w)/2,1),(u,.8),(w,.8))])
    else: raise ValueError('unknown model')
    return v,f,uv

def compile_scene(s):
    fields(s,('schema','domain','description','materials','objects','camera','light'),('world',))
    check(s['schema']==SCHEMA and s['domain'] in DOMAINS,'invalid schema/domain')
    text(s['description']); mats=s['materials']; check(type(mats) is dict and 1<=len(mats)<=32,'material count')
    materials={}
    for k,m in sorted(mats.items()):
        name(k); fields(m,('color','metallic','roughness'),('texture_prompt',))
        materials[k]=dict(color=vec(m['color'],0,1),metallic=num(m['metallic'],0,1),roughness=num(m['roughness'],0,1))
        if 'texture_prompt' in m: materials[k]['texture_prompt']=text(m['texture_prompt'],600)
    objects=s['objects']; check(type(objects) is list and 1<=len(objects)<=64,'object count')
    result=[]; seen=set(); vertices=faces=0
    for o in objects:
        fields(o,('id','model','material','role'),('params','position','rotation','scale','radial'))
        key=name(o['id']); kind=o['model']; check(kind in MODELS,'unknown model'); check(o['material'] in materials,'unknown material'); role=text(o['role'])
        check(key not in seen,'duplicate object id'); seen.add(key)
        raw=o.get('params',{}); spec=MODELS[kind]['params']; fields(raw,(),spec)
        p={k:num(raw.get(k,rule[2]),rule[0],rule[1],rule[3]) for k,rule in spec.items()}
        if kind=='torus': check(p['tube']<p['radius'],'torus tube must be smaller than radius')
        pos=vec(o.get('position',[0,0,0])); rot=vec(o.get('rotation',[0,0,0]),-2*math.pi,2*math.pi); scale=vec(o.get('scale',[1,1,1]),.01,30)
        count=1; rad=0
        if 'radial' in o:
            fields(o['radial'],('count','radius')); count=num(o['radial']['count'],2,24,True); rad=num(o['radial']['radius'],.01,30)
            check(rot[0]==rot[1]==0,'radial composition requires zero X/Y rotation')
        v,f,uv=mesh_for(kind,p); vertices+=len(v)*count; faces+=len(f)*count
        check(vertices<=180000 and faces<=180000 and len(result)+count<=128,'mesh budget exceeded')
        for i in range(count):
            q=2*math.pi*i/count; oid=key if count==1 else f'{key}--{i}'
            result.append(dict(id=oid,model=kind,role=role,material=o['material'],params=p,position=[pos[0]+rad*math.cos(q),pos[1]+rad*math.sin(q),pos[2]],rotation=[rot[0],rot[1],rot[2]+q],scale=scale,vertices=v,faces=f,uv=uv,smooth=kind in ('ellipsoid','torus','tube','terrain')))
    check(len({x['id'] for x in result})==len(result),'expanded id collision')
    check(not {'bc03d-camera','bc03d-light'} & {x['id'] for x in result},'reserved object id')
    def pose(d,light=False):
        fields(d,('position','target','energy','size') if light else ('position','target','lens'))
        a,b=vec(d['position']),vec(d['target']); check(math.dist(a,b)>.01,'coincident pose')
        return dict(position=a,target=b,**(dict(energy=num(d['energy'],1,100000),size=num(d['size'],.01,30)) if light else dict(lens=num(d['lens'],12,120))))
    camera=pose(s['camera']); light=pose(s['light'],True); world=vec(s.get('world',[.12,.15,.2]),0,1)
    return dict(schema=SCHEMA,domain=s['domain'],description=s['description'],materials=materials,objects=result,camera=camera,light=light,world=world,counts=dict(objects=len(result),vertices=vertices,faces=faces),source_sha256=digest(s))

def example(domain):
    check(domain in DOMAINS,'unknown domain')
    mats={'amber':dict(color=[.62,.22,.055],metallic=.25,roughness=.42,texture_prompt='Flat seamless material swatch, amber organic composite, cellular microstructure, branching interconnected pattern, matte finish. Full-frame texture, even neutral illumination, orthographic close-up, no objects or text.'), 'blue':dict(color=[.04,.24,.48],metallic=.6,roughness=.32,texture_prompt='Flat seamless material swatch, blue metal, layered microstructure, striated pattern, brushed finish. Full-frame texture, even neutral illumination, orthographic close-up, no objects or text.'), 'stone':dict(color=[.16,.19,.15],metallic=0,roughness=.8)}
    def obj(id,model,material,role,**kw): return dict(id=id,model=model,material=material,role=role,**kw)
    if domain=='space':
        objects=[obj('habitat','ellipsoid','amber','central habitation volume',scale=[1.4,1.4,.8]),obj('orbit-ring','torus','blue','circumferential structure',params={'radius':2,'tube':.12}),obj('pods','ellipsoid','blue','radially arranged modules',scale=[.3,.3,.65],radial={'count':8,'radius':2})]; cam=[6,-8,5]; target=[0,0,0]
    elif domain=='craft':
        objects=[obj('deck','box','stone','deck',position=[0,0,-.3],scale=[3,3,.3]),obj('wall','box','blue','rear bulkhead',position=[0,2.9,1.6],scale=[3,.1,1.6]),obj('side','box','blue','side bulkhead',position=[-2.9,0,1.6],scale=[.1,3,1.6]),obj('columns','tube','amber','curving conduits',position=[0,0,0],params={'radius':.18,'length':2.5,'bend':.4},radial={'count':5,'radius':1.8}),obj('console','box','amber','central equipment',position=[0,0,.5],scale=[.8,.6,.5])]; cam=[5,-7,4]; target=[0,0,1]
    elif domain=='surface':
        objects=[obj('land','terrain','stone','ridged ground',scale=[4,4,.6]),obj('growth','crystal','amber','faceted mineral growth',position=[0,0,.25],params={'length':2.3},radial={'count':7,'radius':1.3}),obj('organism','tube','blue','curving growth',params={'length':3,'bend':1,'radius':.22,'taper':.4})]; cam=[6,-8,5]; target=[0,0,.8]
    else:
        objects=[obj('cavern','tube','stone','open curved subsurface passage',params={'radius':2.4,'length':7,'bend':.7,'inward':1},rotation=[math.pi/2,0,0],position=[0,3,0]),obj('veins','crystal','blue','mineral deposits',position=[0,0,-1.65],params={'length':1.8,'radius':.35},radial={'count':5,'radius':1.1}),obj('deposit','ellipsoid','amber','mineral mass',position=[.6,0,-1.7],scale=[.6,.8,.5])]; cam=[0,-5,0]; target=[0,0,-.25]
    return dict(schema=SCHEMA,domain=domain,description='Deterministic '+domain+' composition fixture; not AI authored.',materials=mats,objects=objects,camera=dict(position=cam,target=target,lens=45),light=dict(position=[-3,-4,5] if domain!='subsurface' else [0,-2,1],target=target,energy=1400,size=3),world=[.12,.15,.2])
