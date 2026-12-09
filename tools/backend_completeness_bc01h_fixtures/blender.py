import sys,pathlib,math,bpy
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data')
def finished(result):
    assert result=={'FINISHED'},'BLENDER_OPERATOR_FAILED'
if mode=='mesh_export':
    finished(bpy.ops.wm.read_factory_settings(use_empty=True))
    finished(bpy.ops.mesh.primitive_cube_add(size=2)); o=bpy.context.object; o.name=nonce
    finished(bpy.ops.wm.save_as_mainfile(filepath=str(p/'fixture.blend')))
    finished(bpy.ops.wm.obj_export(filepath=str(p/'fixture.obj')))
    assert all((p/f).is_file() and (p/f).stat().st_size>0 for f in ('fixture.blend','fixture.obj')),'BLENDER_EXPORT_MISSING'
elif mode=='independent_geometry':
    finished(bpy.ops.wm.read_factory_settings(use_empty=True)); finished(bpy.ops.wm.obj_import(filepath=str(p/'fixture.obj')))
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
    assert len(meshes)==1,'BLENDER_GEOMETRY_MISMATCH'
    o=meshes[0]; assert len(o.data.vertices)==8 and len(o.data.polygons)==6 and all(abs(x-2)<1e-5 for x in o.dimensions),'BLENDER_GEOMETRY_MISMATCH'
elif mode=='bounded_render':
    finished(bpy.ops.wm.open_mainfile(filepath=str(p/'fixture.blend')))
    assert any(o.type=='MESH' and o.name==nonce for o in bpy.context.scene.objects),'BLENDER_GEOMETRY_MISMATCH'
    finished(bpy.ops.object.camera_add(location=(4,-4,4))); cam=bpy.context.object; cam.rotation_euler=(-cam.location).to_track_quat('-Z','Y').to_euler(); scene=bpy.context.scene; scene.camera=cam; scene.render.engine='CYCLES'; scene.cycles.device='CPU'; scene.cycles.samples=1; scene.render.threads_mode='FIXED'; scene.render.threads=1
    finished(bpy.ops.object.light_add(type='AREA',location=(2,-2,4))); bpy.context.object.data.energy=500; scene.render.resolution_x=64; scene.render.resolution_y=64; scene.render.resolution_percentage=100; scene.render.image_settings.file_format='PNG'; scene.render.filepath=str(p/'frame.png')
    finished(bpy.ops.render.render(write_still=True)); frame=p/'frame.png'; assert frame.is_file() and frame.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'),'BLENDER_RENDER_MISSING'
elif mode=='invalid_input':
    bad=p/'invalid.blend'; bad.write_text('not a blend file')
    try: result=bpy.ops.wm.open_mainfile(filepath=str(bad))
    except RuntimeError: pass
    else: assert result=={'CANCELLED'},'BLENDER_INVALID_ACCEPTED'
else: raise ValueError(mode)
print('BC01D_PASS',flush=True)
