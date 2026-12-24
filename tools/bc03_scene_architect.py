"""BC03E: live local AI authors bounded BC03D scene data; Janus generates and inspects.
No generated code execution, fixture fallback, or semantic self-certification.
"""
from __future__ import annotations
import argparse
import gc
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
import shutil
import threading
import time
import traceback
import urllib.request
import uuid
from tools import bc03_scene_registry as registry
from tools import bc03_scene_lab as lab
from tools import bc03_blender_reactivate as blender
from tools import bc03_janus_blender as incumbent
from tools import bc03_diffusion_bakeoff as bakeoff

ROOT = Path(__file__).resolve().parents[1]
MODEL = 'qwen4:35b-a3b-q4_K_M'
REVISION = '1655280bb75959cc1cb85529a2a8b26e7016072e'
BRIEFS = {
    'space': 'A free-floating alien observatory built by a radial-sensing species. Unequal nested or offset structural components, a clear visual focal point, no terrestrial ground plane. Its silhouette should express a coherent nonhuman construction principle.',
    'craft': 'The interior of an alien vessel whose occupants move along curved supports rather than walk on a flat floor. Show an inhabitable open volume and distinctive connected equipment. View from within the volume, not outside a sealed box.',
    'surface': 'An alien mineral-biological landscape: organisms grow in response to a directional environmental gradient. Compose varied scales, terrain, and connected growth forms with an unusual coherent silhouette. Avoid a mere regular ring of identical crystals.',
    'subsurface': 'An alien subterranean passage with a navigable void, an irregular enclosing mineral structure and branching deposits that interact with the passage. Camera inside the void; do not block the entire view with a solid.',
}
AUTHOR_MIN_NODES = 3
AUTHOR_MAX_NODES = 6
AUTHOR_MAX_RADIAL = 3
AUTHOR_MATERIALS = ('m1','m2','m3')

SYSTEM = '''You are the scene architect for a deterministic physical universe. Return ONLY one JSON scene object conforming exactly to the supplied BC03D registry. No prose, Markdown, code, external paths, or invented primitives. Use explicit mathematical construction, meaningful object roles, a coherent spatial composition, varied scales and a camera with clear sight of the main subject. Use 3 to 6 source objects; a radial object repeats 2 or 3 times, so the expanded total is always 3 to 18. For a radial object OMIT rotation entirely; its base orientation is zero and instances rotate around Z automatically. For a tilted or individually oriented object omit radial and use rotation. Use at least two model families, material keys m1, m2, m3 (m1 required; others optional), and one or two texture_prompt fields on actually used materials. All materials must be used. Each texture_prompt is a specific full-frame flat material description, not a photograph of the scene; no baked shadows or isolated objects. The color is linear RGB in [0,1]. Keep the same environment and construction brief in a revision. The feedback is fallible visual evidence, not physical truth. In a revision change real mesh geometry or spatial arrangement to improve a visible aspect; do not merely rename things, change color, camera or lighting. Do not copy the registry example. The example has been removed from the catalog. Physical plausibility is a goal, not a proven result.''' 


def strict_json(raw):
    if not isinstance(raw,str) or len(raw)>100_000:
        raise ValueError('invalid response size/type')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result: raise ValueError('duplicate JSON key: '+key)
            result[key]=value
        return result
    def bad(value): raise ValueError('nonfinite JSON constant: '+value)
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)


def geometry_signature(spec):
    # Ignore names, semantic labels, materials, UV, and presentation. Preserve geometry and transforms.
    return registry.digest(sorted(registry.digest({k:o[k] for k in ('vertices','faces','position','rotation','scale')}) for o in spec['objects']))


def form_signature(spec):
    # Ignore mere tessellation changes as well as names and materials.
    density={'ellipsoid':{'segments','rings'},'torus':{'major','minor'},'tube':{'segments','rings'},'terrain':{'steps'}}
    forms=[]
    for o in spec['objects']:
        v={k:o[k] for k in ('model','position','rotation','scale')}
        v['params']={k:x for k,x in o['params'].items() if k not in density.get(o['model'],set())}
        forms.append(registry.digest(v))
    return registry.digest(sorted(forms))


