"""SC25B read-only replay companion, generated from native replay receipts.
No game-law reimplementation and no inference in the browser.
"""
from __future__ import annotations
import json
import statistics
from pathlib import Path
from tools import nanojev_sc25b_temporal_smoke as S


def bracket_readouts(case, config):
    p=case['mathProbabilityX'];out=[]
    for gain in sorted(set((1,20,*S.GAINS,config['gain']))):
        samples=[S.D.readout(p,r['margins'],gain) for r in config['samples']]
        arms={a:S.D.bounded_signal(p,statistics.mean(r[a]['signal'] for r in samples)) for a in S.ARMS}
        out.append(dict(gain=gain,separationPP=S.D.contrast(arms)['separationPP'],probabilityX={a:arms[a]['probabilityX'] for a in S.ARMS},clipped=[a for a,v in arms.items() if abs(v['requestedShift']-v['appliedShift'])>1e-12]))
    return out


def read_actions(path):
    rows=[];round_no=1
    for step,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1):
        r=json.loads(line)
        if r['kind']=='tick':
            rows.append(dict(step=step,round=round_no,kind='tick',capitalHeld=r['capitalHeld'],stateHash=r['summary']['stateHash']));round_no+=1
        else:
            detail=r.get('detail') or {};extra=detail.get('experimental') or {}
            rows.append(dict(step=step,round=round_no,kind='action',actor=r['actor'],key=r['key'],mathWinner=detail.get('mathWinner'),sampled=extra.get('sampled',False),capitalHeld=r['capitalHeld'],mathScoreDeficit=extra.get('mathScoreDeficit')))
    S.A.need(len(rows)==57 and round_no==4,'REPLAY_RECEIPT_COUNT')
    return rows


