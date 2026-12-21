# MCEL samplers, layout oracles, and FLOG

The capability layer is saturated: anything a computer can do, some program
already does. The scarce work is translation — a user's want, in the language
of intent, becoming a specification precise enough to execute and verify.
MCEL is that translation layer, and its method is sampling scored against
oracles.

## Samplers

- **MCEL apps sample the intent space.** Each app in `mcel_apps/` (calculator,
  code-editor, file-explorer, task-manager, wallet, worker, byzantine-agent,
  ...) declares a region of wantable things in computer-parsable form: typed
  state and fields, capabilities, intents, bound surface regions. The library
  is a sampled map of what can be wanted; a new want is parsed by locating it
  among the samples.
- **The dev loop samples declared intents headlessly.**
  `main_computer/mcel_dev_loop.py` activates an app with diagnostic plugins
  (parity, hover) enabled before activation, drives declared intents with
  deterministic fake capabilities, and asserts state, surface, computed style,
  geometry, and trace as a claim ledger. Geometry alone is insufficient:
  geometry claims once passed while computed style failed.
- **FLOG samples the running app.** `main_computer/flog_mcel_runtime_smoke.py`
  opens contracted apps in a real browser, waits past startup grace, reads the
  same diagnostics payload the user sees, keeps the raw report as evidence
  under `runtime/reports/flog`, and classifies the contract. Registry-driven;
  verdict and counts must agree.
- The same pattern repeats outside MCEL: the WEC scheduler bundle samples
  completions, Taguchi arrays sample dial space, WEC surprisal samples the
  model's own distribution. Sample, score against a contract, keep evidence,
  never blur what the sample proves.

## Layout oracles

The good apps have layout oracles: independent, human-authored geometry
expectations, not outputs of the layout planner or compositor.

- `tools/mcel_paired_app_oracles.py` — expected region zones authored by hand
  for file-manager, task-manager, and code-editor (navigator / workspace /
  tools / details / status), scored against browser-observed DOM geometry.
  The oracle does not trust the plan; it checks where regions actually landed.
- `tools/mcel_chat_console_layout_oracle.py` — standalone and embedded chat
  console across viewports; thresholds deliberately modest, catching
  miscomposition rather than judging aesthetics. It fails on known raw-embed
  defects as its baseline.
- Related: `tools/mcel_layout_frob.py`, conversation-flow and
  functional-parity oracles for chat console, and the oracle design docs in
  `pretty_docs/mcel-*-oracle-*.md`.

An oracle is authored **before** the edit it judges. Geometry claims invented
after the fact are worthless; an oracle is a contract. UI work is complete
when the oracle is green, not when it looks right.

## Completing an app's UI

1. Author the layout oracle: expected zones for the app's regions, visibility
   per view, modest thresholds.
2. Add a dev-loop scenario: fake capability contracts, drive declared intents,
   assert parity identity (never `unknown/production`), regions, style,
   geometry against the oracle, trace, no live effects.
3. Make the smallest MCEL-native change that turns named FAILs green. Never
   hand-roll HTML/CSS imitating a template; typed state, intents, and bound
   surfaces only.
4. Rerun the same ledger. Then FLOG in the real shell once admitted.

## Known gap

`mcel_apps/byzantine-agent` (BA04A/BA04B) is MCEL-native DSL — capabilities,
intents, bound surfaces — but conformance is `paired-source-compiled`, target
`semantic-runtime-proven`, missing host-route-adoption and
browser-runtime-acceptance bridges, not admitted to production navigation. It
has no layout oracle and no dev-loop scenario. Wiring Byzantine Scheduler
(BS01) state into it — provisional verdicts, damage states, consent — goes
through the four steps above, oracle first.

## Frob

Between oracle-on-paper and FLOG-in-shell sits the frob:
`tools/mcel_layout_frob.py`, executable read-only machine/engine/layout
comparisons (smoke, sweep across widths and fixtures, paired-workspace,
viewport-composition). It runs production workspace inference, the canonical
layout tree, and the adaptive control contract; it does not register apps,
invoke live operations, or certify backend integration. A frob needs a
package host or a fixture design (`tools/fixtures/mcel/<app>/design.yaml`);
an unregistered app cannot be frobbled, and that refusal is a named gap,
never a pass. Full sequence: Operations, layout oracle, fixture design,
frob sweep scored against the oracle, dev-loop scenario, FLOG.

## Agent smoke experiment nav and init race

