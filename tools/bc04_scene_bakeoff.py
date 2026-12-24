"""BC04B executable scene-generator bake-off, levels 1-2.

Same frozen briefs to every generator. Each generator emits a BC03D scene
(JSON) plus a capability declaration; the harness compiles through the
registry, measures declaration size, expanded complexity, repetition,
hierarchy/relationship expressiveness, and determinism (compile twice,
identical signature). Rendering/inspection reuse BC03E stage on request.
Generators that need external images (Infinigen, BlenderProc, Geometry
Nodes) are recorded NOT_RUN with reason, never silently substituted.
"""
from __future__ import annotations
import argparse, hashlib, json, math, random, time
from types import SimpleNamespace
from pathlib import Path
from tools import bc03_scene_registry as registry
ROOT=Path(__file__).resolve().parents[1]
BRIEFS={(1,'craft'):'individual mechanical assembly',(1,'surface'):'individual geological formation',
        (2,'craft'):'vessel compartment with inhabitable open volume and connected equipment',
        (2,'surface'):'rocky clearing with landmarks'}
MATS={'amber':dict(color=[.62,.22,.055],metallic=.25,roughness=.42,texture_prompt='amber composite swatch'),
      'blue':dict(color=[.04,.24,.48],metallic=.6,roughness=.32,texture_prompt='blue metal swatch'),
      'stone':dict(color=[.16,.19,.15],metallic=0,roughness=.8)}
def scene(domain,desc,objects):
    return dict(schema=registry.SCHEMA,domain=domain,description=desc,materials=dict(MATS),objects=objects,
        camera=dict(position=[7,-9,6],target=[0,0,0.5],lens=45),
        light=dict(position=[-3,-4,5],target=[0,0,0],energy=1400,size=3),world=[.18,.22,.30])
def obj(i,model,mat,role,**kw): return dict(id=i,model=model,material=mat,role=role,**kw)

def gen_baseline(level,domain,seed,density=2,landmark=True,layout=None):
    s=registry.example(domain); return s,dict(hierarchy=0,relationships=0,repetition=1,negative_space=False)

def gen_procedural(level,domain,seed,density=2,landmark=True,layout=None):
    # Repetition/distribution: ribs or rocks expanded from one declaration.
    n=(6 if level==1 else 12)*density//2
    if domain=='craft':
        objs=[obj('hull','ellipsoid','amber','compartment shell',scale=[2.2,2.2,1.2]),
              obj('ribs','torus','blue','structural ribs',params={'radius':2.3,'tube':.07},radial={'count':n,'radius':0.01}),
              obj('core','crystal','blue','connected equipment core',scale=[.5,.5,1.1],position=[0,0,.4]),
              obj('pods','box','stone','equipment pods',scale=[.45,.45,.7],radial={'count':6,'radius':1.7})]
    else:
        objs=[obj('terrain','terrain','stone','rocky ground',scale=[4,4,1]),
              obj('rocks','crystal','stone','distributed rocks',scale=[.35,.35,.8],radial={'count':n,'radius':2.4}),
              obj('spire','crystal','amber','landmark spire',scale=[.5,.5,1.8],position=[0,0,.8]),
              obj('arc','torus','blue','landmark arc',params={'radius':1.6,'tube':.09},position=[1.2,0,.6])]
    return scene(domain,BRIEFS[(level,domain)],objs),dict(hierarchy=1,relationships=n,repetition=n,negative_space=domain=='craft')

