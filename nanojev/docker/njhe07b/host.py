"""NJHE07B: deterministic no-bootstrap reference, no GPU, no inference."""
import argparse,hashlib,json,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];REPORTS=NANO.parent/'runtime/reports/nanojev-he'
sys.path[:0]=[str(HERE),str(NANO),*[str(HERE.parent/n) for n in ('njhe05','njhe05e','njhe05e4','njhe05e2','njhe05e11c1','njhe05e11c2')]]
from bench_common import load,save,require,REVISION,CERIUM_COMMIT
from tools import nanojev_he_qwen_compiler as ir
from depth import legacy_backbone,packed_attention,params,retained_first_block
from parameters import inventory
from global_algebra import GlobalAlgebra
from joint_algebra import JointAlgebra
from speed_math import policy
from joint_math import joint_policy
from planner import compare_trace
from collections import Counter

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def check_sources():
    expected=load(HERE/'source_bindings.json')
    actual={f:hashlib.sha256((NANO/f).read_bytes().replace(b'\r\n',b'\n')).hexdigest() for f in expected}
    require(actual==expected,'LOWERING_SOURCE_DRIFT:'+','.join(f for f in expected if actual[f]!=expected[f]))
    return actual

def select(paths,predicate):
    for p in paths:
        try:
            data=load(p)
            if predicate(data,p):return p,data
        except (OSError,ValueError,KeyError,TypeError):pass
    raise ValueError('REQUIRED_EVIDENCE_NOT_FOUND:'+str(paths[:1]))

def plan_ok(p,path):
    r=load(path.parent/'report.json')
    return (p['schema']==ir.SCHEMA and p['revision']==REVISION and p['sequence_tokens']==4 and p['layers']==28 and len(p['nodes'])==365 and r['compiler_status']=='PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL' and r['polynomial_oracle_pass'] is True and r['plan_sha256']==ir.digest(p))

def head_ok(r,p):
    m=r['native'];return (r['status']=='PASS_SC26A_SELECTED_LOGIT_BATTERY' and r['cerium_commit']==CERIUM_COMMIT and m['identity']['revision']==REVISION and len(m['rows'])==30 and all(t['status']=='PASS_BATTERY_HEAD' and t['bootstrap_calls']==t['intermediate_decryptions']==0 and len(t['groups'])==15 and t['container_exit']==0 and all(g['accuracy']['accepted'] is True for g in t['groups']) for t in r['trials']) and len(r['trials'])==4 and len(r['decisions'])==4 and all(d['accepted'] is True for d in r['decisions']))

def attention_ok(r,p,joint):
    return (r['schema']=='nanojev.he05e11c1.global_refresh.v1' and r['status']==('FRONTIER_JOINT_REFRESH' if joint else 'PASS_GLOBAL_REFRESH_SCHEDULE') and r['cerium_commit']==CERIUM_COMMIT and len(r['accepted_candidates'])>0)

def check_ledger(rows):
    """Cross-check the transfer rules on actual zero-refresh suboperations."""
    counts=Counter()
    for row in rows:
        ledger=row['level_ledger']
        require(bool(ledger),'MISSING_LEVEL_LEDGER')
        refresh_ancestors=set()
        for e in ledger:
            if e['op']=='refresh':
                parent=e['parent_seq']
                while parent is not None:
                    refresh_ancestors.add(parent);parent=ledger[parent]['parent_seq']
        for e in ledger:
            if e['seq'] in refresh_ancestors or e['bootstrap_delta'] or e['op'] not in ('scale','mul','stride_sum','scaled_stride_sum','add','shift','raw_rotate','ready','lift','unlift'):continue
            ins=[x['level'] for x in e['inputs']];out=e['output']['level'];op=e['op']
            loss={'scale':1,'mul':3,'stride_sum':1,'scaled_stride_sum':1,'unlift':1}.get(op,0)
            require(bool(ins) and out==min(ins)-loss,'LIVE_LEVEL_RULE_DRIFT:'+op)
            counts[op]+=1
    require(all(counts[k]>0 for k in ('mul','scale','stride_sum','raw_rotate','add')),'LEVEL_RULE_COVERAGE')
    return dict(counts)

def retained_schedules(r,joint):
    rows=r['trials']; accepted=r['accepted_candidates'] if joint else [r['selected_candidate']]
    for candidate in accepted:
        matched=[x for x in rows if x['case'] in candidate['cases']]
        require(len(matched)==len(candidate['cases'])==2,'ATTENTION_COVERAGE')
        s=matched[0]['global_schedule'];stages=s['stages'];
        if not joint:
            matched=[x for x in rows if x['method']==candidate['method']];require(len(matched)==4,'C1_CONFIRMATION_COVERAGE')
        require(all(compare_trace(stages,x) and x['global_schedule']==s and x['status']=='PASS_NODE' and x['accuracy']['accepted'] and x['bootstrap_calls']==s['predicted_bootstraps']==candidate['max_bootstraps'] and x['intermediate_decryptions']==0 and x['completed_nodes']==18 for x in matched),'ATTENTION_EVIDENCE')
        require(s['sha256']==ir.digest(stages),'SCHEDULE_DIGEST')
        yield candidate['method'],{x['node']:x['choice'] for x in stages},s['sha256'],check_ledger(matched)

