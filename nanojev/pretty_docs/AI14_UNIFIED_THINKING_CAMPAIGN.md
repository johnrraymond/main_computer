# AI14 unified thinking-substrate campaign

This additive, read-only campaign uses Qwen/Qwen3-0.6B at revision
`c1899de289a04d12100db370d81485cdf75e47ca`. It does not train, load any
active training checkpoint, change OS time, download weights, or overwrite
model artifacts. CPU is the default; opt in to CUDA only when available.

## Launch

From Main Computer repository root:

```powershell
Expand-Archive -Path "$env:USERPROFILE\Downloads\AI14_unified_thinking_campaign_patch.zip" -DestinationPath . -Force
$source = '.\runtime\reports\nanojev_thinking_substrate_bakeoff\801a0badacf1400497d2b8efec5b686c\report.json'
$env:AI14B_TEST_REPORT = (Resolve-Path $source).Path
python -m pytest -q nanojev/tests/test_nanojev_thinking_campaign.py nanojev/tests/test_nanojev_thinking_block_smoke.py nanojev/tests/test_nanojev_thinking_substrate_bakeoff.py
python -u .\nanojev\tools\nanojev_thinking_campaign.py --plan-only
python -u .\nanojev\tools\nanojev_thinking_campaign.py
```

The source report is located automatically at the path above, even when launched
from `nanojev`. To use a relocated copy, provide `--source-report <path>`. The
source must be the actual completed AI14B run; identity, plan hash, discovery
body hashes and historical permutation hashes are verified. The report is not
modified. No separate AI14R installation is needed. AI14A/B support files in
this archive are the unchanged versions used by that run.

`--plan-only` creates a new campaign report without model loading; use `--resume`
to run that exact plan. Without `--resume`, a new campaign is created.

## Stages

- **M**: 49 paired historical multiplication trials, both A/B ordered and
  shuffled open, fresh, empty, and the historical B shuffled closed condition.
  Historical holdout replay prompt and generation equality are reported. Record
  explicit numerical witnesses inside newly generated thoughts separately from
  finished answers; force-close unfinished reasoning as a separate diagnostic.
  No forced result counts toward native accuracy.
- **R**: 212 default trials on 12 new questions (4 per family), including exact
  historical permutations, ordered/fresh/empty baselines, two independently
  seeded permutations at each of 10/25/50/75/100%, eight-token block shuffling,
  other-domain ordered/shuffled controls, and the second multiplication source.
  All populated lanes are open. Actual changed-position counts are retained.
  Candidates require a paired improvement with no numerical regression against
  both fresh and empty controls on the R selection deck to enter the R pool.
- **C**: bounded iterative whole-shard selection/append. Preserve historical
  prefixes as indivisible reference units (they are explicitly marked truncated).
  Discover two new complete blocks per family; accept only a naturally generated
  close, never a budget-truncated new shard. Test these and carried forward
  references, including cross-domain candidates, on new C selection questions.
  Each addition must yield a paired numerical gain with no loss against the
  incumbent. Generate a new candidate conditioned on the accepted composition
  after each addition. Default maximum 3 additions; no unconditional promotion.
- **D**: only decompose when at least two shards were productively accumulated.
  Test whole-shard deletion, reversal, and 50%/75% prefixes on new D development
  questions. Preserve numerical successes and prefer higher accuracy, then strict
  accuracy, then fewer total tokens. Freeze one candidate per family; evaluate
  against fresh and empty on 8 new final questions per family. Require paired
  improvement with no regressions against both; do not retune on final questions.
  If no composite, pruning is gated, but a useful singleton may be tested.
- **E**: if any substrate passes D and a compatible existing frozen numerical
  head is supplied, test four arms on a separate head deck: no substrate + LM
  readout, substrate + LM readout, no substrate + numerical readout, substrate +
  numerical readout. Both readouts consume exactly the same thought prefix at
  the answer boundary within each conditioning arm. Forced closures are marked.
  The direct readout is evaluated by nearest integer and mean absolute error;
  raw complex output is retained. No answers are supplied during inference.

All stages are screening, not statistical certification. Questions use the
same mathematical templates as AI14B, with disjoint signatures; no claim of
cross-template generalization. Teacher-forced decimal-continuation probabilities
are separate diagnostics, not accuracy. Historical prefix tokens may contain
concrete discovery examples, but no evaluation question was supplied at discovery.

## Incremental reports, resume, and fork

Report path: `runtime/reports/nanojev_thinking_campaign/<run-id>/report.json`.
Each completed observation is atomically saved. An OS lock prevents concurrent
writers; process exit releases the lock. Resume with the same device, budgets,
seed, source report, and model/software environment:

```powershell
python -u .\nanojev\tools\nanojev_thinking_campaign.py --resume '<report path>'
```

To complete just multiplication on a new campaign, add `--through M`. Continue
that campaign with `--resume '<report path>'` (default through E). Use `--through
R`, `C`, or `D` for other boundaries. To rerun a stage without destroying the
previous evidence, fork a new campaign with `--resume '<report path>' --rerun-stage R`.
The fork retains earlier stages and their observations, generates new downstream
decks excluding previously used signatures, and runs through the requested stage
by default. Add `--through E` to run downstream stages in the same fork.

If a configuration is changed, start a new campaign rather than silently mixing
trials. The report retains exact token IDs, statuses, all selection decisions,
reference identity and code hashes. Stop with Ctrl+C; the current unfinished trial
may be recomputed, but completed trials are reused.

## Numerical-head admission

A real compatible numerical checkpoint was not present in the supplied source
archive. The existing `nanojev_numeric_complex_contract._numeric_head` is a
native real/complex projection implementation. Its old numeric-dual cutover
trained next-addition transitions with LoRA, not final integer outputs on this
unadapted frozen chat backbone. It cannot be substituted silently.

Stage E therefore deliberately blocks without a compatible checkpoint and a
manifest from its actual training/provenance records. It accepts the native
numerical architecture, with `numeric` containing the exact state dict and
no LoRA. The manifest must identify the actual checkpoint SHA-256, scale and
following contract (illustrative, not a generated attestation):

```json
{
  "schema": "nanojev.thinking-campaign.final-answer-head.v1",
  "model": "Qwen/Qwen3-0.6B",
  "revision": "c1899de289a04d12100db370d81485cdf75e47ca",
  "template_sha256": "41d5929bf73796beb66809ac700b2cf3ff81694f933e5c14d52b7fd6963c947d",
  "backbone": "frozen_unadapted",
  "input_site": "last_decoder_hidden_at_answer_boundary",
  "target": "root_integer",
  "architecture": "nanojev.numeric-complex-contract.v1",
  "checkpoint_sha256": "<actual checkpoint SHA-256>",
  "scale": 64.0
}
```

Do not manufacture these declarations for an incompatible checkpoint. The
manifest is an explicit provenance assertion, not independent proof of training
compatibility. The loader uses weights-only loading, strict tensor names and
shapes, finite-weight checks and frozen inference. Once admitted, resume using
`--head-checkpoint '<immutable checkpoint>' --head-manifest '<manifest>'`.
If a verified substrate does not exist, E remains blocked regardless of head.
No training is added to this campaign.
