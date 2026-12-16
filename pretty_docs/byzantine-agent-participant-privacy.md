# BA05UI03 — Participant identity privacy

## O — Governing requirement

The Hub retains the canonical wallet identity for accounting, evidence attribution and trust estimation. A Requester/Agent must receive a random opaque participant reference, never a Worker wallet address or an unkeyed, wallet-derived identity hash. A participant reference is not authentication, authorization or a payment destination. Correlation is allowed only within the intended assessment scope, where it is needed to review previous responses and trust changes. Cross-scope correlation must not be enabled by a globally shared public identifier.

## F — Implemented offline scope

The existing Stable Hub Lab capture is an operator-side synthetic fixture, not an Agent response. The checkpoint adapter recomputes and checks the three captured wallet estimates from the original internal facts, then creates a new projected observation set before writing any Agent campaign file. Each wallet receives a random `worker-` reference with 128 random bits, unique within that campaign and unrelated to the wallet address, seed or balance. The source wallet ordering is not preserved in the projected participant list. All outstanding responses from that wallet carry the same reference in a campaign. A new campaign uses a new assignment. The saved projection is immutable within the run and provides stable identifiers during pause/resume and replay.

The projection contains only the participant reference, policy names/versions, three proxy estimates, observed history counts and historical arithmetic queries/results. It excludes wallet addresses, raw balances, wallet-bound input-revision hashes, raw wallet facts, evaluator records and the reverse mapping. The Agent observation journal, review receipts and completed records use the reference. Original capture hashes are validated before projection; the campaign validates the projected copy's digest thereafter. Three numerical scores remain unchanged and correctness trust remains unknown. Verification does not change financial facts or grant authority.

Pre-existing checkpoint campaigns created before this change may contain wallet identifiers in their journals and copied checkpoints. They are preserved as historical evidence, not silently rewritten. The updated smoke host refuses their inspection/replay; start a new campaign from the unchanged original capture. No old files are erased, nor can prior disclosures be undone. Other synthetic WEC designs retain their existing non-wallet fixture identities. The operator's capture and evaluator directories remain private inputs; the local CLI and filesystem are not access-controlled by the smoke UI. This is an interface and data-minimization boundary, not an OS sandbox or proof of anonymity against side-channel correlation.

## M — Ownership and future live contract

The offline projection belongs to `tools/byzantine_agent_checkpoint.py`, executed by the local lab host at capture-to-campaign handoff. The existing campaign journal and MCEL renderer consume only the projected identity. No production Hub, wallet, payout or estimator code is changed.

When adding live Hub trust metadata, preserve this rule in the Hub's authenticated Requester-facing projection. Generate and persist an opaque reference per canonical wallet **within an authorized requester/cluster scope**, reuse it for that requester's historical attribution, and keep any reverse mapping exclusively inside the Hub. Bind result and evidence references to their authorized scope. Do not publish the private mapping, raw financial inputs or wallet-derived digests. The current production trust-metadata path is not implemented or qualified by this patch. Random references do not prevent all correlation through independently visible trust/history or timing observations; minimize those disclosures and qualify scope isolation separately.

## Qualification

Run:

```powershell
python -m pytest -q --confcutdir=tests tests/test_byzantine_agent_checkpoints.py tests/test_byzantine_agent_checkpoint_defaults.py tests/test_byzantine_agent_live.py tests/test_stable_hub_trust_checkpoints.py tests/test_stable_hub_wallet_trust.py
```

Opt-in browser tests use `BA_BROWSER_TEST=1`. Coverage includes repeated identity within one campaign, cross-campaign separation, random reference uniqueness, unchanged proxy scores, private-field omission, raw-wallet absence from campaign artifacts and response payloads, original capture preservation, replay/resume and rejection of unprojected historical campaigns. Production requester isolation and live Hub identity persistence remain separate requirements.
