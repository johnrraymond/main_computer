# WEC05BD — Offline trust initialization and reusable laboratory checkpoints

## O — Operations

Initialize repeatable synthetic economic and computational histories, including
outstanding incorrect arithmetic responses that have not received a reference
check. Capture observed facts independently of evaluator-only labels. List,
inspect, and restore independent experimental copies without altering the capture
or any operational Hub, wallet, credit ledger, or production storage.

This is an offline qualification step, not a live Hub seeding or deployment
mechanism. There are no real keys, authenticated sessions, payments, model calls,
network operations, or executable task payloads. Historical tasks are integer
addition only. Fixture verification compares canonical decimal responses.

## F — Functionality

From the repository root in PowerShell:

```powershell
python -m tools.stable_hub_lab.run_lab --trust-initialize "name=mixed-economy;workers=100;history=10000;hostile=20;verified=5;correlation=50;seed=62028421"
python -m tools.stable_hub_lab.run_lab --trust-list
python -m tools.stable_hub_lab.run_lab --trust-inspect "mixed-economy"
python -m tools.stable_hub_lab.run_lab --trust-restore "mixed-economy"
```

A sweep creates nine captures, not nine repetitions of the same mutated state:

```powershell
python -m tools.stable_hub_lab.run_lab --trust-initialize "name=sweep;workers=100;history=10000;hostile=5,20,50;verified=1,5,20;seed=62028421"
```

Use exact checkpoint IDs from `--trust-list` for ambiguous names. All four
commands output JSON. Other lab operations cannot be combined with them.

| Option | Default | Allowed |
|---|---:|---|
| name | trust-fixture | 1–48 ASCII alphanumerics, `_`, `-`, begins with alphanumeric |
| workers | 20 | 1–1000 |
| history | 1000 | 0–100000 total attempts |
| hostile | 20 | 0–100, fraction of elevated-error synthetic profiles |
| verified | 5 | 0–100, fraction of attempts selected for historical checks |
| correlation | 50 | 0–100, shared-draw mixture weight, not measured correlation |
| balance | varied | uniform, varied, concentrated |
| behaviors | mixed | mixed, steady, changing |
| days | 90 | 1–3650 synthetic days |
| seed | 62028421 | 0–4294967295 |

Semicolon-delimited `key=value` fields; comma-separated levels generate a
Cartesian product. Unspecified fields use the defaults. Unknown, repeated,
malformed and out-of-range fields are rejected. The name is fixed per sweep.
Limit: 64 configurations and 500000 combined case/wallet records per invocation.
These safeguards bound local workload, not production capacity. A zero-history
capture tests cold start. The `hostile` input describes test fixture error rates,
not real-world actors. Historical checks are selected independently of result
correctness; the realized percentage of returned responses checked can differ
from the requested percentage of attempts. No minimum count of undiscovered
errors is guaranteed. All generated fixture requests have temperature 0.

The synthetic economy grants one fixture credit per completed task. The starting
balance distribution is a synthetic observation, not a real deposit or payout.
All three WEC05BC estimators use the same normalized wallet facts. Their proxy
scores are not probabilities of correctness. The observed fixture verification
counts are separate because WEC05BC does not yet accept independent verification
history. No artificial correctness trust is assigned.

## M — Modules and authority

- `tools/stable_hub_lab/run_lab.py`: additive offline command dispatch only.
- `tools/stable_hub_lab/trust_checkpoints.py`: specification validation, fixture
  generation, WEC05BC estimator evaluation, capture, inspection, restoration.
- `main_computer/stable_hub_wallet_trust.py`: existing unmodified estimators.
- `tests/test_stable_hub_trust_checkpoints.py`: deterministic and isolation tests.

All files live under `runtime/reports/stable-hub-lab/trust-checkpoints/`:

- `captures/<id>/observable.json`: wallet facts, estimates, historical queries,
  responses and observed verification outcomes.
- `captures/<id>/manifest.json`: schema and SHA-256 of observable bytes.
- `evaluator-only/<id>.json`: configuration, fixture profiles and reference
  answers/labels, including previously undetected incorrect results.
- `restored/<run-id>/observable.json` and `restore.json`: independent writable
  experimental copy and its starting hash. No evaluator file is copied.

Identical configuration and implementation give identical checkpoint bytes;
initializing an existing checkpoint checks both files instead of overwriting.
Restore and inspection verify the observable hash. A different restored run
cannot modify another run or the original through these operations. This is
application-level immutability, not cryptographic authenticity or a protection
against a local filesystem administrator. Evaluator separation is by artifact
and API, not an OS sandbox; public deterministic seeds and arithmetic make this
appropriate only for controlled experiments. An independent evaluator may use
the labels for scoring; the future Agent should receive only observable data.

## Qualification and next boundary

```powershell
python -m pytest -q --confcutdir=tests tests/test_stable_hub_trust_checkpoints.py tests/test_stable_hub_wallet_trust.py tests/test_stable_hub_lab_contract.py
```

Tests cover parameter validation, grids, reproducibility, observed/evaluator
separation, cold start, historical verification counts, estimator agreement,
repeated capture, independent restoration, corrupted captures, and offline CLI
mode separation. Restore does not start a live Hub or load an actual session
store. MCEL selection, real Hub Lab transport, evidence-based correctness trust,
and subsequent detection/repair scoring require later qualification. No existing
production code, accounting rules, or payload retention rules are modified.