def validate_contract(scene):
    """Give authors precise field paths; registry remains the final authority."""
    def at(path, fn, *args):
        try:
            return fn(*args)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            raise ValueError(f'{path}: {exc}') from exc
    def exact(path, value, required, optional=()):
        if type(value) is not dict:
            raise ValueError(f'{path}: expected object')
        missing=sorted(set(required)-set(value)); extra=sorted(set(value)-set(required)-set(optional))
        if missing or extra:
            raise ValueError(f'{path}: missing {missing}; unexpected {extra}; allowed {sorted(set(required)|set(optional))}')
    exact('$',scene,('schema','domain','description','materials','objects','camera','light'),('world',))
    at('$.description (1..300 characters)',registry.text,scene['description'])
    if type(scene['materials']) is not dict: raise ValueError('$.materials: expected named material object')
    for key,m in scene['materials'].items():
        path=f'$.materials.{key}'
        at(path+' identifier',registry.name,key)
        exact(path,m,('color','metallic','roughness'),('texture_prompt',))
        if 'texture_prompt' in m: at(path+'.texture_prompt (1..600 characters)',registry.text,m['texture_prompt'],600)
    if type(scene['objects']) is not list: raise ValueError('$.objects: expected array')
    for i,o in enumerate(scene['objects']):
        path=f'$.objects[{i}]'
        exact(path,o,('id','model','material','role'),('params','position','rotation','scale','radial'))
        at(path+'.id',registry.name,o['id'])
        at(path+'.role (1..300 characters)',registry.text,o['role'])
        kind=o['model']
        if type(kind) is not str or kind not in registry.MODELS: raise ValueError(f'{path}.model: unknown model {kind!r}')
        if 'params' in o:
            rules=registry.MODELS[kind]['params']; exact(path+'.params',o['params'],(),rules)
            for key,val in o['params'].items():
                lo,hi,_,integer=rules[key]; at(path+'.params.'+key,registry.num,val,lo,hi,integer)
        if 'radial' in o:
            exact(path+'.radial',o['radial'],('count','radius'))
            at(path+'.radial.count',registry.num,o['radial']['count'],2,24,True)
            at(path+'.radial.radius',registry.num,o['radial']['radius'],.01,30)
            rot=at(path+'.rotation',registry.vec,o.get('rotation',[0,0,0]),-6.283185307179586,6.283185307179586)
            if rot[:2]!=[0,0]: raise ValueError(f'{path}.rotation: radial requires zero X/Y rotation')
    exact('$.camera',scene['camera'],('position','target','lens'))
    exact('$.light',scene['light'],('position','target','energy','size'))


def budget(scene, *, author_envelope=False):
    # Validate contract before calling this function. Count before allocating meshes.
    nodes=scene['objects']
    counts=[(o['id'],o.get('radial',{}).get('count',1)) for o in nodes]
    total=sum(n for _,n in counts)
    detail=', '.join(f'{k}={n}' for k,n in counts)
    if not 3<=total<=18:
        raise ValueError(f'$.objects: expanded count {total}; require 3..18 expanded objects; source nodes {len(nodes)}; contributions [{detail}]. Reduce repetition counts or remove complete nodes while retaining at least two model families and all used materials.')
    if author_envelope:
        if not AUTHOR_MIN_NODES<=len(nodes)<=AUTHOR_MAX_NODES:
            raise ValueError(f'$.objects: {len(nodes)} source nodes; author envelope requires 3..6; expanded count {total}; contributions [{detail}]')
        if any(n>AUTHOR_MAX_RADIAL for _,n in counts):
            raise ValueError(f'$.objects: author radial count must be 2..3; expanded count {total}; contributions [{detail}]')
        for i,o in enumerate(nodes):
            if 'radial' in o and 'rotation' in o:
                raise ValueError(f'$.objects[{i}].rotation: omit rotation on radial nodes in the author envelope; use individually rotated single nodes for tilted groups')
        if 'm1' not in scene['materials'] or set(scene['materials'])-set(AUTHOR_MATERIALS):
            raise ValueError('$.materials: author envelope requires m1, with optional m2 and m3 only; update object material references accordingly')
    return dict(source_nodes=len(nodes),expanded_objects=total,contributions=[{'id':k,'count':n} for k,n in counts])


