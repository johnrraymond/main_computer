'use strict';
const fs = require('node:fs');
const path = require('node:path');
const g = require('./game-core.js');
const view = require('./view.js');
const root = path.resolve(__dirname, '../../../..');
const stamp = new Date().toISOString().replace(/[:.]/g, '-');
const reportDir = path.join(root, 'runtime', 'reports', 'space-captain-gameplay-prototype', stamp + '-' + process.pid);
fs.mkdirSync(reportDir, { recursive: true });
const reportPath = path.join(reportDir, 'report.json');
const report = { schema: 'sc00.gameplay-smoke.v1', scope: 'MOCK_ONLY', productionIntegration: 'NOT_TESTED', nanojev: 'NOT_TESTED', humanPlayability: 'NOT_TESTED', cases: [], status: 'RUNNING' };
function persist() { fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n'); }
function check(name, actual, expected) {
  const pass = JSON.stringify(actual) === JSON.stringify(expected);
  if (!pass) throw new Error(`${name}: expected=${JSON.stringify(expected)} observed=${JSON.stringify(actual)}`);
  return { name, expected, observed: actual };
}
function run(name, init, fn) {
  let s = init(), trace = [], checks = [];
  const act = id => {
    const before = s, snapshot = g.save(s);
    s = g.step(s, id);
    trace.push({ action: id, player: s.player, contract: s.contract, newEvents: s.events.slice(before.events.length) });
    eq('input state unchanged: ' + id, g.save(before) === snapshot, true);
    eq('one elapsed turn: ' + id, s.turn, before.turn + 1);
    eq('nonnegative ship resources: ' + id, [s.player.fuel, s.player.credits, s.player.hull].every(v=>v>=0), true);
    eq('cargo conservation: ' + id, s.freighter.cargo + s.raider.cargo, 20);
    return s;
  };
  const eq = (label, actual, expected) => checks.push(check(label, actual, expected));
  try {
    fn({ act, eq, get: () => s, reload: () => { s = g.load(g.save(s)); } });
    report.cases.push({ name, status:'PASS', checks, trace, finalState:s });
    console.log(`SC00 PASS ${name} checks=${checks.length} turns=${s.turn} hull=${s.player.hull} credits=${s.player.credits} outcome=${s.freighter.status}`);
  } catch (e) {
    report.cases.push({ name, status:'FAIL', checks, trace, state:s, error: e.stack });
    console.error(`SC00 FAIL ${name}\n${e.stack}\nSTATE ${JSON.stringify(s)}\nREPORT ${reportPath}`);
  }
  persist();
}
function finish({ act, eq, get, reload }) {
  act('debrief');
  const before = g.save(get()); reload(); eq('save/reload exact state', g.save(get()), before);
  eq('settlement cannot be repeated', g.actions(get()).some(a=>a.id==='debrief'), false);
  act('accept-dispatch'); eq('follow-up objective is visible', g.observe(get()).contract.dispatch, 'accepted');
  if (get().player.fuel < 3) act('refuel');
  act('jump:origin'); act('deliver-dispatch');
  eq('campaign continued', get().contract.dispatch, 'delivered');
  eq('dispatch cannot be farmed', g.actions(get()).some(a=>a.id==='deliver-dispatch'), false);
}
console.log('SC00 MOCK-ONLY gameplay assembly smoke');
console.log(`SC00 REPORT ${reportPath}`);
persist();
run('negotiation-escort-followup', () => g.start(), ctx => {
  const { act, eq, get } = ctx;
  act('jump:crossroads'); eq('distress observable', g.observe(get()).knowledge.distress, true);
  act('hail'); act('offer:18'); eq('negotiation outcome', get().freighter.status,'safe');
  eq('offer actually paid', [get().player.credits,get().raider.creditsReceived],[12,18]);
  act('escort'); act('jump:harbor'); eq('escort fulfilled', get().contract.escort,'fulfilled');
  eq('freighter reached harbor', get().freighter.location, 'harbor'); finish(ctx);
  eq('negotiation costs and rewards', get().player.credits, 46);
  eq('no combat damage', get().player.hull,100);
});
run('fight-damage-repair-followup', () => g.start(), ctx => {
  const { act, eq, get } = ctx;
  act('jump:crossroads'); act('defend'); eq('fight damages ship',get().player.hull,75);
  eq('freighter damage',get().freighter.hull,50); act('jump:harbor');
  act('repair'); eq('repair consumes resources',[get().player.hull,get().player.credits],[95,10]);
  finish(ctx);
  eq('combat and repair affect later state',get().player.hull,95);
  eq('combat costs and rewards',get().player.credits,38);
});
run('ignore-offscreen-and-followup', () => g.start(), ctx => {
  const { act, eq, get } = ctx;
  act('jump:harbor'); act('wait'); act('wait'); act('wait');
  eq('raider acts without player',get().freighter.status,'raided');
  eq('cargo transferred', [get().freighter.cargo,get().raider.cargo],[0,20]);
  eq('unobserved outcome not magically known',g.observe(get()).knowledge.outcome,null);
  act('wait'); eq('report arrives at port',g.observe(get()).knowledge.outcome,'raided');
  finish(ctx); eq('no rescue reward for ignoring',get().player.credits,42);
});
run('counterfactual-character-risk', () => g.start({raiderRisk:2}), ({act,eq,get}) => {
  act('jump:crossroads'); act('defend');
  eq('same intervention different opponent choice',get().events.find(e=>e.type==='raider-decision').decision,'withdraw');
  eq('deterrence avoids combat damage',get().player.hull,100);
});
run('refusal-and-broken-promise', () => g.start(), ({act,eq,get}) => {
  act('jump:crossroads'); act('offer:5'); eq('rejected offer not charged',get().player.credits,30);
  eq('rejected offer leaves threat unresolved',get().freighter.status,'threatened');
  act('offer:18'); act('escort'); act('jump:origin');
  eq('betrayal persists',get().contract.escort,'broken'); eq('betrayal costs reputation',get().player.reputation,-1);
  act('wait'); eq('freighter continues independently',get().freighter.location,'harbor');
});
run('commitment-deadline-and-replay', () => g.start(), ({act,eq,get,reload}) => {
  act('jump:crossroads'); act('offer:18'); act('escort'); act('wait'); act('wait');
  eq('expired promise',get().contract.escort,'broken');
  const before = g.save(get()); reload(); eq('broken promise survives reload',g.save(get()),before);
  act('wait'); eq('freighter reaches port without escort',get().freighter.location,'harbor');
  const actions=['jump:crossroads','offer:18','escort','wait','wait','wait'];
  eq('deterministic replay',g.save(actions.reduce((s,a)=>g.step(s,a),g.start())),g.save(get()));
});
run('authority-and-knowledge-boundaries', () => g.start(), ({act,eq,get}) => {
  const before = g.save(get()); let rejected = false;
  try { g.step(get(),'deliver-dispatch'); } catch(e) { rejected = /illegal player action/.test(e.message); }
  eq('illegal action refused',rejected,true); eq('rejection has no mutation',g.save(get()),before);
  eq('UI has no hidden NPC parameters or event trace',['raiderRisk','freighterResolve','events','raider','freighter'].some(k=>Object.hasOwn(g.observe(get()),k)),false);
  const old = get(), original = g.save(old); act('jump:crossroads'); eq('prior snapshot immutable',g.save(old),original);
  let blocked=false; try { g.step(get(),'offer:18',()=> 'invented-action'); } catch(e) { blocked = /invalid raider decision/.test(e.message); }
  eq('provider cannot invent actions',blocked,true);
});
run('visual-projection-and-knowledge', () => g.start(), ({act,eq,get,reload}) => {
  const project = () => view.project(g.observe(get()));
  const contacts = () => project().contacts.map(c=>c.id);
  eq('only local station shown at origin',contacts(),['station']);
  eq('map includes every route with cost',project().links.map(l=>l.fuel),[2,1,3]);
  eq('current system',project().systems.filter(x=>x.current).map(x=>x.id),['origin']);
  eq('distress relay shown',project().systems.find(x=>x.id==='crossroads').distress,true);
  act('jump:crossroads'); eq('both local ships visible',contacts(),['freighter','raider']);
  eq('private risk not in contact',project().contacts.some(c=>Object.hasOwn(c,'risk')||Object.hasOwn(c,'resolve')),false);
  act('defend'); eq('departed raider no longer visible',contacts(),['freighter']);
  eq('displayed hull reflects combat',project().ship.hull,75);
  eq('freighter damage visible',project().contacts[0].hull,50);
  eq('distress resolved on chart',project().systems.find(x=>x.id==='crossroads').distress,false);
  act('escort');eq('escort objective shown',project().objective,'Escort freighter to Harbor');
  const before=project();reload();eq('reload preserves projection',project(),before);
  act('jump:harbor');eq('station and freighter visible',contacts(),['station','freighter']);
  eq('arrival shown on chart',project().systems.filter(x=>x.current).map(x=>x.id),['harbor']);
  const world=g.save(get());project();eq('projection is read-only',g.save(get()),world);
});
run('visual-offscreen-isolation', () => g.start(), ({act,eq,get}) => {
  act('wait');act('wait');act('wait');act('wait');
  const v=view.project(g.observe(get()));
  eq('offscreen outcome not yet known',g.observe(get()).knowledge.outcome,null);
  eq('only local contacts',v.contacts.map(c=>c.id),['station']);
  eq('unconfirmed distress marker remains',v.systems.find(s=>s.id==='crossroads').distress,true);
  act('jump:harbor');eq('confirmed outcome clears distress',view.project(g.observe(get())).systems.find(s=>s.id==='crossroads').distress,false);
});
report.status = report.cases.every(c=>c.status==='PASS') ? 'PASS' : 'FAIL';
report.passed=report.cases.filter(c=>c.status==='PASS').length;
report.failed=report.cases.length-report.passed;
persist();
console.log(`SC00 ${report.status} ${report.passed}/${report.cases.length} — mock only; production integration, AI17, human playtesting not tested\nSC00 REPORT ${reportPath}`);
process.exitCode=report.status==='PASS'?0:1;
