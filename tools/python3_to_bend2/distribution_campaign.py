"""Container-local adapter: run the existing governing-law campaign for one ELF.

The host preparation authority supplies a unique run ID. This adapter neither
stages nor publishes artifacts, and never promotes scoped evidence to service
certification.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from .docker_guest import atomic_json

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--name', choices=('seh', 'stable-hub'), required=True)
    p.add_argument('--run-id', required=True)
    a = p.parse_args(argv)
    image = os.environ.get('PY2BEND_IMAGE_ID', '')
    if (sys.platform != 'linux' or os.environ.get('PY2BEND_EXECUTION_BACKEND') != 'docker-v1'
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', image)
            or not re.fullmatch(r'[0-9a-f]{32}', a.run_id)):
        p.error('Run only through the certified Py2Bend Docker authority with a unique run ID.')
    work = ROOT / 'runtime/reports/native-distribution/campaigns' / a.run_id
    work.mkdir(parents=True, exist_ok=False)
    if a.name == 'seh':
        from . import law_seh
        row = law_seh.run(ROOT, work / 'law', timeout=600)
        good = 'LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN'
    else:
        from . import law_stable_hub
        row = law_stable_hub.run(ROOT, work / 'law', SimpleNamespace(timeout=600, new_laws_only=False,
                            proof_only=False, source_only=False))
        good = 'LAW_STABLE_HUB_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN'
    ok = row.get('status') == good and row.get('source_integrity') == 'PASS' and row.get('production_promotion') is False and not row.get('blockers')
    atomic_json(work / 'campaign.json', {'schema':'mc.native-distribution.campaign.v1',
        'run_id':a.run_id,'name':a.name,'image_id':image,'status':'PASS' if ok else 'BLOCKED',
        'law_status':row.get('status'),'production_promotion':False})
    return 0 if ok else 2


if __name__ == '__main__':
    raise SystemExit(main())
