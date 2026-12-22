# Stable Hub Close-Out Operations

Operational documentation for the blackball / close-out scheme designed
2026-12-21. Simulation: `tools/closeout_scheduler_smoke.py`
(`--monte-carlo`, `--scheduler`, `--lottery`); HTML artifacts under
`runtime/reports/closeout-scheduler/` with graphs, write-up, and
recommendation state. Evidence class: simulated population until Hub
join lands.

## Layers

1. Detection: WEC surprisal flags asynchronously; UI sees answers
   immediately. Flag forces completion check; mismatch is qualified
   proof. Neural suspicion never authorizes consequences.
2. Local invalidation: two proven mismatches exclude the worker
   locally; every chat that used it goes suspect; audit, rewind,
   regenerate. Free, immediate, agent authority.
3. Personal blackball: request-driven blacklist, no hard limit --
   proportional fee per slug per request in the buying ring's
   denomination disciplines the list. Fees earn interest while held
   and are regained if the wallet is ever globally blackballed.
4. Ring 0 blackball: global, expensive because Ring 0 redoes every
   completion in the evidence package itself. Agreement pays amount
   plus reward on the bridge; disagreement keeps the amount.

## Scheduler and lottery

Close-out is scheduled ring0 > ring1 > ring2 > ring3; busier machine,
higher close-out cost; the scheduler is the price discovery. Variable
cost follows the receipt: per entry, per token depth (verification at
a known token location costs prefill to that token plus one
generation), remainder tranches while blackball holds.

Selection is a ticket lottery per scheduler duty cycle, not an
auction: anyone pays any amount for a script to be chosen, chance
proportional to amount^exponent (exponent 2 recommended). Chosen
proof good: full bridged bounty. Proof a lie: whole amount
confiscated, liar blackballed, round restarts. Risk is information --
only right proof can afford to risk, so stake weighting biases
selection toward true proof. Big stakers smash liars; little guys are
refunded with interest and it just works.

Monte Carlo (16 seeds, 200 rounds): p_good 0.994 at exponent 2,
stake ratio 10; ~0.97 even at ratio 1 because punishment cleans the
field. Solvency frontier for surcharge/reward is a ratio (~+75 reward
per +1 surcharge at simulated population), denominated at Ring 0
base 10; base is a scale factor (swept 6/7/10/13/16, pool invariant
96.5 base units). Flat surcharge cannot be charged on Ring 3
(0.1 cr/GPU-s); protection is priced proportionally in the buying
ring, close-out in Ring 0, pool is the exchange.

## Money rules

- Bounty, refunds, interest, finder fees draw only on confiscation
  from the punished worker's bridge balance/bond. Never printed.
  Empty bridge pays nobody -- anti-collusion invariant.
- Real blackball: every script holder gets money back, plus interest
  on held fees. Chosen entrant takes bounty taxed 5%; tax
  redistributes to the other script holders. Tax disincentivizes
  bounty sharing; staged cycles leak 5% per round-trip.
- Two reward packages: closer bounty (liquidity + conviction) and
  finder package (flat fee if proof chosen, interest, refunds) for
  users who ran the check themselves but cannot afford close-out.
- Same pathway for everyone; Ring 0 force-closes by liquidity because
  credits come back. Paying remainder blackballs until close-out says
  okay; Ring 0 insta-blackballs anyone regardless of AI state and
  operates a whitelist that withstands a blackball. Whitelist vs
  blacklist, called in via harness/crypto, is the Ring 0 decision.
- Name clearing: recorded verdict, whitelist during dispute,
  compensation from losing stake.
- Auto-close when pool has enough, but someone must risk stake for
  their receipt to be the one; without a closer the system does not
  know what to close out.

## Boundaries

Simulated workers/prices; collusion detection not modeled; interest
funding vs pool float tension open (bounty = full confiscation leaves
interest unfunded; net interest first or fund from tax); no Hub join,
bridge settlement, or whitelist mechanics yet. Re-derive prices when
population, cheater fraction, or live evidence changes.

## Caveats (2026-12-21)

- Simulated population/prices/stakes; frontier ratios move with real
  population, cheater fraction, volume. No Hub join yet.
- Stake ratio assumed, not earned: it emerges from bounty size,
  finder wealth, risk appetite. Ratio collapse -> p_good ~0.97,
  more restarts wasting Ring 0 redo compute.
- Interest funding gap: bounty = full confiscation leaves interest
  on pool float; net interest first or fund from tax.
- Collusion modeled only as arithmetic (cap by confiscation);
  coordinated rotation/covering/Sybil clusters need the collusive
  behavior monitor, not built.
- Proof assumed binary, redo exact. Harder tasks may not reproduce;
  a lie verdict on honest-but-unlucky proof blackballs the finder.
