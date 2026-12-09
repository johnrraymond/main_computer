"""Tests of evidence integrity; no actual generative or trained-model inference."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from contextlib import nullcontext
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import nanojev_sc08_set1_affix_smoke as R

class HonestTest(unittest.TestCase):
    def test_local_design(self):
        d,f,seed=H.read_fixture();p=H.design(d,f['affix_words'],bytes([173])*100);rows=p['rows']
        self.assertEqual([r['id'] for r in rows],['00','10','01','11'])
        self.assertEqual(rows[0]['words'],f['affix_words'])
        self.assertEqual([sum(x!=y for x,y in zip(r['words'],rows[0]['words'])) for r in rows],[0,1,1,2])
        for r in rows:self.assertEqual(R.decode(r['words'],d).hex(),r['seedHex'])
    def test_no_rank_on_missing_or_tied(self):
        self.assertEqual(H.factorial({})['status'],'INCOMPLETE_NO_RANKING')
        s={i:{'matchedWinDelta':0,'meanDelta':{'capacity':0}} for i in ['00','10','01','11']}
        self.assertIsNone(H.factorial(s)['winRanking']);self.assertFalse(H.factorial(s)['decisiveOutcomeVariation'])
        for i,v in zip(['00','10','01','11'],[0,2,3,9]):s[i]['meanDelta']['capacity']=v
        x=H.factorial(s)['contrasts']['capacity'];self.assertEqual((x['factor1'],x['factor2'],x['interaction']),(4,5,4))
    def test_revision_separates_text_and_mechanics(self):
        r=H.calibration(None);s=json.loads(json.dumps(r));s['description']='new';s['rules'][0]['name']='new name'
        self.assertTrue(H.revision(r,s)['descriptionChanged']);self.assertFalse(H.revision(r,s)['mechanicsChanged']);s['rules'][0]['yield']=2
        self.assertTrue(H.revision(r,s)['mechanicsChanged']);self.assertIsNone(H.revision({'description':'old'},s)['mechanicsChanged'])
    def test_authority_interface(self):
        p=subprocess.run(['node',str(H.LAB/'foundry/set1_authority_smoke.js')],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)
        self.assertIn('PASS',p.stdout)
    def test_mock_reading_updates_reference_without_fallback(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t);m={'name':'MOCK','bytes':1,'digest':'MOCK'};calls=[]
            def reading(url,model,words,out,timeout,generation_seed):
                calls.append((list(words),generation_seed));r=H.calibration(None);r['description']='mock independent '+str(len(calls));return r
            with patch.object(H,'DEFAULT',base),patch.object(H,'native_session',side_effect=lambda args:nullcontext(('mock',m))),patch.object(H,'request_reading',side_effect=reading),patch.object(H,'locate_model',return_value=(None,'TEST_NO_HEAD')):
                self.assertEqual(H.main(['--turns','4']),0)
                first=json.loads((base/'active-reference.json').read_text());self.assertEqual(first['realization']['description'],'mock independent 1');self.assertEqual(len(calls),4)
                self.assertEqual(len({x[1] for x in calls}),1);self.assertEqual(len({tuple(x[0]) for x in calls}),4)
                self.assertEqual(H.main(['--turns','4']),0);second=json.loads((base/'active-reference.json').read_text());self.assertEqual(second['realization']['description'],'mock independent 5');self.assertNotEqual(first['run'],second['run'])
                first_report=json.loads((Path(first['run'])/'report.json').read_text());second_report=json.loads((Path(second['run'])/'report.json').read_text());self.assertEqual(first_report['status'],'COMPLETE');self.assertTrue(second_report['referenceRevision']['descriptionChanged']);self.assertEqual(first_report['gameRuns'],28);self.assertEqual(second_report['gates']['generalization'],'NOT_TESTED')
                with patch.object(H,'request_reading',side_effect=TimeoutError('mock timeout')) as failed:
                    self.assertEqual(H.main(['--turns','4']),2);self.assertEqual(failed.call_count,1)
                self.assertEqual(json.loads((base/'active-reference.json').read_text()),second)
                blocked=[json.loads(p.read_text()) for p in base.glob('*/report.json') if json.loads(p.read_text())['status']=='BLOCKED'];self.assertEqual(len(blocked),1);self.assertEqual(blocked[0]['gameRuns'],0);self.assertEqual(blocked[0]['modelCalls'],1)
    def test_invalid_response_stops_before_game(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t)
            with patch.object(H,'DEFAULT',base),patch.object(H,'native_session',side_effect=lambda args:nullcontext(('mock',{'name':'MOCK','bytes':1,'digest':'MOCK'}))),patch.object(H,'request_reading',return_value={'description':'bad'}) as req:
                self.assertEqual(H.main(['--turns','4']),2);self.assertEqual(req.call_count,1);self.assertFalse((base/'active-reference.json').exists())
    def test_matching_does_not_confuse_finite_rank_with_exact_seed(self):
        d,f,seed=H.read_fixture();rows=[{'id':'00','words':f['affix_words'],'seedHex':seed.hex(),'realization':{'description':f['description']}}];m=H.matching(d,rows)
        self.assertEqual(m['qualification'],'LEXICAL_ONLY_NOT_SEMANTIC_BITS');self.assertFalse(m['rows'][0]['retention']['exact_seed_recovered']);self.assertEqual(m['rows'][0]['retention']['random_candidate_bank']['size'],1024)

if __name__=='__main__':unittest.main()
