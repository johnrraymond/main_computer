"""Regression for the diagnostic-plugin pilot's failure mode.

The documented assertion and initial source excerpt reproduce the reported
shape; the late registration statements are synthetic, not a reconstruction
of undisclosed production source. Provider replies are scripted.
"""
import json
import tempfile
import unittest
from pathlib import Path
from tools import mc_encoding_atomic as atom
from tools import mc_encoding_checker as ck
from tools import mc_encoding_execution as ex

CLAUSE = ('The Applications host includes `mcel-diagnostic-plugins.js` early, before routing and application activation. '
          'It registers **seven independent adapters** but enables none by default. '
          'No remote scripts or reporting are enabled by this patch.')
TARGET = 'docs/mcel_diagnostic_plugins.md'
PLUGIN = 'main_computer/web/applications/scripts/mcel-diagnostic-plugins.js'
HOST = 'main_computer/web/applications.html'
SELF_TEST = 'tests/test_mc_encoding_atomic.py'

class AtomicEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.store=self.root/'atomic'; self.store.mkdir()
        self.write(TARGET,'# MCEL Applications diagnostic integrations (opt-in)\n\n'+CLAUSE+'\n')
        self.write(HOST,'<html>\n<script src="scripts/mcel-diagnostic-plugins.js"></script>\n<script src="scripts/routing.js"></script>\n</html>\n')
        lines=['/* Optional, independent diagnostic integrations for the Applications host.',
               ' * No remote scripts or telemetry are loaded automatically.', ' */',
               'const definitions = new Map();', 'const running = new Map();',
               'function register(spec) {', '  definitions.set(spec.id, spec);', '}']+['']*688
        self.call_lines=[101,180,260,350,440,530,680]
        for i,n in enumerate(self.call_lines):
            lines[n-1]='register({id: "adapter-%s", enabled: false});'%i
        lines[650]='function enable(id) { running.set(id, true); }'
        lines[655]='function disable(id) { running.delete(id); }'
        self.write(PLUGIN,'\n'.join(lines)+'\n')
        self.write(SELF_TEST,'# mcel-diagnostic-plugins.js seven independent adapters\nregister({id: "fake"});\n')
        self.scan=ck.scan(self.root,['main_computer','tests'],['docs']); self.scan.index=ck.CandidateIndex(self.scan)
        self.issue=next(i for i in self.scan.issues if i['path']==TARGET and i['kind']=='UNCHECKED_DOCUMENT')
        self.unit={'start':3,'end':3,'responsibility':'Exactly seven independent adapters are registered.',
                   'queries':['mcel-diagnostic-plugins.js','seven independent adapters','register']}

    def write(self,path,body):
        f=self.root/path; f.parent.mkdir(parents=True,exist_ok=True); f.write_text(body,encoding='utf-8')

    def test_original_compound_discovery_rejected(self):
        chunk=atom.anchor_chunks(self.scan,self.issue)[0]
        self.assertEqual(chunk['end'],3)
        chunk={**chunk,'clause_hints':atom.clause_hints(chunk)}
        self.assertEqual(len(chunk['clause_hints'][0]['clauses']),4)
        original={'start':3,'end':3,'responsibility':'Documents early script inclusion, seven disabled adapters and no remote scripts or reporting.', 'queries':['mcel-diagnostic-plugins.js','seven independent adapters','No remote scripts']}
        self.assertTrue(atom.validate_plan({'units':[original],'uncovered':[]},chunk))
        units=[{**self.unit,'responsibility':x} for x in ['Script inclusion','Early script execution order','Seven registered adapters','Disabled by default','No remote scripts','No reporting']]
        self.assertFalse(atom.validate_plan({'units':units,'uncovered':[]},chunk))

    def test_structural_reads_reach_late_calls_and_exclude_self(self):
        ev,blocks,packet=atom.make_packet(self.scan,self.issue,'DOC_TO_CODE',self.unit)
        self.assertNotIn(SELF_TEST,ev.allowed); self.assertNotIn(SELF_TEST,self.scan.index.paths)
        seen={n for n in self.call_lines if any(r['path']==PLUGIN and r['start']<=n<=r['end'] for r in blocks.values())}
        self.assertGreaterEqual(len(seen),3)
        self.assertTrue(any(n>250 for n in seen))
        self.assertFalse(packet['coverage']['absence_eligible'])
        self.assertLessEqual(len(blocks),atom.INITIAL_MAX_READS)
        for r in blocks.values(): self.assertEqual(r['lines'],ev.line_list(r['path'])[r['start']-1:r['end']])

    @staticmethod
    def uncertain(packet):
        k=next(k for k,r in packet['blocks'].items() if r['path']==PLUGIN)
        return {'kind':'descriptive','verdict':'UNVERIFIED','counterparts':[k], 'evidence':[{'id':'A','observation':'The document specifies a registration count.'},{'id':k,'observation':'This is only part of the registration evidence.'}], 'link_relation':'none','required_verification':['Inspect remaining register calls in mcel-diagnostic-plugins.js to establish the exact number.']}

    def test_expansion_reaches_remaining_calls_and_resumes(self):
        calls=[]; packets=[]
        def investigator(messages):
            data=json.loads(messages[1]['content']); packet=data.get('packet',data)
            calls.append('investigate'); packets.append(packet)
            if len(packets)==2: self.assertIn('previous_gaps',data)
            return json.dumps(self.uncertain(packet))
        def judge(messages):
            self.assertIn('Missing evidence is not itself a failure',messages[0]['content'])
            calls.append('judge')
            return json.dumps({'status':'PASS','items':[{'index':1,'status':'PASS','reason':'The uncertainty is justified by partial coverage.'}],'omissions':[]})
        r=atom.assess(investigator,judge,self.scan,self.issue,'DOC_TO_CODE',self.unit,self.store,lambda _:None)
        self.assertEqual(calls,['investigate','judge','investigate','judge'])
        self.assertEqual(r['decision']['verdict'],'UNVERIFIED'); self.assertEqual(r['evaluation']['status'],'PASS')
        self.assertEqual(len(list(self.store.glob('unit-*.json'))),2)
        self.assertGreater(len(packets[1]['blocks']),len(packets[0]['blocks']))
        covered={n for n in self.call_lines if any(b['path']==PLUGIN and b['start']<=n<=b['end'] for b in packets[1]['blocks'].values())}
        self.assertEqual(covered,set(self.call_lines))
        def no_call(_): self.fail('checkpointed inference repeated')
        r2=atom.assess(no_call,no_call,self.scan,self.issue,'DOC_TO_CODE',self.unit,self.store,lambda _:None)
        self.assertTrue(r2['_reused']); self.assertEqual(r2['key'],r['key'])

    def test_evaluator_rejection_triggers_expansion_but_never_forces_pass(self):
        calls=[]
        def investigator(messages):
            data=json.loads(messages[1]['content']); calls.append('decision')
            return json.dumps(self.uncertain(data.get('packet',data)))
        def judge(_):
            calls.append('judge')
            return json.dumps({'status':'FAIL','items':[{'index':1,'status':'FAIL','reason':'Registration count lacks sufficient support.'}],'omissions':['Read remaining register calls.']})
        r=atom.assess(investigator,judge,self.scan,self.issue,'DOC_TO_CODE',self.unit,self.store,lambda _:None)
        self.assertEqual(calls,['decision','judge','decision','judge'])
        self.assertEqual(r['evaluation']['status'],'FAIL')
        self.assertEqual(len(list(self.store.glob('unit-*.json'))),2)

if __name__=='__main__': unittest.main()
