"""Read complete SC17L reports; verify declared scope and summarize actual outcomes."""
import collections, hashlib, json, sys
from pathlib import Path
P=Path(sys.argv[1]); read=lambda p:[json.loads(l) for l in p.read_text().splitlines() if l]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
replays={r['name']:r for r in read(P/'replay.jsonl')}; counts=collections.Counter(); campaigns={}
for f in sorted(P.glob('*/report.json')):
 d=json.loads(f.read_text()); name=f.parent.name; replay=replays[name]; rows=read(f.parent/'records.jsonl'); a=[r for r in rows if r['kind']=='action'];ticks=[r for r in rows if r['kind']=='tick']; assert d['status']=='PASS' and len(a)==144 and len(ticks)==8 and d['replayTransitions']==replay['replays']==152
 subject=[r for r in a if r['actor']//6==0];dec=[r for r in subject if r.get('detail')];sec=[r for r in dec if r['detail'].get('security')];noms=[r for r in dec if r['detail']['recon']]; c=collections.Counter(campaigns=1,orders=len(a),ticks=len(ticks),replayTransitions=152,subjectOrders=len(subject),fullPlannerDecisions=len(dec),securityDecisions=len(sec),economicReplays=replay['economic'],reconNominations=len(noms),reconSelected=sum(any(r['key']==f"recon:{z['source']}:-1::" for z in r['detail']['recon']) for r in noms),changedFromOrdinary=sum(r['key']!=r['detail']['ordinary'] for r in dec))
 for r in sec:
  dd=r['detail'];e=dd['security'];best=min((z['jointLoss'],z['losses']) for z in e['rows']);allowed={z['i'] for z in e['rows'] if (z['jointLoss'],z['losses'])==best};sel=next(z for z in e['rows'] if z['key']==r['key']);assert allowed==set(dd['securityEligible']) and sel['i'] in dd['tierDominance'] and set(dd['tierDominance'])<=allowed
  c.update(securityForecastOrders=e['stats']['orders'],securityForecastTicks=e['stats']['ticks'],jointUnresolved=sel['jointLoss'],independentUnresolved=int(sel['losses']>0),reinstatedTierFinalists=len(set(dd['tierDominance'])-set(dd['eligible'])))
 counts.update(c);campaigns[name]={'config':d['config'],'final':d['final']['totals'][0],'capitalHeldFinal':d['capitalHeld'],'capitalContinuouslyHeld':not replay['events'],'capitalEvents':replay['events'],'ticksWithoutCapital':replay['ticksWithout'],'wallSeconds':d['wallSeconds'],'globalShortages':replay['turns'][-1]['shortages'],'globalAttrition':replay['turns'][-1]['attrition'],'counts':dict(c),'trajectory':replay['turns']}
assert len(campaigns)==6
coal=read(P/'coalition.jsonl'); assert len(coal)==6
for r in coal:
 w,b=r['rows'];assert all(x['safe'] for x in w['separate']) and not w['joint']['safe'] and b['joint']['safe'] and not w['actual'][-1]['held'] and b['actual'][-1]['held']
 counts['coalitionForecastOrders']+=sum(x['stats']['orders'] for x in r['rows']);counts['coalitionForecastTicks']+=sum(x['stats']['ticks'] for x in r['rows'])
checks=json.loads((P/'planner_results.json').read_text());assert len(checks)==6 and all(x['selected']==f"recruit:5:-1::" and x['selectedRow']['jointLoss']==0 for x in checks)
counts.update(coalitionFixtures=len(coal),coalitionFullPlannerChecks=len(checks),coalitionPlannerOverrides=sum(x['selected']!=x['ordinary'] for x in checks))
lab=Path(__file__).resolve().parents[2]/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
expected={'lab.js':'8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741','policy.js':'324b73128bbc74f0c1041e7cf6a1482190e1d0d850893a6e369e8f8ee799aca2','planning.js':'c9f23adf758b319a933605c0fa244410501553a58d3fc5d98575448e70c59128','foundry/competitive_authority.js':'393299e7cce81655f97f1baae221b662f19c5c78041d1374b3073e29247f3ace'}
actual={k:sha(lab/k) for k in expected};assert expected==actual
summary={'schema':'sc17l.qualification.v1','status':'BOUNDED_QUALIFICATION_PASS_PRODUCTION_ADMISSION_WITHHELD','counts':dict(counts),'campaigns':campaigns,'coalition':coal,'plannerChecks':checks,'nativeFingerprints':actual,'neuralCalls':0,'productionDefaultChanged':False,'limitations':['One new seed per campaign environment, 8 turns. Controlled scripted opponents.','Independent staging and coalition direct attacks/raids/breaches until next friendly military activation; nonmilitary actors other than rival rulers wait. No joint staging or general strategic guarantees.','Unobserved 12-unit prior, stale verified report +2 per turn, technology 3 for adjacent rivals; not calibrated bounds.','Recon nomination not selected; no decision authority justified. Intent and economic intelligence advisory.','No final production integration, sustained economic security unresolved; preserve original default and historical replay authority.']}
(P/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(counts,indent=2))