def author_schema(domain):
    # Bounded grammar supplied to Ollama; compiler checks all semantic invariants.
    def number(lo,hi,integer=False):
        return {'type':'integer' if integer else 'number','minimum':lo,'maximum':hi}
    def vector(lo,hi):
        return {'type':'array','items':number(lo,hi),'minItems':3,'maxItems':3}
    def string(n): return {'type':'string','minLength':1,'maxLength':n}
    def obj(properties,required):
        return {'type':'object','properties':properties,'required':list(required),'additionalProperties':False}
    material=obj({'color':vector(0,1),'metallic':number(0,1),'roughness':number(0,1),'texture_prompt':string(600)},('color','metallic','roughness'))
    common={'id':string(48),'material':{'type':'string','enum':list(AUTHOR_MATERIALS)},'role':string(300),
            'position':vector(-100,100),'scale':vector(.01,30)}
    # Disjoint branches: no tuple constraints or conditional keywords needed.
    # Radial nodes use the compiler's default zero base rotation. Single nodes
    # retain the full XYZ rotation range. Do not silently discard author fields.
    variants=[]
    for kind,model in registry.MODELS.items():
        params={k:number(v[0],v[1],v[3]) for k,v in model['params'].items()}
        base={'id':common['id'],'model':{'type':'string','enum':[kind]},'material':common['material'],'role':common['role'],
              'params':obj(params,()),'position':common['position'],'scale':common['scale']}
        required=('id','model','material','role')
        variants.append(obj({**base,'rotation':vector(-6.283185307179586,6.283185307179586)},required))
        variants.append(obj({**base,'radial':obj({'count':number(2,AUTHOR_MAX_RADIAL,True),'radius':number(.01,30)},('count','radius'))},required+('radial',)))
    camera=obj({'position':vector(-100,100),'target':vector(-100,100),'lens':number(12,120)},('position','target','lens'))
    light=obj({'position':vector(-100,100),'target':vector(-100,100),'energy':number(1,100000),'size':number(.01,30)},('position','target','energy','size'))
    return obj({'schema':{'type':'string','enum':[registry.SCHEMA]},'domain':{'type':'string','enum':[domain]},'description':string(300),
                'materials':obj({k:material for k in AUTHOR_MATERIALS},('m1',)),
                'objects':{'type':'array','items':{'anyOf':variants},'minItems':AUTHOR_MIN_NODES,'maxItems':AUTHOR_MAX_NODES},
                'camera':camera,'light':light,'world':vector(0,1)},('schema','domain','description','materials','objects','camera','light'))


