"""Audit the actual native asset, not just its rendered image."""
import bpy
import hashlib
import json
from pathlib import Path
import struct
import sys

root = Path(sys.argv[1])
blends = sorted(root.rglob('scene.blend'))
if len(blends) != 1:
    raise RuntimeError(f'expected one native blend, got {len(blends)}')
scene = blends[0]
frame = scene.with_name('Image.png')
if not frame.is_file(): raise RuntimeError('native render missing')
bpy.ops.wm.open_mainfile(filepath=str(scene), use_scripts=False, load_ui=False)
records = []
for inst in bpy.context.evaluated_depsgraph_get().object_instances:
    ob = inst.object
    if ob.type != 'MESH' or ob.hide_render: continue
    mesh = ob.to_mesh()
    if mesh is None: continue
    try:
        h = hashlib.sha256()
        h.update(struct.pack('<QQ', len(mesh.vertices), len(mesh.polygons)))
        for v in mesh.vertices: h.update(struct.pack('<3f', *v.co))
        for p in mesh.polygons:
            h.update(struct.pack('<I', len(p.vertices)))
            for i in p.vertices: h.update(struct.pack('<I', i))
        records.append(dict(mesh=h.hexdigest(), vertices=len(mesh.vertices), faces=len(mesh.polygons), matrix=[float(v) for row in inst.matrix_world for v in row]))
    finally: ob.to_mesh_clear()
if not records or not sum(r['faces'] for r in records): raise RuntimeError('no evaluated mesh faces')
def digest(v): return hashlib.sha256(json.dumps(v,sort_keys=True,allow_nan=False).encode()).hexdigest()
records.sort(key=lambda r:json.dumps(r,sort_keys=True))
(root/'geometry.json').write_text(json.dumps(dict(blender=bpy.app.version_string, mesh_instances=len(records), vertices=sum(r['vertices'] for r in records), faces=sum(r['faces'] for r in records), geometry_sha256=digest(records), shape_sha256=digest(sorted(r['mesh'] for r in records)), scene=scene.relative_to(root).as_posix(), frame=frame.relative_to(root).as_posix()),indent=2),encoding='utf-8')
