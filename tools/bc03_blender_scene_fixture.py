"""BC03B fixed scene, executed inside the incumbent bpy container only."""
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def main():
    mode, resolution, samples, threads = sys.argv[-4:]
    resolution, samples, threads = map(int, (resolution, samples, threads))
    require(mode in ('reference', 'repeat', 'relight'), 'invalid scene mode')
    require(bpy.app.version == (4, 3, 0), 'unexpected Blender version')
    out = Path('/tmp/bc03b')
    out.mkdir(exist_ok=False)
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
    scene.view_settings.view_transform = 'AgX'
    scene.world = bpy.data.worlds.new('dark environment')
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = (0.12, 0.15, 0.20, 1)
    bg.inputs['Strength'].default_value = 0.15

    def material(name, color, metal, roughness, bump=0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nodes, links = m.node_tree.nodes, m.node_tree.links
        bs = nodes.get('Principled BSDF')
        bs.inputs['Base Color'].default_value = (*color, 1)
        bs.inputs['Metallic'].default_value = metal
        bs.inputs['Roughness'].default_value = roughness
        if bump:
            noise = nodes.new('ShaderNodeTexNoise')
            noise.inputs['Scale'].default_value = 36
            noise.inputs['Detail'].default_value = 3
            b = nodes.new('ShaderNodeBump')
            b.inputs['Strength'].default_value = bump
            b.inputs['Distance'].default_value = 0.05
            links.new(noise.outputs['Fac'], b.inputs['Height'])
            links.new(b.outputs['Normal'], bs.inputs['Normal'])
        return m

    shell = material('amber alloy', (0.48, 0.19, 0.045), 0.7, 0.3, 0.22)
    ring = material('blue ceramic', (0.045, 0.18, 0.35), 0.15, 0.36, 0.1)
    ground = material('basalt', (0.08, 0.09, 0.10), 0, 0.8, 0.3)
    def finish(name, m, smooth=False):
        o = bpy.context.object
        o.name = name
        o.data.materials.append(m)
        if smooth:
            for p in o.data.polygons:
                p.use_smooth = True
        return o

    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, location=(0, 0, 1.45))
    core = finish('core', shell, True)
    core.scale = (0.85, 0.85, 1.2)
    for i in range(3):
        bpy.ops.mesh.primitive_torus_add(major_segments=64, minor_segments=16,
            major_radius=1.08, minor_radius=0.12, location=(0, 0, 1.45),
            rotation=(math.pi/2, 0, i*math.pi/3))
        finish('rib-%d' % i, ring, True)
    bpy.ops.mesh.primitive_plane_add(size=200)
    finish('ground', ground)
    bpy.ops.object.camera_add(location=(4.8, -6.2, 3.9))
    camera = bpy.context.object
    from mathutils import Vector
    def aim(obj, target):
        obj.rotation_euler = (Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
    aim(camera, (0, 0, 1.25))
    camera.data.lens = 50
    scene.camera = camera
    loc = (-3, -4, 5) if mode != 'relight' else (3, 4, 5)
    bpy.ops.object.light_add(type='AREA', location=loc)
    light = bpy.context.object
    light.name = 'key light'
    light.data.energy = 1100
    light.data.shape = 'DISK'
    light.data.size = 3
    aim(light, (0, 0, 1.4))
    bpy.context.view_layer.update()
    # Hash actual mesh coordinates, connectivity, transforms and assignments, not names alone.
    geometry = []
    for o in sorted(scene.objects, key=lambda o: o.name):
        if o.type == 'MESH':
            geometry.append(dict(name=o.name, vertices=[list(v.co) for v in o.data.vertices],
                faces=[list(p.vertices) for p in o.data.polygons],
                transform=[list(r) for r in o.matrix_world], materials=[m.name for m in o.data.materials]))
    require(len(geometry) == 5, 'wrong mesh count')
    geo_sha = hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    scene.render.filepath = str(out/'frame.png')
    if mode == 'reference':
        require(bpy.ops.wm.save_as_mainfile(filepath=str(out/'scene.blend')) == {'FINISHED'}, 'save failed')
    print('BC03B RENDER', mode, flush=True)
    require(bpy.ops.render.render(write_still=True) == {'FINISHED'}, 'render failed')
    im = bpy.data.images.load(str(out/'frame.png'), check_existing=False)
    require(tuple(im.size) == (resolution, resolution), 'wrong image dimensions')
    pixels = np.empty(resolution*resolution*4, dtype=np.float32)
    im.pixels.foreach_get(pixels)
    rgb = pixels.reshape(-1,4)[:,:3]
    require(np.isfinite(rgb).all() and float(rgb.std()) > .01 and float(rgb.max()) > .05, 'blank/invalid image')
    result = dict(mode=mode, blender=bpy.app.version_string, device='CPU', seed=42,
        resolution=resolution, samples=samples, threads=threads, geometry_sha256=geo_sha,
        mesh_count=len(geometry), light_location=list(light.location),
        pixel_sha256=hashlib.sha256(np.ascontiguousarray(rgb, dtype='<f4').tobytes()).hexdigest(),
        pixel_std=float(rgb.std()), pixel_max=float(rgb.max()))
    (out/'evidence.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('BC03B_RENDER_COMPLETE', flush=True)


if __name__ == '__main__':
    main()
