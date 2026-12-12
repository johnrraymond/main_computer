"""SC25B inverse quadratic calibration of the *existing* bounded readout.
No model calls: training/validation gains are counterfactual evaluations on
precheck margins, not independent game states. Only explicit targets gate play.
"""
from __future__ import annotations
import math
import statistics
import numpy as np

TRAIN=(0.,1.,2.,4.,6.,8.,10.,12.,15.,17.,20.,25.,33.,40.,45.,51.,60.,67.,75.,89.,100.,120.,140.,160.,178.)
BRACKETS=(33.,51.) # percentage points, not gains
TOLERANCE=2.0


def quadratic_fit(points):
    """Least squares, normalized x for numerical conditioning; quadratic only."""
    lo,hi=points[0][0],points[-1][0]
    scale=hi-lo
    if scale<=0 or len(points)<3:raise ValueError('CALIBRATION_POINTS')
    x=np.array([(g-lo)/scale for g,_ in points]); y=np.array([v for _,v in points])
    c,_,rank,_=np.linalg.lstsq(np.column_stack((np.ones(len(x)),x,x*x)),y,rcond=None)
    if rank!=3 or not np.isfinite(c).all():raise ValueError('CALIBRATION_RANK')
    return dict(domain=[lo,hi],origin=lo,scale=scale,coefficients=[float(v) for v in c],rank=int(rank))


def predict(fit,gain):
    x=(gain-fit['origin'])/fit['scale']; c,b,a=fit['coefficients']
    return c+b*x+a*x*x


def roots(fit,target):
    c,b,a=fit['coefficients']; c-=target
    if abs(a)<1e-12:
        candidates=[] if abs(b)<1e-12 else [-c/b]
    else:
        disc=b*b-4*a*c
        candidates=[] if disc<0 else [(-b+math.sqrt(disc))/(2*a),(-b-math.sqrt(disc))/(2*a)]
    return sorted(set(fit['origin']+fit['scale']*min(1.,max(0.,x)) for x in candidates if -1e-9<=x<=1+1e-9))


def curve(response, targets=BRACKETS, tolerance=TOLERANCE):
    """Fit global quadratic, then local quadratic windows if global fit is
    inadequate (e.g. clipping). Validate at withheld gain midpoints and at
    the inverted gain using the original nonlinear readout. Never extrapolate.
    """
    points=[(g,float(response(g))) for g in TRAIN]
    if not all(math.isfinite(y) and 0<=y<=100 for _,y in points):raise ValueError('CALIBRATION_RESPONSE')
    def fitted(data):
        f=quadratic_fit(data)
        validation=[((a[0]+b[0])/2,float(response((a[0]+b[0])/2))) for a,b in zip(data,data[1:])]
        f['trainMaxErrorPP']=max(abs(predict(f,g)-v) for g,v in data)
        f['holdout']=[dict(gain=g,measuredPP=v,predictedPP=predict(f,g),errorPP=predict(f,g)-v) for g,v in validation]
        f['holdoutMaxErrorPP']=max(abs(r['errorPP']) for r in f['holdout'])
        f['adequate']=max(f['trainMaxErrorPP'],f['holdoutMaxErrorPP'])<=tolerance
        return f
    global_fit=fitted(points)
    local=[fitted(points[i:i+3]) for i in range(len(points)-2)]
    results=[]
    measured=[*points,*[(r['gain'],r['measuredPP']) for r in global_fit['holdout']]]
    for t in sorted(set(targets)):
        if t==0 and points[0][1]==0:
            results.append(dict(status='PASS',targetPP=t,gain=0.,predictedPP=0.,observedPP=0.,errorPP=0.,fitKind='zero',fit=None))
            continue
        best=None
        for kind,fs in [('global',[global_fit]),('local',local)]:
            candidates=[]
            for f in fs:
                if not f['adequate']:continue
                for gain in roots(f,t):
                    observed=float(response(gain)); pred=predict(f,gain)
                    if abs(observed-t)<=tolerance:
                        candidates.append(dict(status='PASS',targetPP=t,gain=gain,predictedPP=pred,observedPP=observed,errorPP=observed-t,fitKind=kind,fit=f))
            if candidates:
                best=min(candidates,key=lambda r:r['gain']);break
        if best is None:
            nearest=min(measured,key=lambda p:abs(p[1]-t))
            best=dict(status='UNREACHED_IN_SWEEP' if t>max(v for _,v in measured)+tolerance else 'FIT_OR_INVERSE_UNVERIFIED',targetPP=t,gain=None,predictedPP=None,observedPP=None,errorPP=None,nearest=dict(gain=nearest[0],separationPP=nearest[1]))
        results.append(best)
    return dict(training=[dict(gain=g,separationPP=v) for g,v in points],globalFit=global_fit,localFits=local,targets=results,observedRangePP=[min(v for _,v in measured),max(v for _,v in measured)])


