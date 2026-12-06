"""Single SEH law expansion acceptance; never asserts whole-service proof."""
from __future__ import annotations
import argparse
import ast
import json
from pathlib import Path
import traceback
from types import SimpleNamespace
import uuid
from . import proof_effects_lean as effects, proof_adversarial_lean as adversarial
from . import proof_current_seh as current, b01_b02_acceptance as native
from .docker_guest import atomic_json

ROOT=effects.ROOT
RELAY=effects.RELAY
MODEL=Path(__file__).with_name('SEHGoverningLaws.lean')
THEOREMS=tuple('SEHGoverningLaws.'+n for n in ('auth_exact','nonobject_refused','bad_signature_refused','foreign_scope_inert','stale_generation_inert','retired_inert','identity_preserved','owner_retires','owner_authenticates','history_identity','history_retired','public_ready_noninterference'))
AUTH_GUARD="            if not isinstance(result, dict):\n                ws.close(code=1008, reason='SLH_IDENTITY_REJECTED')\n                return\n"
TUNNEL_GUARD="                if not isinstance(msg, dict):\n                    break\n"
INVALID=('[]','null','0','true','false','1.5','"text"','{}','{')
MUTANTS={'auth_shape_removed':(AUTH_GUARD,''),'tunnel_shape_removed':(TUNNEL_GUARD,'')}
# These obligations are independent of implementation. Scope gaps are not passes.
OBLIGATIONS={
 'AUTH':('Only a fresh, scope-bound proof by the enrolled public key publishes a tunnel; all non-object JSON is rejected','adversarial.auth, json_domain, current guards','entropy across processes; cryptographic refinement'),
 'OWNER':('Every stream effect is confined to its original tunnel and scope','adversarial.inbound, effects.routing, model history','arbitrary thread interleavings and source refinement'),
 'IDENTITY':('A stream identifier is never reissued during process lifetime','current allocator Lean model','cross-restart uniqueness is probabilistic'),
 'RESOURCE':('Live clients, pending admissions, admin slots, and queued/inflight bytes stay bounded','current systematic, effects.writer, native capacity cases','complete queue/socket/thread resource refinement'),
 'RECOVERY':('Departure, failure or expiration retires only the owning generation; no resurrection','current ownership, model history, native reconnect','arbitrary concurrent cleanup and shutdown'),
 'PRIVACY':('No private key in relay; health reveals primary readiness, not stream payloads or laboratory traffic','model public readiness, native lab isolation','TLS end-to-end assurance, telemetry/access control and timing channels'),
 'PROGRESS':('Admitted streams progress or retire; refusal cannot reserve indefinitely','native endurance and capacity reuse, Python lifetime tests','scheduler fairness, timer delivery, socket termination and liveness proof'),
 'CORRESPONDENCE':('Actual native executable preserves the verified application obligations','actual-source native differential and fresh ELF hash','universal Python/Bend/C semantic refinement'),
}

def auth_domain(module):
    from main_computer.slh.authenticator import generate_identity, sign_object
    key,pub=generate_identity();rows=[]
    for lab in (None,'a'*32):
        for phase in ('pre','post'):
            for idx,raw in enumerate(INVALID if phase=='pre' else INVALID[:-2]):
                relay=module.SEHRelay(slh_public_key=pub)
                class Socket:
                    def __init__(self):self.sent=[];self.closes=[]
                    def send(self,value):self.sent.append(json.loads(value))
                    def recv(self,timeout):
                        if phase=='pre':return raw
                        return json.dumps({'type':'seh.auth.proof','signature':sign_object(key,self.sent[0]['statement'])})
                    def __iter__(self):return iter((raw,))
                    def close(self,**kw):self.closes.append(kw)
                ws=Socket();escaped=0
                try:relay._handle_slh(ws,lab_id=lab)
                except AttributeError:escaped=1 # the exact audited defect, not a generic harness error
                actual=[escaped,relay.authenticated_slh_count,sum(x.get('type')=='seh.auth.accepted' for x in ws.sent),sum(x=={'code':1008,'reason':'SLH_IDENTITY_REJECTED'} for x in ws.closes),int(relay._slh is None and not relay._lab_slhs)]
                expected=[0,0,0,1,1] if phase=='pre' else [0,1,1,0,1]
                effects.observation(rows,f'{phase}_{bool(lab)}_{idx}',actual,expected)
    return rows


