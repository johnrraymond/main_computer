# Agent stack connection plan

## How it connects

One script flows through one ledger. Nothing is a separate smoke
once joined; each smoke becomes one stage with one verdict shape.

1. Assignment. Hub matches requester to worker by cached session,
   suffix price, ring entitlement, reliability bucket, and wallet
   category. Prompt includes any random variation. Temperature is
   zero always. Prompt, variation, model identity, ring, worker
   slug, and session slug are hashed before assignment. That hash
   is the anchor every later proof binds to.
2. Generation. Worker generates at temperature zero. Completion
   returns immediately to the user; checking never blocks delivery.
   Script enters monitor ledger as provisional, with total
   branchpoint uncertainty accumulated during scoring, checked
   uncertainty, remainder, coverage, window, top-three, and
   weakest endpoints.
3. Pre-proof while hot. While GPU state is hot, monitor scores
   branchpoints, runs localized redo at weakest endpoints, and
   writes script plus proof packet to disk. Proof packet contains
   prompt hash, model, completion, total uncertainty, checked,
   remainder, coverage, branchpoints checked, redo result, window,
   spike, simulation expectation, and slug report path.
4. Duty cycle. Current chat first. Then scripts over remainder
   threshold, largest remainder first. Paranoia chats use threshold
   factor 0.1 and claim checking capacity after current work;
   paranoia is priced depth, not content suspicion. Idle cycles
   backfile whole scripts largest remainder first, holding total
   open remainder under threshold. Burst arrivals are pre-proofed
   to disk, then closed in the same order; lowering threshold
   forces deeper checking until a hidden spike endpoint is checked.
5. Sidecar checks. Independent sidecar worker redoes weakest
   endpoints first, then backward bisection when a script looks
   hassled, then anchor endpoint. Each check closes uncertainty;
   remainder is always quantified, never silent. Natural scripts
   close to remainder near zero. Tampered scripts diverge on redo
   and spike at the tampered endpoint.
6. Detector. Short completions use mean surprisal. Long and
   thinking completions use moving window and top-three, because
   mean dilutes. Localized redo is decisive: match means natural,
   divergence at high surprisal means tampered. Neural suspicion
   alone never authorizes blackball or confiscation.
7. Blackball. Deterministic completion mismatch is qualified
   proof. Filing is free, proof is mandatory, chooser weights each
   open-blackball wallet by bridged credits divided by total
   accumulated blackballers per draw. Wrong and chosen means
   banned and confiscated. Whitelist is absolute: blackball against
   whitelisted wallet is never realized or checked and automatically
   confiscates the blackballer. Ring 0 blacklists on say-so, no
   cost, no draw. Blacklists persist until cleared or ejected.
   Time-gated bridged-credit drain prevents polluters exiting
   before confiscation. Clearing a name is a recorded verdict.
8. Hub enforcement. Hub matching refuses blacklisted workers for
   the blackballing user everywhere, respects whitelist absolutely,
   applies drain before credit removal, and settles confiscation
   and bounty through the bridge. Reliability buckets update from
   deterministic outcomes only, bucketed so exact counts and
   thresholds cannot be gamed.
9. Dashboard. Monitor pane shows status phase by integrity,
   total open remainder against threshold, paranoia flag, audit
   coverage, blackball state, and estimated times. Cards show just
   the number when the list below carries detail. One shared
   larger-model runtime, hard cap in code, one fault chat first.
10. Reports. Every run writes report.html inside a unique slug
    directory, graphs with axes and final values, full write-up,
    recommendation, and unproven boundaries. Bare WEC run is the
    combined report on the project qwen model, with --no-think,
    --no-threshold, and --no-scheduler for slow sections. Agent
    stack audit is the wider ledger. Render gate and unit tests
    are mechanical: no screenshot, no zip; new function, new test.

## Join order

First audit remainder into duty cycle live, because blackball
proof needs a live remainder ledger. Second proof packet hash
binding. Third whitelist and drain in Hub matching. Fourth
confiscation bridge. Fifth dashboard remainder and blackball
state displaying real state. Each join reruns the same evidence:
unit tests, render gate, slug report, then live run only where
the outcome cannot be known backend.