Experiments navigation is owned by `tools/stable_hub_lab/rag_observer_ui.html`
and `rag_observer_ui.js`. Adding an experiment means an Experiments entry
plus a handler mirroring Canon/Stateful Chat: hide other pages, exclusive
`aria-pressed`, and clear pressed/hide page in every other experiment
handler. The Current experiment subgroup belongs to RAG/Arithmetic only.
Canon modes are not nav destinations and not a separate pressed group.
Following the Worker hub-choice pattern, Muse Canon is the clickable
destination (current mode shown only as a muted subtitle), and
Deterministic / API key (actual Muse) / Fallback Ollama are one radio
choice inside the Canon workspace. Opening Muse Canon reads status only;
choosing a mode starts that mode test. Only the active experiment may be
full pressed in the Experiments nav.

Default-view init race: `rag_observer_ui.js` finishes with
`selectExperiment(defaultView)`. A new default experiment must guard that
call, or Arithmetic/RAG stomps the new pane a split second after load,
timing-dependent per machine. Verify with backend twiddle sampling
pressed/visible over time in both default modes, clicking through other
experiments and back.

## Sub-apps as agent UI variants

Each experiment is a variant of the agent UI being settled on, differing
because its inputs differ (backend, operations, evidence, risk). Shell
grammar is shared: nav, conversation, consequences, timeline, composer.
A variant is an input mapping through its oracle. Lessons from each
variant feed the settled agent UI; do not polish variants in isolation.

## BS01 lab ledger behind the Scheduler variant (2026-12-20)

The Scheduler pane and the MCEL byzantine-scheduler ledger endpoint now
share one disposable BS01 ledger: `LedgerStore` appends, `rebuild()`
projection, `derived_status()` per turn. Seeded history is lab fixture
input; evidence class is `bs01-lab-ledger`, never live Hub state.
Mark/validate/consent/regenerate append real events in legal order only
(suspicion + obligation, scoped finding + obligation resolved, scoped
consent, remedy claimed through `decide_remedy`, replacement linked,
abandoned branch preserved). Refusals are recorded `PLAN_RECORDED` facts.
Threaded hosts require `check_same_thread=False` in the ledger store with
caller-serialized access; a non-reentrant lock around composing endpoints
deadlocks, so the lab lock is reentrant. Next coupling step remains live
Hub rows joining this ledger, not another stage machine.
Live Hub rows join the ledger through `ingest_live_hub_result`:
`--live-hub` appends turns, settlement receipts (integer milli-credit
minor units), Ring 0 findings, the Hub blackball, and the dispatch plan
to `runtime/reports/byzantine-scheduler/live-hub/ledger.db`, evidence
class `bs01-live-hub-lab`, idempotent on re-ingest.
WEC rows join through `--with-wec-report` (filename optional; Python
finds the report with the most scheduler rows, so a cheap probe never
shadows the sweep): heuristic trajectory findings, mutants damaged,
nobody blackballed (BS01N), evidence class `bs01-wec-lab`.
Bastion rows join through `--with-bastion-report` (filename optional;
with no report on disk the tool runs `qualify()` itself): checkpoint
history becomes turns, final branch validated-clean, rolled-back suffix
quarantined under admission hold and preserved as an abandoned branch,
evidence class `bs01-bastion-lab`. Both report schemas are read
(`original/recovered_checkpoint_ids` and `checkpoint/final_checkpoint_ids`).
The pane shows all evidence classes with per-message source labels;
sources are never blurred.

## Head-mount oracle (2026-12-20)

The scheduler layout oracle also authors `HEAD_MOUNT` expectations for
how the variant sits in the agent-smoke shell: one pressed destination,
Canon subchoices out of nav, Scheduler visible by default, toolbar
actions in legal order, accordions with one open, embedded app route,
composer visible, no inline-style surfaces. `tools/layout_irregularity.py`
probes the real head and scores the observation through
`check_head_mount`; divergence is a finding with a root cause. The
tester verdict is PASS with zero findings when shell grammar holds.
NanoJev shadow is an effective stub in the main pathway
(`nanojev_stub_signal`: constant low probability of malice,
`detector_version: stub-v0`, source `bs01-nanojev-stub`); the
`--nanojev-shadow` exercise injects high signals in the harness only
to cover TP/FP/TN/FN against ground truth. `--all-seams` reports the
seam STUB, never PASS. All MCEL byzantine-scheduler consequential
intents are handled by the ledger endpoint: mark, validate, consent,
regenerate (legal order, refusals recorded), and update-policy
(`POLICY_VERSION_ADOPTED`, unknown presets refused).

## audit_deviation deprecated (2026-12-20)

`audit_deviation` (token-set Jaccard vs a reference answer) is deprecated: checking a paraphrase against a known script proves nothing. Malicious-script detection is WEC trajectory surprisal, proven live. Do not calibrate its tolerance or build new verification on it; it remains only for existing canon-seat callers.