def payload(root,report):
    base=report['math'];data=dict(status=report['status'],design=[*report['plan']['design'],*report['plan'].get('supplemental',[])],settings=report['plan'].get('settings'),precheck=report.get('precheck'),inverseCalibration=report.get('inverseCalibration'),calibrationObserved=report.get('calibrationObserved'),phaseRouting=report['plan']['phaseRouting'],horizonRouting=report['plan']['horizonRouting'],math=base['ticks'],mathActions=read_actions(root/'math/records.jsonl'),runs=[])
    for run in report['runs']:
        decisions=[]
        for d in run['decisions']:
            if not d['sampled']:continue
            configs=[]
            for config in d['configurations']:
                configs.append(dict(config,brackets=bracket_readouts(d['case'],config)))
            decisions.append(dict(d,configurations=configs))
        data['runs'].append(dict(name=run['name'],row=run['row'],ticks=run['game']['ticks'],actions=read_actions(root/run['replay']),decisions=decisions,outcomeDeltas=run['outcomeDeltas'],modelCalls=run['modelCalls']))
    return data


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SC25B replay evidence</title>
<style>
:root{color-scheme:dark;background:#101925;color:#e6edf5;font:15px system-ui}body{margin:24px auto;max-width:1160px;padding:0 18px}h1{font-size:26px}h2{font-size:18px;margin:0 0 14px}h3{font-size:15px}p{line-height:1.5}.muted{color:#aebdcd}.panel{background:#172333;border:1px solid #34465c;border-radius:8px;padding:18px;margin:16px 0}.controls{display:flex;gap:18px;flex-wrap:wrap}label{display:flex;flex-direction:column;gap:5px}select{background:#0e1928;border:1px solid #55667a;border-radius:5px;padding:8px;color:inherit}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:7px 8px;text-align:left;border-bottom:1px solid #324155}th{color:#bfcbd8}td.num,th.num{text-align:right}.barrow{display:grid;grid-template-columns:125px 1fr 95px;align-items:center;gap:10px;margin:9px 0}.track{height:16px;background:#2c3a49;border-radius:4px;overflow:hidden}.fill{height:100%;background:#789fc3}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}.grid .panel{margin:0}.scroll{overflow:auto;max-height:440px}tr.selected{background:#304865}button{padding:8px;background:#263b50;color:inherit;border:1px solid #55667a;border-radius:5px}code{overflow-wrap:anywhere}small{color:#aebdcd} @media(max-width:550px){.barrow{grid-template-columns:90px 1fr 65px}body{margin:12px auto}td,th{padding:5px}}
</style></head><body><h1>Space Captain · SC25B replay</h1><p class="muted" id="status"></p><p>Native action and tick receipts; experimental phase routing and forecast channels. One sampled comparison per phase. The L32 and supplemental configurations are same-state counterfactuals unless separately executed. The 20× precheck is a separate disposable trajectory, not a production-game admission.</p>
<section class="panel"><h2>Game settings and 20× precheck</h2><p id="precheck"></p><div id="settings"></div></section><section class="panel"><h2>Inverse quadratic calibration</h2><p id="calibrationStatus" class="muted"></p><div id="calibration" class="scroll"></div><h3>Configured trajectory — measured influence</h3><div id="calibrationObserved" class="scroll"></div></section><div class="panel controls"><label>Recorded trajectory<select id="run"></select></label><label>Round / phase<select id="round"><option value="0">1 · Beginning</option><option value="1">2 · Middle</option><option value="2">3 · Endgame</option></select></label><label>Counterfactual configuration<select id="config"></select></label></div>
<div class="grid"><section class="panel"><h2>Amplification readout</h2><p id="sample" class="muted"></p><div id="bars"></div><p id="integral"></p><p id="winner"></p></section><section class="panel"><h2>Strategic outcomes</h2><p class="muted">Subject civilization, actual round endpoint versus matched mathematics.</p><div id="metrics" class="scroll"></div></section></div>
<section class="panel"><h2>Five-scale local response</h2><p class="muted">Raw margins before gain and clipping, then amplified probabilities.</p><div id="scales" class="scroll"></div></section>
<section class="panel"><h2>Orthogonal array · same-state readout</h2><div id="matrix" class="scroll"></div></section>
<section class="panel"><h2>Native action replay</h2><p class="muted">All actions in the selected round, including unmodified opponents. Counterfactual row selection never alters this log.</p><div id="actions" class="scroll"></div></section>
<script id="evidence" type="application/json">__DATA__</script><script>
'use strict';const d=JSON.parse(document.getElementById('evidence').textContent);const $=id=>document.getElementById(id);const num=(x,n=3)=>Number.isFinite(x)?x.toFixed(n):'—';const keys=['beginning','middle','endgame','short','long'];
function el(tag,t){const x=document.createElement(tag);if(t!==undefined)x.textContent=t;return x}function clear(id){$(id).replaceChildren()}function option(parent,value,label){const o=el('option',label);o.value=value;parent.append(o)}
function table(id,headers,rows,selected=-1){clear(id);const t=el('table'),head=el('thead'),tr=el('tr');headers.forEach(v=>tr.append(el('th',v)));head.append(tr);t.append(head);const b=el('tbody');rows.forEach((r,i)=>{const row=el('tr');if(i===selected)row.className='selected';r.forEach(v=>row.append(el('td',v)));b.append(row)});t.append(b);$(id).append(t)}
$('status').textContent=d.status+' · '+d.phaseRouting+' · '+d.horizonRouting;
$('precheck').textContent=d.precheck?'20× precheck: '+d.precheck.status+' · configured game gain: '+d.settings.gain+'×':'Precheck not present in this receipt.';
const q=d.inverseCalibration; $('calibrationStatus').textContent=q? q.status+' · '+q.mode+' · '+q.contextCount+' distinct precheck contexts · tolerance '+q.tolerancePP+' pp. Isolated channel targets are not combined-game targets.':'No calibration receipt.';
if(q)table('calibration',['Channel / composition','Target pp','Gain','Predicted pp','Precheck pp','Error pp','Fit / status'],Object.entries(q.curves).flatMap(([k,f])=>f.targets.map(t=>[k,num(t.targetPP,1),num(t.gain,2),num(t.predictedPP,2),num(t.observedPP,2),num(t.errorPP,2),t.status+(t.fitKind?' · '+t.fitKind:'')])));
const obs=d.calibrationObserved;if(obs)table('calibrationObserved',['Target','Requested pp','Predicted pp','Observed pp','Error pp','Status'],[...Object.entries(obs.targets).map(([k,r])=>[k,num(r.targetPP,2),num(r.predictedPP,2),num(r.observedPP,2),num(r.errorPP,2),r.status]),...obs.composed.map(r=>['composed-'+r.phase,'—','—',num(r.separationPP,2),'—','actual combined'])]);
if(d.settings)table('settings',['Dial','Strength'],keys.map(k=>[k,num(d.settings.dials[k],2)+'×']));
option($('run'),'math','Math baseline');d.runs.forEach(r=>option($('run'),r.name,r.name+(r.row?' · '+r.row.gain+'×':' · neutral')));d.design.forEach(r=>option($('config'),r.id,(r.label||'Row '+r.id)+' · '+r.gain+'× · '+keys.filter(k=>r[k]).map(k=>k+' '+Number(r[k])+'×').join(', ')));if(d.runs.length){$('run').value=d.runs[d.runs.length-1].name;$('config').value=d.runs[d.runs.length-1].row?.id||16;}
function render(){const i=Number($('round').value),rid=Number($('config').value),run=d.runs.find(r=>r.name===$('run').value),b=d.math[i].totals[0],t=run?run.ticks[i].totals[0]:b,decision=run?.decisions.find(x=>x.round===i+1),config=decision?.configurations.find(x=>x.row===rid);table('metrics',['Capability','Math','Actual','Δ'],['fleet','population','territory','effectiveCapacity','technology','credits','inventory','legitimacy','unrest','damage','loyalty','activeRoutes','pacts'].map(k=>[k,num(b[k],2),num(t[k],2),num(t[k]-b[k],2)]));clear('bars');$('sample').textContent=decision?decision.case.role+' · '+decision.case.x+' versus '+decision.case.y:'No neural observations on the pure mathematical trajectory.';$('integral').textContent='';$('winner').textContent='';
if(config){config.brackets.forEach(v=>{const row=el('div');row.className='barrow';row.append(el('span',v.gain+'×'+(v.gain===1?' native':'')));const track=el('div');track.className='track';const fill=el('div');fill.className='fill';fill.style.width=Math.max(0,Math.min(100,v.separationPP))+'%';track.append(fill);row.append(track,el('span',num(v.separationPP,2)+' pp'));$('bars').append(row)});$('integral').textContent='Scalar reference sweep above; actual effective gains: '+Object.entries(config.channelGains||{}).map(([k,v])=>k+' '+num(v,2)+'×').join(', ')+' · actual separation '+num(config.aggregate.separationPP,2)+' pp. Local raw integral: plus '+num(config.integral.plus,5)+' / minus '+num(config.integral.minus,5)+' · active: '+(config.active.join(', ')||'none');$('winner').textContent='Mathematical index '+decision.incumbent+' · actual index '+decision.appliedWinner+' · row '+rid+' hypothetical index '+config.winner+' · actual score deficit '+num(decision.mathScoreDeficit,6);table('scales',['W','Neutral','Plus','Minus','P(X) +','P(X) −','Separation pp'],config.samples.map(s=>[s.W+'%',num(s.margins.neutral,5),num(s.margins.plus,5),num(s.margins.minus,5),num(s.amplified.plus.probabilityX,4),num(s.amplified.minus.probabilityX,4),num(s.separationPP,2)]));}
else{clear('scales');$('scales').textContent='No sampled comparison.';}table('matrix',['Row','Begin','Middle','End','Short','Long','Gain','Separation pp','Hyp. winner','Clipped'],d.design.map(r=>{const c=decision?.configurations.find(x=>x.row===r.id);return [r.id,...keys.map(k=>r[k]?Number(r[k])+'×':'—'),r.gain+'×',c?num(c.aggregate.separationPP,2):'—',c?c.winner:'—',c?c.clippedArms.join(', '):'—']}),rid-1);table('actions',['Step','Actor','Executed','Mathematical','Sampled','Capital held'],(run?run.actions:d.mathActions).filter(x=>x.round===i+1).map(x=>[x.step,x.kind==='tick'?'Tick':x.actor,x.key||x.stateHash,x.mathWinner||'—',x.sampled?'Yes':'—',x.capitalHeld?'Yes':'No']));}
$('run').addEventListener('change',()=>{const r=d.runs.find(x=>x.name===$('run').value);if(r?.row)$('config').value=r.row.id;render()});$('round').addEventListener('change',render);$('config').addEventListener('change',render);render();
</script></body></html>'''


def publish(root,report):
    root=Path(root);data=payload(root,report)
    encoded=json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    target=root/'replay.html';temp=target.with_suffix('.html.tmp');temp.write_text(HTML.replace('__DATA__',encoded),encoding='utf-8');temp.replace(target)
    return target


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args();print(publish(a.root,json.loads((a.root/'report.json').read_text(encoding='utf-8'))))

if __name__=='__main__':main()
