import copy
import math
import unittest
from collections import Counter
from tools import bc03_scene_registry as r
from tools.bc03_scene_lab import checks

class RegistryTest(unittest.TestCase):
    def test_catalog(self):
        c=r.catalog(); self.assertEqual(set(c['models']),set(r.MODELS)); self.assertEqual(c['schema'],r.SCHEMA); r.compile_scene(c['example'])
    def test_all_domains_deterministic_and_distinct(self):
        digests=set(); models=set()
        for domain in r.DOMAINS:
            a=r.compile_scene(r.example(domain)); b=r.compile_scene(r.example(domain)); self.assertEqual(r.digest(a),r.digest(b)); digests.add(r.digest(a['objects'])); models.update(o['model'] for o in a['objects'])
        self.assertEqual(len(digests),4); self.assertEqual(models,set(r.MODELS))
    def test_mesh_topology(self):
        for kind,m in r.MODELS.items():
            p={k:v[2] for k,v in m['params'].items()}; vertices,faces,uv=r.mesh_for(kind,p)
            with self.subTest(kind=kind):
                self.assertTrue(all(math.isfinite(x) for v in vertices for x in v)); self.assertEqual(len(faces),len(uv)); edges=Counter(); directions=Counter()
                for face,coords in zip(faces,uv):
                    self.assertEqual(len(face),len(coords)); self.assertEqual(len(set(face)),len(face)); self.assertTrue(all(0<=i<len(vertices) for i in face)); self.assertTrue(all(0<=x<=1 for c in coords for x in c))
                    for a,b in zip(face,face[1:]+face[:1]): edges[tuple(sorted((a,b)))]+=1; directions[a,b]+=1
                self.assertTrue(all(n in (1,2) for n in edges.values()))
                for (a,b),n in edges.items():
                    if n==2: self.assertEqual(directions[a,b],directions[b,a])
                if m['topology'].startswith('closed'): self.assertTrue(all(n==2 for n in edges.values()))
                else: self.assertIn(1,edges.values())
    def test_radial_composition(self):
        s=r.compile_scene(r.example('space')); pods=[o for o in s['objects'] if o['id'].startswith('pods--')]; self.assertEqual(len(pods),8)
        self.assertTrue(all(abs(math.hypot(*o['position'][:2])-2)<1e-10 for o in pods))
    def test_parameter_changes_actual_mesh(self):
        s=r.example('space'); a=r.compile_scene(s); s['objects'][1]['params']['radius']=2.6; b=r.compile_scene(s); self.assertNotEqual(a['objects'][1]['vertices'],b['objects'][1]['vertices'])
    def test_material_changes_not_geometry(self):
        s=r.example('space'); a=r.compile_scene(s); s['materials']['amber']['color']=[1,0,0]; b=r.compile_scene(s); self.assertEqual(a['objects'],b['objects']); self.assertNotEqual(a['materials'],b['materials'])
    def test_reject_unknown_fields_and_models(self):
        for field,val in [('model','invented'),('code','print(1)'),('params',{'bad':1}),('material','missing'),('scale',[0,1,1]),('position',[float('nan'),0,0]),('radial',{'count':100,'radius':1})]:
            with self.subTest(field=field):
                s=r.example('space'); s['objects'][0][field]=val
                with self.assertRaises(ValueError): r.compile_scene(s)
    def test_reject_invalid_torus(self):
        s=r.example('space'); s['objects'][1]['params']['tube']=3
        with self.assertRaises(ValueError): r.compile_scene(s)
    def test_reject_duplicate(self):
        s=r.example('space'); s['objects'].append(copy.deepcopy(s['objects'][0]))
        with self.assertRaises(ValueError): r.compile_scene(s)
    def test_budget(self):
        s=r.example('space'); s['objects']=[]
        for i in range(3): s['objects'].append(dict(id=f'o{i}',model='ellipsoid',material='amber',role='body',params={'segments':96,'rings':48},radial={'count':24,'radius':4}))
        with self.assertRaisesRegex(ValueError,'budget'): r.compile_scene(s)
    def test_render_gate(self):
        a=dict(geometry_sha256='g',pixel_sha256='p',camera=[1],light=[2],packed_assets={},cleanup=True); b=copy.deepcopy(a); self.assertTrue(all(checks([a,b]).values())); b['pixel_sha256']='q'; self.assertFalse(checks([a,b])['pixel_exact'])

if __name__=='__main__': unittest.main()
