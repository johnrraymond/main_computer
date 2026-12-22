import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from tools import bc03_scene_architect as e
from tools import bc03_scene_registry as r


def fixture():
    s=r.example('surface')
    s['description']='test only'
    s['objects'][1]['radial']['count']=4
    return s


def author_fixture():
    s=fixture()
    s['objects'][1]['radial']['count']=3
    names=dict(zip(s['materials'],e.AUTHOR_MATERIALS))
    s['materials']={names[k]:v for k,v in s['materials'].items()}
    for obj in s['objects']: obj['material']=names[obj['material']]
    return s


class ArchitectTests(unittest.TestCase):
    def test_strict_json(self):
        for x in ('{"x":1,"x":2}','{"x":NaN}','```json\n{}\n```'):
            with self.assertRaises(ValueError): e.strict_json(x)

    def test_valid_new_scene(self):
        s=fixture(); _,spec=e.validate(json.dumps(s),'surface')
        self.assertEqual(spec['counts']['objects'],6)
        self.assertEqual(len(e.geometry_signature(spec)),64)

    def test_wrong_domain_and_fixture_copy(self):
        for s,domain in ((fixture(),'space'),(r.example('surface'),'surface')):
            with self.assertRaises(ValueError): e.validate(json.dumps(s),domain)

    def test_revision_rejects_label_and_material_changes(self):
        s=fixture(); before=r.compile_scene(s); s['objects'][0]['id']='renamed'; s['materials']['amber']['color']=[0,1,0]
        with self.assertRaises(ValueError): e.validate(json.dumps(s),'surface',before)

    def test_revision_rejects_tessellation_only(self):
        s=fixture(); before=r.compile_scene(s); s['objects'][0]['params']={'steps':20}
        # preserve existing terrain settings if present
        s['objects'][0]['params'].update(fixture()['objects'][0].get('params',{})); s['objects'][0]['params']['steps']=20
        with self.assertRaises(ValueError): e.validate(json.dumps(s),'surface',before)

    def test_revision_accepts_placement(self):
        s=fixture(); before=r.compile_scene(s); s['objects'][0]['position']=[0,0,-.5]
        _,after=e.validate(json.dumps(s),'surface',before)
        self.assertNotEqual(e.form_signature(before),e.form_signature(after))

    def test_no_texture_rejected(self):
        s=fixture()
        for m in s['materials'].values(): m.pop('texture_prompt',None)
        with self.assertRaises(ValueError): e.validate(json.dumps(s),'surface')

    def test_catalog_without_fixture_and_feedback(self):
        msg=e.author_messages('surface','brief',fixture(),'Observed a blue rock')
        payload=json.loads(msg[1]['content'])
        self.assertNotIn('example',payload['registry']); self.assertEqual(payload['blind_visual_observation'],'Observed a blue rock')
        self.assertEqual(set(payload['registry']['models']),set(r.MODELS))

    def test_path_specific_description_errors(self):
        s=fixture(); s['description']='x'*301
        with self.assertRaisesRegex(ValueError,r'\$\.description'):
            e.validate(json.dumps(s),'surface')
        s=fixture(); s['objects'][0]['role']=''
        with self.assertRaisesRegex(ValueError,r'\$\.objects\[0\]\.role'):
            e.validate(json.dumps(s),'surface')

    def test_radial_axis_rejected_with_path(self):
        s=fixture(); s['objects'][1]['radial']['axis']='z'
        with self.assertRaisesRegex(ValueError,r'\$\.objects\[1\]\.radial.*axis'):
            e.validate(json.dumps(s),'surface')
        s=fixture(); s['objects'][1]['params']={'axis':'z','count':4,'radius':1.2}
        with self.assertRaisesRegex(ValueError,r'\$\.objects\[1\]\.params.*axis'):
            e.validate(json.dumps(s),'surface')

    def test_prompt_contract(self):
        payload=json.loads(e.author_messages('surface','test')[1]['content'])
        self.assertEqual(payload['scene_contract']['schema_literal'],r.SCHEMA)
        self.assertEqual(set(payload['radial_fragment']['radial']),{'count','radius'})
        self.assertEqual(payload['registry']['models']['crystal']['params']['sides']['type'],'integer')
        self.assertIn('300',payload['scene_contract']['description'])
        self.assertNotIn('example',payload['registry'])

    def test_retry_preserves_actual_response(self):
        a=SimpleNamespace(attempts=2); calls=[]; row={}
        def invoke(messages,args):
            calls.append(copy.deepcopy(messages)); return {'model':'test','message':{'content':'{}' if len(calls)==1 else json.dumps(author_fixture())}}
        with TemporaryDirectory() as d:
            folder=Path(d)/'author'; e.author(folder,'surface','test',a,row,invoke=invoke)
            self.assertTrue((folder/'response-1.json').exists()); self.assertTrue((folder/'scene.json').exists())
            self.assertIn('Validation failed',calls[1][-1]['content'])
            self.assertEqual([x['status'] for x in row['attempts']],['REJECTED','ACCEPTED'])

    def test_revision_retry_feedback_and_seed_variation(self):
        # Live 2026-12-19: revision returned tessellation-only 3/3 with identical
        # eval_count. Retry must name concrete geometric changes and vary seed.
        previous=author_fixture(); before=r.compile_scene(previous)
        moved=copy.deepcopy(previous); moved['objects'][0]['position']=[0,0,-.5]
        a=SimpleNamespace(attempts=2,seed=42); calls=[]; seeds=[]; row={}
        def invoke(messages,args):
            calls.append(copy.deepcopy(messages)); seeds.append(args.attempt_seed)
            return {'model':'test','message':{'content':json.dumps(previous if len(calls)==1 else moved)}}
        with TemporaryDirectory() as d:
            e.author(Path(d)/'revision','surface','test',a,row,previous,before,'observed',invoke=invoke)
        self.assertEqual([x['status'] for x in row['attempts']],['REJECTED','ACCEPTED'])
        self.assertIn('tessellation',row['attempts'][0]['error'])
        feedback=calls[1][-1]['content']
        self.assertIn('move at least one object position by 0.5',feedback)
        self.assertIn('segments, rings, major, minor, or steps',feedback)
        self.assertEqual(len(set(seeds)),2)
        self.assertEqual([x['seed'] for x in row['attempts']],seeds)
        task=json.loads(calls[0][1]['content'])['task']
        self.assertIn('REQUIRED: change actual form or placement',task)

    def test_no_fallback(self):
        with TemporaryDirectory() as d:
            folder=Path(d)/'author'
            with self.assertRaises(RuntimeError): e.author(folder,'surface','test',SimpleNamespace(attempts=1),{},invoke=lambda *_:{'message':{'content':'{}'}})
            self.assertFalse((folder/'scene.json').exists())

    def test_budget_rejected_before_mesh_compile(self):
        from unittest.mock import patch
        s=fixture(); s['objects'][1]['radial']['count']=24
        with patch.object(r,'compile_scene',side_effect=AssertionError('must not compile')):
            with self.assertRaisesRegex(ValueError,r'expanded count 26.*growth=24'):
                e.validate(json.dumps(s),'surface')

    def test_author_budget_boundaries(self):
        s=author_fixture(); template=s['objects'][1]
        s['objects']=[dict(copy.deepcopy(template),id=f'node-{i}') for i in range(6)]
        self.assertEqual(e.budget(s,author_envelope=True)['expanded_objects'],18)
        s['objects'].append(dict(copy.deepcopy(template),id='node-6'))
        with self.assertRaisesRegex(ValueError,'expanded count 21'): e.budget(s,author_envelope=True)
        s=author_fixture(); s['objects'][1]['radial']['count']=4
        with self.assertRaisesRegex(ValueError,'radial count must be 2..3'): e.validate(json.dumps(s),'surface',author_envelope=True)

    def test_author_schema_matches_catalog(self):
        schema=e.author_schema('surface'); props=schema['properties']; arr=props['objects']
        self.assertEqual((arr['minItems'],arr['maxItems']),(3,6))
        for branch in arr['items']['anyOf']:
            p=branch['properties']; kind=p['model']['enum'][0]
            if 'radial' in p:
                self.assertEqual(p['radial']['properties']['count']['maximum'],3)
                self.assertIn('radial',branch['required'])
                self.assertNotIn('rotation',p)
            else:
                self.assertIn('rotation',p)
                self.assertNotIn('radial',branch['required'])
            self.assertFalse(branch['additionalProperties'])
            self.assertEqual(set(p['params']['properties']),set(r.MODELS[kind]['params']))
        self.assertEqual(set(props['materials']['properties']),set(e.AUTHOR_MATERIALS))
        payload=json.loads(e.author_messages('surface','brief')[1]['content'])
        self.assertEqual(payload['registry']['limits']['expanded_objects_max'],18)
        self.assertEqual(payload['registry']['limits']['source_nodes_max'],6)
        self.assertNotIn('2..24',json.dumps(payload))
        _,spec=e.validate(json.dumps(author_fixture()),'surface',author_envelope=True)
        self.assertEqual(spec['counts']['objects'],5)

    def test_radial_rotation_author_envelope(self):
        s=author_fixture()
        s['objects'][1]['rotation']=[0.2,0,0]
        with self.assertRaisesRegex(ValueError,r'objects\[1\]\.rotation.*zero X/Y'):
            e.validate(json.dumps(s),'surface',author_envelope=True)
        s['objects'][1]['rotation']=[0,0,0.5]
        e.validate(json.dumps(s),'surface')  # general registry unchanged
        with self.assertRaisesRegex(ValueError,'omit rotation on radial'):
            e.validate(json.dumps(s),'surface',author_envelope=True)
        del s['objects'][1]['rotation']
        s['objects'][2]['rotation']=[.2,.3,.4]
        _,compiled=e.validate(json.dumps(s),'surface',author_envelope=True)
        self.assertEqual(compiled['counts']['objects'],5)

    def test_disjoint_schema_branches(self):
        branches=e.author_schema('surface')['properties']['objects']['items']['anyOf']
        self.assertEqual(len(branches),2*len(r.MODELS))
        for kind in r.MODELS:
            pair=[b for b in branches if b['properties']['model']['enum']==[kind]]
            self.assertEqual(len(pair),2)
            self.assertEqual(sum('radial' in b['required'] for b in pair),1)
            self.assertEqual(sum('rotation' in b['properties'] for b in pair),1)
        prompt=json.loads(e.author_messages('surface','brief')[1]['content'])
        self.assertNotIn('rotation',prompt['radial_object_shape'])
        self.assertIn('rotation',prompt['object_shape'])

    def test_chat_passes_schema_not_plain_json(self):
        from unittest.mock import patch
        from io import BytesIO
        a=SimpleNamespace(model='test',seed=42,author_timeout=10)
        opener=SimpleNamespace(open=lambda req,timeout: BytesIO(b'{"done":true,"message":{"content":"{}"}}'))
        with patch.object(e.urllib.request,'build_opener',return_value=opener) as build:
            from unittest.mock import Mock
            opener.open=Mock(side_effect=opener.open)
            e.chat(e.author_messages('surface','brief'),a)
        req=opener.open.call_args.args[0]; payload=json.loads(req.data)
        self.assertEqual(payload['format'],e.author_schema('surface'))
        self.assertEqual(payload['options']['num_predict'],8192)

    def test_author_rejects_outside_envelope_no_fallback(self):
        s=author_fixture(); s['objects'][1]['radial']['count']=4
        with TemporaryDirectory() as d:
            folder=Path(d)/'author'; row={}
            with self.assertRaises(RuntimeError): e.author(folder,'surface','test',SimpleNamespace(attempts=1),row,invoke=lambda *_:{'message':{'content':json.dumps(s)}})
            self.assertIn('radial count',row['attempts'][0]['error'])
            self.assertFalse((folder/'scene.json').exists())
            self.assertTrue((folder/'author-schema.json').exists())

    def test_texture_cache_and_seed(self):
        from PIL import Image
        class Fake:
            calls=[]
            def generate(self,prompt,seed):
                self.calls.append((prompt,seed)); image=Image.new('RGB',(384,384),(220,80,20)); image.paste((80,40,150),(0,0,192,384)); return image
        a=SimpleNamespace(seed=42,revision=e.REVISION); f=Fake(); spec=r.compile_scene(fixture())
        with TemporaryDirectory() as d:
            base=Path(d); cache=base/'cache'; cache.mkdir(); one=base/'one'; one.mkdir(); two=base/'two'; two.mkdir(); row={}
            first=e.materialize(spec,one,cache,a,f,{})
            second=e.materialize(spec,two,cache,a,f,row)
            self.assertEqual(first,second); self.assertEqual(len(f.calls),2); self.assertTrue(all(t['reused'] for t in row['textures'].values()))
            self.assertNotEqual(e.texture_seed(42,'a'),e.texture_seed(42,'b'))

    def test_author_timeout_is_rejected_attempt_not_crash(self):
        # Live 2026-12-19: revision author hit 900s socket timeout and crashed
        # the run. Transport failure must consume one attempt and retry.
        scene=author_fixture(); a=SimpleNamespace(attempts=2,seed=42); row={}; calls=[]
        def invoke(messages,args):
            calls.append(1)
            if len(calls)==1: raise TimeoutError('timed out')
            return {'model':'test','message':{'content':json.dumps(scene)}}
        with TemporaryDirectory() as d:
            e.author(Path(d)/'initial','surface','test',a,row,invoke=invoke)
        self.assertEqual([x['status'] for x in row['attempts']],['REJECTED','ACCEPTED'])
        self.assertIn('author transport',row['attempts'][0]['error'])

    def test_parse_stream_assembles_chunks_and_metadata(self):
        lines=[json.dumps({'message':{'content':'{"a":'},'done':False}),
               json.dumps({'message':{'content':'1}'},'done':True,'eval_count':7,'model':'m'})]
        result=e.parse_stream(lines)
        self.assertEqual(result['message']['content'],'{"a":1}')
        self.assertEqual(result['eval_count'],7)
        with self.assertRaises(RuntimeError): e.parse_stream(lines[:1])
        with self.assertRaises(TimeoutError): e.parse_stream(lines,deadline=0)

    def test_camera_framing_gate(self):
        s=author_fixture(); s['camera']['position']=[1,-1,1]
        with self.assertRaisesRegex(ValueError,'camera framing too close'):
            e.validate(json.dumps(s),'surface',author_envelope=True)
        e.validate(json.dumps(author_fixture()),'surface',author_envelope=True)
        s=author_fixture(); s['domain']='craft'; s['camera']['position']=[60,-80,50]
        with self.assertRaisesRegex(ValueError,'camera framing too far'):
            e.validate(json.dumps(s),'craft',author_envelope=True)

if __name__=='__main__': unittest.main()
