"""BC03C deterministic fixture. Runs only in the incumbent Blender SDK container."""
import hashlib
import json
import math
from pathlib import Path
import sys



def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sphere_mesh(segments=64, rings=32):
    """Explicitly indexed UV sphere; UV seam is per corner, not split geometry."""
    vertices = [(0., 0., 1.)]
    for i in range(1, rings):
        theta = math.pi*i/rings
        for j in range(segments):
            phi = 2*math.pi*j/segments
            vertices.append((math.sin(theta)*math.cos(phi), math.sin(theta)*math.sin(phi), math.cos(theta)))
    bottom = len(vertices)
    vertices.append((0., 0., -1.))
    faces, uvs = [], []
    def idx(i,j):
        return 1+(i-1)*segments+j%segments
    for i in range(rings):
        for j in range(segments):
            u0,u1 = j/segments,(j+1)/segments
            v0,v1 = 1-i/rings,1-(i+1)/rings
            if i == 0:
                faces.append((0,idx(1,j),idx(1,j+1)))
                uvs.append((((u0+u1)/2,v0),(u0,v1),(u1,v1)))
            elif i == rings-1:
                faces.append((idx(i,j),bottom,idx(i,j+1)))
                uvs.append(((u0,v0),((u0+u1)/2,v1),(u1,v0)))
            else:
                faces.append((idx(i,j),idx(i+1,j),idx(i+1,j+1),idx(i,j+1)))
                uvs.append(((u0,v0),(u0,v1),(u1,v1),(u1,v0)))
    return vertices, faces, uvs


def torus_mesh(major=80, minor=20, radius=1.28, tube=.13):
    vertices, faces, uvs = [], [], []
    for i in range(major):
        phi=2*math.pi*i/major
        for j in range(minor):
            theta=2*math.pi*j/minor
            r=radius+tube*math.cos(theta)
            vertices.append((r*math.cos(phi),r*math.sin(phi),tube*math.sin(theta)))
    def idx(i,j):
        return (i%major)*minor+j%minor
    for i in range(major):
        for j in range(minor):
            faces.append((idx(i,j),idx(i+1,j),idx(i+1,j+1),idx(i,j+1)))
            u0,u1,v0,v1=i/major,(i+1)/major,j/minor,(j+1)/minor
            uvs.append(((u0,v0),(u1,v0),(u1,v1),(u0,v1)))
    return vertices, faces, uvs


def plane_mesh():
    return [(-100.,-100.,0.),(100.,-100.,0.),(100.,100.,0.),(-100.,100.,0.)], [(0,1,2,3)], [((0.,0.),(1.,0.),(1.,1.),(0.,1.))]


def json_digest(value):
    return digest(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())