def sampled(run):
    return [dict(d,channels={k:{int(w):v for w,v in ws.items()} for k,ws in d['channels'].items()}) for d in run['decisions'] if d['sampled']]


def calibrate(run, settings, requested=None, composed=None, tolerance=TOLERANCE):
    from tools import nanojev_sc25b_temporal_smoke as S
    requested=requested or {}; composed=composed or {}; ds=sampled(run)
    S.A.need(len(ds)==3 and {d['phase'] for d in ds}==set(S.PHASES),'CALIBRATION_PHASE_COVERAGE')
    S.A.need(not(requested and composed),'CALIBRATION_MODE_CONFLICT')
    curves={}; targets={}; channel_gains={}; phase_gains={}
    def fit(key, observations, weights, explicit, kind):
        def response(gain):
            row=S.configured_row(36,gain,weights,'calibration')
            return statistics.mean(S.evaluate(d['case'],d['channels'],row,d['phase'])['aggregate']['separationPP'] for d in observations)
        f=curve(response,[*BRACKETS,*([explicit] if explicit is not None else [])],tolerance)
        f.update(contexts=[d['case']['id'] for d in observations],kind=kind,weights=weights)
        curves[key]=f
        if explicit is not None:
            r=next(r for r in f['targets'] if r['targetPP']==explicit)
            targets[key]=r
        return f
    for key in S.FACTORS[:5]:
        obs=[d for d in ds if d['phase']==key] if key in S.PHASES else ds
        weights=dict.fromkeys(S.FACTORS[:5],0.)|{key:settings[key]}
        fit(key,obs,weights,requested.get(key),'isolated-channel')
    for phase in S.PHASES:
        fit('composed-'+phase,[d for d in ds if d['phase']==phase],settings,composed.get(phase),'combined-active-channels')
    for k,r in targets.items():
        if r['status']=='PASS':
            if k.startswith('composed-'):phase_gains[k.removeprefix('composed-')]=r['gain']
            else:channel_gains[k]=r['gain']
    status='PASS' if all(r['status']=='PASS' for r in targets.values()) else 'FAIL'
    # In diagnostic mode unreachable reference targets are findings, not failed
    # smoke execution. Requested targets, by contrast, must verify before play.
    return dict(status=status,mode='channel' if requested else 'composed' if composed else 'diagnostic',tolerancePP=tolerance,metric='mean absolute plus/minus probability separation (pp)',referenceGain=20,contextCount=len(ds),calibrationScope='same-state precheck shadow readouts; no independent state validation',curves=curves,requested=targets,channelGains=channel_gains,phaseGains=phase_gains)


def observed(run, calibration, row):
    """Re-measure configured trajectory. Isolated targets are evaluated in
    isolation on its new states; combined targets use the actual selected row.
    Report drift, do not recalibrate retrospectively or conceal failed targets.
    """
    from tools import nanojev_sc25b_temporal_smoke as S
    ds=sampled(run); out={}
    for key,r in calibration['requested'].items():
        if key.startswith('composed-'):
            phase=key.removeprefix('composed-');obs=[d for d in ds if d['phase']==phase];selected=row
        else:
            obs=[d for d in ds if d['phase']==key] if key in S.PHASES else ds
            weights=dict.fromkeys(S.FACTORS[:5],0.)|{key:row[key]}
            selected=S.configured_row(36,r['gain'],weights,'isolated observed calibration')
        value=statistics.mean(S.evaluate(d['case'],d['channels'],selected,d['phase'])['aggregate']['separationPP'] for d in obs)
        error=value-r['targetPP'];out[key]=dict(targetPP=r['targetPP'],gain=r['gain'],predictedPP=r['predictedPP'],precheckObservedPP=r['observedPP'],observedPP=value,errorPP=error,status='PASS' if abs(error)<=calibration['tolerancePP'] else 'DRIFT',contexts=[d['case']['id'] for d in obs])
    return dict(status='PASS' if all(r['status']=='PASS' for r in out.values()) else 'DRIFT',targets=out,composed=[dict(phase=d['phase'],separationPP=S.evaluate(d['case'],d['channels'],row,d['phase'])['aggregate']['separationPP']) for d in ds])
