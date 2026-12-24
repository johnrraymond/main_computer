# Worker dial section and calibration GLM

Date: 2026-12-23. Status: wired into worker app 2026-12-23 (dial region, Calibrate
button, observation shape, single-flight calibration record,
offer advertisement). Live calibration click on user machine owed. Mockup image:
`worker-dial-mockup.png` in monitor delivery files. Real calibration
example slug: `20261223-000147-worker-calibration-9f45e76f`,
model `qwen4:35b-a3b-q4_K_M`.

## What the worker sees

The dial section is one panel in the worker app. It shows variables
the worker acts on, not raw timings alone:

- Speed promise slider. Example: bucket 8 short, 6 long, promised
  8.07 completion tokens per second overall. Context pills show
  advertised bucket by window: 0 ctx 8, 2k 9, 8k 7, 16k 6 in the
  example run. Text states Hub pays only if promise kept and
  two-times predicted time terminates the session.
- Discount dial. Example 0.75. Effective price equals base price
  times dial, adjusted by reliability bucket in matching.
- Base price slider. Example 50 credits.
- Price-under metric. Example warning: based on reliability 0.50,
  price under 50 to catch a job. This is required so a new or
  low-reliability worker can see the price that gives cheap trials a
  chance to recover reliability instead of being doomed by two misses.
- Reliability big number and context buckets. Example overall 0.50,
  small <=2k 0.50 samples 0, large <=32k 0.50 samples 0. Text states
  cheap trials recover reliability; empty, partial, or over
  two-times pays zero and reliability falls. No partial-payout rule
  exists; no script or small partial is non-follow-through.
- Calibration GLM card with equation, measured prefill and decode at
  long context, advertised long bucket, Calibrate button, and View
  calibration report button. Calibrate text states one shared model,
  warmup discarded, cache off, windows 0-16k.

## GLM

Calibration parameterizes a general linear model of total time:

```text
prefill_seconds(C) = a0 + a1 * C
decode_seconds_per_token(C) = b0 + b1 * C
total_seconds(C, N) = a0 + a1*C + N*(b0 + b1*C)
                    = a0 + a1*C + b0*N + b1*C*N
C = context tokens
N = completion tokens
```

Example fitted parameters from the real run above:

```text
a0 = 2.333 seconds
a1 = 0.001173 seconds per context token
b0 = 0.10196 seconds per completion token
b1 = 0.000002190 seconds per context-completion token pair
total(C,N) = 2.333 + 0.001173C + 0.10196N + 0.000002190CN
```

Advertisement derives from GLM, not one fixed speed:

```text
measured_tps(C) = 1 / (b0 + b1*C)
promised_tps(C) = 0.9 * measured_tps(C)
advertised_bucket(C) = floor(promised_tps(C)) below 10;
                       floor to nearest 5 at or above 10
estimated_time(C,N) = total_seconds(C,N)
termination_bound(C,N) = 2 * total_seconds(C,N)
```

Measured example: decode 9.93, 11.27, 10.27, 7.16, 8.11, 7.70 TPS
at 0, 1k, 2k, 4k, 8k, 16k; prefill 1.69, 4.29, 4.79, 6.70, 11.83,
21.06 seconds. Single-run noise exists; wiring must smooth or repeat
and bucket conservatively. Do not promise a lucky window.

## Calibration rules

- Calibration is part of worker setup so UI can see what speed the
  worker should offer. It cannot truly be forced; flow looks
  mandatory, backend facilitates recalibration after termination,
  Hub punishes lying through payout gate, two-times termination,
  reliability fall, and matching consequences.
- One shared larger-model runtime. Never per-chat or per-click model
  loads. State machine cost before run.
- Warmup generation discarded. Cache prompt off for calibration.
  Direct llama-server timings only: prompt_ms for prefill,
  predicted_ms and predicted_per_second for decode. Missing timings
  is named failure, not slope invention. Slope method failed live
  under cache reuse and completion cap; do not reintroduce it.
- Windows measured 0, 1000, 2000, 4000, 8000, 16000 context tokens
  until larger windows are bounded and proven. Server context size
  must exceed max window.
- Absurd curve verdict fails. Zero, negative, or implausibly high
  decode rate is not PASS.
- Report is slug-protected HTML with graphs, numbers, fully qualified
  native path printed, encoding utf-8, render screenshot proof for
  authored HTML changes.

## Wiring contract when built

Backend record fields: model, calibration slug, timestamp, fake flag,
rows by window, GLM parameters a0/a1/b0/b1, promised TPS by window,
advertised bucket by window, prefill seconds by window, reliability
start, price-to-catch, calibration freshness/stale state.

Worker UI actions: Calibrate starts bounded calibration and updates
dials from record; speed promise slider cannot exceed advertised
bucket without explicit warning that Hub punishment applies; discount
dial and base price publish worker profile; price-under metric
recomputes from reliability; View report opens slug report.

Requester and matching see bucket by context, estimated time from
GLM, price, reliability bucket, ring, cache slot if advertised.
Hub measured completion rate separates prefill from decode, payout
only if promise kept, two-times bound terminates, reliability updates
by context bucket, facilitated recalibration offered after
termination.

Acceptance when wired: actual rendered worker app screenshot through
real entry point, real calibrate button click path traced button to
allowlist to dispatch to handler to render, no mocked route for the
delivered surface, unit tests for GLM fit and bucket derivation, and
live calibration run on user machine for final values.

## Integrated economics lab

Command:

```powershell
python -u -m tools.stable_hub_lab.integrated_economics --fake
```

One ledger drives calibration GLM advertisement, matching,
completion timing, payout gate, reliability update, blackball
proof, whitelist, offered filtering, dashboard state. Fake workers
labeled fake. Live Hub matching seam remains named owed until lab
drive uses real Hub endpoints.

## Inverse-speed grace baseline

Hub enforces inverse advertised speed, seconds per completion
token, not tokens per second directly. Short-script fixed noise
biases measured inverse speed high. Simulation
`python -u -m tools.inverse_grace_simulation` baseline: grace bound
equals GLM predicted seconds plus fixed 2.0 seconds plus 25%
proportional slack. Honest pass 97.9%, liar grace pass 4.7% in
simulation; strict predicted bound honest pass only 27.6%.
Two-times predicted remains outer termination bound. Payout and
reliability use excess beyond grace, not raw short-script noise.
Immediate bias update: bias_seconds = 3.0 * 32 / (32 + completion_tokens),
added before fixed/proportional grace so honest pass approaches
99.9% while long scripts get little free slack.