def validate(raw, domain, previous=None, *, author_envelope=False):
    scene=strict_json(raw)
    validate_contract(scene)
    budget(scene,author_envelope=author_envelope)
    spec=registry.compile_scene(scene)
    if spec['domain']!=domain: raise ValueError('wrong environment domain')
    if not 3<=spec['counts']['objects']<=18: raise ValueError('require 3..18 expanded objects')
    if len({o['model'] for o in spec['objects']})<2: raise ValueError('require at least two model families')
    if spec['counts']['vertices']>40_000 or spec['counts']['faces']>40_000: raise ValueError('experiment mesh budget exceeded')
    mats=spec['materials']; used={o['material'] for o in spec['objects']}
    if used!=set(mats) or len(mats)>3: raise ValueError('require 1..3 used materials, no unused materials')
    textured=[k for k,m in mats.items() if 'texture_prompt' in m]
    if not 1<=len(textured)<=2:
        if not textured:
            first=sorted(mats)[0]
            raise ValueError(f"require 1..2 texture requests: none present; add a texture_prompt field to material '{first}' only, for example \"texture_prompt\": \"brushed alloy surface with fine parallel striations\", and change nothing else")
        raise ValueError(f"require 1..2 texture requests: {len(textured)} present in {textured}; remove texture_prompt from all except {textured[:2]} and change nothing else")
    if author_envelope:
        # Taguchi frob 2026-12-21: 12/14 frames CROPPED across domain/seed/
        # attempts/resolution; framing is systematic, not factor-tunable.
        cam=spec['camera']; target=cam['target']
        extents=sorted(math.dist(o['position'],target)+max(o['scale']) for o in spec['objects'])
        # Effective radius: one far outlier must not inflate the band and
        # shrink the actual subject to EMPTY (craft seed43, 2026-12-21).
        radius=extents[min(len(extents)-1,int(0.75*len(extents)))]
        distance=math.dist(cam['position'],target)
        ratio=1.8 if domain in ('craft','space') else 1.1
        # Concrete passing camera: same direction, 2.4x radius (seed43
        # oscillated too-close -> too-far with bounds-only feedback).
        scale=(2.4*radius/distance) if distance else 1
        suggested=[round(target[i]+(cam['position'][i]-target[i])*scale,2) for i in range(3)]
        # All gate violations in ONE rejection: sequential gates exhausted
        # attempts one fix at a time (craft seed43, 2026-12-22).
        fixes=[]
        if distance<ratio*radius:
            fixes.append(f'camera framing too close: set camera position to {suggested}')
        if domain in ('craft','space') and distance>3.0*radius:
            fixes.append(f'camera framing too far: set camera position to {suggested}')
        centroid=[sum(o['position'][i] for o in spec['objects'])/len(spec['objects']) for i in range(3)]
        if math.dist(target,centroid)>0.6*radius:
            fixes.append(f'camera target off-center: set camera target to {[round(c,2) for c in centroid]}')
        if spec['light']['energy']<800 or sum(spec['world'])<0.45:
            fixes.append('lighting too dark: set light energy to at least 1200 and world to [0.18,0.22,0.30]')
        if fixes:
            raise ValueError('apply ALL of these exact fixes and change nothing else: '+'; '.join(fixes))
    sig=geometry_signature(spec)
    if form_signature(spec)==form_signature(registry.compile_scene(registry.example(domain))): raise ValueError('fixture copy rejected')
    if previous is not None and (sig==geometry_signature(previous) or form_signature(spec)==form_signature(previous)): raise ValueError('revision must change actual form or placement, not just tessellation')
    return scene,spec