- Name clearing unpriced; falsely blackballed workers lose earnings.
- Big-staker dependence: absent/captured big stakers delay refunds;
  Ring 0 liquidity is the backstop and trust concentration.
- Dials (exponent 2, tax 5%, interest, surcharge fraction) are
  starting points from one simulated population.

## Throughput: one worker per cycle

The lottery closes one worker per scheduler duty cycle; that is the
throughput ceiling. Scaling: parallel slots sized by idle Ring 0
compute (busy machine one slot, idle many); one close-out settles
every script against that worker, so throughput is workers/cycle not
proofs; prioritize most-blacklisted/highest-earning when slots are
scarce; remainder tranches blackball fast, settle slow. Binding
question: cheater arrival rate vs redo capacity -- model it before
trusting one-per-cycle.

## Bridge balance is the trust signal

Requesters prefer workers with money on the bridge: confiscation
insures bounty, refunds, interest. New users price very cheaply to
win work, accumulate bridge balance, and climb price with trust.
Bridge balance self-funds enforcement and prices Sybil resets --
fresh slug, zero bridge, bottom prices, whole ladder again.

## Sidecar verifiers, cheap evidence, decision surface

Monitor builds evidence using another cheap worker instead of firing
against itself; agent pays more to detect faster that cheap seats are
good too, growing its own trusted supply. Standing cheap-compute
demand is the newcomer on-ramp; workers tell on each other because
defection (finder reward) pays better than shielding. Collusion risk
bounded: evidence is suspicion, Ring 0 redo is verdict, bonded
bridge balance at stake. Big guys burn rubber into Ring 3 entropy
when clearance lags. Trust per credit-hour (value-at-risk verified /
credits spent) is the agent decision rule: cheap receipt vs Ring 0
verdict vs wait, automatically. Clearance evidence adds dimensions
to the agent decision surface. Sidecar verifiers: per-chat slider
0..3 duplicate workers, price band default cheapest; paranoia priced;
sidecar disagreement targets local verifier effort and may catch the
actor first. Sim: `--clearance`, `--sidecar`.

Hub lab: `--hub-lab-sidecar` on byzantine_scheduler_smoke reuses
disposable-Hub closed-loop machinery; sidecar duplicate settles
through Hub, disagreement forces Ring 0 review. Evidence class
bs01-hub-lab-sidecar, never blended with simulated pane numbers.

Clearance buying finishes in close-out scheduler smoke (`--clearance`
pricing); lab proves settlement once. Lottery finishes in lab:
`--hub-lab-lottery` blackballing rounds against disposable Hub.
Sidecar disagreement = liar on the leash: test with alacrity,
immediate completion check, both suspect until verdict.

## State 2026-12-21 night

Proven live on user tree: BS01 ALL-SEAMS PASS, ten seams, nine PASS,
nanojev-shadow STUB. Hub-lab sidecar PASS, hub-lab lottery PASS
(refunds 160, interest 1.6, tax 50), closed-loop PASS 13 checks.
Settings source: exponent 2, tax 5%, interest 1%, sidecars 1,
clearance budget 10, surcharge fraction 2%, base 10. Interest netted
from bounty first. Collusion co-occurrence first cut in smoke.

Owed backend: clearance lab drive, defaults enforcement, priority
marking, dashboard settings read, harder malice probe, live sidecar
contract. Owed live/policy: real population price re-derivation,
NanoJev real scorer, Ring 0 entitlement backfill, mainnet, cutover
gates, worker v181 run, name-clearing compensation split, whitelist
mechanics. Gap audit verdict: scheme production-shaped; distance is
joins and calibration, nothing structural missing known.

Backend finished 2026-12-21: clearance lab drive
(`--hub-lab-clearance`), defaults enforcement (backlog pause),
priority marking, settings source, harder malice shapes enumerated
(digit_flip, neighbor_value, fluent_substitution, spliced_phrase,
steered_completion), live sidecar contract (mismatch or mean
surprisal >=1.85 forces alacrity), collusion co-occurrence +
rotation detection. Remaining: live runs, real population pricing,
NanoJev scorer, policy choices.

## Corrected scheme 2026-12-22

Close-out pricing removed entirely. Blackballing free, proof
mandatory in request. Chooser finds wallets with open blackballs,
sums bridged amounts, shot proportional to wealth each cycle; poor
can win, less likely; blacklists persist until cleared or ejected
and punished for bad proofs. Wrong and chosen: banned, confiscated.
Whitelist: blackball against whitelist never realized or checked;
every such blackball auto-confiscates the blackballer. Ring 0
blacklisting needs no close-out cost and no scheduler draw: say-so
authority. Time-gated bridged credit removal drain slows exit so
polluters cannot yank credits before confiscation. Sim:
`--wealth-lottery`.