def gen_wfc(level,domain,seed,density=2,landmark=True,layout=None):
    # Constraint adjacency on a grid: cells collapse to floor/wall/equipment
    # (craft) or ground/rock/landmark (surface) with seeded determinism.
    rng=random.Random(seed); size=(3 if level==1 else 4)+density-2; objs=[]; rel=0
    if layout:
        size=len(layout)
        for y,row in enumerate(layout):
            for x,ch in enumerate(row):
                px=(x-len(row)/2+.5)*1.4; py=(y-size/2+.5)*1.4
                if ch=='#': objs.append(obj(f'wall-{x}-{y}','box' if domain=='craft' else 'crystal','amber' if domain=='craft' else 'stone','wall/rock',scale=[.65,.65,1.1],position=[px,py,.6])); rel+=1
                elif ch=='E': objs.append(obj(f'equip-{x}-{y}','crystal','blue','equipment/landmark',scale=[.4,.4,.9],position=[px,py,.5])); rel+=1
        objs.insert(0,obj('deck' if domain=='craft' else 'terrain','box' if domain=='craft' else 'terrain','stone','floor/ground',scale=[3.4,3.4,.15],position=[0,0,-.1]))
        return scene(domain,BRIEFS[(level,domain)],objs),dict(hierarchy=1,relationships=rel,repetition=len(objs),negative_space=True)
    for x in range(size):
        for y in range(size):
            r=rng.random(); px=(x-size/2+.5)*1.4; py=(y-size/2+.5)*1.4
            if domain=='craft':
                if x in (0,size-1) or y in (0,size-1):
                    objs.append(obj(f'wall-{x}-{y}','box','amber','compartment wall',scale=[.65,.65,1.1],position=[px,py,.6])); rel+=1
                elif r<.4:
                    objs.append(obj(f'equip-{x}-{y}','crystal','blue','connected equipment',scale=[.4,.4,.9],position=[px,py,.5])); rel+=1
                # else: negative space, deliberately empty traversable cell
            else:
                if r<.45: objs.append(obj(f'rock-{x}-{y}','crystal','stone','rock formation',scale=[.45,.45,.9],position=[px,py,.4])); rel+=1
                elif r<.55: objs.append(obj(f'mark-{x}-{y}','crystal','amber','landmark',scale=[.35,.35,1.4],position=[px,py,.7])); rel+=1
    if domain=='surface': objs.insert(0,obj('terrain','terrain','stone','ground',scale=[4,4,.8]))
    else: objs.insert(0,obj('deck','box','stone','compartment deck',scale=[2.8,2.8,.15],position=[0,0,-.1]))
    return scene(domain,BRIEFS[(level,domain)],objs),dict(hierarchy=1,relationships=rel,repetition=len(objs),negative_space=True)

