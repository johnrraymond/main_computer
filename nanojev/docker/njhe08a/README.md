# NJHE08A — Actual game smoke wire-size gate

Scope: only the `combined` campaign of `tools.nanojev_sc26a_execution_smoke`
(`nanojev.sc26a.execution-smoke.v1`). Use existing completed campaign receipts,
not the NJHE06A scout, NJHE07B1 head reference, synthetic prompts, matched math
campaign, separate strategic/execution campaigns, precheck/calibration, donor
construction or restoration. No changes to the game or model. The game smoke
itself continues to operate as before; only the prospective private inference
workload is pruned using NJHE07B1's selected decision dependency contract.

## Run

From the repository root, apply the ZIP using `new_patch.py`. From `nanojev`:

```powershell
docker\njhe08a\run.ps1 -Python $py
```

Automatically chooses the most recent SC26A execution-smoke report containing
its completed combined run. To select an exact existing report:

```powershell
docker\njhe08a\run.ps1 -Python $py -SmokeReport "<actual SC26A-execution-smoke report.json>"
```

Requires the accepted NJHE07B1/1A code, the original game smoke `report.json`,
`combined/decisions.json`, `combined/predictions.jsonl`, and context receipts.
Only the pinned locally available tokenizer is loaded; no model, Docker,
network download, GPU, training, bootstrap or new campaign is launched.
`cryptography` must be installed in the chosen Python environment. Missing
smoke evidence or tokenizer is an explicit blocker; no automatic expensive
fallback. A partial outer report is usable only if the combined campaign itself
has complete recorded decisions, replay transition counts and sampler coverage.

The runner replays the original configured stage winner, active channels,
selected arm, five W values and both option orderings against the archived
90-readout comparison, and regenerates the exact prompt hashes. It checks token
IDs and A/B label IDs against the existing pinned tokenizer and receipts. It
reports source hash differences (including unrecorded source hashes); even if
replay matches, this is historical smoke evidence, not current live qualification.
The report does not copy prompt text or secret keys.

## Scope of the bakeoff

Hard reference budget: ten times the original UTF-8 prompt bytes per unique
input group. Count a request once for its shared neutral/signed input; include
both required output pairs. Also sum across each real institutional decision.
No budget averaging may conceal a per-input violation.

- Actual local AES-256-GCM envelope measurements for exact UTF-8, DEFLATE UTF-8,
  losslessly packed 18-bit Qwen token IDs and DEFLATE packed token IDs. Each
  uses a 16-byte session ID, 8-byte sequence, 1-byte format, 12-byte nonce and
  16-byte authentication tag; encrypted metadata contains token count, arm
  mask and two label IDs. The response control carries the recorded A/B logits
  as binary64, plus arm mask. Exact roundtrip is checked. This is an application
  frame reference, not network packet capture; setup/rekey, transport framing,
  retransmits, actual encrypted model outputs and conversion traffic are not
  measured. Response size is the same for every control and measured once per
  group. Keys never leave the local control. No claim that a worker can
  decrypt AES-GCM homomorphically or that ordinary AES decryption is allowed.
- Direct CKKS static representation estimates at the pinned 65536 ring, 32768
  real slots and 28-bit RNS limbs, at 1/4/12/33/64 limbs. Dense embedding
  layout is optimistic. Count raw uint32, bit-packed two-polynomial and
  hypothetical seeded one-polynomial representations. Also show token-ID-only
  seeded cost, which does not implement encrypted embedding lookup. These are
  representation estimates, not entropy bounds, actual serialized artifacts,
  backend-supported parameters or security certificates. One limb is a size
  reference, not an executable model schedule. No need to construct infeasible
  ciphertexts to reject the enumerated representations on their byte budgets.

`PASS_SMOKE_WIRE_SCREEN` means the exact smoke replay and byte accounting ran.
It does NOT mean a compact private inference path exists. All controls remain
unadmitted. The measured formats can inform a hybrid HE candidate but are not
that candidate. No worker receives plaintext or an AES key in an HE test.

## Retained decisions and next live gate

No generic cipher benchmark qualifies an inference technique. Candidate work
must preserve the same actual smoke prompts and exact A/B semantics. AES
transciphering and RtF/HERA/Rubato are graylisted pending a runnable adapter
which converts compact wire input into the **same** encrypted model input
without worker plaintext. Approximate arithmetic cannot silently perturb
integer token IDs or replace the token-to-embedding operation. If a candidate
instead encrypts embeddings at requester, its *entire* wire payload must pass
the original prompt-byte limit, including any representation/quantization
metadata. If a candidate uses client participation, count every recurring
message and do not silently relax the trust boundary.

The RtF implementation is https://github.com/KAIST-CryptLab/RtF-Transciphering
(HERA/Rubato, Lattigo). It is not a Cerium-compatible adapter as supplied.
AES research reference: https://csrc.nist.gov/Presentations/2023/mpts2023-day2-talk-fhe-aes-transcipher
Neither published throughput nor a generic cipher benchmark substitutes for
this exact token-to-embedding-to-selected-logit path. Do not build a new
cipher, bypass integrity, or mark external research implementations admitted.

Next discriminating test: one representative actual smoke input, with the
same exact tokenizer, model embedding table and selected-logit contract;
measure real serialized request, response and intermediate messages, worker
conversion and lookup latency, requester cost, resident peak RAM/VRAM, key
setup/reuse, numerical error and decision parity. Reject on any hard gate;
expand only surviving candidates to the remaining actual smoke inputs. No
bootstrap sweep until ingress is feasible. No automatic whitelist changes.

Results: `runtime/reports/nanojev-he/NJHE08A/run-*/report.json` and
`wire-measurements.json`. No production files, model or game source modified.