def author_messages(domain,brief,previous=None,observation=None):
    catalog=registry.catalog().copy(); catalog.pop('example',None)
    # Convert compact registry tuples into explicit named rules for the author.
    catalog['models']={kind:{**model,'params':{key:{'min':v[0],'max':v[1],'default':v[2],'type':'integer' if v[3] else 'number'} for key,v in model['params'].items()}} for kind,model in registry.MODELS.items()}
    catalog.pop('parameter_encoding',None)
    catalog['limits']={'source_nodes_min':AUTHOR_MIN_NODES,'source_nodes_max':AUTHOR_MAX_NODES,'expanded_objects_min':3,'expanded_objects_max':18,'vertices':40000,'faces':40000,'materials':3,'texture_requests_min':1,'texture_requests_max':2}
    catalog['composition']={**catalog['composition'],'radial':'Optional Z-axis repetition, count 2..3, radius 0.01..30; each repeat counts as a separate expanded object. Omit rotation on radial nodes; use individual nodes for nonzero base orientation.'}
    user={'domain':domain,'brief':brief,'registry':catalog,
          'scene_contract':{
              'required_root_fields':['schema','domain','description','materials','objects','camera','light'],
              'schema_literal':registry.SCHEMA,'optional_root_fields':['world'],
              'description':'Nonempty string, 1..300 characters (not a paragraph or object).',
              'material_keys':'Use m1, optional m2 and m3. All must be used.',
              'object_budget':'Use exactly 3..6 source objects. Each without radial costs 1; each with radial costs count (2..3). Sum must be 3..18. Example: 3 singles + 2 groups of 3 = 9 expanded objects. Do not create more than 6 source objects.',
              'object_id':'Unique identifier matching [a-z][a-z0-9_-]{0,47}.',
              'role':'Nonempty string, 1..300 characters.',
              'texture_prompt':'Nonempty string, 1..600 characters; omit field for untextured material.',
              'params':'Optional object containing ONLY the listed parameters of the selected model. Omitted parameters take defaults. For box omit params or use {}.',
              'radial':'Optional sibling of params, NOT inside params. Exactly {"count": integer 2..3, "radius": number 0.01..30}. No axis, center, type, or extra keys. Always around Z. OMIT the rotation key entirely when radial is used; base rotation defaults to zero. Omit radial for an individually rotated single object.',
              'transform':'Position each axis -100..100; rotation radians each axis -2*pi..2*pi (single objects only; omit rotation for radial objects); scale each axis 0.01..30.',
              'camera_light':'Positions and targets differ; lens 12..120, energy 1..100000, size 0.01..30.',
              'world':'Optional 3-number RGB vector, each 0..1.'},
          'material_shape':{'color':[.25,.4,.6],'metallic':.3,'roughness':.6,'texture_prompt':'specific flat full-frame material texture'},
          'object_shape':{'id':'distinct-id','model':'box','material':'m1','role':'functional purpose','params':{},'position':[0,0,0],'rotation':[0,0,0],'scale':[1,1,1]},
          'radial_fragment':{'radial':{'count':3,'radius':1.5}},
          'radial_object_shape':{'id':'radial-group','model':'box','material':'m1','role':'repeated functional component','params':{},'position':[0,0,0],'scale':[1,1,1],'radial':{'count':3,'radius':1.5}},
          'camera_shape':{'position':[5,-7,4],'target':[0,0,1],'lens':45},
          'light_shape':{'position':[-3,-4,5],'target':[0,0,1],'energy':1400,'size':3}}
    if previous is not None:
        user.update(previous_scene=previous,blind_visual_observation=observation,
                    task='Revise the construction using the observation. Return the complete revised scene. REQUIRED: change actual form or placement of at least one object: move its position, change its scale or rotation, add/remove/replace an object, or change radial count/radius or a non-density model parameter. Changing only tessellation density (segments, rings, major, minor, steps), names, roles, materials, camera, or light does NOT count and will be rejected. Do not invent invisible facts.')
    else: user['task']='Invent a new scene satisfying the brief; return the complete scene.'
    return [{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps(user,ensure_ascii=True)}]


def parse_stream(lines,deadline=None):
    # Ollama streaming: content chunks then a final done chunk with metadata.
    content=[]; result=None; chars=0
    for line in lines:
        if deadline is not None and time.monotonic()>deadline: raise TimeoutError('author overall deadline exceeded')
        if not line.strip(): continue
        chunk=strict_json(line.decode('utf-8') if isinstance(line,bytes) else line)
        if chunk.get('error'): raise RuntimeError('Ollama error: '+str(chunk['error']))
        piece=chunk.get('message',{}).get('content',''); content.append(piece); chars+=len(piece)
        if chars>2_000_000: raise RuntimeError('Ollama response too large')
        if chunk.get('done') is True: result=chunk
    if result is None: raise RuntimeError('incomplete Ollama response: stream ended before done')
    result=dict(result); result['message']={'role':'assistant','content':''.join(content)}
    return result

def chat(messages,a):
    # Only loopback; no credentials, no external services, no environment proxies.
    # Streaming gives stall detection: socket timeout bounds silence between
    # chunks (author_stall_timeout, default 180s), author_timeout bounds total.
    # keep_alive holds the model across attempts/revision instead of paying a
    # full reload (observed ~86s) after every call.
    domain=strict_json(messages[1]['content'])['domain']
    payload={'model':a.model,'messages':messages,'stream':True,'format':author_schema(domain),'think':False,'keep_alive':'10m',
             'options':{'num_predict':8192,'num_ctx':16384,'temperature':.2,'seed':getattr(a,'attempt_seed',a.seed)}}
    req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    done=threading.Event(); start=time.monotonic(); stall=getattr(a,'author_stall_timeout',600)
    def heartbeat():
        while not done.wait(30): print('BC03E WAIT author',int(time.monotonic()-start),'s',flush=True)
    threading.Thread(target=heartbeat,daemon=True).start()
    try:
        with opener.open(req,timeout=stall) as response:
            return parse_stream(response,deadline=start+a.author_timeout)
    finally: done.set()


