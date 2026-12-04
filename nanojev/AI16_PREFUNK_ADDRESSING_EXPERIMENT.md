# AI16 — Prefunk addressing experiment

## Objective

Resolve the address of a fixed thinking-token string from the original question's frozen transformer activation. The selection mechanism, rather than a manually authored question classifier or domain routing table, is the candidate intelligence. Do not modify the transformer or any existing task readout. The small experimental addressing probes are the only fitted parameters.

## Fixed database

AI15 source defaults to `runtime/reports/nanojev_ai15/cfd11cd9206243f6aad048b3b35b49fd` under the parent repository. Read its `plan.json`, `report.json`, `donors.json`, and durable survey prediction shards, not the confirmation outcome tables. Reconstruct the actual token sequences and placement with AI15's original donor resolver, check each saved token hash and prediction receipt, and score raw predictions. The bank stores exact token IDs and placement together with their SHA-256 address. An address never depends on the current question. Address 0 is the unaugmented input. Up to eight additional addresses are selected by default: historical AI14 strings (up to three), then observed positive marginal coverage for Wide, semantic and vocabulary readouts, followed by balanced marginal coverage across readouts. Missing cells in AI15 are not interpreted as negative observations. This is a compact experimental bank, not the oracle ceiling of every possible AI15 string or of all possible thinking strings.

The train matrix evaluates each original AI15 survey question against every fixed bank address under its compatible native head. Exact matching prior AI15 predictions can be reused if all identity and string receipts agree. Numeric selection is based on continuous utility `1 / (1 + normalized_absolute_error)`, with invalid numeric outputs receiving zero utility. Vocabulary and semantic selection use native exact correctness. The numeric target remains the native head's documented target; Dual is a transition head, not an arbitrary root predictor.

## Addressing and confirmation

Capture the last decoder hidden state of the original prompt in the frozen Qwen3 empty-thinking chat template, with no inserted string, no generated answer, no gold value, no family label or question identifier provided to the probe. Use these same prompt features for each head-specific address readout. Train on the original 404 AI15 survey cases; test against a newly generated 404-case deck, excluding both old AI15 decks and available historical certified game prompts. There are 80 mathematical, 292 game and 32 semantic cases in each deck. The holdout is prompt-disjoint within the known generator families, not a proof of novelty relative to all original model training or generalization to entirely unseen families.

Compare fixed probes:

- Baseline: address 0.
- Random: one uniformly sampled address, deterministic seed; includes address 0.
- Global: best average training utility address, constant for every question.
- Nearest: cosine similarity, up to 5 nearest training states, average utility by address.
- Ridge: centered and normalized hidden state, linear ridge regression with lambda 1, one score per address.
- Oracle: offline best utility among all bank addresses including null, uses gold solely to measure the attainable ceiling. Also report exact-answer oracle ceiling separately.

A trained probe and predicted holdout address choices are durably sealed before measuring the holdout output matrix. Probe scores and training vectors/weights are retained. No model or hyperparameter is selected using holdout labels. Comparisons are by question, not by treating bank addresses as independent question samples. Record exact accuracy, corrections, regressions, continuous utility, available paired error and semantic metrics, metric coverage, and address distributions. No claim of success unless the learned address selection improves on the unaugmented and global controls on fresh prompts; even then more confirmation is required before deployment. In particular, a high oracle ceiling with weak learned selection means the bank is useful but the addressing probe is insufficient. Low oracle gain means expand or improve the bank before making the selector more complex.

## Execution

From `C:\Users\subsi\main_computer\nanojev`:

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_ai16 --device cuda
```

Default evaluates Wide, integrated semantic and vocabulary. For an initial quick numerical-only pass, use `--head wide`; running the default command subsequently extends the same campaign. The ambiguous Dual checkpoint is not silently chosen; opt in with `--head dual --dual-checkpoint <certified best.pt>` and additional native parent arguments if necessary. `--plan-only` reads and validates source evidence and creates the bank/decks without loading model weights. `--bank-size` changes the number of non-null addresses; `--seed` changes the independent deck and campaign identity. A different source, size or seed creates a separate run.

No original AI15 data are written, no existing head is retrained, no network downloads are authorized. Native model identity and baseline parity are checked through the AI15 bridges. Reports are under `runtime/reports/nanojev_ai16/<AI15-source-id>-s1602026-b8/`. Every feature and matrix cell is atomically written with integrity checks. Restart by issuing the exact same command; no UUID or manual resume argument is required. Existing completed heads are skipped; partially evaluated heads resume their saved cells. A device/implementation/identity change may intentionally block reuse. Do not start two concurrent processes for the same run. New seed or bank size means a new experiment rather than resumption.

Outputs: `plan.json` (bank and decks), `legacy.json` (verified reused observations), `features/`, `matrix/`, `*-prefunk-model.json`, `*-sealed-addresses.json`, `*-holdout-atlas.json`, `*-holdout-choices.json`, `report.json`.

Default budget: 12,528 matrix cells across the 3 readouts and two decks before AI15 reuse, plus 808 prompt feature captures and native admission checks. The CPU option can be slower and cannot reuse prediction receipts recorded under different device identity. This survey is intentionally smaller per question than AI15's 16-way augmented design. Runtime depends strongly on vocabulary generation.

## Local validation boundary

The implementation and tests were exercised against the two uploaded source archives with the two AI15 repairs applied. Local tests use mock predictors and synthetic activation clusters, and verify string reconstruction, survey-only harvest, train/test isolation, tie behavior, numerical utility, sealing, reuse, resumption and tamper detection. Native deck generation also produced 404 new cases disjoint from 808 reconstructed AI15 prompts. Actual AI15 donor/prediction shards and live GPU checkpoints reside on the user's machine and are not in the supplied results ZIP; the real bank, live inference and scientific results are therefore not yet certified.

## V2: interrupted-campaign execution repair

The original runner pinned its own SHA-256 inside the plan. V2 explicitly admits the exact published V1 SHA-256 while continuing to verify the AI15 dependency receipts, legacy cache hash, sealed plan hash, per-cell identities and hashes. The old plan is not rewritten. A migration receipt is stored in the report. Already completed heads and validated feature caches are reused; only missing matrix cells invoke inference. Each new vocabulary cell logs begin and saved timing.

Use the original campaign arguments (including `--device cuda`) after stopping the old process. For the vocabulary-only CPU execution path, append `--vocab-device cpu --vocab-threads 4`. The original vocabulary model, tokenizer, FP32 dtype, greedy decoding, KV cache, 128-token cap and EOS behavior are unchanged. This option moves the remaining vocabulary work off the GPU, which can be advantageous when another process occupies VRAM. It does not change the experiment namespace, feature representation, or scoring. It verifies raw decoded prediction parity against up to eight deterministically spaced, already completed original-device LIVE survey cells (minimum four). Admission receipts include actual backend and thread count; every new live cell records its actual backend and threads. Parity failure blocks continuation with no replacement of old cells. Omit the vocabulary override to continue on the original backend. Witness parity is a limited test, not proof of identical outputs on every unseen question: reports explicitly identify mixed-backend runs. Live throughput on the user's hardware is not certified by the offline tests. No generation budgets are shortened and no new answer parser or stopping rule is introduced.
