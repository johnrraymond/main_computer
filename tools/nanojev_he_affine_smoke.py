"""Acceptance for the opt-in resident HE service. No game or manager changes."""
from __future__ import annotations
import argparse, json, math, time, urllib.request
from pathlib import Path
from datetime import datetime, timezone
import uuid

MODEL = 'nanojev-he-affine'
OP = 'nanojev.he-affine.encrypted.v1'
SHA = '3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e'

def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--port', type=int, default=9775); p.add_argument('--timeout', type=float, default=900); a = p.parse_args()
    root=Path(__file__).resolve().parents[1]/'runtime'/'reports'/'nanojev-he'/'NJHE11ABC'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); root.mkdir(parents=True)
    report={'schema':'nanojev.he.service-smoke.v1','status':'RUNNING','production_admitted':False}; path=root/'report.json'; print('NJHE11ABC REPORT',path,flush=True)
    def call(route,body=None):
        r=urllib.request.Request(f'http://127.0.0.1:{a.port}'+route, data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'}); return json.load(urllib.request.urlopen(r,timeout=a.timeout))
    def need(ok,msg):
        if not ok: raise RuntimeError(msg)
    try:
        health=call('/api/health'); report['health']=health; need(health['ready'] and health['he_affine']['ready'],'OPTIONAL_ENGINE_NOT_READY')
        catalog=call('/api/models'); report['catalog']=catalog; models={m['id']:m for m in catalog['models']}; need('nanojev-clef' in models and MODEL in models,'MISSING_MODELS')
        m=models[MODEL]; need(m['operations']==[OP] and m['checkpoint']['model_sha256']==SHA,'MODEL_CONTRACT')
        prompt='Choose A or B. A conserves supplies. B consumes them.'; reverse='Choose A or B. A consumes supplies. B conserves them.'
        rows=[{'id':f'{i}-{arm}','prompt':q,'arm':arm} for i,q in enumerate((prompt,reverse)) for arm in ('neutral','plus','minus')]
        body={'schema':'nanojev.inference-request.v1','model':MODEL,'operation':OP,'checkpoint_sha256':m['checkpoint']['release_manifest_sha256'],'input':{'readouts':rows}}
        report['replies']=[]
        for _ in range(2):
            reply=call('/api/infer',body); report['replies'].append(reply); result=reply['result']; need(reply['checkpoint']==m['checkpoint'] and reply['operation']==OP and result['execution']=='ckks' and result['clear_fallbacks']==0,'EXECUTION_IDENTITY')
            need([v['id'] for v in result['readouts']]==[v['id'] for v in rows] and [v['arm'] for v in result['readouts']]==[v['arm'] for v in rows] and all(math.isfinite(v['raw_margin']) for v in result['readouts']),'READOUTS')
        x,y=[[v['raw_margin'] for v in r['result']['readouts']] for r in report['replies']]; need(all(abs(i-j)<=1e-4+1e-5*abs(i) for i,j in zip(x,y)),'REPEATED_HE_DIFFERENTIAL')
        for bad in (dict(body,checkpoint_sha256='0'*64),dict(body,operation='nanojev.he-affine.clear.v1')):
            try:call('/api/infer',bad)
            except urllib.error.HTTPError as e:need(e.code==400,'INVALID_REQUEST_STATUS')
            else:raise RuntimeError('UNSUPPORTED_REQUEST_ACCEPTED')
        report['status']='PASS_RESEARCH_SERVICE'
    except BaseException as e:report.update(status='BLOCKED_OR_FAILED',error=f'{type(e).__name__}: {e}');raise
    finally:path.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf-8');print(report['status'],path,flush=True)
if __name__=='__main__':main()
