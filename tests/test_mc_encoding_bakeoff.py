import copy
import json
import unittest
import tempfile
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from tools import mc_encoding_bakeoff as b
from tools import mc_encoding_execution as ex

class BakeoffTests(unittest.TestCase):
    def setUp(self):
        self.f=b.fixture(); self.chunk,self.data=b.plan_input(self.f)
        self.labels=['The host includes the diagnostic script.','The script loads before routing and activation.','Exactly seven adapters are registered.','All adapters are disabled by default.','No remote scripts are loaded.','No remote reporting is enabled.']
        self.good={'units':[{'start':3,'end':3,'responsibility':x,'queries':[]} for x in self.labels],'uncovered':[]}
    def test_actual_historical_plan_fails_despite_schema_acceptance(self):
        score=b.plan_score(self.f['original_plan'],self.chunk)
        self.assertFalse(score['pass']); self.assertEqual(len(score['missing']),6); self.assertFalse(score['errors'])
    def test_same_line_units_cover_gold(self):
        score=b.plan_score(self.good,self.chunk); self.assertTrue(score['pass'],score)
    def test_compound_and_inverted_polarity_not_accepted(self):
        bad=copy.deepcopy(self.good); bad['units'][2]['responsibility']='Exactly seven adapters are registered and disabled by default.'; bad['units'].pop(3)
        self.assertFalse(b.plan_score(bad,self.chunk)['pass'])
        bad=copy.deepcopy(self.good); bad['units'][4]['responsibility']='Remote scripts are loaded.'
        self.assertFalse(b.plan_score(bad,self.chunk)['pass'])
    def test_quote_resolves_identical_line_and_rejects_fabrication(self):
        quote={'units':[{'quote':self.f['blocks']['A']['text'],'responsibility':x,'queries':[]} for x in self.labels],'uncovered':[]}
        self.assertEqual(b.normalize_quote(quote,self.chunk),self.good)
        quote['units'][0]['quote']='fake'; self.assertRaises(ValueError,b.normalize_quote,quote,self.chunk)
    def decision(self,expected,cp):
        return {'kind':'descriptive','verdict':expected,'counterparts':[cp],'evidence':[{'id':'A','observation':'Anchor assertion.'},{'id':cp,'observation':'Code evidence.'}],'link_relation':'none','required_verification':['Read remaining register calls to count adapters.'] if expected=='UNVERIFIED' else []}
    def test_conditional_schema_and_oracle(self):
        for name,p,expected in b.decision_cases(self.f):
            d=self.decision(expected,'E2' if name=='diagnostic-count' else 'E1'); self.assertFalse(ex.schema_errors(d,b.CONDITIONAL)); self.assertTrue(b.decision_score(d,p,expected)['pass'])
            if expected=='UNVERIFIED':
                d['required_verification']=[]; self.assertTrue(ex.schema_errors(d,b.CONDITIONAL)); self.assertFalse(b.decision_score(d,p,expected)['pass'])
            else:
                d['verdict']='UNVERIFIED'; d['required_verification']=['Read more.']; self.assertFalse(b.decision_score(d,p,expected)['pass'])
    def test_repair_receives_original_and_error_not_gold(self):
        case=next(b.decision_cases(self.f)); d=self.decision('UNVERIFIED','E2'); bad={**d,'required_verification':[]}; calls=[]
        def fake(messages):
            calls.append(json.loads(messages[1]['content'])); return json.dumps(bad if len(calls)==1 else d)
        r=b.trial(fake,'explicit-repair','decision',self.f,case); self.assertTrue(r['pass']); self.assertEqual(len(calls),2); self.assertEqual(calls[1]['previous_response'],bad); self.assertNotIn('expected',calls[1])
    def test_baseline_skips_and_no_candidate_for_partial_results(self):
        r=b.trial(lambda _:json.dumps(self.f['original_plan']),'baseline','plan',self.f); self.assertFalse(r['pass']); self.assertEqual(len(r['attempts']),1); self.assertIsNone(b.summarize([r])['plan']['candidate'])
    def test_retrieval_probe_measures_real_lines_in_controlled_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); target=root/self.f['blocks']['A']['path']; plugin=root/self.f['blocks']['E2']['path']
            target.parent.mkdir(parents=True); plugin.parent.mkdir(parents=True)
            target.write_text(self.chunk['text']+'\n\nBrowser console: `MCELDiagnosticPlugins.list()` returns adapters.\n',encoding='utf-8')
            plugin.write_text('function register(spec) {}\n'+'\n'.join('register({id: "p'+str(i)+'"});\n'+'\n'*40 for i in range(7))+'window.MCELDiagnosticPlugins = {list, configure};\n',encoding='utf-8')
            with redirect_stdout(StringIO()): self.assertEqual(b.retrieval_probe(root,self.f),0)
            report=json.loads((root/'runtime/reports/mc_encoding/bakeoff-retrieval.json').read_text())
            self.assertEqual(len(report['results'][0]['lead_lines']),7)
            for r in report['results']:
                self.assertTrue(set(r['initial']['covered_leads'])<=set(r['expanded']['covered_leads']))
                self.assertEqual(set(r['expanded']['covered_leads'])|set(r['expanded']['missing_leads']),set(r['lead_lines']))
            self.assertEqual(report['semantic_certification'],'NOT_PERFORMED')
    def test_invalid_evidence_cannot_win(self):
        _,p,expected=next(b.decision_cases(self.f)); d=self.decision(expected,'E2'); d['evidence'][1]['id']='fake'; self.assertFalse(b.decision_score(d,p,expected)['pass'])

if __name__=='__main__': unittest.main()