def author(folder,domain,brief,a,row,previous_scene=None,previous_spec=None,observation=None,invoke=chat):
    if folder.exists(): shutil.rmtree(folder)
    folder.mkdir(); messages=author_messages(domain,brief,previous_scene,observation)
    row['attempts']=[]
    lab.write(folder/'author-schema.json',author_schema(domain))
    for i in range(a.attempts):
        print('BC03E AUTHOR',domain,folder.name,'attempt',i+1,flush=True)
        lab.write(folder/f'prompt-{i+1}.json',messages)
        a.attempt_seed=getattr(a,'seed',42)+(7919 if previous_scene is not None else 0)+i*1009
        start=time.monotonic()
        try: response=invoke(messages,a)
        except (TimeoutError,OSError) as exc:
            row['attempts'].append({'attempt':i+1,'seed':a.attempt_seed,'seconds':round(time.monotonic()-start,3),'status':'REJECTED','error':f'author transport: {exc}'})
            print('BC03E REJECTED author transport:',exc,flush=True); continue
        lab.write(folder/f'response-{i+1}.json',response)
        item={'attempt':i+1,'seed':a.attempt_seed,'seconds':round(time.monotonic()-start,3),'model':response.get('model'),'done_reason':response.get('done_reason'),'eval_count':response.get('eval_count'),'prompt_eval_count':response.get('prompt_eval_count'),'load_duration_ns':response.get('load_duration'),'eval_duration_ns':response.get('eval_duration')}
        row['attempts'].append(item)
        raw=response.get('message',{}).get('content','')
        try:
            scene,spec=validate(raw,domain,previous_spec,author_envelope=True)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
            item.update(status='REJECTED',error=str(exc)); print('BC03E REJECTED',str(exc),flush=True)
            feedback='Validation failed: '+str(exc)+'. Correct the indicated field; use 3..6 source objects, radial count 2..3 (omit rotation entirely on radial nodes), and material keys m1/m2/m3. Return the complete corrected JSON scene. Preserve the intended scene, use short descriptions, and do not add unlisted keys.'
            if 'tessellation' in str(exc):
                target=''
                if previous_scene and previous_scene.get('objects'):
                    o=previous_scene['objects'][0]; pos=o.get('position',[0,0,0])
                    moved=[round(pos[0]+0.75,3),pos[1],pos[2]]
                    target=f" Concrete example that WILL pass: keep every object identical except object '{o.get('id')}', whose position changes from {pos} to {moved}. Copy the previous scene exactly and make only that position change if unsure."
                feedback='Validation failed: '+str(exc)+'. Your revision changed no actual form or placement. Make ONE concrete geometric change now: move at least one object position by 0.5 or more on an axis, OR change at least one scale axis by 25% or more, OR add/remove/replace an object, OR change a radial count/radius. Do NOT only change segments, rings, major, minor, or steps; those are tessellation and will be rejected again.'+target+' Keep 3..6 source objects, radial count 2..3 with rotation omitted on radial nodes, material keys m1/m2/m3, short descriptions, no unlisted keys. Return the complete revised JSON scene.'
            messages=messages+[{'role':'assistant','content':raw[:30000]},{'role':'user','content':feedback}]
            continue
        item['status']='ACCEPTED'; row['object_budget']=budget(scene,author_envelope=True); row.update(source_sha256=registry.digest(scene),geometry_signature=geometry_signature(spec),form_signature=form_signature(spec),counts=spec['counts'],models=sorted({o['model'] for o in spec['objects']}))
        lab.write(folder/'scene.json',scene); print('BC03E COMPILED',domain,folder.name,spec['counts'],flush=True)
        return scene,spec
    raise RuntimeError('AI scene validation exhausted; no fixture fallback')


def texture_seed(seed,prompt):
    return int.from_bytes(hashlib.sha256((str(seed)+'\0'+prompt).encode()).digest()[:4],'big') & 0x7fffffff


