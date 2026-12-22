import tempfile,unittest
from pathlib import Path
from PIL import Image,ImageDraw
from tools import bc03e_scene_frob as f
class FrobTests(unittest.TestCase):
    def test_framed_vs_cropped_vs_empty(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            im=Image.new('RGB',(384,384),(10,10,20)); ImageDraw.Draw(im).ellipse([120,120,260,260],fill=(200,160,60)); im.save(d/'framed.png')
            im=Image.new('RGB',(384,384),(10,10,20)); ImageDraw.Draw(im).rectangle([0,0,383,150],fill=(200,160,60)); im.save(d/'cropped.png')
            Image.new('RGB',(384,384),(10,10,20)).save(d/'empty.png')
            self.assertEqual(f.verdict(f.frame_metrics(d/'framed.png')),'FRAMED')
            self.assertEqual(f.verdict(f.frame_metrics(d/'cropped.png')),'CROPPED')
            self.assertEqual(f.verdict(f.frame_metrics(d/'empty.png')),'EMPTY')
    def test_taguchi_l8_balanced_and_effects(self):
        cells=f.taguchi_cells(); self.assertEqual(len(cells),8)
        for factor,levels in f.FACTORS.items():
            self.assertEqual([sum(c[factor]==level for c in cells) for level in levels],[4,4])
        fake=[dict(cell=c,rows=[dict(edge_touch=0.1 if c['domain']=='craft' else 0.5,coverage=0.3,verdict='FRAMED')]) for c in cells]
        effects=f.factor_effects(fake)
        self.assertEqual(effects['domain']['craft']['mean_edge'],0.1)
        self.assertEqual(effects['domain']['surface']['mean_edge'],0.5)

if __name__=='__main__': unittest.main()
