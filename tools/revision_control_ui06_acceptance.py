"""Run UI06 locally, with durable evidence and no production publication.

Usage: python -m tools.revision_control_ui06_acceptance
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    'visual': ['tests/test_revision_control_ui06.py'],
    'semantic': ['tests/test_revision_control_ui01a.py', 'tests/test_revision_control_ui03.py', 'tests/test_revision_control_ui04.py', 'tests/test_revision_control_ui05.py', 'mcel_apps/revision-control/tests/test_source_contract.py'],
    'publication': ['tests/test_revision_control_main02a.py', 'tests/test_revision_control_main02b.py', 'tests/test_revision_control_main02b1.py', 'tests/test_revision_control_main02b2.py', 'tests/test_revision_control_main02c.py', 'tests/test_revision_control_main02c4.py', 'tests/test_revision_control_main02d.py', 'tests/test_revision_control_main02e.py'],
    'presentation': ['tests/test_mcel_operational_presentation.py', 'tests/test_mcel_chrome_unapply_contract.py', 'tests/test_mcel_collection_workspace_scroll_fit.py'],
    'navigation': ['tests/test_revision_control_navigation_n01.py'],
}


def xml_counts(path):
    if not path.is_file(): return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else root.findall('testsuite')
    return {key: sum(int(s.get(key, '0')) for s in suites) for key in ('tests','failures','errors','skipped')}


def gallery(path):
    manifest = path/'manifest.json'
    data = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    cards=[]
    for r in data.get('screenshots', []):
        image = Path(r['image']).name
        if (path/image).is_file():
            cards.append(f'<article><h2>{html.escape(r["name"])} · {r["width"]} px</h2><a href="{html.escape(image,quote=True)}"><img loading="lazy" src="{html.escape(image,quote=True)}" alt="{html.escape(r["name"],quote=True)}"></a></article>')
    (path/'index.html').write_text('''<!doctype html><html lang="en"><meta charset="utf-8"><title>Revision Control UI06 visual evidence</title><style>body{font:16px system-ui;margin:24px;color:#202124;background:#f4f5f7}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:16px}article{background:white;padding:12px;border:1px solid #ccc}h2{font-size:16px}img{width:100%;height:auto}</style><h1>Revision Control UI06</h1><p>Isolated API fixture. Visual judgment required; screenshots are not proof of live publication.</p><main>'''+''.join(cards)+'</main></html>', encoding='utf-8')
    return len(cards)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', action='append', choices=SUITES, help='Run only specified suite(s); default all')
    args=parser.parse_args()
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:10]
    out=ROOT/'runtime/reports/revision-control/REVCTRL-UI06'/stamp
    images=out/'gallery';images.mkdir(parents=True)
    env=dict(os.environ,REVCTRL_UI06_GALLERY=str(images))
    requested=list(dict.fromkeys(args.suite or SUITES))
    report={'tranche':'REVCTRL-UI06','status':'RUNNING','root':str(ROOT),'suites':{},'production_push_requested':False,'actual_github_publication':'NOT_EXERCISED','visual_review':'REQUIRED','report':str(out/'report.json')}
    def save(): (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    save()
    print('REVCTRL-UI06 REPORT', report['report'],flush=True)
    try:
        for name in requested:
            xml=out/(name+'.xml');log=out/(name+'.log')
            cmd=[sys.executable,'-m','pytest','-q','--confcutdir=tests',*SUITES[name],f'--junitxml={xml}']
            print('REVCTRL-UI06 START',name,flush=True)
            with log.open('w',encoding='utf-8') as stream:
                rc=subprocess.run(cmd,cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT).returncode
            counts=xml_counts(xml)
            status='FAIL' if rc or not counts or not counts['tests'] else 'INCOMPLETE_SKIPS' if counts['skipped'] else 'PASS'
            report['suites'][name]={'status':status,'exit_code':rc,'counts':counts,'log':str(log),'junit':str(xml)}
            save();print('REVCTRL-UI06',name,status,counts,flush=True)
        report['status']='FAIL' if any(r['status']=='FAIL' for r in report['suites'].values()) else 'INCOMPLETE' if set(requested)!=set(SUITES) or any(r['status']!='PASS' for r in report['suites'].values()) else 'PASS_AUTOMATED_VISUAL_REVIEW_REQUIRED'
    except (KeyboardInterrupt, Exception) as exc:
        report['status']='INTERRUPTED' if isinstance(exc,KeyboardInterrupt) else 'FAIL'
        report['error_type']=type(exc).__name__;report['error']=str(exc)
    finally:
        report['screenshots']=gallery(images);report['gallery']=str(images/'index.html');save()
        print(json.dumps(report,indent=2),flush=True)
    return 0 if report['status']=='PASS_AUTOMATED_VISUAL_REVIEW_REQUIRED' else 1


if __name__=='__main__':
    raise SystemExit(main())
