import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from game_projects.space_captain.tools.mcel_space_captain_command_lab import (
    Captain, profiles, partner_probe, campaign, Native, load_surface, Session, DEFAULT_MODE)


class CommandTest(unittest.TestCase):
    def test_reversal(self):
        p=partner_probe(profiles())
        self.assertGreater(p['adaptive']['afterSwitch'],p['frozen']['afterSwitch'])
        self.assertEqual(p['adaptive']['trace'][8]['peer'],0)

    def test_observable_pact_feedback(self):
        for opportunity,sign in [('break',1),('offer',-1)]:
            cap=Captain(profiles(),1)
            slot={'role':'ruler','actions':[dict(kind='offer',order={'j':2},value='offer')],'view':{'clock':1}}
            cap.remember(slot,'offer')
            self.assertFalse(cap.reciprocity)
            slot['actions'][0]['kind']=opportunity
            cap.remember(slot,None)
            self.assertGreater(sign*cap.reciprocity[2],0)

    def test_focal_rotation_and_replay(self):
        with TemporaryDirectory() as d:
            for p in range(3):
                r=campaign(62028417,4,p,profiles(),Path(d)/str(p))
                self.assertEqual(len(r['roles']),14)
                self.assertTrue(all(not k.startswith(str(p)+'/') for k in r['roles']))
                self.assertGreater(r['verified'],0)

    def test_same_orders_and_authority(self):
        native=Native()
        try:
            f=load_surface()
            with TemporaryDirectory() as d:
                s=Session(native,Path(d),62028417,DEFAULT_MODE,0,4,f.project,f.changed,lambda *a: None,captain_config=profiles())
                self.assertEqual(s.current['polity'],0)
                with self.assertRaises(ValueError):
                    s.commanders[1].decide(s.current,None,{})
                while not s.finished:
                    if s.current:
                        s.command(dict(action='pass',revision=s.revision))
                    else:
                        s.command(dict(action='advance',revision=s.revision))
                for row in s.decisions:
                    if row['polity']==0:continue
                    opts=row['policyEvidence']['decision']['options']
                    self.assertEqual([a['value'] for a in opts if a['value'] is not None],row['legal'])
                self.assertEqual(s.verify(),len(s.records))
        finally:
            native.close()

if __name__=='__main__':
    unittest.main()
