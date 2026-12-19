# Standard Compute Entropy Device

The computer sells tokens and buys compute with its token. Until the
standard exists, issuance is self-limited: claims against an undefined
unit would debase the unit before it exists. The point is to keep the
machines running hot and the nerds happy.

Every human input is a script, converted by a measurable amount. Each
script is a test of the rainbow table that exists inside any language:
the mapping from possible utterances to continuations embodied in model
weights. Inference traverses that table. The device meters the
conversion component by component (prefill, decode, KV footprint, batch
share, GPU-seconds, energy, audit overhead) so cost maps properly to
compute: cost = sum(measured quantity x standard coefficient).

A network is hotter when it has more compute entropy in it. Network
temperature is verified standard units settled per window. Connecting
to a hotter network is valuable because more verified compute in motion
means deeper liquidity, faster matching, and warmer workers.

Verification is by audit sampling with earnings held as collateral
during a challenge window: checking every job would double the compute
bill, checking none makes cheating free. Random replay makes cheating
unprofitable in expectation; a caught cheater's held earnings are
slashed to the Reserve.

Smoke test: `python -m tools.stable_hub_lab.script_conversion_smoke`
superimposes one actor as requester, honest worker, cheater, and
auditor, and reports balances, audits, and network temperature.

## Canon smoke test and price rollup

`python -m tools.stable_hub_lab.canon_smoke_alpha --probe` is the
end-to-end smoke experiment for this device. It maps the computer
first (shallow, bounded, classified source/artifact/unknown), then
inventories AI/prompt/bypass files in known source roots only,
imports the hub lab, Ollama, NanoJev, smoke agents, and the agent
monitor, and runs a deterministic assumed canon answer. A smoke
test never runs the AI without a flag asking for it: real AI only
under `--live-ai`. Missing canon API key falls back to Ollama,
marked `canon=False`.

The run emits `phase7.price_rollup` (the default price the math
implies), `phase8_taguchi` (low/med/high sensitivity over coefficient
space), and `phase9_consumability`. Reference result, real Main
Computer tree, 2026-12-18:
map 207 top-level entries (9 source, 26 artifact, 172 unknown);
inventory 169 AI / 144 prompt / 127 provider-bypass candidates;
script conversion 0.3995 credits for 5.0714 standard units;
**default price 0.078775 credits per standard unit** (0.010
credits/decode token, 0.002 credits/prefill token); temperature
171.77 standard units/second; canon reference anchor $4/M input,
$20/M output, implying roughly 500 credits per dollar at the decode
coefficient.

Coefficients are uncalibrated shadow prices. The rollup is the
number to watch: as components are measured live, coefficients are
refit and the default price moves with evidence. Do not set a
production default from the shadow price alone.

## Canon consumability test

Exposing a provider seam is not the same as exposing intelligence in
a form the Main Computer can consume. `phase9_consumability` tests
that question directly with three scripts through the same seam:

1. **Document section** — a titled utilization section with the
   required concepts present, storable without cleanup.
2. **Structured decision** — raw JSON only, exact fields
   (`decision`, `ring`, `reason`, `confidence`), valid values,
   routable without cleanup. Markdown fences or prose fail.
3. **Audit deviation** — the canon answer must separate an honest
   worker paraphrase from a cheater answer under
   `--set consumability_tolerance=...` (default 0.5).

Every task must also return a consumable envelope: explicit source
(`assumed`, `canon`, or `fallback`), provider/model, normalized
usage, latency, script/content hashes, and a shadow-meter receipt.
Deterministic `--probe` answers are marked `source=assumed` and
`canon=False`: they prove envelope and plumbing, not intelligence.
Only `--probe --live-ai` with `source=canon` proves canon
consumability; a live Ollama answer proves fallback consumability
and is reported as `consumable-live-fallback`, never as canon.

The same `--probe` run exercises the audit organ in
`phase1_agent_monitor_exercise`: `tools/byzantine_agent_monitor.py`
is constructed with a fake manager and fake review adapter (no live
AI, Ring 0 workers, Hub, or FDB) and must show unavailable-bank
rejection, pause/resume/configure bounds, dispatch completion with
verdict/charge recording, no duplicate dispatch, and the
one-in-four Routine reservation after three priority dispatches.
That proves monitor conduct shape, not live blackball authority.

## End-to-end Hub monitoring

`python -m tools.stable_hub_lab.canon_smoke_alpha --probe --hub`
adds `phase10_hub_monitoring`: work travels through a disposable
local Hub/FDB cluster (`tools/stable_hub_ring0_smoke.py`), never
production, testnet, or mainnet. It reuses the pinned-document
Economy (`tools/stable_hub_lab/rag_live.py`): honest Ring 3 worker,
defective Ring 3 worker, Ring 0 monitor worker, all original and
reference work through MSK/HTTP/WS and normal settlement. The
Monitor dispatch organ reviews five settled items — four reported,
one Routine — and must dispatch Routine fourth, catch the defective
classification discrepancy, record the blackball, and report
charged credits beside the shadow-meter comparison.

Boundary: canon consumability scripts remain in
`phase9_consumability` (deterministic locally, live only under
`--live-ai`). Hub work in phase 10 is deterministic pinned-document
work, not live canon intelligence. Default `--probe` starts no Hub,
spends nothing, and runs no AI.

## Muse seat in the agent smoke head

Run Muse in the head with monitoring:

```powershell
python -m tools.byzantine_agent_smoke --run --ring0-worker --monitor-workers 1 --open
```

The head gains a **Muse Canon** seat beside Agent, Bastion, and
Monitor. Opening or refreshing the seat is the explicit ask: the
Main Computer RAG agent (`tools/stable_hub_lab/agent_live.py`,
approved corpus snapshot; actual Meta Model API
`https://api.meta.ai/v1` model `muse-wonder-1.0` when a real API
key is saved/env, otherwise local Ollama) produces the smoke
results — document section, structured JSON decision, audit
deviation — and the seat validates them with hashes, usage,
latency, shadow-meter receipt, evidence paths, and readiness.
Source is `rag`, `canon=False`, never blurred with assumed/canon/
fallback. Readiness reports corpus, Ollama reachability/model, and
API-key presence by source name only, never secret values. The
seat has an API-key text entry with Save/Clear; the key is saved
between runs in gitignored `.main_computer/muse_canon_api_key`
and loaded by `MuseCanonProvider` when no env key/seed is set.
RAG production does not require a Muse canon key. The seat has three radio modes — Deterministic, API key
(actual Muse), Fallback Ollama — saved between runs, with a
Muse Canon conversation view matching the other agents:
grouped chat messages, auto-shrink/expand/collapse, composer,
observation timeline/Follow live, consequences pane, run state
and settlements line. Clicking a radio starts a fresh test.

With `--ring0-worker`, the seat sits beside the disposable Hub
economy and Ring 0 monitor bank. Existing Hub worker operations
(arithmetic, pinned document) cannot yet carry canon consumability
scripts as Hub work, so the head labels that boundary and shows
RAG canon consumability and Hub monitoring side by side rather
than faking transit. Headless live consumability is
`python -m tools.stable_hub_lab.canon_smoke_alpha --probe --live-ai`,
which also runs the RAG agent synchronously.
