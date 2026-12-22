# NJLV20 signed completion pilot

NJLV19 accepted a transferred differential signal. This independent control removes the latent channel. It changes the trust assumption and retains the cost of NJLV11B's exact token control on a second machine in a deployment. It does not provide a single-worker proof or evidence of physical execution.

Run from nanojev with previous NJLV tools through NJLV19, the pinned local Qwen3-0.6B snapshot and cryptography >= 40.

    python -m unittest discover -s tests -p test_nanojev_signed_completion.py
    python -u -m tools.nanojev_monitor_bakeoff

The benchmark creates two ephemeral Ed25519 key pairs, sharing the CPU model process for convenience. It deliberately simulates compromised roles in negative controls. Never deploy the harness as a trust boundary. Production would require independent custody, pinned public keys, an authenticated scheduler and durable, atomic request consumption. Different keys alone do not demonstrate independent control.

## Protocol

Requester selects the exact prompt IDs, model digest (revision, files, tokenizer, template, dtype), greedy budget and random 32-byte nonce. The requester must keep its own immutable request and instantiate one Pending for that job. A worker generates greedily and signs G followed by the canonical request and completion IDs. A monitor verifies that signature, checks its local model identity and checks every claimed token via one causal forward pass, including the full output vocabulary. It signs M and the same transcript only upon equality. The monitor may return both signatures and IDs directly to the requester. Only render IDs returned by Pending.accept with the pinned tokenizer. Discard any separate text. No quorum fallback. A compromised signer can block completion.

For a fixed deterministic causal model and tie rule, any different valid sequence has a first differing token. At that position the prior prefix is identical so the honest check requires the original greedy token. Stop validation excludes early truncation and trailing data. This relies on agreement of numerical semantics. Native floating point schedules can disagree on close choices. An honest monitor guarantees only its own batched contract. Requiring both signatures protects the statement under the honest signer's contract, assuming authentic public keys and unforgeable signatures. Two colluding signers can certify arbitrary structurally valid IDs. No claim about factual accuracy.

## Measurement

The ordinary batched check is the monitor inference itself. Requester timings cover creation of pending state and local packet validation on repeated receipts, excluding prompt preparation, tokenization, key enrollment, transport and rendering. The response includes a two-byte token count, four bytes per ID and two 64-byte signatures. Request and forwarding bytes are serialized payload sizes. Four prompts from NJLV16 are regression cases. Negative cases include an independently generated alternate answer and edits to first, middle and last positions. No statistical security level follows from this sample.