def materialize(spec,source,cache,a,janus,row):
    assets={}; row['textures']={}
    for key,m in sorted(spec['materials'].items()):
        if 'texture_prompt' not in m: continue
        prompt=m['texture_prompt']; seed=texture_seed(a.seed,prompt)
        cache_key=registry.digest([a.revision,prompt,seed]); cached=cache/(cache_key+'.png'); dest=source/(key+'.png')
        start=time.monotonic(); reused=cached.exists()
        if not reused:
            print('BC03E GENERATE',key,flush=True); janus.generate(prompt,seed).save(cached,format='PNG')
        image=incumbent.open_image(cached,384); metrics=bakeoff.metrics(image)
        if metrics['contrast']<.005: raise RuntimeError('texture has insufficient spatial variation: '+key)
        shutil.copyfile(cached,dest); sha=blender.sha(dest); assets[key]=sha
        row['textures'][key]=dict(prompt=prompt,seed=seed,sha256=sha,seconds=round(time.monotonic()-start,3),reused=reused,metrics=metrics)
    lab.write(source/'assets.json',assets); return assets


def release_model(model):
    # Explicitly release registered weights before asking the local author model to load.
    if model is not None:
        torch=model.torch
        del model.model, model.proc
        gc.collect()
        if torch.cuda.is_available(): torch.cuda.empty_cache()


def stage(folder,spec,cache,a,image,row,final=False):
    source=folder/'input'; source.mkdir(); lab.write(source/'compiled.json',spec)
    row['compiled_sha256']=blender.sha(source/'compiled.json'); row['renders']=[]
    j=None
    try:
        identity={}; j=incumbent.Janus(a,identity); row['janus']=identity['janus']
        assets=materialize(spec,source,cache,a,j,row); row['assets']=assets
        for mode in ('reference','repeat') if final else ('reference',):
            ev={}; row['renders'].append(ev); print('BC03E RENDER',folder.name,mode,flush=True)
            lab.render(image,folder/mode,source,spec,assets,a,ev)
            lab.write(folder/'stage-evidence.json',row)
        if final:
            row['checks']=lab.checks(row['renders']); row['pixel_comparison']=incumbent.compare_pixels(folder/'reference'/'frame.png',folder/'repeat'/'frame.png')
            if not all(row['checks'].values()): raise RuntimeError('final deterministic replay failed')
        frame=incumbent.open_image(folder/'reference'/'frame.png',a.resolution); start=time.monotonic()
        print('BC03E INSPECT',folder.name,flush=True); text=j.inspect(frame)
        row['inspection']=dict(text=text,seconds=round(time.monotonic()-start,3),pixel_sha256=incumbent.pixel_digest(frame),prompt=incumbent.INSPECTION)
        print('BC03E OBSERVATION',text,flush=True); return text
    finally:
        release_model(j); lab.write(folder/'stage-evidence.json',row)


