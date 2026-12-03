"""AI15-only out-of-support sampling for depleted historical game populations.

Do not alter legacy generators or their SHA-bound certification contracts.
The native generator supplies the objective/template and a certified anchor.
A deterministic positive numerical dilation (or rational probability change
for probability-only objectives) creates new operands, not merely new prose.
Native independent oracles and factor reconstruction are both rerun.
"""
from __future__ import annotations
import copy
import math
from decimal import Decimal
from fractions import Fraction
from tools import nanojev_gamer_v1_pairs as P

SCHEMA='nanojev.ai15.expanded-game-case.v1'
PROB_FIELDS={'prior','l_true','l_false','gamma','p','discount','p_good','likelihood_high','likelihood_low'}

def prob_field(k):
    return k in PROB_FIELDS or 'probability' in k or 'fraction' in k

def scaled_params(p,scale):
    probability_only=all(prob_field(k) for k in p)
    out={}
    for k,v in p.items():
        if prob_field(k):
            if not probability_only:out[k]=v;continue
            q=Fraction(str(v));z=Fraction(q.numerator*scale+1,q.denominator*scale+1)
            out[k]=str(z) if isinstance(v,str) else float(z)
        elif type(v) is int:out[k]=v*scale
        elif isinstance(v,float):out[k]=float(Decimal(str(v))*scale)
        else:raise ValueError('AI15_UNSUPPORTED_OPERAND:'+k)
    if out==p:raise ValueError('AI15_EXPANSION_UNCHANGED')
    return out

def expanded(anchor,scale):
    if type(scale) is not int or scale<2:raise ValueError('AI15_INVALID_DILATION')
    g=anchor['game_id'];old=anchor['source'];kind=old['kind'];source=copy.deepcopy(old)
    if kind in ('scalar','bounded_scalar','bounded_state_transition'):
        p=scaled_params(old['parameters'],scale);source['parameters']=p
        if kind=='scalar':
            name=P.src.SCALAR_MODELS[g][0]
            P.native._validate_facts(P.native._facts('scalar',g,name,{'parameters':p},'scalar_value'))
            oracle=P.src.scalar_oracle(g,p);f,last=P.factorize_scalar(g,p)
            prompt=P.render_original_scalar(g,p);table=P.render_scalar(g,p,f)
        elif kind=='bounded_scalar':
            if not P.ext.domain_ok(g,p):raise ValueError('AI15_EXTENSION_DOMAIN')
            oracle=P.extension_oracle(g,p);f,last=P.factorize_extension_scalar(g,p)
            prompt=P.ext.EXTRA_SCALARS[g]['prompt'].format(**{k:P.number(v) for k,v in p.items()})
            table=P.render_extension_scalar(g,p,f)
        else:
            rows=P.transition.model_rows(g,p);P.transition.validate_kernel(g,p,rows);source['transition_rows']=rows
            oracle=P.transition.oracle(g,p);f,last=P.transition_factorize(g,p)
            prompt=P.transition.prompt(g,p);table=P.transition.math_table(g,p,rows,f,P.render_factors)
    elif kind in ('matrix','bounded_named_matrix'):
        # Positive scaling preserves preferences and ties, including named-game
        # strategic equivalence. All payoff observations are changed together.
        source['U']=[[[scale*x for x in cell] for cell in row] for row in old['U']]
        source['base_affine_scale']=old['base_affine_scale']*scale
        U=source['U'];j=source['rival_index'];n=len(U)
        if n==2:
            oracle=Fraction(int(U[1][j][0]>U[0][j][0]));f,last=P.factorize_matrix(U,j)
        else:
            oracle=Fraction(max(row[j][0] for row in U));f=[{'step':1,'left':U[0][j][0],'operation':'larger of','right':U[1][j][0]},{'step':2,'left':'step 1','operation':'larger of','right':U[2][j][0]}];last=2
        if kind=='matrix':
            facts=P.native._facts('matrix',g,P.src.MATRICES[g][0],{'U':U,'row_actions':source['row_actions'],'column_actions':source['column_actions']},'best_response',j)
            P.native._validate_facts(facts);_,_,_,answer,meaning,_,_=P.native._compute(facts)
            if int(answer)!=int(oracle) or meaning!=source['row_actions'][int(oracle)]:raise ValueError('AI15_NATIVE_MATRIX_ORACLE_DISAGREEMENT')
            prompt=P.render_original_matrix(g,source);table=P.render_matrix(g,source,f)
        else:
            prompt=P.render_original_extension_matrix(g,source);table=P.render_extension_matrix(g,source,f)
    else:raise ValueError('AI15_UNKNOWN_SOURCE_KIND:'+kind)
    calculated=P.evaluate_factors(f,last)
    if not math.isfinite(float(oracle)) or (not math.isclose(float(calculated),float(oracle),rel_tol=1e-10,abs_tol=1e-9) if kind=='scalar' else calculated!=oracle):
        raise ValueError('AI15_EXPANDED_ORACLE_TABLE_DISAGREEMENT')
    if prompt==anchor['prompt_08']:raise ValueError('AI15_EXPANDED_PROMPT_UNCHANGED')
    row={k:copy.deepcopy(anchor[k]) for k in ('game_id','source_registry_sha256','table_families','oracle_scope','bounded_catalog_objective','bounded_transition_objective') if k in anchor}
    row.update(schema=SCHEMA,generator_schema=SCHEMA,split='ai15_survey_or_confirmation',prompt_08=prompt,math_prompt=table,answer=repr(float(calculated)),source=source,factor_steps=f,factor_final_step=last,oracle_verified=True,table_verified=True,expansion={'anchor_index':anchor['case_index'],'anchor_seed':anchor['seed'],'anchor_attempt':anchor['attempt'],'anchor_sha256':anchor['case_sha256'],'scale':scale})
    row['case_sha256']=P.sha(row)
    return row

def certify(row):
    if row.get('generator_schema')!=SCHEMA:return P.certify(row)
    meta=row['expansion'];anchor=P.generate_case(row['game_id'],meta['anchor_index'],meta['anchor_seed'],meta['anchor_attempt'])
    P.certify(anchor)
    if anchor['case_sha256']!=meta['anchor_sha256'] or P.canon(expanded(anchor,meta['scale']))!=P.canon(row):raise ValueError('AI15_EXPANDED_CASE_DRIFT')
    return True