def gen_grammar(level,domain,seed,density=2,landmark=True,layout=None):
    # Hierarchical grammar: assembly -> subassemblies -> primitives.
    objs=[]; depth=2 if level==1 else 3
    def assembly(prefix,cx,cy,scale):
        objs.append(obj(f'{prefix}-body','ellipsoid','amber','assembly body',scale=[scale,scale,scale*.7],position=[cx,cy,.6]))
        objs.append(obj(f'{prefix}-ring','torus','blue','assembly ring',params={'radius':scale*1.15,'tube':.06},position=[cx,cy,.6]))
        objs.append(obj(f'{prefix}-node','crystal','blue','assembly node',scale=[scale*.3,scale*.3,scale*.7],position=[cx,cy,1.1]))
    if level==1: assembly('main',0,0,1.4)
    else:
        for i,(cx,cy) in enumerate([(-1.8,0),(0,1.2),(1.8,0),(-1.8,1.8),(1.8,1.8)][:2+density]): assembly(f'unit{i}',cx,cy,1.0)
        objs.append(obj('link','tube','stone','connecting conduit',scale=[2.2,.18,.18],position=[0,.4,.5]))
    if domain=='surface': objs.insert(0,obj('terrain','terrain','stone','ground',scale=[4,4,.8]))
    return scene(domain,BRIEFS[(level,domain)],objs),dict(hierarchy=depth,relationships=len(objs),repetition=len(objs)//3,negative_space=level==2)

GENERATORS={'dsl-baseline':gen_baseline,'procedural-repetition':gen_procedural,
            'wave-function-collapse':gen_wfc,'shape-grammar':gen_grammar}
EXTERNAL={'blender-geometry-nodes':'requires Blender guest graph authoring, BC04B phase 2',
          'infinigen':'factory images qualified BC04A; scene-level brief adapter not built',
          'blenderproc':'image build and asset policy not established',
          'blender-python':'expressiveness ceiling probe, phase 2'}

def run_cell(name,level,domain,seed=42,density=2,landmark=True,layout=None):
    start=time.monotonic(); s,cap=GENERATORS[name](level,domain,seed,density,landmark,layout)
    spec=registry.compile_scene(s); again=registry.compile_scene(s)
    decl=json.dumps(s,sort_keys=True).encode()
    return dict(generator=name,level=level,domain=domain,brief=BRIEFS[(level,domain)],
        declaration_bytes=len(decl),objects=spec['counts']['objects'],vertices=spec['counts']['vertices'],
        deterministic=spec['source_sha256']==again['source_sha256'],capabilities=cap,
        seconds=round(time.monotonic()-start,3),scene=s)

INTENT_SCHEMA={'type':'object','additionalProperties':False,
 'required':['summary','density','seed_offset','landmark','layout','assemblies'],
 'properties':{'summary':{'type':'string','minLength':20,'maxLength':300},
   'density':{'type':'integer','minimum':1,'maximum':3},
   'seed_offset':{'type':'integer','minimum':0,'maximum':999},
   'landmark':{'type':'boolean'},
   'layout':{'type':'array','minItems':3,'maxItems':5,'items':{'type':'string','minLength':3,'maxLength':5}},
   'assemblies':{'type':'array','minItems':2,'maxItems':5,'items':{'type':'object','additionalProperties':False,
     'required':['name','role','material'],
     'properties':{'name':{'type':'string','minLength':2,'maxLength':40},
                   'role':{'type':'string','minLength':5,'maxLength':80},
                   'material':{'type':'string','enum':['amber','blue','stone']}}}}}}
def author_intent(name,level,domain,seed,invoke=None):
    """Model authors higher-level intent only; generator expands it.
    Returns (intent, evidence). Baseline authors whole scene via BC03E
    contract for token-cost comparison is recorded separately by caller."""
    from tools import bc03_scene_architect as arch
    if invoke is None:
        def invoke(messages,a):
            import urllib.request
            payload={'model':a.model,'messages':messages,'stream':True,'format':INTENT_SCHEMA,
                     'think':False,'keep_alive':'10m',
                     'options':{'num_predict':2048,'num_ctx':4096,'temperature':.2,'seed':a.seed}}
            req=urllib.request.Request('http://127.0.0.1:11434/api/chat',
                data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req,timeout=a.author_stall_timeout) as r:
                return arch.parse_stream(r,deadline=time.monotonic()+a.author_timeout)
    a=SimpleNamespace(model='qwen4:35b-a3b-q4_K_M',ollama='http://127.0.0.1:11434',
        author_timeout=1800,author_stall_timeout=600,seed=seed,attempt_seed=seed)
    msgs=[{'role':'system','content':'You author scene intent, not geometry. Reply with JSON only.'},
          {'role':'user','content':f"Brief: {BRIEFS[(level,domain)]}. Generator: {name}. "
           "Author the scene intent: summary of what the scene is; density 1..3; seed_offset 0..999; "
           "landmark true/false; layout as 3-5 rows of 3-5 characters where # is wall/rock, "
           "E is equipment/landmark, . is open traversable space; assemblies as 2-5 named components "
           "with role and material (amber/blue/stone). The generator expands your intent into geometry. JSON only."}]
    start=time.monotonic(); result=invoke(msgs,a)
    if isinstance(result,tuple): raw,meta=result
    else: raw,meta=result['message']['content'],result
    intent=json.loads(raw) if isinstance(raw,str) else raw
    assert 1<=intent['density']<=3 and 0<=intent['seed_offset']<=999
    return intent,dict(eval_count=meta.get('eval_count'),prompt_eval_count=meta.get('prompt_eval_count'),
                       seconds=round(time.monotonic()-start,1),intent_bytes=len(json.dumps(intent)))
def run_authored(seed=42,invoke=None):
    rows=[]
    for domain in ('craft','surface'):
        for name in GENERATORS:
            intent,ev=author_intent(name,2,domain,seed+hash((name,domain))%10000,invoke=invoke)
            row=run_cell(name,2,domain,seed+intent['seed_offset'],intent['density'],intent['landmark'],intent.get('layout')); row['intent_summary']=intent.get('summary')
            row['intent']=intent; row['author']=ev; rows.append(row)
            print('BC04B AUTHORED',domain,name,'intent',intent,'tokens',ev['eval_count'],
                  'objects',row['objects'],flush=True)
    return rows


def render_rows(rows,out):
    """Render each authored cell through Blender (BC03E stage: Janus
    textures, Cycles render, blind inspection) and build contact sheet."""
    from tools import bc03_scene_architect as arch, bc03_blender_reactivate as blender
    a=SimpleNamespace(model='qwen4:35b-a3b-q4_K_M',seed=42,attempt_seed=42,attempts=3,
        author_timeout=1800,author_stall_timeout=600,offline=False,pull=True,image=None,
        revision=arch.REVISION,device='cuda',resolution=384,samples=32,threads=2,
        memory='4096m',timeout=600)
    tag,image=blender.choose_image(None)
    if image is None: tag,image=blender.acquire_image({})
    cache=ROOT/'runtime'/'cache'/'bc03e-textures'; cache.mkdir(parents=True,exist_ok=True)
    frames=[]
    for row in rows:
        folder=out/f"{row['domain']}-{row['generator']}"
        import shutil; shutil.rmtree(folder,ignore_errors=True); folder.mkdir(parents=True)
        spec=registry.compile_scene(row['scene']); ev={}
        print('BC04B RENDER',row['domain'],row['generator'],flush=True)
        arch.stage(folder,spec,cache,a,image['Id'],ev)
        row['inspection']=ev.get('inspection',{}).get('text')
        frames.append((f"{row['domain']} {row['generator']}",folder/'reference'/'frame.png'))
    from PIL import Image,ImageDraw
    cols=4; cell=384; sheet=Image.new('RGB',(cols*cell,((len(frames)+cols-1)//cols)*(cell+26)),(24,24,24))
    draw=ImageDraw.Draw(sheet)
    for i,(label,path) in enumerate(frames):
        x,y=(i%cols)*cell,(i//cols)*(cell+26)
        with Image.open(path) as im: sheet.paste(im.convert('RGB').resize((cell,cell)),(x,y+26))
        draw.text((x+8,y+6),label,fill=(240,240,240))
    sheet.save(out/'authored-contact-sheet.png')
    print('BC04B CONTACT SHEET',out/'authored-contact-sheet.png',flush=True)
    return out/'authored-contact-sheet.png'


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--seed',type=int,default=42); p.add_argument('--author',action='store_true',help='Model authors intent per generator (level 2, both domains); generator expands'); p.add_argument('--render',action='store_true',help='Render authored cells through Blender and build contact sheet')
    a=p.parse_args(argv)
    if a.author:
        rows=run_authored(a.seed)
        out=ROOT/'runtime'/'reports'/'bc04-scene-bakeoff'; out.mkdir(parents=True,exist_ok=True)
        if a.render: render_rows(rows,out)
        (out/'authored-report.json').write_text(json.dumps(dict(schema='mc.bc04b.authored.v1',cells=rows),indent=2),encoding='utf-8')
        print('BC04B AUTHORED DONE',out/'authored-report.json',flush=True); return 0
    rows=[]
    for level in (1,2):
        for domain in ('craft','surface'):
            for name in GENERATORS:
                row=run_cell(name,level,domain,a.seed); rows.append(row)
                print('BC04B',level,domain,name,'objects',row['objects'],'decl',row['declaration_bytes'],
                      'det',row['deterministic'],'cap',row['capabilities'],flush=True)
    for name,reason in EXTERNAL.items(): print('BC04B NOT_RUN',name,reason,flush=True)
    out=ROOT/'runtime'/'reports'/'bc04-scene-bakeoff'; out.mkdir(parents=True,exist_ok=True)
    report=dict(schema='mc.bc04b.bakeoff.v1',seed=a.seed,cells=rows,
                not_run=[dict(generator=k,reason=v) for k,v in EXTERNAL.items()])
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('BC04B DONE',out/'report.json',flush=True); return 0
if __name__=='__main__': raise SystemExit(main())
