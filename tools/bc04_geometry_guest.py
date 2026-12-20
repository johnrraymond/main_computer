"""Extract evaluated world-space geometry from a retained Blender scene."""
import bpy
import json
import sys
from pathlib import Path
bpy.ops.wm.open_mainfile(filepath=sys.argv[1],use_scripts=False,load_ui=False)
records=[]
for inst in bpy.context.evaluated_depsgraph_get().object_instances:
    ob=inst.object
    if ob.type!='MESH' or ob.hide_render: continue
    mesh=ob.to_mesh()
    if mesh is None: continue
    try:
        records.append({'vertices':[list(inst.matrix_world @ v.co) for v in mesh.vertices], 'faces':[list(p.vertices) for p in mesh.polygons], 'edges':[list(e.vertices) for e in mesh.edges]})
    finally: ob.to_mesh_clear()
if not records or not any(r['faces'] for r in records): raise RuntimeError('empty geometry')
Path(sys.argv[2]).write_text(json.dumps(records,allow_nan=False),encoding='utf-8')