def calculate(plan,head,c1,c2=None):
    out={};a=legacy_backbone(plan);a.update(parameters=params(a['minimum_initial_level']),scope='Retained four-token NJHE05 full 365-node backbone + public SC26A shift + selected-logit head; original low-scale rotation path is NOT numerically qualified')
    out['retained_four_token_backbone']=a
    a=retained_first_block(plan);a.update(parameters=params(a['minimum_initial_level']),scope='Corrected NJHE05E first-block lowering, four tokens; full-block live acceptance not established');out['retained_corrected_first_block']=a
    for data,joint in [(c1,False),(c2,True)]:
        if data is None:continue
        require(data['accepted_plan_sha256']==ir.digest(plan),'ATTENTION_PLAN_DRIFT')
        for method,choices,sha,checks in retained_schedules(data,joint):
            a=packed_attention(JointAlgebra if joint else GlobalAlgebra,joint_policy() if joint else policy('coarse3'),choices);a.update(parameters=params(a['minimum_initial_level']),scope='Isolated packed four-token post-RoPE Q/K/V attention; same arithmetic choices with all refreshes removed',historical_schedule_sha256=sha,live_no_refresh_operation_checks=checks);out[method]=a
    m=head['native'];reads=[x for row in m['rows'] for x in row['reads']];require(len(reads)==180,'SC26A_READOUT_COVERAGE');lengths=sorted({x['sequence_tokens'] for x in reads});require(m['head']['intervention']['layer']==13 and m['head']['kind']=='native_lm_head' and m['head']['hidden']==1024,'SC26A_CONTRACT')
    out['sc26a_selected_head']={'minimum_initial_level':4,'output_levels_at_minimum':[3,3],'output_depths':[1,1],'bootstrap_calls':0,'parameters':params(4),'scope':'Qualified projection arithmetic at level 12; theoretical minimum 4 under adapter output floor 3, not live-tested at 4'}
    # Deliberately do not stretch the four-token reciprocal intervals to real
    # prompt lengths. For n keys, normalized sum-of-squares may be as low as 1/n.
    return dict(parameter_inventory=inventory(),circuits=out,sc26a=dict(readouts=len(reads),sequence_lengths=lengths,intervention_layer=13,head='selected vocabulary rows',full_prompt_chain=None,full_prompt_status='BLOCKED_LONG_PROMPT_LOWERING',missing=['source-bound polynomial ranges and degrees for all SC26A lengths and intervention arms','corrected continuous full-backbone arithmetic lowering','decision-only output and workload contract from NJHE07B1 (full-vocabulary mass is optional diagnostic)'],public_causal_square_sum_minima={str(n):1/n for n in lengths},note='No four-token depth extrapolation or full-prompt requester contract. A fixed long-prompt lowering is necessary before the exact chain can be derived.'))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan');p.add_argument('--head-report');p.add_argument('--schedule-report');p.add_argument('--joint-report');p.add_argument('--reports',type=Path,default=REPORTS);a=p.parse_args();root=a.reports/'NJHE07B'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True);r=dict(schema='nanojev.he07b.static_modulus.v1',status='RUNNING',gpu_calls=0,model_calls=0,production_modified=False,security_audit='NOT_PERFORMED',requester_specification=None)
    def paths(explicit,pattern):return [Path(explicit)] if explicit else sorted(a.reports.glob(pattern),reverse=True)
    try:
        r['retained_lowering_source_sha256']=check_sources()
        pp,plan=select(paths(a.plan,'NJHE03/docker-*/compiled_backbone.json'),plan_ok);hp,head=select(paths(a.head_report,'NJHE06A/*/report.json'),head_ok);cp,c1=select(paths(a.schedule_report,'NJHE05E11C1/*/report.json'),lambda r,p:attention_ok(r,p,False))
        c2p=c2=None
        try:c2p,c2=select(paths(a.joint_report,'NJHE05E11C2/*/report.json'),lambda r,p:attention_ok(r,p,True))
        except ValueError:
            if a.joint_report:raise
        r['inputs']={k:{'path':str(v),'sha256':digest(v)} for k,v in [('plan',pp),('head',hp),('schedule',cp),('joint',c2p)] if v};r['plan_sha256']=ir.digest(plan)
        r['source_sha256']={str(f.relative_to(NANO)).replace('\\','/'):digest(f) for f in [HERE/'host.py',HERE/'depth.py',HERE/'parameters.py',HERE.parent/'njhe05e/block_algebra.py',HERE.parent/'njhe05e/block_math.py',NANO/'tools/nanojev_he_qwen_compiler.py',HERE.parent/'njhe05/encrypted.py',HERE.parent/'njhe05d/probe_scale.py',HERE.parent/'njhe05e11c1/global_algebra.py',HERE.parent/'njhe05e11c2/joint_algebra.py',HERE.parent/'njhe05e4/speed_math.py',HERE.parent/'njhe05e11c2/joint_math.py']}
        r.update(calculate(plan,head,c1,c2));r['status']='FRONTIER_SC26A_LONG_PROMPT_CHAIN';r['static_reference_status']='PASS_RETAINED_GRAPH_DEPTH';r['backend_parameter_status']='FULL_BACKBONE_AND_ATTENTION_EXCEED_PINNED_PRIME_TABLE'
        for name,c in r['circuits'].items():print('NJHE07B CHAIN',name,c['minimum_initial_level'],c['parameters']['nominal_data_modulus_bits'],flush=True)
    except Exception as e:r.update(status='BLOCKED_STATIC_DEPTH',error=repr(e))
    finally:save(root/'report.json',r);print('NJHE07B REPORT',root/'report.json',r['status'],flush=True)
    return 0 if r.get('static_reference_status')=='PASS_RETAINED_GRAPH_DEPTH' else 1

if __name__=='__main__':raise SystemExit(main())
