"""SC07AB mechanical calibration and institutional control acceptance; no model checkpoint needed."""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time, traceback
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
CAMPAIGN=ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign'
LAB=CAMPAIGN/'galaxy/laboratory'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-regressions',action='store_true',help='Also run retained SC02–SC06 JS smokes')
    parser.add_argument('--browser',action='store_true',help='Also run Playwright Chromium browser smoke')
    parser.add_argument('--embedded-browser',action='store_true',help='Explicit fallback if local file navigation is prohibited')
    args=parser.parse_args()
    if args.embedded_browser and not args.browser:parser.error('--embedded-browser requires --browser')
    out=ROOT/'runtime/reports/space-captain-sc07ab'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
    out.mkdir(parents=True,exist_ok=False);dest=out/'report.json';results=[]
    print('SC07AB REPORT',dest,flush=True)
    def update(status, error=None):
        try:report=json.loads(dest.read_text(encoding='utf-8')) if dest.exists() else {'schema':'sc07ab.acceptance.v1','qualification':'CONSTRUCTIVE_MECHANIC_AND_INSTITUTIONAL_LAB_ONLY'}
        except Exception:report={'schema':'sc07ab.acceptance.v1','qualification':'CONSTRUCTIVE_MECHANIC_AND_INSTITUTIONAL_LAB_ONLY'}
        report.update(status=status,verification=results)
        if error:report['runnerError']=error
        tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2),encoding='utf-8');tmp.replace(dest)
    def run(name,command):
        path=out/(name+'.log');t=time.monotonic();print('SC07AB CHECK',name,'LOG',path,flush=True)
        with path.open('w',encoding='utf-8') as f:
            proc=subprocess.Popen(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            for line in proc.stdout:print(line,end='',flush=True);f.write(line);f.flush()
            code=proc.wait()
        results.append({'check':name,'exit':code,'status':'PASS' if code==0 else 'FAIL','seconds':round(time.monotonic()-t,3),'log':str(path),'command':list(map(str,command))})
        if code!=0:raise RuntimeError(f'{name}: expected exit=0 observed={code}; command={command}; full log={path}')
    try:
        run('sc07ab-smoke',['node',str(LAB/'smoke.js')])
        run('sc07ab-calibration-and-campaigns',['node',str(LAB/'acceptance.js'),str(out)])
        if args.with_regressions:
            for name,script in [('sc02','smoke.js'),('sc03','decision_smoke.js'),('sc04','dynamics_smoke.js'),('sc05','narrative_smoke.js'),('sc06','galaxy/smoke.js')]:run(name,['node',str(CAMPAIGN/script)])
        if args.browser:
            command=[sys.executable,str(LAB/'browser_smoke.py'),'--screenshot',str(out/'browser.png')]
            if args.embedded_browser:command.append('--embedded')
            run('sc07ab-browser',command)
        update('COMPLETE');print('SC07AB DONE',dest,flush=True);return 0
    except Exception:
        detail=traceback.format_exc();update('FAIL',detail);print(detail,file=sys.stderr,flush=True);print('SC07AB FAIL REPORT',dest,file=sys.stderr,flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
