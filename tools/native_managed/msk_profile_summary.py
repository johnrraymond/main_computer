"""Summarize a retained diagnostic receipt; no execution, credentials or promotion."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path


def names(root):
    labels={}
    for p in sorted((root/'main_computer').rglob('*.py')):
        rel=p.relative_to(root).with_suffix('')
        module='.'.join(rel.parts[:-1] if rel.name=='__init__' else rel.parts)
        try:tree=ast.parse(p.read_text(encoding='utf-8-sig'))
        except (OSError, UnicodeError, SyntaxError):continue
        def add(name):
            label='SOF.f'+hashlib.sha256((module+':'+name).encode()).hexdigest()[:20]
            labels[label]=module+'.'+name
        for node in tree.body:
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):add(node.name)
            elif isinstance(node,ast.ClassDef):
                for fn in node.body:
                    if isinstance(fn,(ast.FunctionDef,ast.AsyncFunctionDef)):
                        for name in (node.name+'.'+fn.name,node.name+'.@bound:'+fn.name,node.name+'.@property:'+fn.name):add(name)
    return labels


def summarize(root, report):
    row=json.loads(report.read_text(encoding='utf8'))
    record=row['full_build_evidence']['partition_manifest'];path=(root/record['path']).resolve()
    if not path.is_relative_to(root.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']:
        raise ValueError('Partition manifest identity mismatch')
    manifest=json.loads(path.read_text(encoding='utf8'));symbols={v['id']:k for k,v in manifest['specs'].items()};labels=names(root)
    g=row['gates']['combined']['guest'];out={'candidate_sha256':g['executable_sha256']['slh'],'profile':g['diagnostic_profile'],'http_timings':g.get('diagnostic_http_timings',[]),'gates':{}}
    for gate in ('SLH_CROSS_HUB_MSK','SLH_WORKER_SESSION'):
        x=g['gates'][gate];samples=x.get('diagnostic_samples',[]);result={'status':x['status'],'seconds':x.get('seconds'),'hubs':{}}
        if samples:
            first,last=samples[0],samples[-1];wall=last['elapsed_seconds']-first['elapsed_seconds']
            for hub,b in last['hubs'].items():
                a=first['hubs'].get(hub,{})
                if 'cpu_seconds' not in a or 'cpu_seconds' not in b:continue
                threads=[{'tid':tid,'cpu_seconds':round(t['cpu_seconds']-a.get('threads',{}).get(tid,{}).get('cpu_seconds',0),3)} for tid,t in b.get('threads',{}).items()]
                bridge=x.get('bridge_activity',{}).get(hub,{});targets=[]
                for t in bridge.get('targets',[])[:20]:
                    symbol=symbols.get(t['target']);targets.append({**t,'symbol':symbol,'source_function':labels.get(symbol)})
                result['hubs'][hub]={'wall_seconds':wall,'cpu_cores':round((b['cpu_seconds']-a['cpu_seconds'])/wall,3) if wall else None,
                     'top_threads':sorted(threads,key=lambda t:-t['cpu_seconds'])[:8],
                     'bridge':{k:v for k,v in bridge.items() if k!='targets'},'top_targets':targets}
        out['gates'][gate]=result
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
    print(json.dumps(summarize(Path(__file__).resolve().parents[2],a.report),indent=2))

if __name__=='__main__':main()