def witnesses(root):
    source=(root/RELAY).read_text(encoding='utf-8-sig')
    with effects.loaded(RELAY,source,root) as m: rows=auth_domain(m)
    controls={}
    for name,(old,new) in MUTANTS.items():
        if source.count(old)!=1:raise RuntimeError(f'{name}: exact source anchor drift')
        with effects.loaded(RELAY,source.replace(old,new,1),root) as m: trial=auth_domain(m)
        if [(x['name'],x['expected']) for x in rows]!=[(x['name'],x['expected']) for x in trial]:raise RuntimeError('oracle changed')
        bad=[x for x,base in zip(trial,rows) if base['matches'] and not x['matches']]
        controls[name]={'status':'COUNTEREXAMPLE_OBSERVED' if bad else 'SURVIVED','counterexamples':bad,'mutation_sha256':effects.sha(source.replace(old,new,1).encode())}
    return rows,controls


def census(root):
    result=[]
    for rel in (effects.RELAY,effects.WRITER,'main_computer/slh/authenticator.py'):
        src=(root/rel).read_bytes()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                # Conservative inventory, including calls, assignments, and concurrency scopes.
                sites=[{'line':n.lineno,'expression':ast.unparse(n)[:500]} for n in ast.walk(node) if isinstance(n,(ast.Call,ast.Assign,ast.AugAssign,ast.Delete,ast.With,ast.Raise))]
                result.append({'source':rel,'source_sha256':effects.sha(src),'function':node.name,'line':node.lineno,'candidate_effects':sites,'universal_refinement':'NOT_ESTABLISHED'})
    return result


