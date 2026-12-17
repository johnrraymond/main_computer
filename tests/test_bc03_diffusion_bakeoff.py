import itertools
import unittest
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from tools.bc03_diffusion_bakeoff import acquire_custom, prepare_custom
from collections import Counter
from tools.bc03_diffusion_bakeoff import AXES,cases,metrics

class DesignTests(unittest.TestCase):
    def test_smoke_interventions(self):
        rows=cases();self.assertEqual(len(rows),10)
        anchor=rows[0]['affixes']
        for row in rows[1:6]:
            self.assertEqual([k for k in AXES if anchor[k]!=row['affixes'][k]],[row['intervention']])
    def test_full_pair_coverage(self):
        rows=cases(True);self.assertEqual(len(rows),50)
        oa=[r['affixes'] for r in rows if r['kind']=='orthogonal']
        for a,b in itertools.combinations(AXES,2):
            counts=Counter((r[a],r[b]) for r in oa)
            self.assertEqual(len(counts),25);self.assertEqual(set(counts.values()),{1})
    def test_seam_metrics(self):
        from PIL import Image
        im=Image.new('RGB',(8,8),(0,0,0));self.assertEqual(metrics(im)['seam_x'],0)
        im.paste((255,255,255),(0,0,1,8));self.assertEqual(metrics(im)['seam_x'],1)

class AcquisitionTests(unittest.TestCase):
    def test_online_pinned_lazy_download(self):
        hub=SimpleNamespace(model_info=Mock(return_value=SimpleNamespace(sha='a'*40)),snapshot_download=Mock(return_value='/cache/snapshots/'+'a'*40))
        with patch.dict(sys.modules,{'huggingface_hub':hub}):
            path,revision=acquire_custom('matfuse',False)
        self.assertEqual(revision,'a'*40)
        hub.snapshot_download.assert_called_once_with(repo_id='gvecchio/MatFuse',local_files_only=False,ignore_patterns=['checkpoints/*'],revision='a'*40)
    def test_offline_does_not_query_hub(self):
        hub=SimpleNamespace(model_info=Mock(),snapshot_download=Mock(return_value='/cache/snapshots/'+'b'*40))
        with patch.dict(sys.modules,{'huggingface_hub':hub}):
            _,revision=acquire_custom('aurora',True)
        self.assertEqual(revision,'b'*40);hub.model_info.assert_not_called()
        self.assertTrue(hub.snapshot_download.call_args.kwargs['local_files_only'])
    def test_download_before_authorization_and_keep_evidence(self):
        a=SimpleNamespace(snapshots={},downloaded_revisions={},offline=False,allow_custom_code=False);info={}
        with patch('tools.bc03_diffusion_bakeoff.acquire_custom',return_value=(Path('/cache/a'),'a')) as fetch:
            with self.assertRaisesRegex(RuntimeError,'Snapshot downloaded'):
                prepare_custom('aurora',a,info)
            self.assertEqual(info['acquisition']['revision'],'a');self.assertFalse(a.snapshots)
            a.allow_custom_code=True;prepare_custom('aurora',a,info)
            self.assertEqual(a.snapshots['aurora'],Path('/cache/a'));self.assertEqual(a.downloaded_revisions['aurora'],'a')
            self.assertEqual(fetch.call_count,2)
    def test_native_and_reviewed_skip_custom_download(self):
        a=SimpleNamespace(snapshots={'aurora':Path('/reviewed')},downloaded_revisions={},offline=False,allow_custom_code=False)
        with patch('tools.bc03_diffusion_bakeoff.acquire_custom') as fetch:
            prepare_custom('aurora',a,{});prepare_custom('bk-tiny',a,{})
            fetch.assert_not_called()

class DiagnosticsTests(unittest.TestCase):
    def test_empty_exception_has_traceback(self):
        from tools.bc03_diffusion_bakeoff import record_generation_error
        row=dict(model='matfuse',case='anchor')
        with patch('builtins.print') as printer:
            try:
                raise AssertionError()
            except AssertionError as e:
                record_generation_error(row,e)
        self.assertEqual(row['error_type'],'AssertionError')
        self.assertIn('AssertionError',row['traceback'])
        self.assertIn('Traceback',row['traceback'])
        self.assertEqual(printer.call_count,2)

if __name__=='__main__': unittest.main()
