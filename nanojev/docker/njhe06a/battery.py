"""The actual SC25B paired aggregation, with no replacement scoring law."""
import math, statistics
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from tools import nanojev_sc25b_temporal_smoke as S

def channels(rows, logits):
    if len(rows)!=15 or len(logits)!=15: raise ValueError('BATTERY_COVERAGE')
    result={c:{} for c in S.CHANNELS}
    for row, vals in zip(rows,logits):
        c,w=row['channel'],row['W']
        if c not in result or w not in S.D.W or w in result[c] or len(vals)!=6: raise ValueError('BATTERY_IDENTITY')
        pairs={}
        for j,(name,level) in enumerate(S.D.ARMS.items()):
            a,b=vals[2*j]; d,e=vals[2*j+1]
            if not all(math.isfinite(v) for v in (a,b,d,e)): raise ValueError('NONFINITE')
            for k,reverse in ((2*j,False),(2*j+1,True)):
                r=row['reads'][k]
                if (r['arm'],r['reverse'],r['channel'],r['W'])!=(level,reverse,c,w): raise ValueError('READ_ORDER')
            pairs[name]=statistics.mean((a-b,e-d))
        result[c][w]=pairs
    if any(set(v)!=set(S.D.W) for v in result.values()): raise ValueError('BATTERY_SCALE_COVERAGE')
    return result

def compare(rows,actual,gains=(1.,20.,33.,89.)):
    expected=channels(rows,[[r['logits'] for r in row['reads']] for row in rows]); observed=channels(rows,actual)
    case=rows[0]['case'];phase=rows[0]['phase']
    if any(r['case']!=case or r['phase']!=phase for r in rows): raise ValueError('CONTEXT_DRIFT')
    records=[]
    for gain in gains:
        row=S.configured_row(36,gain,S.DEFAULT_DIALS,'matched fixed gain differential')
        a=S.evaluate(case,expected,row,phase); b=S.evaluate(case,observed,row,phase)
        p=a['aggregate']['arms'];q=b['aggregate']['arms']; errors={k:abs(p[k]['probabilityX']-q[k]['probabilityX'])*100 for k in p}
        # Actual pair selection law, including the strict .5 boundary.
        winners={k:case['yIndex'] if p[k]['probabilityY']>.5 else case['xIndex'] for k in p}
        got={k:case['yIndex'] if q[k]['probabilityY']>.5 else case['xIndex'] for k in p}
        records.append(dict(gain=gain,probability_error_pp=errors,native_winners=winners,encrypted_winners=got,agreement=winners==got,separation_error_pp=abs(a['aggregate']['separationPP']-b['aggregate']['separationPP']),native=a,encrypted=b))
    return dict(accepted=all(r['agreement'] and max(r['probability_error_pp'].values())<=2 and r['separation_error_pp']<=2 for r in records),fixed_gain_rows=records,calibration_scope='fixed gains only; not the three-phase inverse calibration or campaign')
