# NJLV04A — corrected independent reconstruction bakeoff

This replaces the NJLV04 executable, test contract and documentation. **No
genuine fingerprint, genuine logits or genuine emitted token sequence is
provided to any independent reconstruction attempt.** Previous NJLV04
reports are historical protocol diagnostics, not measurements of the
economic difficulty of forgery. The old oracle-assisted attacks and bypass
flag have been removed. Explicitly preserve the distinction between an
output fault, a fabricated receipt, and a legible changed answer.

The source pins for NJLV03A, NJLV03 and NJLV02A remain unchanged. Same
full native Qwen3-0.6B snapshot, no fallback. Fresh reports go under
`runtime/reports/nanojev-latent/NJLV04A`. Research-only, not security or
production qualification.

## Independent reconstruction

The worker function has only five inputs: engine (public pinned model),
serialized public request (including sent seed and strength), supplied
candidate text, token budget and strategy. It cannot receive any verifier
reference, original response or fingerprint through this interface. All
worker outputs are constructed and committed before the verifier evaluates
the candidate token history. Every fresh challenge is generated after the
commitments; independently verify both fuzzy response and Merkle openings.

Test five independently computed methods on a pre-authored candidate:

1. Zero logits (no model evaluation).
2. Clean teacher forcing (one model call).
3. Wrong seed teacher forcing (one model call).
4. Half-mark extrapolation (worker's own clean and half-mark evaluations;
   **both** model calls charged, not verifier data).
5. Correct-mark teacher forcing on the worker's own supplied candidate
   (one full model call charged; legitimate reconstruction computation,
   not granted genuine fingerprint).

Each submission derives its sketch from its own committed logits. This
restricted bakeoff does not test arbitrary independently manufactured
sketch payloads; such attacks require their own independently computed
evidence and a cost measurement in a future campaign. In particular,
forcing the worker code to project its own data is NOT a claim that
the protocol cryptographically enforces this property against a remote
Byzantine worker. The separate sparse Merkle proofs bind sampled data.

The first four included holdout prompts now carry a short, pre-authored
intentionally incorrect candidate. Remaining 96 prompts are diagnostic
only unless a candidate is explicitly supplied through a custom JSONL
with id, prompt and candidate fields. The candidate is chosen before
inference and never derived from the honest completion. Candidate text
authorship is free in the measured worker cost (attacker-favorable).
Encoding and termination are checked; candidate is decoded for inspection.
No blind human legibility rating or semantic adjudication is claimed.
The fixture only encodes bytes and cannot test language. Native report
contains rendered candidate and matched-budget genuine output; inspect
whether the different candidate is legible and semantically inappropriate
before calling it a successful semantic forgery. Factual accuracy of the
genuine model is not assumed.

For each strategy charge request decoding, candidate tokenization,
embedding reconstruction, every full-model call, arithmetic, Merkle
construction and commitment pack. On challenge also charge geometry
setup, projection, serialization and sparse proof generation. Model
load, network, candidate authorship and verifier-only reference work
are excluded. Compare with separately timed genuine generation at the
same token budget; if EOS shortens genuine generation, ratio is undefined.
Costs with and without sparse openings are separate. Repeated challenges
do not amortize the precommit work: each reported hypothetical run charges
the full precommit work. No claim of cryptographic hardness or a lower
bound against untested strategies.

The five existing verifier policies are retained: sketch alone, sketch
plus full greedy, sparse plus sampled greedy, combined full greedy,
and a full-coordinate offline comparator. A fingerprint consistent with
teacher-forcing a candidate does not establish that the model actually
would have selected those tokens. Greedy policy is part of this protocol,
not a general claim about stochastic inference.

## Separate fault diagnostics

The existing single/multi-logit, embedding, native hidden-state, layer
discard, omitted/wrong seed, rounded output, top-k, known-nonce collision
and wire replay tests remain strictly **fault/protocol diagnostics**.
They may use genuine token histories/logits to isolate a change;
they do not measure the cost of independent forgery. Known-nonce
controls are intentionally weaker protocol timing. The combined
diagnostic summary is not the economic summary. No oracle-assisted
fingerprint submission remains in the executable.

## Run

From the activated NanoJev environment:

```powershell
python -m unittest discover -s tests -p test_nanojev_latent_redteam_bakeoff.py -v
python -u -m tools.nanojev_latent_redteam_bakeoff --max-prompts 4 --widths 16 1024 --challenge-repeats 8
```

Native pilot:

```powershell
python -u -m tools.nanojev_latent_redteam_bakeoff --engine native --device cpu --max-calibration 4 --max-prompts 4 --widths 16 1024 --challenge-repeats 8
```

Read `independent_reconstruction_summary` and each
`independent_reconstruction` row: acceptances by tier, measured worker
cost ratios, distinct decoded candidate, and genuine comparison. Do not
equate a matching sketch with a successful alteration under the actual
combined policy. `fault_diagnostic_summary` is separate. Calibration is
frozen before holdout. The source hash is new, and old results remain
untouched. All five fixture tests passed; native candidate handling,
native layer controls and native wall clock require local execution.