def review(folder):
    from PIL import Image,ImageDraw
    sheet=Image.new('RGB',(768,410),(24,24,24)); draw=ImageDraw.Draw(sheet)
    for i,k in enumerate(('initial','revision')):
        with Image.open(folder/k/'reference'/'frame.png') as im:
            sheet.paste(im.convert('RGB').resize((384,384)),(i*384,26))
        draw.text((i*384+8,6),k,fill=(240,240,240))
    sheet.save(folder/'review.png')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--domain',choices=(*registry.DOMAINS,'all'),default='surface'); p.add_argument('--brief'); p.add_argument('--model',default=MODEL); p.add_argument('--seed',type=int,default=42)
    p.add_argument('--attempts',type=int,default=3); p.add_argument('--author-timeout',type=int,default=1800); p.add_argument('--author-stall-timeout',type=int,default=600); p.add_argument('--offline',action='store_true'); p.add_argument('--resume',type=Path,help='Resume an interrupted BC03E run directory, reusing completed initial author/render/inspect'); p.add_argument('--pull',action='store_true'); p.add_argument('--image'); p.add_argument('--revision',default=REVISION); p.add_argument('--device',choices=('cuda','cpu'),default='cuda')
    p.add_argument('--resolution',type=int,default=384); p.add_argument('--samples',type=int,default=32); p.add_argument('--threads',type=int,default=2); p.add_argument('--memory',default='4096m'); p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    if a.brief and a.domain=='all': p.error('--brief requires one domain')
    if a.offline and a.pull: p.error('--offline and --pull conflict')
    if not (1<=a.attempts<=5 and 0<=a.seed<=2**31-1 and a.author_timeout>0 and a.author_stall_timeout>0 and a.timeout>0 and 64<=a.resolution<=1024 and 1<=a.samples<=256 and 1<=a.threads<=8): p.error('experiment parameters out of bounds')
    if a.resume:
        run=a.resume.resolve()
        if not (run/'report.json').is_file(): p.error('--resume requires an existing BC03E run directory with report.json')
        report=json.loads((run/'report.json').read_text(encoding='utf-8'))
        if report.get('schema')!='mc.bc03e.architect.v1': p.error('--resume report schema mismatch')
        report.update(status='INCOMPLETE'); report.pop('error',None); report.pop('traceback',None)
        print('BC03E RESUME',run,flush=True)
    else:
        run=ROOT/'runtime'/'reports'/'bc03-blender'/'BC03E'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); run.mkdir(parents=True)
        report=dict(schema='mc.bc03e.architect.v1',status='INCOMPLETE',production_admitted=False,ai_authorship_qualified=False,physical_simulation_qualified=False,semantic_accuracy_qualified=False,visual_improvement_qualified=False,texture_tileability_qualified=False,registry_sha256=registry.digest(registry.catalog()),guest_sha256=blender.sha(lab.GUEST),author_model=a.model,seed=a.seed,domains={})
    cache=ROOT/'runtime'/'cache'/'bc03e-textures'; cache.mkdir(parents=True,exist_ok=True)
    path=run/'report.json'
    print('BC03E REPORT',path,flush=True); lab.write(path,report)
    try:
        tag,image=blender.choose_image(a.image)
        if image is None:
            if not a.pull: raise RuntimeError('Blender image missing; use --pull')
            tag,image=blender.acquire_image(report)
        if image['Os']!='linux': raise RuntimeError('Linux image required')
        report['image']={'tag':tag,'id':image['Id']}
        for domain in registry.DOMAINS if a.domain=='all' else (a.domain,):
            brief=a.brief or BRIEFS[domain]; folder=run/domain; folder.mkdir(exist_ok=True)
            row=report['domains'].setdefault(domain,{'brief':brief,'initial':{},'revision':{}})
            lab.write(path,report)
            scene_path=folder/'initial'/'scene.json'
            if scene_path.is_file() and row['initial'].get('inspection',{}).get('text'):
                s=json.loads(scene_path.read_text(encoding='utf-8')); initial=registry.compile_scene(s)
                observation=row['initial']['inspection']['text']
                print('BC03E RESUME initial reused',domain,flush=True)
            else:
                if (folder/'initial').exists(): shutil.rmtree(folder/'initial')
                row['initial']={}
                s,initial=author(folder/'initial',domain,brief,a,row['initial']); lab.write(path,report)
                observation=stage(folder/'initial',initial,cache,a,image['Id'],row['initial']); lab.write(path,report)
            if (folder/'revision').exists():
                shutil.rmtree(folder/'revision'); row['revision']={}; row.pop('checks',None)
            _,revised=author(folder/'revision',domain,brief,a,row['revision'],s,initial,observation); lab.write(path,report)
            stage(folder/'revision',revised,cache,a,image['Id'],row['revision'],final=True)
            row['checks']={'authored_geometry_changed':geometry_signature(initial)!=geometry_signature(revised),'final_replay_exact':all(row['revision']['checks'].values()),'actual_frames_inspected':all(row[k]['inspection']['pixel_sha256']==row[k]['renders'][0]['pixel_sha256'] for k in ('initial','revision')),'revision_frame_changed':row['initial']['renders'][0]['pixel_sha256']!=row['revision']['renders'][0]['pixel_sha256']}
            review(folder); lab.write(path,report)
            if not all(row['checks'].values()): raise RuntimeError('architect evidence failed: '+domain)
        report.update(status='PASS',ai_authorship_qualified=True)
    except Exception as exc:
        report.update(status='FAIL',error=repr(exc),traceback=traceback.format_exc()); traceback.print_exc()
    finally: lab.write(path,report)
    print('BC03E',report['status'],path,flush=True); return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
