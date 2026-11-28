import copy
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from tools import mc_encoding_decomposition_bakeoff as d
from tools import mc_encoding_execution as ex
from tools import mc_encoding_bakeoff as old

class DecompositionBakeoffTests(unittest.TestCase):
    def setUp(self): self.cases=d.load_cases(); self.case=self.cases[0]
    def good(self,case=None): return d.run_case(case or self.case,'deterministic')
    def test_captured_source_exact_and_historical_plan_rejected(self):
        f=old.fixture(); self.assertEqual(self.case['text'],f['blocks']['A']['text'])
        chunk,_=old.plan_input(f); self.assertFalse(old.plan_score(f['original_plan'],chunk)['pass'])
    def test_deterministic_reference_screen_and_exact_spans(self):
        for case in self.cases:
            r=self.good(case); self.assertTrue(r['score']['screening_pass'],r['score']); self.assertEqual(r['calls'],[])
            for c in r['candidates']:
                self.assertEqual(case['text'][c['start_offset']:c['end_offset']],c['quote'])
                self.assertEqual(c['start_line'],case['start']+case['text'][:c['start_offset']].count('\n'))
        self.assertEqual(len(self.good()['claims']),6)
        self.assertTrue(all(c['source']['start_line']==3 for c in self.good()['claims']))
    def test_dotted_inline_code_and_conditions(self):
        r=self.good(); self.assertIn('`mcel-diagnostic-plugins.js`',r['claims'][0]['claim'])
        r=self.good(self.cases[2]); self.assertIn('Unless maintenance mode is active',r['claims'][0]['claim'])
        self.assertEqual(len(r['claims']),4)
    def test_omission_and_duplicate_are_distinguished(self):
        r=self.good(); claims=r['claims'][:-1]; s=d.score(self.case,claims,[],[])
        self.assertFalse(s['screening_pass']); self.assertEqual(s['missing'],['reporting'])
        s=d.score(self.case,r['claims']+[r['claims'][0]],[],[]); self.assertTrue(s['duplicates']); self.assertFalse(s['screening_pass'])
    def test_compound_and_wrong_polarity_rejected(self):
        r=self.good(); claims=copy.deepcopy(r['claims']); claims[2]['claim']='The host registers seven independent adapters and enables none by default.'
        s=d.score(self.case,claims,[],[]); self.assertTrue(s['compound']); self.assertFalse(s['screening_pass'])
        for i,bad in [(4,'Remote scripts are enabled.'),(3,'None of the adapters are disabled by default.')]:
            claims=copy.deepcopy(r['claims']); claims[i]['claim']=bad
            self.assertFalse(d.score(self.case,claims,[],[])['screening_pass'])
    def test_wrong_source_and_missing_condition_rejected(self):
        r=self.good(); claims=copy.deepcopy(r['claims']); claims[0]['source']=claims[-1]['source']
        self.assertTrue(d.score(self.case,claims,[],[])['unsupported_or_needs_review'])
        case=self.cases[2]; r=self.good(case); r['claims'][0]['claim']='The gateway refuses anonymous requests.'
        self.assertFalse(d.score(case,r['claims'],[],[])['screening_pass'])
    def test_unknown_duplicate_and_missing_groups_rejected(self):
        r=self.good(); cs=r['candidates']; bad=copy.deepcopy(r['response']); bad['groups'][0]['id']='FAKE'
        self.assertTrue(d.normalized(bad,cs)[2]); bad=copy.deepcopy(r['response']); bad['groups'][0]['id']=bad['groups'][1]['id']; self.assertTrue(d.normalized(bad,cs)[2])
        bad=copy.deepcopy(r['response']); bad['groups'].pop(); self.assertTrue(d.normalized(bad,cs)[2])
    def test_uncovered_is_not_completion(self):
        r=self.good(); response=copy.deepcopy(r['response']); response['groups'][0]['uncovered']='still need to resolve this clause'
        claims,gaps,err=d.normalized(response,r['candidates']); self.assertFalse(err); self.assertFalse(d.score(self.case,claims,gaps,err)['screening_pass'])
    def test_hybrid_and_classification_do_not_receive_gold(self):
        for variant in ('hybrid','classification'):
            candidates=d.units(self.case,variant); calls=[]
            # Scripted reply maps reference claims to a compatible sentence, not
            # a claim of live model behavior. Each source group stays represented.
            proposed=self.good()['claims']; groups=[{'id':c['id'],'claims':[],'uncovered':''} for c in candidates]
            for claim in proposed:
                compatible=[i for i,c in enumerate(candidates) if c['sentence']==claim['source']['sentence']]
                i=next((i for i in compatible if not groups[i]['claims']),compatible[0]); groups[i]['claims'].append(claim['claim'])
            def fake(messages):
                data=json.loads(messages[1]['content']); calls.append(data)
                self.assertNotIn('gold',data); self.assertNotIn('reference',data); self.assertNotIn('start_line',json.dumps(data))
                self.assertEqual('proposal' in data['clauses'][0],variant=='classification')
                return json.dumps({'groups':groups})
            r=d.run_case(self.case,variant,fake); self.assertTrue(r['score']['screening_pass'],r['score']); self.assertEqual(len(calls),1)
    def test_transport_failure_stays_failure(self):
        def blocked(_): raise ex.ProviderBlocked('test deadline',{'phase':'streaming'})
        r=d.run_case(self.case,'hybrid',blocked); self.assertFalse(r['score']['screening_pass']); self.assertEqual(r['calls'][0]['error'],'test deadline')
    def test_no_winner_before_full_comparison(self):
        rows=[self.good(c) for c in self.cases]; s=d.summarize(rows,self.cases); self.assertIsNone(s['provisional_screening_candidate'])
        for v in ('hybrid','classification'):
            for r in rows[:3]: rows.append({**r,'variant':v,'calls':[{}]})
        self.assertEqual(d.summarize(rows,self.cases)['provisional_screening_candidate'],'deterministic')
    def test_deterministic_cli_resume_and_no_production_edit(self):
        import os
        cwd=Path.cwd()
        with tempfile.TemporaryDirectory() as t:
            try:
                os.chdir(t)
                with redirect_stdout(StringIO()):
                    self.assertEqual(d.main(['--deterministic-only']),0)
                    with patch.object(d,'run_case',side_effect=AssertionError('should reuse')):
                        self.assertEqual(d.main(['--deterministic-only','--resume']),0)
                path=next(Path(t).glob('runtime/reports/mc_encoding/decomposition-*/summary.json'))
                summary=json.loads(path.read_text()); self.assertEqual(summary['production_edits'],'NONE'); self.assertEqual(summary['results']['scores'][0]['covered_assertions'],14)
                self.assertIsNone(summary['results']['provisional_screening_candidate'])
            finally: os.chdir(cwd)

if __name__=='__main__': unittest.main()