def main():
    import bpy
    import numpy as np
    from mathutils import Vector
    mode, resolution, samples, threads = sys.argv[-4:]
    resolution, samples, threads = map(int, (resolution, samples, threads))
    require(mode in ('baseline', 'reference', 'repeat', 'relight'), 'invalid mode')
    require(bpy.app.version == (4, 3, 0), 'unexpected Blender version')
    out = Path('/tmp/bc03c-output')
    out.mkdir(exist_ok=False)
    source = Path('/tmp/bc03c-input')
    manifest = json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    require(set(manifest) == {'shell', 'rib'}, 'wrong material manifest')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.seed = 42
    scene.cycles.use_animated_seed = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = threads
    scene.render.resolution_x = scene.render.resolution_y = resolution
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.dither_intensity = 0.0
    scene.view_settings.view_transform = 'AgX'
    scene.world = bpy.data.worlds.new('dark environment')
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = (0.12, 0.15, 0.20, 1)
    bg.inputs['Strength'].default_value = 0.25
    material_evidence = {}

    def material(name, color, metal, roughness, texture=None):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nodes, links = m.node_tree.nodes, m.node_tree.links
        bs = nodes.get('Principled BSDF')
        bs.inputs['Base Color'].default_value = (*color, 1)
        bs.inputs['Metallic'].default_value = metal
        bs.inputs['Roughness'].default_value = roughness
        if texture:
            path = source/(texture+'.png')
            sha = digest(path.read_bytes())
            require(sha == manifest[texture], 'input texture digest mismatch')
            ev = dict(input_sha256=sha, linked=False, packed=False,
                      metallic=metal, roughness=roughness)
            if mode != 'baseline':
                im = bpy.data.images.load(str(path), check_existing=False)
                im.colorspace_settings.name = 'sRGB'
                im.pack()
                require(im.packed_file is not None, 'texture packing failed')
                require(digest(bytes(im.packed_file.data)) == sha, 'packed texture differs from input')
                tex = nodes.new('ShaderNodeTexImage')
                tex.image = im
                tex.extension = 'EXTEND'
                uv = nodes.new('ShaderNodeTexCoord')
                links.new(uv.outputs['UV'], tex.inputs['Vector'])
                links.new(tex.outputs['Color'], bs.inputs['Base Color'])
                ev.update(linked=bs.inputs['Base Color'].is_linked, packed=True,
                          packed_sha256=sha, size=list(im.size))
            material_evidence[texture] = ev
        return m

    shell = material('shell', (0.48, 0.19, 0.045), 0.35, 0.42, 'shell')
    rib = material('rib', (0.045, 0.18, 0.35), 0.25, 0.38, 'rib')
    ground = material('ground', (0.09, 0.1, 0.12), 0, 0.8)

    def build(name, mat, data, location=(0,0,0), rotation=(0,0,0), smooth=False):
        vertices, faces, uvs = data
        mesh = bpy.data.meshes.new(name+'-mesh')
        mesh.from_pydata(vertices, [], faces)
        require(not mesh.validate(verbose=False), 'invalid generated mesh: '+name)
        mesh.update()
        o = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(o)
        o.location = location
        o.rotation_euler = rotation
        mesh.materials.append(mat)
        uv = mesh.uv_layers.new(name='UVMap')
        for poly, face, coords in zip(mesh.polygons, faces, uvs, strict=True):
            require(tuple(poly.vertices)==tuple(face), 'unexpected face ordering: '+name)
            poly.use_smooth = smooth
            for loop, coord in zip(poly.loop_indices, coords, strict=True):
                uv.data[loop].uv = coord
        return o

    core = build('core', shell, sphere_mesh(), location=(0,0,1.65), smooth=True)
    core.scale = (0.95,0.95,1.4)
    for i in range(3):
        build('rib-%d'%i, rib, torus_mesh(), location=(0,0,1.65),
              rotation=(math.pi/2,0,i*math.pi/3), smooth=True)
    build('ground', ground, plane_mesh())
    bpy.ops.object.camera_add(location=(4.6, -6.5, 3.7))
    camera = bpy.context.object
    def aim(obj, target):
        obj.rotation_euler = (Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
    aim(camera, (0, 0, 1.55))
    camera.data.lens = 52
    scene.camera = camera
    loc = (-3, -4, 5) if mode != 'relight' else (3, 4, 5)
    bpy.ops.object.light_add(type='AREA', location=loc)
    light = bpy.context.object
    light.data.energy = 1400
    light.data.shape = 'DISK'
    light.data.size = 3
    aim(light, (0, 0, 1.5))
    bpy.context.view_layer.update()
    geometry = []
    for o in sorted(scene.objects, key=lambda obj: obj.name):
        if o.type == 'MESH':
            geometry.append(dict(name=o.name, vertices=[list(v.co) for v in o.data.vertices],
                faces=[list(p.vertices) for p in o.data.polygons],
                edges=sorted(tuple(sorted(e.vertices)) for e in o.data.edges),
                shading=[(p.use_smooth,p.material_index) for p in o.data.polygons],
                uv=[list(x.uv) for x in o.data.uv_layers.active.data],
                transform=[list(r) for r in o.matrix_world], materials=[m.name for m in o.data.materials]))
    require(len(geometry) == 5, 'wrong mesh count')
    geo_sha = json_digest(geometry)
    components = {g['name']:{k:json_digest(v) for k,v in g.items() if k!='name'} for g in geometry}
    scene.render.filepath = str(out/'frame.png')
    if mode == 'reference':
        require(bpy.ops.wm.save_as_mainfile(filepath=str(out/'scene.blend')) == {'FINISHED'}, 'save failed')
    print('BC03C RENDER', mode, flush=True)
    require(bpy.ops.render.render(write_still=True) == {'FINISHED'}, 'render failed')
    im = bpy.data.images.load(str(out/'frame.png'), check_existing=False)
    require(tuple(im.size) == (resolution, resolution), 'wrong frame size')
    pixels = np.empty(resolution*resolution*4, dtype=np.float32)
    im.pixels.foreach_get(pixels)
    rgb = pixels.reshape(-1,4)[:,:3]
    require(np.isfinite(rgb).all() and float(rgb.std()) > .01 and float(rgb.max()) > .05, 'invalid frame')
    result = dict(mode=mode, blender=bpy.app.version_string, device='CPU', seed=42,
        resolution=resolution, samples=samples, threads=threads, geometry_sha256=geo_sha,
        mesh_count=len(geometry), geometry_components=components, dither_intensity=scene.render.dither_intensity, light_location=list(light.location), camera_transform=[list(r) for r in camera.matrix_world],
        materials=material_evidence, pixel_std=float(rgb.std()), pixel_max=float(rgb.max()))
    (out/'evidence.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('BC03C_RENDER_COMPLETE', flush=True)


if __name__ == '__main__':
    main()
