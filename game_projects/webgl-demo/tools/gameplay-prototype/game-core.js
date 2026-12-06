/* SC00: isolated design prototype. No production game or AI imports. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.SpaceCaptainPrototype = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const copy = x => JSON.parse(JSON.stringify(x));
  const routes = { origin: { crossroads: 2, harbor: 3 }, crossroads: { origin: 2, harbor: 1 }, harbor: { origin: 3, crossroads: 1 } };
  const names = { origin: 'Origin Station', crossroads: 'Crossroads', harbor: 'Harbor Station' };
  function start({ raiderRisk = 0.6, freighterResolve = 0.2 } = {}) {
    if (![raiderRisk, freighterResolve].every(x => Number.isFinite(x) && x >= 0)) throw new Error('invalid mock character parameters');
    return { schema: 'sc00.prototype.v1', turn: 0, player: { location: 'origin', fuel: 6, hull: 100, credits: 30, reputation: 0 },
      freighter: { location: 'crossroads', hull: 60, cargo: 20, resolve: freighterResolve, status: 'threatened', arrivalTurn: null },
      raider: { location: 'crossroads', risk: raiderRisk, cargo: 0, creditsReceived: 0, status: 'active' },
      knowledge: { distress: true, hailed: false, outcome: null }, contract: { escort: 'none', escortDue: null, settlement: 'none', dispatch: 'none' }, events: [] };
  }
  function emit(s, type, data = {}) { s.events.push({ id: s.events.length + 1, turn: s.turn, type, ...data }); }
  function decideRaider(obs) {
    // Deliberation mock: score only reachable options using supplied local observations.
    // No text transformer, no NanoJev checkpoint, no secret player objective.
    const raid = obs.cargo - obs.risk * obs.threat;
    const options = [{ id: 'raid', utility: raid }, { id: 'withdraw', utility: 0 }];
    if (obs.offer > 0) options.push({ id: 'accept', utility: obs.offer });
    return options.sort((a,b) => b.utility - a.utility || a.id.localeCompare(b.id))[0].id;
  }
  function settleThreat(s, status, mechanism) {
    s.freighter.status = status;
    s.freighter.arrivalTurn = s.turn + 1;
    s.raider.status = 'departed';
    s.raider.location = 'offscreen';
    if (s.player.location === 'crossroads') s.knowledge.outcome = status;
    emit(s, 'encounter-resolved', { status, mechanism, freighterHull: s.freighter.hull, cargo: s.freighter.cargo });
  }
  function resolveRaid(s, mechanism) {
    const f = s.freighter, r = s.raider;
    if (f.resolve >= 0.8) { f.hull -= 35; emit(s, 'freighter-resistance', { hull: f.hull }); }
    else emit(s, 'freighter-surrender', { cargo: f.cargo });
    r.cargo += f.cargo; f.cargo = 0;
    settleThreat(s, 'raided', mechanism);
  }
  function tick(s, policy) {
    // World progression is driven by elapsed turns, never solely by player proximity.
    if (s.freighter.status === 'threatened' && s.turn >= 4) {
      const decision = policy({ cargo: s.freighter.cargo, risk: s.raider.risk, threat: 2, offer: 0 });
      emit(s, 'raider-decision', { decision, context: 'offscreen-deadline' });
      if (decision === 'withdraw') settleThreat(s, 'safe', 'offscreen-withdrawal');
      else if (decision === 'raid') resolveRaid(s, 'offscreen-deadline');
      else throw new Error('invalid offscreen raider decision: ' + decision);
    }
    if (s.contract.escort === 'accepted' && s.turn >= s.contract.escortDue) {
      s.contract.escort = 'broken'; s.contract.escortDue = null; s.player.reputation -= 1; s.freighter.arrivalTurn = s.turn + 1;
      emit(s, 'escort-commitment', { status: 'broken', reason: 'deadline' });
    }
    if (s.freighter.arrivalTurn !== null && s.turn >= s.freighter.arrivalTurn && s.freighter.location !== 'harbor') {
      s.freighter.location = 'harbor'; emit(s, 'freighter-arrived', { status: s.freighter.status });
      if (s.player.location === 'harbor') s.knowledge.outcome = s.freighter.status;
    }
    if (s.player.location === 'crossroads' && s.freighter.status === 'threatened') s.knowledge.distress = true;
    if (s.player.location === 'harbor' && s.freighter.location === 'harbor') s.knowledge.outcome = s.freighter.status;
  }
  function actions(s) {
    const p = s.player, f = s.freighter, c = s.contract, a = [];
    const add = (id, label) => a.push({ id, label });
    for (const [dest, cost] of Object.entries(routes[p.location])) if (p.fuel >= cost) add('jump:' + dest, `Travel to ${names[dest]} (${cost} fuel)`);
    add('wait', 'Wait one turn');
    if (p.location === 'crossroads' && f.status === 'threatened') {
      if (!s.knowledge.hailed) add('hail', 'Hail the freighter and raider');
      if (p.credits >= 5) add('offer:5', 'Offer 5 credits to leave the freighter alone');
      if (p.credits >= 18) add('offer:18', 'Offer 18 credits to leave the freighter alone');
      if (p.hull > 25) add('defend', 'Interpose your ship and threaten to fight');
    }
    if (p.location === 'crossroads' && f.status === 'safe' && f.location === 'crossroads' && c.escort === 'none') add('escort', 'Promise to escort the freighter to Harbor');
    if (p.location === 'origin' || p.location === 'harbor') {
      if (p.fuel < 8 && p.credits >= 2) add('refuel', 'Buy up to 3 fuel (2 credits/unit)');
      if (p.hull < 100 && p.credits >= 1) add('repair', 'Repair up to 20 hull (1 credit/point)');
    }
    if (p.location === 'harbor' && f.location === 'harbor' && c.settlement === 'none') add('debrief', 'Speak with the freighter captain and port officials');
    if (p.location === 'harbor' && c.settlement === 'done' && c.dispatch === 'none') add('accept-dispatch', 'Accept a paid dispatch to Origin');
    if (p.location === 'origin' && c.dispatch === 'accepted') add('deliver-dispatch', 'Deliver the dispatch and receive 12 credits');
    return a;
  }
  function step(before, id, policy = decideRaider) {
    if (!actions(before).some(a => a.id === id)) throw new Error('illegal player action: ' + id);
    const s = copy(before), p = s.player, f = s.freighter, c = s.contract;
    s.turn += 1;
    emit(s, 'player-action', { action: id });
    if (id.startsWith('jump:')) {
      const dest = id.slice(5), from = p.location, cost = routes[from][dest];
      p.fuel -= cost; p.location = dest; emit(s, 'travel', { from, dest, fuelCost: cost });
      if (c.escort === 'accepted') {
        c.escort = dest === 'harbor' ? 'fulfilled' : 'broken';
        c.escortDue = null; f.arrivalTurn = c.escort === 'fulfilled' ? s.turn : s.turn + 1;
        if (c.escort === 'broken') p.reputation -= 1;
        emit(s, 'escort-commitment', { status: c.escort });
      }
    } else if (id === 'hail') {
      s.knowledge.hailed = true; emit(s, 'communication', { message: 'Freighter: hull damaged. Raider: cargo or compensation, not a fight.' });
    } else if (id.startsWith('offer:') || id === 'defend') {
      const offer = id.startsWith('offer:') ? Number(id.slice(6)) : 0;
      const threat = id === 'defend' ? p.hull / 5 : 4;
      const d = policy({ cargo: f.cargo, risk: s.raider.risk, threat, offer });
      emit(s, 'raider-decision', { decision: d, context: id });
      if (d === 'accept' && offer > 0) {
        p.credits -= offer; s.raider.creditsReceived += offer; settleThreat(s, 'safe', 'negotiation');
      } else if (d === 'withdraw') {
        settleThreat(s, 'safe', 'deterrence');
      } else if (d === 'raid' && id === 'defend') {
        p.hull -= 25; f.hull -= 10; emit(s, 'combat', { playerDamage: 25, freighterDamage: 10 });
        settleThreat(s, 'safe', 'combat');
      } else if (d === 'raid') {
        emit(s, 'offer-refused', { offer });
      } else throw new Error('invalid raider decision: ' + d);
    } else if (id === 'escort') {
      c.escort = 'accepted'; c.escortDue = s.turn + 2; f.arrivalTurn = null; emit(s, 'escort-commitment', { status: 'accepted' });
    } else if (id === 'refuel') {
      const n = Math.min(3, 8 - p.fuel, Math.floor(p.credits / 2)); p.fuel += n; p.credits -= n * 2; emit(s, 'purchase', { fuel: n, cost: n * 2 });
    } else if (id === 'repair') {
      const n = Math.min(20, 100 - p.hull, p.credits); p.hull += n; p.credits -= n; emit(s, 'repair', { hull: n, cost: n });
    } else if (id === 'debrief') {
      c.settlement = 'done'; s.knowledge.outcome = f.status;
      // Payment for actual intervention, not mere survival of the NPC.
      const helped = s.events.some(e => e.type === 'encounter-resolved' && ['negotiation','deterrence','combat'].includes(e.mechanism));
      const reward = helped ? 16 + (c.escort === 'fulfilled' ? 6 : 0) : 0;
      p.credits += reward; if (helped) p.reputation += 2;
      emit(s, 'debrief', { status: f.status, reward, helped });
    } else if (id === 'accept-dispatch') {
      c.dispatch = 'accepted'; emit(s, 'new-objective', { destination: 'origin', objective: 'deliver dispatch' });
    } else if (id === 'deliver-dispatch') {
      c.dispatch = 'delivered'; p.credits += 12; p.reputation += 1; emit(s, 'dispatch-delivered', { reward: 12 });
    }
    tick(s, policy);
    return s;
  }
  function observe(s) {
    const p = s.player, here = p.location === 'crossroads', f = s.freighter;
    let brief = s.turn === 0 ? 'Distress relay: a freighter at Crossroads reports a raider. Harbor Station offers fuel and repairs. Choose where to go.' : 'Choose a destination. Your ship is ready.';
    if (here && f.status === 'threatened') brief = 'Distress signal: a damaged freighter is threatened by a raider. Act before the encounter resolves.';
    if (here && s.knowledge.hailed && f.status === 'threatened') brief += ' The raider indicates it seeks cargo or compensation.';
    if (here && s.knowledge.outcome) brief = 'The local encounter is resolved: freighter ' + s.knowledge.outcome + '.';
    if (p.location === 'harbor') brief = s.knowledge.outcome ? 'Port report: freighter ' + s.knowledge.outcome + '. Speak to the captain for a debrief.' : 'Port facilities are available. No confirmed encounter report yet.';
    if (s.contract.dispatch === 'accepted') brief += ' Active objective: deliver the dispatch to Origin.';
    if (s.contract.dispatch === 'delivered') brief += ' Dispatch complete. You may continue travelling.';
    // Do not surface omniscient event trace or hidden captain parameters to player UI.
    // Contact summaries are local observations, not access to private NPC state.
    const contacts = [];
    if (p.location === 'origin' || p.location === 'harbor') contacts.push({ id: 'station', kind: 'station', label: names[p.location], status: 'Port services' });
    if (f.location === p.location) contacts.push({ id: 'freighter', kind: 'freighter', label: 'Freighter', status: f.status, hull: f.hull });
    if (s.raider.location === p.location && s.raider.status === 'active') contacts.push({ id: 'raider', kind: 'raider', label: 'Raider', status: 'Threatening freighter' });
    return { turn: s.turn, location: names[p.location], ship: copy(p), brief, knowledge: copy(s.knowledge), contract: copy(s.contract), contacts, actions: actions(s) };
  }
  function save(s) { return JSON.stringify(s); }
  function load(serialized) {
    const s = JSON.parse(serialized);
    if (!s || s.schema !== 'sc00.prototype.v1' || !s.player || !routes[s.player.location] || !s.freighter || !s.raider || !s.knowledge || !s.contract || !Array.isArray(s.events) || !Number.isInteger(s.turn) || s.turn < 0 || !['fuel','hull','credits','reputation'].every(k => Number.isFinite(s.player[k]))) throw new Error('invalid prototype save');
    return s;
  }
  return { start, actions, step, observe, save, load, decideRaider };
});
