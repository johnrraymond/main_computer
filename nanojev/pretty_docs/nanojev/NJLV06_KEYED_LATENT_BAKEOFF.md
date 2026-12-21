# NJLV06 — private keyed signal with a nuisance noise field

Use the already pinned Qwen3-0.6B full native FP32 inference backend from
NJLV02A, NJLV03A and NJLV05. No GGUF, llama.cpp, compilation or new downloads.
All prior source pins are enforced. This experiment is additive.

The requester-private signal is a request-specific pseudorandom signed pattern
selected by a fresh secret key, not encryption of an arbitrary user payload.
The independent background field is a continuous approximately Gaussian noise
field generated via domain-separated SHAKE256 and normalized to unit RMS. At
target total relative RMS t, noise-to-signal RMS ratio r, and base embedding RMS
b, the target signal amplitude is b*t/sqrt(1+r^2). The nuisance amplitude is r
times that. The actual FP32 perturbations are measured, including total RMS
and the ratio. An equal-total-RMS independent noise control measures whether
the detector is merely responding to a similarly sized perturbation.

Only the dense marked embedding frame and generation budget enter the worker
function. The worker returns committed token IDs and full raw logits. The
requester checks the commitment, runs the complete marked and nuisance-only
reference on the same received token history, and privately projects both
using two signed bucket banks. The transformed signal is the difference from
the **nuisance-only** reference, not from the original clean input. A fresh
private projection secret is drawn after commitment and is shared only
locally between widths for paired comparisons. The generator key, decoy
field key, detector projection secret, nuisance baseline and private
reference never go to the worker or report. This is an in-process protocol
boundary, not an enforced isolation mechanism.

A randomly selected unrelated *encoding* key must define a different
expected mark with the same background. Applying a different projection to
two matching arrays is not a discriminator. For each holdout we compute
the unrelated reference only on the requester side, with the same nuisance
and signal amplitude and the same private projection as the genuine score.
The noise-only and unmarked evidence controls use a sequential evaluation
on the same history. Wrong-key controls do not receive a genuine fingerprint
or issue worker requests. The inconsistency control verifies that a different
reported final token cannot pass the frame binding or complete independent
greedy relation, even if the raw evidence has a matching private signal.

Calibrate numeric residuals separately for each amplitude and noise ratio on
disjoint prompts, including marked and nuisance sequential-vs-batch controls.
Freeze both raw and projected residual thresholds before holdout. The same
full raw evidence and reference passes are reused for all widths; charge online
projection costs separately and account for diagnostic control passes outside
online verification. A parameter arm qualifies if the legitimate full and
projected references agree, every greedy token agrees, the completion is
unchanged from clean generation, unmarked/background-only/equal-energy noise
are rejected, all unrelated keys are rejected, and the inconsistent-token
control fails both gates. Nonqualifying arms are valid measured research
results, not silently retuned. The report summarizes each relative/ratio/width
combination and retains actual wire bytes, costs, RMS signal/residual
separation, and counts. No exact detector secrets are retained.

The worker sees the total marked representation. If it knows the original
embedding, the overall perturbation can be observed. These controls estimate
legitimate detection and independent-key discrimination, **not cryptographic
hiding or an attacker's probability of recovering the key or fabricating a
receipt**. The full requester-side reference and full raw logit transmission
remain necessary in this baseline. No security-bit or multiplicative
independence claim follows from the small number of correlated trials.

## Run

From NanoJev, using the existing native model environment:

```powershell
python -u -m tools.nanojev_keyed_latent_bakeoff --engine native --device cpu --max-calibration 2 --max-prompts 2 --max-new-tokens 12 --relative .001 .005 .02 --noise-ratios 0 1 4 16 64 --widths 256 1024 4096 --wrong-keys 4 --include-text
```

For a shorter pilot use only --relative .001. The report is printed before
load, updated after each calibration and holdout, and stored under
runtime/reports/nanojev-latent/NJLV06. MEASURED_RESEARCH_ONLY means the
sweep finished, not that every parameter setting qualified. Fixture mode
must be labeled FIXTURE_ONLY and does not establish native Qwen behavior.

```powershell
python -m unittest discover -s tests -p "test_nanojev_keyed_latent_bakeoff.py" -v
```
