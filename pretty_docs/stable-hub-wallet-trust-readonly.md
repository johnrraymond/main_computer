# WEC05BC — Read-only wallet observations and experimental estimators

Companion to [WEC05A requirements](stable-hub-wallet-trust-authority.md) and [implementation census](stable-hub-wallet-trust-census.md). This additive stage combines WEC05B1, B2, C1 and C2. It is not shadow-mode live integration (C3) or production trust authority admission.

## O — Required behavior

- Observe existing canonical wallet-account economic facts and retained work history from one scoped store read, without financial, routing, identity, retention or other state mutations.
- Preserve unknowns, exact credit-wei amounts, and the distinction between terminal work reports and independently established result correctness.
- Compute three deterministic, bounded experimental estimates on the same normalized facts. Do not grant authority, infer ring membership, or assign correctness trust from economic or completion proxies.
- Evaluate the estimates offline, with repeatable fixture data and independent synthetic correctness labels unavailable to the estimator.

## F — Observations and mathematical projection

`observe_wallet(store, cluster_id=..., wallet=...)` requires an already authorized store selected by the internal caller for its cluster. It calls `load()` once, with no calls to `save()`, no account creation, and no use of current connection slots for historical attribution. The existing wallet account normalization is used. Account scope/identity mismatch and attributable session scope/identity mismatch are rejected. This is not an authenticated endpoint; authorization and store/network selection are prerequisites supplied by the caller. The normalized record contains private financial inputs and is for internal use only.

| Fact | Source and meaning |
| --- | --- |
| Available, held, spent, settled earned, bridged credit-wei | Existing canonical payout account; missing/malformed amounts are unknown. `earned_credit_wei` in the wallet-backed account records settled earnings, not necessarily all accrued earnings. |
| Accepted, running, succeeded, failed, cancelled, other | Retained accepted-session rows with `payout.worker_account_id` exactly equal to the canonical wallet account ID; one row per durable session ID. |
| Independent verification counts | Unknown (null); the existing storage contract does not establish these. |
| Input revision | SHA-256 of normalized facts, not a store transaction ID, signature, or proof of identity. |

Old sessions without a durable wallet association are omitted, never inferred from a process ID, market profile, requester address, or a reconnect. Counts are observations of retained attributable rows, not lifetime coverage. A reported failure need not be dishonesty. Content, secrets, and Worker-supplied trust fields are not copied into the record. The existing store currently loads the full shared document; the observer scans retained sessions. No claim is made about scalable live latency, FDB performance, or complete historical coverage. No new persistent schema is created.

The three experimental policies share the following pure function. Let `s`, `f` be retained succeeded/failed counts, `p` a prior in basis points, `n` its weight, `b` available credit-wei, `e` settled earned credit-wei, `K` an economic saturation scale, `w` the economic weight in basis points, and `c` the cap in basis points:

```
activity = (p*n + 10000*s) / (n+s+f)
economic = (b/(b+K) + e/(e+K))/2
proxy_bps = min(c, floor(activity*(10000-w)/10000 + economic*w))
```

Exact rational arithmetic avoids floating-point ambiguity. An absent balance or settled earnings field, or zero terminal observations, yields an unknown proxy. Pending/cancelled work is not a success or failure. Missing fields are not zero. Economic inputs are separate bounded signals, not added as collateral. No policy can output 100% for this proxy. All estimates carry the same normalized input revision, policy parameters and estimator version. The separate `correctness_trust_bps` field is always null until independent evidence is qualified.

| Policy | Prior | Weight | Economic weight | Cap |
| --- | ---: | ---: | ---: | ---: |
| Conservative | 10% | 20 | 5% | 60% |
| Moderate | 30% | 10 | 10% | 75% |
| Permissive | 50% | 5 | 20% | 90% |

All use `K = 100` compute credits. These are experimental choices, not production defaults or calibrated probabilities. Balance and completion can be poor predictors of correctness. Changes in available balance affect the proxy, not independently established reliability. The future qualified estimator must incorporate independent historical evidence, temporal coverage and calibration. Do not feed these proxy values to Agent authorization or RAG admission.

## M — Implementation and test boundary

- `main_computer/stable_hub_wallet_trust.py`: additive internal observation and pure estimation module. No existing live module imports it.
- `tools/stable_hub_lab/wallet_trust_estimators.py`: offline in-memory fixture runner; no Hub start, network, FDB, chain, real wallet or LLM access. Fixed seeds generate economic and completion observations plus separately sampled synthetic correctness rates. The latter are evaluation labels, not estimator inputs. Reports include mean proxy and mean absolute error against fixture completion and correctness probabilities; neither is empirical production calibration. Results are saved under `runtime/reports/stable-hub-lab/wallet-trust-estimators/`.
- `tests/test_stable_hub_wallet_trust.py`: uses actual existing ledger and session-directory methods against memory and temporary JSON stores, checks a single read and no writes, persisted bytes, wallet attribution across connection/Hub slots, private content omission, missing inputs, scope/identity checks, deterministic estimates, bounds, and seed repeatability.

Run from repository root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_stable_hub_wallet_trust.py
python -m tools.stable_hub_lab.wallet_trust_estimators --seeds 62028421 62028422 62028423 --samples 100
```

Regression anchors:

```powershell
python -m pytest -q --confcutdir=tests tests/test_stable_hub_backend_parity.py tests/test_stable_hub_payload_retention.py tests/test_stable_hub_financial_privacy.py tests/test_stable_hub_lab_ring3_trust_model.py tests/test_stable_hub_lab_ring3_verification_adaptive.py
```

Qualification against supplied `main_computer_test-20261215-093826.zip`: six new tests passed; existing regression suite 49 passed, one failed (`test_worker_capacity_reservation_rejects_second_same_epoch_claim`, fixture lacks required model list). No existing source or test is modified. Three offline seeds of 100 wallet profiles completed. The synthetic correctness labels are intentionally independent of the observable completion/economic inputs; the experiment does not claim to discover real malicious participants or to establish a calibrated result trust metric. Live FDB and native executable qualification are pending.

## Next gate — WEC05C3

Before importing the observer into live Hub execution, establish a bounded observation schedule and measure read/scan overhead with authorized Hub Lab workloads; qualify scope binding and storage consistency; preserve the existing public APIs, financial and execution behavior. Do not call a full-document scan per result without evidence it meets latency requirements. Live trust response metadata, persistence of verification history, ring admission, retention changes and operational reliance remain separate stages.
