'use strict';
// Opt-in acceptance law. Only the focal ship is exposed to boarding.
const assert = require('node:assert/strict');
const pack = 'pack.opening-shuttle.elite-boarders';
const outcomes = {cleared: 0, overrun: 56, expired: 136};

function enable(s, polity) {
  const c = s.origins.captains[polity];
  assert(c && c.polity === polity, 'INVALID_FOCAL_SHIP');
  c.ship = {shield: 36, hull: 100, crew: 12, pending: null};
}
function validate(c) {
  const b = c.ship;
  if (!b) return;
  for (const [key, max] of [['shield',36],['hull',100],['crew',12]]) {
    assert(Number.isInteger(b[key]) && b[key] >= 0 && b[key] <= max, 'SHIP_CONDITION');
  }
  const e = b.pending;
  if (e) {
    assert(!c.activity && c.systemId === e.system && e.pack === pack, 'SHUTTLE_LOCATION');
    assert.equal(e.id, identity(c, e.arrival), 'SHUTTLE_ID');
    assert.equal(e.deadline, e.arrival + 3, 'SHUTTLE_DEADLINE');
    assert(['ready','open'].includes(e.phase), 'SHUTTLE_PHASE');
  }
}
function lost(c) {
  return !!c.ship && (!c.ship.hull || !c.ship.crew);
}
function identity(c, clock) {
  return [pack,c.id,c.systemId,clock].join('/');
}
function arrive(c, clock) {
  if (c.ship) c.ship.pending = {
    id: identity(c, clock), pack, system: c.systemId, arrival: clock,
    deadline: clock + 3, phase: 'ready', allowed: ['cleared','overrun']
  };
}
function settle(c, outcome) {
  const b = c.ship, damage = outcomes[outcome];
  const absorbed = Math.min(b.shield, damage);
  b.shield -= absorbed;
  b.hull = Math.max(0, b.hull - (damage - absorbed));
  b.pending = null;
}
function expire(c, clock, receipt) {
  const e = c.ship?.pending;
  if (e && clock >= e.deadline) {
    receipt.expired = e.id;
    settle(c, 'expired');
  }
}
function handle(s, r, receipt) {
  const c = s.origins.captains[r.polity], e = c?.ship?.pending;
  assert(e && e.id === r.id && c.polity === r.polity, 'NO_MATCHING_ENCOUNTER');
  Object.assign(receipt, {id:e.id, polity:c.polity});
  if (r.op === 'encounter-open') {
    assert.equal(e.phase, 'ready', 'ALREADY_OPEN');
    e.phase = 'open';
  } else {
    assert.equal(e.phase, 'open', 'NOT_OPEN');
    assert(['cleared','overrun'].includes(r.outcome) && e.allowed.includes(r.outcome), 'INVALID_OUTCOME');
    receipt.outcome = r.outcome;
    settle(c, r.outcome);
  }
}
module.exports = {enable, validate, lost, arrive, expire, handle};
