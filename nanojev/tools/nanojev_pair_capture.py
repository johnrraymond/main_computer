"""NJLV21 independent data generation for the differential consistency screen."""
from tools import nanojev_differential_bakeoff as D
from pathlib import Path
import secrets, json, numpy as np, time, sys

def main(path):
    path.mkdir(parents=True,exist_ok=False)
    m,e,ident=D.J.load(D.SimpleNamespace(engine='native',device='cpu',threads=4))
    key=secrets.token_bytes(32)
    dirs=D.directions(key,1024)
    splits={'fit':D.P.TRAIN[:8],'val':D.P.VAL[:4],'test':D.Q.TEST[:8]}
    assert len(set(sum(splits.values(),[])))==20
    info=dict(model=ident,key_hash=D.hashlib.sha256(key).hexdigest(),splits=splits,
              cap=.005,budget=64,files={},source=D.L.file_sha(__file__),base=D.L.file_sha(D.__file__))
    for name,texts in splits.items():
        for i in range(0,len(texts),4):
            t=time.perf_counter()
            gs=D.capture(m,e,texts[i:i+4],dirs,.005,64)
            for j,g in enumerate(gs,i):
                if any(len(x)!=64 for x in g['tokens']):raise ValueError('requires full budget')
                f=path/f'{name}{j}.npz'
                np.savez(f,h=np.stack(g['h']),tokens=np.array(g['tokens']),input_bytes=g['input_bytes_per_pair'])
                info['files'][f.name]=D.L.file_sha(f)
            print(name,i+4,time.perf_counter()-t,flush=True)
    (path/'meta.json').write_text(json.dumps(info))
if __name__=='__main__':main(Path(sys.argv[1]))
