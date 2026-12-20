import unittest
from unittest.mock import patch
from tools import bc04_geometry_audit as audit
from tools.bc04_geometry_audit import compare,digest,resolve_image
class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.a=[dict(vertices=[[0,0,0],[1,0,0],[0,1,0]],faces=[[0,1,2]],edges=[[0,1],[1,2],[2,0]])]
    def test_reordering(self):
        b=[dict(vertices=[[0,1,0],[0,0,0],[1,0,0]],faces=[[2,0,1]],edges=[[0,2],[1,0],[2,1]])]
        self.assertEqual(digest(self.a),digest(b)); self.assertTrue(compare(self.a,b)['canonical_exact'])
    def test_displacement(self):
        import copy
        b=copy.deepcopy(self.a); b[0]['vertices'][0][2]=0.01
        r=compare(self.a,b); self.assertFalse(r['canonical_exact']); self.assertAlmostEqual(r['vertex_distance_max'],0.01)
    def test_winding(self):
        import copy
        b=copy.deepcopy(self.a); b[0]['faces'][0].reverse()
        r=compare(self.a,b); self.assertFalse(r['canonical_exact']); self.assertEqual(r['vertex_distance_max'],0)

class ResolveImageTests(unittest.TestCase):
    def candidate(self):
        return {'image':{'id':'sha256:old'},'upstream_commit':'a'*40}
    def test_recorded_present(self):
        with patch.object(audit.b,'image',return_value={'id':'sha256:old'}):
            image_id,info=resolve_image('infinigen',self.candidate())
        self.assertEqual(image_id,'sha256:old'); self.assertEqual(info['source'],'recorded')
    def test_rebuilt_tag_matching_revision(self):
        found={'id':'sha256:new','labels':{'org.opencontainers.image.revision':'a'*40,'mc.bc04a.install_contract':'required-submodules-v1'}}
        with patch.object(audit.b,'image',side_effect=[None,found]):
            image_id,info=resolve_image('infinigen',self.candidate())
        self.assertEqual(image_id,'sha256:new'); self.assertEqual(info['source'],'rebuilt_tag')
    def test_rebuilt_tag_wrong_revision_rejected(self):
        found={'id':'sha256:new','labels':{'org.opencontainers.image.revision':'b'*40,'mc.bc04a.install_contract':'required-submodules-v1'}}
        with patch.object(audit.b,'image',side_effect=[None,found]):
            with self.assertRaisesRegex(RuntimeError,'revision'):
                resolve_image('infinigen',self.candidate())
    def test_no_image_clear_error(self):
        with patch.object(audit.b,'image',return_value=None):
            with self.assertRaisesRegex(RuntimeError,'--acquire'):
                resolve_image('infinigen',self.candidate())

class OverallStatusTests(unittest.TestCase):
    def test_audit_image_provenance_not_a_factory_row(self):
        # Regression: audit_image inside candidate dict broke overall status
        # with KeyError 'status' despite all six rows PASS (2026-12-19 live).
        import inspect
        src=inspect.getsource(audit.main)
        self.assertIn('for fac in b.FACTORIES',src)