def run(root,folder,*,source_only=False,timeout=600,new_laws_only=False):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py2bend.law-seh.v1','status':'INCOMPLETE','production_promotion':False,'law_sufficiency':'NOT_ESTABLISHED','whole_service_proof':'NOT_ESTABLISHED','obligations':OBLIGATIONS,'stages':{},'blockers':[],'new_laws_only':new_laws_only}
    def save():atomic_json(folder/'report.json',report)
    def stage(name,fn,expected):
        print('LAW_SEH BEGIN',name,flush=True)
        try:r=fn()
        except Exception as exc:r={'status':'ERROR','diagnostic':str(exc),'traceback':traceback.format_exc()}
        report['stages'][name]={'status':r.get('status'),'expected':expected,'report':str(folder/name/'report.json') if (folder/name/'report.json').exists() else None}
        if r.get('status')!=expected:
            blocker={'stage':name,'expected':expected,'observed':r.get('status'),'detail':r.get('diagnostic') or r.get('detail') or r.get('error') or r.get('traceback'),'failed_cases':[]}
            for c in r.get('cases',[]):
                want='VERIFIED_REJECTION' if c.get('expectation')=='false' else 'VERIFIED_SUBSET'
                if c.get('status')!=want:blocker['failed_cases'].append({k:c.get(k) for k in ('name','status','checker','laws','diagnostic')})
            for k,v in r.get('stages',{}).items():
                if 'PASS' not in str(v.get('status')) and v.get('status')!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' and v.get('status')!='SOURCE_CLOSURE_DIAGNOSTICS_ONLY':blocker['failed_cases'].append({'name':k,'status':v.get('status'),'diagnostic':v.get('diagnostic') or v.get('detail'),'cases':v.get('cases')})
            report['blockers'].append(blocker);print('LAW_SEH BLOCKER',json.dumps(blocker,default=str),flush=True)
        save();print('LAW_SEH END',name,r.get('status'),flush=True);return r
    pinned=set(current.lifetime.REVIEWED)|set(current.SPEC_PINS)|set(adversarial.sources(root))|set(effects.FIXTURES)
    pinned|={p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir() if p.is_file() and p.suffix in ('.py','.lean','.bend','.c','.h','.js')}
    before={rel:effects.sha((root/rel).read_bytes()) for rel in sorted(pinned)}
    report['input_sha256']=before;save()
    def new_laws():
        work=folder/'new_laws';work.mkdir();rows,controls=witnesses(root)
        model=work/MODEL.name;model.write_bytes(MODEL.read_bytes())
        text,names=effects.witness_book({'json_domain':rows},controls);w=work/'Witnesses.lean';w.write_text(text,encoding='utf-8')
        r={'status':'FAILED','observations':rows,'mutations':controls,'effect_census':census(root),'source_sha256':effects.sha((root/RELAY).read_bytes())}
        ok=all(x['matches'] for x in rows) and len(rows)==32 and all(x['status']=='COUNTEREXAMPLE_OBSERVED' for x in controls.values())
        for x in rows:
            if not x['matches']:print('LAW_SEH VIOLATION',json.dumps(x),flush=True)
        if not source_only:
            for k,p,ns in [('model_kernel',model,THEOREMS),('witness_kernel',w,names)]:
                r[k]=effects.kernel(p,list(ns),timeout)
                if r[k]['status']!='KERNEL_OK':print('LAW_SEH KERNEL_FAILURE',k,p.with_suffix('.stdout.txt').read_text(),p.with_suffix('.stderr.txt').read_text(),flush=True)
                ok &= r[k]['status']=='KERNEL_OK'
        r['status']=('SOURCE_ONLY_PREPARED' if source_only else 'SCOPED_LAWS_PASS') if ok else 'FAILED';atomic_json(work/'report.json',r);return r
    stage('new_laws',new_laws,'SOURCE_ONLY_PREPARED' if source_only else 'SCOPED_LAWS_PASS')
    if new_laws_only:
        drift=[rel for rel,digest in before.items() if not (root/rel).is_file() or effects.sha((root/rel).read_bytes())!=digest]
        report['source_integrity']='FAIL' if drift else 'PASS'
        if drift:report['blockers'].append({'stage':'source_integrity','expected':'UNCHANGED','observed':drift})
        report['status']='BLOCKED' if report['blockers'] else ('NEW_LAWS_SOURCE_ONLY_PREPARED' if source_only else 'LAW_SEH_NEW_LAWS_PASS')
        report['not_executed']=['current_seh','adversarial','python_wire','native']
        report['remaining_obligations']={k:v[2] for k,v in OBLIGATIONS.items()}
        save();print('LAW_SEH SUMMARY',json.dumps({'status':report['status'],'blockers':report['blockers'],'not_executed':report['not_executed'],'report':str(folder/'report.json')}),flush=True);return report
    args=SimpleNamespace(source_only=source_only,systematic=True,wsl=False,bend='bend',timeout=timeout,resume=None,no_monitor=True)
    stage('current_seh',lambda:current.run(root,folder/'current_seh',args),'SEH_CURRENT_SOURCE_ONLY_PREPARED' if source_only else 'SEH_CURRENT_SCOPED_LAWS_VERIFIED')
    stage('adversarial',lambda:adversarial.run(root,folder/'adversarial',source_only,timeout),'SOURCE_ONLY_PREPARED' if source_only else 'LEAN_ADVERSARIAL_LAWS_SCOPED_OK')
    if not source_only:
        def python_wire():
            from .seh_bound_probe import reference,auth_json_domain
            from main_computer.slh.authenticator import generate_identity
            import base64,socket
            path=folder/'python_wire';path.mkdir()
            key,pub=generate_identity();encoded=base64.b64encode(pub.encode()).decode()
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            with reference(port,encoded):rows=auth_json_domain(port,key)
            r={'status':'PASS','observed':rows};atomic_json(path/'report.json',r);return r
        stage('python_wire',python_wire,'PASS')
        stage('native',lambda:native.run(root,folder/'native',timeout=timeout),'B01_B02_SCOPED_NATIVE_PASS')
    drift=[rel for rel,digest in before.items() if not (root/rel).is_file() or effects.sha((root/rel).read_bytes())!=digest]
    report['source_integrity']='PASS' if not drift else 'FAIL'
    if drift:
        report['blockers'].append({'stage':'source_integrity','expected':'UNCHANGED','observed':drift})
    report['status']=('SOURCE_ONLY_PREPARED' if source_only else 'LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN') if not report['blockers'] else 'BLOCKED'
    report['remaining_obligations']={k:v[2] for k,v in OBLIGATIONS.items()};save();print('LAW_SEH SUMMARY',json.dumps({'status':report['status'],'blockers':report['blockers'],'remaining_obligations':report['remaining_obligations'],'report':str(folder/'report.json')}),flush=True);return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600);p.add_argument('--new-laws-only',action='store_true',help='Rerun only new governing-law kernels and witnesses; not full acceptance');a=p.parse_args(argv)
    if a.timeout<=0:p.error('positive timeout required')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('law_seh',argv)
        if routed is not None:return routed
    folder=ROOT/'runtime/reports/law-seh'/('run-'+uuid.uuid4().hex[:16]);r=run(ROOT,folder,source_only=a.source_only,timeout=a.timeout,new_laws_only=a.new_laws_only)
    return 0 if r['status'] in ('LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN','LAW_SEH_NEW_LAWS_PASS') else 2
if __name__=='__main__':raise SystemExit(main())
