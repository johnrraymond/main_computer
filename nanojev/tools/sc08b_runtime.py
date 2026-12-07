"""SC08B execution helpers. Experimental context extension and padded batch readout.
No prose parsing, model fitting, candidate pruning, or decision fallback.
"""
import math, statistics, time
from pathlib import Path


def configure(head, context, batch):
    trained=int(head.identity['max_length'])
    config=head.model.config
    cap=int(config.max_position_embeddings)
    if not trained<=context<=cap:raise ValueError(f'CONTEXT_CONFIGURATION_REFUSED historical={trained} requested={context} architecture={cap}')
    head.max_length=context
    head.sc08_batch=batch
    head.sc08_qualified=set()
    return {'historicalLimit':trained,'effectiveLimit':context,'architectureLimit':cap,'batchSize':batch,'extensionQualification':'EXPERIMENTAL_NOT_TRAINING_DOMAIN_CERTIFIED' if context>trained else 'HISTORICAL_LIMIT'}


def batch_predict(head, ids):
    """Right pad with a masked valid ID, gather original last token, same frozen readout.
    Retain per-row head eval (batch=1) to isolate backbone batching differences.
    """
    from tools import nanojev_qwen_c0_compressive_train as C
    t=head.torch;lengths=[len(x) for x in ids];width=max(lengths)
    x=t.tensor([r+[0]*(width-len(r)) for r in ids],device=head.a.device)
    mask=t.tensor([[1]*n+[0]*(width-n) for n in lengths],device=head.a.device)
    with t.inference_mode():
        out=head.model(input_ids=x,attention_mask=mask,output_hidden_states=True,return_dict=True,use_cache=False)
        h=out.hidden_states[-1][t.arange(len(ids),device=head.a.device),t.tensor(lengths,device=head.a.device)-1,:].float().cpu().numpy()
    y,_=C.eval_heads(t,head.net,h,None,0.,1.,head.a.device,1)
    return [(float(v),a.tolist()) for v,a in zip(y,h)]


def decision_margin(scores):
    ranked=sorted(scores,reverse=True)
    return ranked[0]-ranked[1] if len(ranked)>1 else None


def metric_vector(summary,seat):
    """Positive values are more of the named quantity, not necessarily better.
    No hidden scalar utility; keep raw and opponent-relative values separately.
    """
    def flatten(row):
        return {**{k:v for k,v in row.items() if k!='id' and isinstance(v,(int,float))},**{'stock.'+k:v for k,v in row['stocks'].items()}}
    rows={r['id']:flatten(r) for r in summary['totals']};mine=rows[seat];others=[r for k,r in rows.items() if k!=seat]
    return {'absolute':mine,'relative':{k:v-statistics.mean(r[k] for r in others) for k,v in mine.items()}}


def paired_statistics(values):
    return {'values':values,'mean':statistics.mean(values),'median':statistics.median(values),'sampleSD':statistics.stdev(values) if len(values)>1 else None,'min':min(values),'max':max(values),'blocks':len(values)}


def fitness(games,modes,nblocks):
    result={}
    for mode in modes:
        pairs=[]
        for j in range(nblocks):
            z={r['variant']:r for r in games if r['mode']==mode and r['cohort']==j}
            if set(z)!={'base','mutant'}:raise ValueError('INCOMPLETE_MATCHED_BLOCK')
            a,b=z['base'],z['mutant']
            for k in ('initialHash','opponents','seat','seed','enemyConditioningHashes'):
                if a[k]!=b[k]:raise ValueError('UNMATCHED_BLOCK '+k)
            pairs.append((a,b))
        deltas=[b['score']-a['score'] for a,b in pairs]
        result[mode]={'pairedDeltas':deltas,'mean':statistics.mean(deltas),'median':statistics.median(deltas),'matchedBlocks':len(pairs),'territorialScore':paired_statistics(deltas),'metrics':{}}
        for scope in ('absolute','relative'):
            result[mode]['metrics'][scope]={k:paired_statistics([b['fitnessVector'][scope][k]-a['fitnessVector'][scope][k] for a,b in pairs]) for k in pairs[0][0]['fitnessVector'][scope]}
    return result