## Boundaries

NanoJev tabled until deterministic audit is proven live at scale
and must beat additional spot checks for the same cost. Docker is
opt-in verification, llama-server is default. Negative attempts
require corrected generator with unique prompts, zero holdout
overlap proven backend, no answer in prompt, low-surprise filter.


## Status 2026-12-22 evening

Join 1 audit duty ledger built, unit tested, wired into bare
combined report; live proof on user tree pending run, assumed
working for planning. Join 2 proof packet hash binding built as
primitive, unit tested. Join 3 whitelist and drain built as
registry primitive, unit tested; Hub matching enforcement and
confiscation bridge still owed live. Dashboard remainder and
blackball state still owed. Backend primitive is not live proof.

Whitelisting is automatic for Ring 0 wallets (user, 2026-12-22). Blackball against a Ring 0 wallet is therefore never realized and automatically confiscates the accuser, unless a higher authority rule is later stated.
Whitelist mechanic needs real Ring 0 certs to know (user, 2026-12-22): claimed ring alone never whitelists; verified cert digest required.
Hub already has Ring 0 knowledge: stable_hub_ring0 Ring0Registry entitlement, wallet-bound pass validation, Captain-signed admin registration, assigned ring in acceptance transaction. Whitelist adapter must query entitlement and bind pass_id, never trust claimed ring.
Ring 0 cannot blackball Ring 0; harness can revoke a cert (user, 2026-12-22). Revocation is harness authority distinct from blackball and removes automatic whitelist.
Chooser denominator is total riding: weight equals blackballer bridged credits at risk divided by total riding of all open blackballers (user, 2026-12-22).

## Proof file duty cycle (user correction 2026-12-22)

Feed completions into the GPU as fast as possible as they arrive
so as to pre-close, then send to disk, then back to the GPU, then
archive. Decision point of interest only: am I Ring 0 or not when
I find a bad actor? If Ring 0, initiate forced close out. Else
blackball with the proof-skeleton. Proof-skeleton is the minimal
bound packet: assignment hash, model, worker, session, completion,
uncertainty, coverage, remainder, weakest endpoint, redo divergence,
spike. Whitelist automatic only with real Ring 0 certs from hub
entitlement. Ring 0 cannot blackball Ring 0; harness can revoke a
cert. Chooser weighted by how much the blackballer has riding,
denominator total riding.
Ring 0 uses same blackball function everyone else does; cert gets checked and because of whitelist the blackball occurs as forced close out. Request-blackball courtesy superseded same day; see next line.
No pre-request blackball. Require a blackball with proof-skeleton; honor it when user is offered workers, blackballed workers never offered to that user (user, 2026-12-22).
Blackball endpoint requires MSK; from there cert, whitelist, proof, chooser, offered filtering work out. Ring 0 actors can request blackball list to weave into agent work (user, 2026-12-22).
Require account has earned enough to be worth blackballing if they are liars, so agent does not stunlock verifying fake accounts over and over (user, 2026-12-22).
Proof value simulation: threshold alone does not stop colluder sacrifices; dedupe plus riding priority required. Value-added proofs only for agent work.
Honesty metric corrected: correct proof does not make lottery winner honest if wasting agent time vs fake creation time. Ring 0 agents cleanup by buying cheap time in work cycles.
Anyone can blackball anyone with proof; threshold is scheduling, agent refuses waste expensive time under threshold if other work. UI hook and rollup for Ring 0 actors plus API; behavioral Ring 0 cleanup visible beside cert Ring 0 (user, 2026-12-22).
Ring 0 UI can force agent check next and push rewards to winner of that round; forcing does not bypass proof, whitelist, dedupe, honesty scoring (user, 2026-12-22).
Persistent blackball registry SQLite WAL FULL, dedupe proof hash, whitelist confiscation record, restart survival unit-tested.
Each worker promises speed mapping correctly to completion tokens; advertised bucket, measured verification, QOL dial (user, 2026-12-22).
Reliability price simulation: many little non-follow-through, no partial payout invented, cheap low-reliability trials, price-under metric, doom/recovery tracked in simulation and smoke tests.
