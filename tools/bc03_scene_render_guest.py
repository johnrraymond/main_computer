"""Trusted Blender interpreter of compiled BC03D scene data. No AI code execution."""
import hashlib
import json
from pathlib import Path
import sys


def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def main():
    import bpy
    from mathutils import Vector
    source=Path('/tmp/bc03d-input'); out=Path('/tmp/bc03d-output'); out.mkdir()
    data=(source/'compiled.json').read_bytes(); spec=json.loads(data)
    resolution,samples,threads=map(int,sys.argv[-3:])
    if bpy.app.version != (4,3,0): raise RuntimeError('unexpected Blender version')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene; scene.render.engine='CYCLES'; scene.cycles.device='CPU'
    scene.cycles.samples=samples; scene.cycles.seed=42; scene.cycles.use_animated_seed=False
    scene.cycles.use_adaptive_sampling=False; scene.cycles.use_denoising=False
    scene.render.threads_mode='FIXED'; scene.render.threads=threads
    scene.render.resolution_x=scene.render.resolution_y=resolution; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'; scene.render.image_settings.color_mode='RGB'; scene.render.image_settings.color_depth='8'
    scene.render.dither_intensity=0; scene.view_settings.view_transform='AgX'
    scene.world=bpy.data.worlds.new('environment'); scene.world.use_nodes=True
    bg=scene.world.node_tree.nodes.get('Background'); bg.inputs['Color'].default_value=(*spec['world'],1); bg.inputs['Strength'].default_value=.25
    materials={}; evidence={}; manifest=json.loads((source/'assets.json').read_text())
    for k,p in sorted(spec['materials'].items()):
        m=bpy.data.materials.new(k); m.use_nodes=True; bs=m.node_tree.nodes.get('Principled BSDF')
        bs.inputs['Base Color'].default_value=(*p['color'],1); bs.inputs['Metallic'].default_value=p['metallic']; bs.inputs['Roughness'].default_value=p['roughness']
        if k in manifest:
            path=source/(k+'.png'); sha=hashlib.sha256(path.read_bytes()).hexdigest()
            if sha!=manifest[k]: raise RuntimeError('texture hash mismatch')
            im=bpy.data.images.load(str(path),check_existing=False); im.colorspace_settings.name='sRGB'; im.pack()
            if im.packed_file is None or hashlib.sha256(bytes(im.packed_file.data)).hexdigest()!=sha: raise RuntimeError('packed asset mismatch')
            tex=m.node_tree.nodes.new('ShaderNodeTexImage'); tex.image=im; tex.extension='EXTEND'; uv=m.node_tree.nodes.new('ShaderNodeTexCoord')
            m.node_tree.links.new(uv.outputs['UV'],tex.inputs['Vector']); m.node_tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
            evidence[k]=sha
        materials[k]=m
    for p in spec['objects']:
        mesh=bpy.data.meshes.new(p['id']+'-mesh'); mesh.from_pydata(p['vertices'],[],p['faces'])
        if mesh.validate(verbose=False): raise RuntimeError('invalid mesh '+p['id'])
        mesh.update(); o=bpy.data.objects.new(p['id'],mesh); scene.collection.objects.link(o)
        o.location=p['position']; o.rotation_euler=p['rotation']; o.scale=p['scale']; mesh.materials.append(materials[p['material']])
        o['semantic_role']=p['role']; o['model_kind']=p['model']
        uv=mesh.uv_layers.new(name='UVMap')
        for poly,face,coords in zip(mesh.polygons,p['faces'],p['uv'],strict=True):
            if tuple(poly.vertices)!=tuple(face): raise RuntimeError('face order changed')
            poly.use_smooth=p['smooth']
            for i,c in zip(poly.loop_indices,coords,strict=True): uv.data[i].uv=c
    def aim(obj,target): obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
    p=spec['camera']; cam=bpy.data.objects.new('bc03d-camera',bpy.data.cameras.new('bc03d-camera')); scene.collection.objects.link(cam); cam.location=p['position']; aim(cam,p['target']); cam.data.lens=p['lens']; scene.camera=cam
    p=spec['light']; light=bpy.data.objects.new('bc03d-light',bpy.data.lights.new('bc03d-light','AREA')); scene.collection.objects.link(light); light.location=p['position']; aim(light,p['target']); light.data.energy=p['energy']; light.data.shape='DISK'; light.data.size=p['size']
    bpy.context.view_layer.update(); geometry=[]
    for o in sorted(scene.objects,key=lambda o:o.name):
        if o.type=='MESH':
            geometry.append(dict(name=o.name,vertices=[list(v.co) for v in o.data.vertices],faces=[list(p.vertices) for p in o.data.polygons],edges=sorted(tuple(sorted(e.vertices)) for e in o.data.edges),shading=[(p.use_smooth,p.material_index) for p in o.data.polygons],uv=[list(x.uv) for x in o.data.uv_layers.active.data],transform=[list(r) for r in o.matrix_world],materials=[m.name for m in o.data.materials]))
    scene.render.filepath=str(out/'frame.png')
    if bpy.ops.wm.save_as_mainfile(filepath=str(out/'scene.blend'))!={'FINISHED'}: raise RuntimeError('save failed')
    if bpy.ops.render.render(write_still=True)!={'FINISHED'}: raise RuntimeError('render failed')
    result=dict(compiled_sha256=hashlib.sha256(data).hexdigest(),geometry_sha256=digest(geometry),objects=[g['name'] for g in geometry],counts=dict(objects=len(geometry),vertices=sum(len(g['vertices']) for g in geometry),faces=sum(len(g['faces']) for g in geometry)),packed_assets=evidence,camera=[list(r) for r in cam.matrix_world],light=[list(r) for r in light.matrix_world],resolution=resolution,samples=samples,threads=threads,blender=bpy.app.version_string)
    (out/'evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8'); print('BC03D_RENDER_COMPLETE',flush=True)

if __name__=='__main__': main()
