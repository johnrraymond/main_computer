"""Verify the installed NJHE12A model through the normal managed HTTP service."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from datetime import datetime, timezone

from main_computer.providers.nanojev import (
    NanoJevModelClient, CLEF_MODEL, HE_AFFINE_MODEL, HE_AFFINE_RESIDUAL_MODEL,
)


def run(port: int, timeout: float) -> dict:
    base_url = f'http://127.0.0.1:{port}'
    clef = NanoJevModelClient(model=CLEF_MODEL, base_url=base_url, timeout_s=timeout)
    catalog = clef.discover_models()
    required = {CLEF_MODEL, HE_AFFINE_MODEL, HE_AFFINE_RESIDUAL_MODEL}
    if not required.issubset({m['id'] for m in catalog['models']}):
        raise RuntimeError('Required models not ready; inspect /control/status: ' + json.dumps(catalog))
    rows = [dict(id=f'{i}-{arm}', prompt=prompt, arm=arm)
            for i,prompt in enumerate(('Choose A or B. A preserves supplies. B spends supplies.',
                                       'Choose A or B. A waits. B travels.'))
            for arm in ('neutral','plus','minus')]
    report = {'schema':'nanojev.he12a2.managed-smoke.v1','status':'PASS','catalog':catalog,'models':{}}
    for model in (HE_AFFINE_MODEL, HE_AFFINE_RESIDUAL_MODEL):
        client = NanoJevModelClient(model=model,base_url=base_url,timeout_s=timeout)
        start = time.perf_counter()
        reply = client.score_encrypted(rows)
        elapsed = time.perf_counter()-start
        report['models'][model] = dict(reply=reply, elapsed_seconds=elapsed,
                                      wall_ms_per_readout=elapsed*1000/len(rows))
        print(f'{model}: CKKS PASS, {elapsed*1000/len(rows):.3f} ms/readout (HTTP wall time)',flush=True)
    return report


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',type=int,default=9765)
    p.add_argument('--timeout',type=float,default=1200)
    a=p.parse_args()
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path=Path(__file__).resolve().parents[1]/'runtime'/'reports'/'nanojev-he'/'NJHE12A2'/stamp/'report.json'
    path.parent.mkdir(parents=True,exist_ok=False)
    try:
        report=run(a.port,a.timeout)
    except Exception as exc:
        report={'schema':'nanojev.he12a2.managed-smoke.v1','status':'FAIL','error':f'{type(exc).__name__}: {exc}'}
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(f'{report["status"]}: {path}',flush=True)
    if report['status']!='PASS':print(report['error'],flush=True)
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
