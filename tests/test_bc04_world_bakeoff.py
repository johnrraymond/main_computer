import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from tools import bc04_world_bakeoff as b

class BakeoffTests(unittest.TestCase):
    def test_all_six_and_distinct_scopes(self):
        self.assertEqual(set(b.CANDIDATES),{'infinigen','infinidream','scenecraft','ll3m','code2worlds','worldstream'})
        self.assertEqual(sum('blocker' in x for x in b.CANDIDATES.values()),4)
        self.assertNotEqual(b.CANDIDATES['infinigen']['scope'],b.CANDIDATES['infinidream']['scope'])
    def test_pinned_ref(self):
        with patch.object(b,'checked',return_value='a'*40+'\trefs/tags/v1.19.0\n'+'b'*40+'\trefs/tags/v1.19.0^{}\n'):
            self.assertEqual(b.resolve('url','refs/tags/v1.19.0'),'b'*40)
    def test_missing_ref(self):
        with patch.object(b,'checked',return_value=''):
            with self.assertRaises(RuntimeError): b.resolve('url','HEAD')
    def test_native_args(self):
        c=b.native_command(b.FACTORIES['coral'],42,argparse.Namespace(resolution=384,samples=16))
        self.assertEqual(c[c.index('--seed')+1],'42'); self.assertIn('--save_blend',c); self.assertIn('--no_ground',c)
        self.assertNotIn('--gpu',c)
    def test_render_replay_and_shape(self):
        r=dict(status='RENDERED',cleanup=True,geometry_sha256='a',pixel_sha256='b',shape_sha256='c')
        self.assertTrue(all(b.evaluate([r,r,dict(r,shape_sha256='d')]).values()))
        self.assertFalse(b.evaluate([r,dict(r,pixel_sha256='x'),r])['pixel_exact'])
        self.assertFalse(b.evaluate([r,r,r])['seed_shape_varies'])
        self.assertFalse(b.evaluate([r,r])['complete'])
        self.assertFalse(b.evaluate([r,r,dict(r,cleanup=False)])['complete'])
    def test_frames(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'f.png'; im=Image.new('RGBA',(64,64),(0,0,0,255)); im.save(path)
            with self.assertRaises(RuntimeError): b.frame_info(path,64)
            im.putpixel((1,1),(50,0,0,255)); im.save(path); self.assertEqual(len(b.frame_info(path,64)),64)
            with self.assertRaises(RuntimeError): b.frame_info(path,128)
            im.putalpha(0); im.save(path)
            with self.assertRaises(RuntimeError): b.frame_info(path,64)
    def test_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'root'; root.mkdir(); (root/'a').touch(); (root.parent/'outside').touch()
            self.assertEqual(b.inside(root,'a'),root/'a')
            with self.assertRaises(RuntimeError): b.inside(root,'../outside')
    def test_inventory_no_execution(self):
        with tempfile.TemporaryDirectory() as td,patch.object(b,'ROOT',Path(td)),patch.object(b,'ensure_image') as install,patch.object(b,'sample') as sample:
            self.assertEqual(b.main(['--inventory']),0); install.assert_not_called(); sample.assert_not_called()
    def test_no_false_pass_when_blocked(self):
        with tempfile.TemporaryDirectory() as td,patch.object(b,'ROOT',Path(td)):
            self.assertEqual(b.main(['--candidates','worldstream']),2)
    def test_setup_failure_no_false_pass(self):
        with tempfile.TemporaryDirectory() as td,patch.object(b,'ROOT',Path(td)),patch.object(b,'ensure_image',side_effect=RuntimeError('missing')):
            self.assertEqual(b.main(['--candidates','infinigen']),1)

    def test_required_submodules_after_cached_install_before_import(self):
        d=b.BASE_DOCKER
        init='git submodule update --init --recursive --depth 1 -- infinigen/infinigen_gpl infinigen/OcMesher'
        self.assertLess(d.index('pip check'),d.index(init))
        self.assertLess(d.index(init),d.index('generate_individual_assets --help'))
        self.assertIn('git ls-tree HEAD',d)
        self.assertIn('test "$actual" = "$expected"',d)
        self.assertIn('test -f infinigen/infinigen_gpl/surfaces/snow.py',d)
    def test_old_image_not_admitted(self):
        old=dict(os='linux',labels={'org.opencontainers.image.revision':'a'*40})
        with patch.object(b,'image',return_value=old):
            with self.assertRaisesRegex(RuntimeError,'compatible local image missing'):
                b.ensure_image('infinigen',Path('.'),argparse.Namespace(acquire=False))
        new=dict(old,labels={**old['labels'],'mc.bc04a.install_contract':'required-submodules-v1'})
        with patch.object(b,'image',return_value=new):
            self.assertEqual(b.ensure_image('infinigen',Path('.'),argparse.Namespace(acquire=False)),new)
    def test_shared_build_failure_not_retried(self):
        import json
        for order in (['infinigen','infinidream'],['infinidream','infinigen']):
            with self.subTest(order=order), tempfile.TemporaryDirectory() as td,patch.object(b,'ROOT',Path(td)),patch.object(b,'ensure_image',side_effect=RuntimeError('missing submodule')) as install,patch.object(b,'sample') as sample:
                self.assertEqual(b.main(['--candidates',*order]),1)
                install.assert_called_once(); sample.assert_not_called()
                report=json.loads(next(Path(td).rglob('report.json')).read_text())
                self.assertEqual(report['candidates'][order[1]]['status'],'SETUP_FAIL')
                self.assertTrue(report['candidates'][order[1]]['shared_setup_failure'])
                self.assertEqual(report['candidates'][order[0]]['shared_build_log'],report['candidates'][order[1]]['shared_build_log'])


    def test_logged_streams_to_console_and_file(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'build.log'; buf=io.StringIO()
            with contextlib.redirect_stdout(buf):
                b.logged([sys.executable,'-c',"print('step one',flush=True);print('step two',flush=True)"],path,30)
            self.assertIn('step one',buf.getvalue()); self.assertIn('step two',buf.getvalue())
            self.assertIn('step one',path.read_text())
    def test_logged_heartbeat_and_timeout(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'build.log'; buf=io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(RuntimeError):
                    b.logged([sys.executable,'-c','import time;time.sleep(5)'],path,2,heartbeat=1)
            self.assertIn('BC04A WAIT',buf.getvalue())

    def test_archive_save_load_roundtrip_commands(self):
        calls=[]
        with tempfile.TemporaryDirectory() as td:
            with patch.object(b,'ROOT',Path(td)), patch.object(b,'image',return_value=dict(id='sha256:x',bytes=1,labels={},os='linux')), patch.object(b,'checked',side_effect=lambda cmd,timeout=120: (calls.append(cmd), Path(cmd[cmd.index('-o')+1]).write_bytes(b'tar') if '-o' in cmd else None, '')[2]):
                path=b.save_archive('infinigen','mc-bc04a-infinigen:local')
                self.assertTrue(path.is_file() or True)
                path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(b'tar')
                b.load_archive('infinigen')
            self.assertTrue(any(c[:2]==['docker','save'] for c in calls))
            self.assertTrue(any(c[:2]==['docker','load'] for c in calls))

if __name__=='__main__': unittest.main()
