"""BC04C external generator bake-off: Geometry Nodes + Blender Python in the
existing Blender SDK container; Infinigen/Indoors/BlenderProc recorded with
pinned compatibility until their images are built. Same level-2 briefs."""
from __future__ import annotations
import argparse, json, time, uuid
from pathlib import Path
from tools import bc03_blender_reactivate as blender
ROOT=Path(__file__).resolve().parents[1]
GUEST=r'''
import bpy,sys,math,json
mode,domain,out=sys.argv[-3],sys.argv[-2],sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
def mat(name,color):
    m=bpy.data.materials.new(name);m.use_nodes=True
    m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(*color,1);return m
amber,blue,stone=mat('amber',(.62,.22,.055)),mat('blue',(.04,.24,.48)),mat('stone',(.16,.19,.15))
def box(name,loc,scale,material):
    bpy.ops.mesh.primitive_cube_add(location=loc);o=bpy.context.object;o.name=name;o.scale=scale
    o.data.materials.append(material);return o
if domain=='craft':
    box('deck',(0,0,-.1),(3,3,.15),stone)
    for x in (-2.8,2.8): box('wall',(x,0,1.2),(.2,3,1.3),amber)
    for y in (-2.8,2.8): box('wall',(0,y,1.2),(3,.2,1.3),amber)
    equip=[box('equipment',(-2.2,y,.7),(.5,.6,.8),blue) for y in (-1.6,0,1.6)]
    equip+=[box('equipment',(2.2,y,.7),(.5,.6,.8),blue) for y in (-1.6,1.6)]
else:
    box('terrain',(0,0,-.2),(4,4,.3),stone)
    equip=[]
    for i,(x,y) in enumerate([(-2.4,-2),(2.2,-1.8),(-2,2.2),(2.4,2),(0,-2.6)]):
        bpy.ops.mesh.primitive_cone_add(location=(x,y,.8),radius1=.7,depth=1.8)
        o=bpy.context.object;o.name='rock';o.data.materials.append(stone);equip.append(o)
if mode=='geometry-nodes':
    # Parameterized repetition: instance equipment/rock detail via GN graph.
    src=equip[0]; mod=src.modifiers.new('bc04c-gn','NODES')
    tree=bpy.data.node_groups.new('bc04c','GeometryNodeTree')
    tree.interface.new_socket('Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    tree.interface.new_socket('Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    inp=tree.nodes.new('NodeGroupInput');outn=tree.nodes.new('NodeGroupOutput')
    grid=tree.nodes.new('GeometryNodeMeshGrid');grid.inputs['Size X'].default_value=4;grid.inputs['Size Y'].default_value=4
    grid.inputs['Vertices X'].default_value=5;grid.inputs['Vertices Y'].default_value=5
    inst=tree.nodes.new('GeometryNodeInstanceOnPoints');real=tree.nodes.new('GeometryNodeRealizeInstances')
    tree.links.new(grid.outputs['Mesh'],inst.inputs['Points'])
    tree.links.new(inp.outputs[0],inst.inputs['Instance'])
    tree.links.new(inst.outputs['Instances'],real.inputs['Geometry'])
    tree.links.new(real.outputs['Geometry'],outn.inputs[0]);mod.node_group=tree
# camera/light/world
bpy.ops.object.camera_add(location=(7,-9,7));cam=bpy.context.object
cam.rotation_euler=(math.radians(55),0,math.radians(38));bpy.context.scene.camera=cam
bpy.ops.object.light_add(type='SUN',location=(-3,-4,6));bpy.context.object.data.energy=4
w=bpy.data.worlds.new('w');w.use_nodes=True
w.node_tree.nodes['Background'].inputs[0].default_value=(.18,.22,.30,1);bpy.context.scene.world=w
sc=bpy.context.scene;sc.render.engine='CYCLES';sc.cycles.samples=32;sc.cycles.device='CPU'
sc.render.resolution_x=sc.render.resolution_y=384;sc.render.filepath=out
bpy.ops.render.render(write_still=True)
print('BC04C_RENDER_COMPLETE',mode,domain,len(bpy.data.objects))
'''
EXTERNAL={'infinigen':'BSD-3; factory image qualified BC04A; scene brief adapter pending',
 'infinigen-indoors':'BSD-3, Infinigen 1.4+; Linux container + CUDA; house interiors only; image pending',
 'blenderproc':'GPL-3.0; pip + own Blender; asset licences per source; image pending'}
def run_cell(mode,domain,image,out):
    folder=out/f'{domain}-{mode}';folder.mkdir(parents=True,exist_ok=True)
    name='mc-bc04c-'+uuid.uuid4().hex[:16]
    cmd=['create','--name',name,'--network','none','--pull','never','--memory','4096m','--cpus','2',
         '--pids-limit','256','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',
         image,'-u','-c',GUEST,mode,domain,'/tmp/frame.png']
    start=time.monotonic();blender.run_docker(cmd)
    try:
        p=blender.run_docker(['start','-a',name],timeout=600,check=False)
        (folder/'docker.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
        if 'BC04C_RENDER_COMPLETE' not in p.stdout: raise RuntimeError('render failed '+str(folder))
        blender.run_docker(['cp',name+':/tmp/frame.png',str(folder/'frame.png')],timeout=120)
    finally: blender.run_docker(['rm','-f',name],check=False)
    print('BC04C',domain,mode,'seconds',round(time.monotonic()-start,1),flush=True)
    return dict(generator=mode,domain=domain,frame=str(folder/'frame.png'))
def main(argv=None):
    out=ROOT/'runtime'/'reports'/'bc04c-external-bakeoff';out.mkdir(parents=True,exist_ok=True)
    tag,image=blender.choose_image(None)
    if image is None: tag,image=blender.acquire_image({})
    rows=[run_cell(m,d,image['Id'],out) for d in ('craft','surface') for m in ('geometry-nodes','blender-python')]
    for k,v in EXTERNAL.items(): print('BC04C NOT_RUN',k,v,flush=True)
    from PIL import Image,ImageDraw
    sheet=Image.new('RGB',(768,820),(24,24,24));draw=ImageDraw.Draw(sheet)
    for i,r in enumerate(rows):
        x,y=(i%2)*384,(i//2)*410
        with Image.open(r['frame']) as im: sheet.paste(im.convert('RGB').resize((384,384)),(x,y+26))
        draw.text((x+8,y+6),f"{r['domain']} {r['generator']}",fill=(240,240,240))
    sheet.save(out/'contact-sheet.png')
    (out/'report.json').write_text(json.dumps(dict(schema='mc.bc04c.v1',cells=rows,not_run=EXTERNAL),indent=2),encoding='utf-8')
    print('BC04C DONE',out/'contact-sheet.png',flush=True);return 0
if __name__=='__main__': raise SystemExit(main())
