import sys,subprocess,re,time,math,pathlib
mode=sys.argv[1]; p=pathlib.Path('/data/position')
def cmd(*a): return subprocess.run(['gz',*a],capture_output=True,text=True,timeout=15,check=True).stdout
def service(path,typ,data):
 r=cmd('service','-s','/world/fixture/'+path,'--reqtype',typ,'--reptype','gz.msgs.Boolean','--timeout','5000','--req',data); assert re.search(r'data:\s*true',r),r

def parse_z(raw):
 # Harmonic prints world/model identifiers and a bracketed XYZ/RPY header
 # before the two numeric rows. Anchor to the model pose, not the first [].
 number=r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?'
 match=re.search(r'(?m)^\s*-\s*Pose\s*\[\s*XYZ\s*\(m\)\s*\]\s*\[\s*RPY\s*\(rad\)\s*\]\s*:\s*\[([^\]\r\n]+)\]',raw)
 assert match,'GZ_POSE_MISSING'
 xyz=re.fullmatch(r'\s*('+number+r')\s*\|\s*('+number+r')\s*\|\s*('+number+r')\s*',match[1])
 assert xyz,'GZ_POSE_INVALID'
 vals=tuple(float(v) for v in xyz.groups()); assert all(math.isfinite(v) for v in vals),'GZ_POSE_INVALID'
 return vals[2]
def z(): return parse_z(cmd('model','-m','ball','-p'))
def near(expected):
 for _ in range(20):
  v=z()
  if abs(v-expected)<0.025:return v
  time.sleep(.25)
 raise AssertionError('GZ_PHYSICS_INVARIANT')
def reset(): service('control','gz.msgs.WorldControl','pause: true reset: {all: true}'); return near(10.)
def advance(): service('control','gz.msgs.WorldControl','pause: true multi_step: 500'); return near(10.-.5*9.81*.5**2)
if mode=='spawn_world': near(10.)
elif mode=='step_invariant': p.write_text(str(advance()))
elif mode=='command_and_reset':
 service('set_pose','gz.msgs.Pose','name: "ball" position: {x: 0 y: 0 z: 12} orientation: {w: 1}'); service('control','gz.msgs.WorldControl','pause: true multi_step: 1'); near(12.); reset()
elif mode=='repeatability': assert abs(advance()-float(p.read_text()))<.005; reset()
else: raise ValueError(mode)
print('BC01D_PASS')
