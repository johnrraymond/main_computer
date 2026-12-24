from PIL import Image
from tools import bc03_img2img_fill as f
class FakePipe:
    def __call__(self,**kw):
        assert kw['strength']==0.35 and kw['image'].size==(512,512)
        return type('R',(),{'images':[Image.new('RGB',(512,512),'red')]})()
def test_fill_receipt(tmp_path):
    src=tmp_path/'frame.png';Image.new('RGB',(768,768)).save(src)
    r=f.fill(src,pipe=FakePipe())
    assert r['diffusion_completed'] and not r['render_evidence']
    assert (tmp_path/'frame-filled.png').exists() and (tmp_path/'frame-filled.fill.json').exists()
    assert r['source_sha256']!=r['filled_sha256']
