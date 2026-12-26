# DET12 — Multiresolution verification bakeoff

Additive experiment. DET11B and existing runtime files are unchanged.

## Run

From Main Computer root, in the existing virtual environment:

    python -m unittest discover -s tests -p test_det12.py
    python -u -m tools.det12 --smoke
    python -u -m tools.det12 --replay
    python -u -m tools.det12 --native

Replay reads runtime/reports/det11b/captures_v655.jsonl, already produced by DET11B.
It defaults to F0, all 16 dev tasks, 20 paired trials per attack. Native defaults
to four F0 tasks, one from each subject, one trial each of honest/single/cluster,
and all nine arms. Native requires the same local GGUF blob and a working
PythonModel. It uses one loaded model, one GPU layer, 32768 context, 2048 batch,
512 microbatch, 6/6 threads. It verifies serial repeatability before trials.
The native reference is freshly measured, not read from an older capture.
Native runs may take considerable time. To reduce the first run:

    python -u -m tools.det12 --native --limit 1 --policies A0_serial A1_fixed B1_exponential C1_binary D1_cantor

To broaden replay: --framings F0 F1 F2 F3 F4 F5. To broaden native: --limit 0
--trials 3 --attacks honest single cluster diffuse alternating. Specify
--dataset to override the input and --output to choose a fresh output directory.
The native scorer retokenizes the raw DET11B prompt (not a chat template), because
v655 didn't preserve exact prompt IDs. Native scores are not claimed identical
to DET11B. No new completion generation is required.

## What each arm does

A0 exact sequential scan; A1 full batched scan then ranked serial audit;
A2 random exact audit; B1 1,2,4,... forward scan capped at 64 then ranked audit;
B2 adapts forward batch by tail rank / accumulated rank; C1 full scan followed
by binary depth-first refinement; C2 priority-queue binary refinement; D1
randomly defers a third at every subdivision; D2 priority-guided Cantor with
random early reopening. Both Cantor variants keep deferred regions on the
frontier and can return to them. No interval is declared authentic merely
because it is omitted. All arms stop at first serial discrepancy or exhaustion.
No live Worker trust or market decisions are changed.

The probability chain rule gives log p(xy|P)=log p(x|P)+log p(y|P,x).
It does not make different native batch histories bitwise equivalent.
Every native region is evaluated under its full actual prefix. Adjacent screen
queries reuse state, while backtracking resets/replays; serial audits always use
a serial continuation prefix. Native checkpoint save/restore is NOT enabled
until recurrent state restoration and next-token-row equivalence qualify.
The score of a region is not the independent evidence of its tokens, nor does
re-scoring an interval acquire a second copy of an already verified bit.

## Evidence and budget

Committed claims are serial-reference scores plus controlled synthetic
displacements, not actual adversarial model executions. The evaluator-only
planted locations are never provided to a policy. Audits compare raw full-vocab
token log probabilities to the committed claim; 1e-5 nats default serial
repeat tolerance catches numerical differences, not semantic falsity.
A coherent alternate completion, a different model, or forged hidden state
requires separate evidence. Seeds are reproducible experimental seeds, not
cryptographic commitments or unpredictable live Worker challenges.

Tail calibration uses absolute serial-vs-64 discrepancies of other DEV tasks
of the same framing (all framings of the target task excluded).
The adaptive accumulator is a scheduling heuristic; its values are NOT
independent bits of evidence or a calibrated sequential hypothesis test.
The arms use the same claim, attack placement and cost fractions. Each arm
logs queries, timings, target counts, prefix replay and prompt decode counts;
the frontier reports 0.25/0.5/1/2 times the complete serial-reference scoring
cost. Budget decisions happen between operations: do not use a result until
its entire query has completed. The cutoff charges time in an unfinished
query even though its results are unavailable. Report both false alarms and
planted-location catches; worst observed subject/attack is descriptive, not
a minimax guarantee. No estimated bits of verified truth are presented.

Replay is only a two-endpoint PROXY: batch-64 observed discrepancy reused for
all nonserial screen sizes, serial value for batch 1. Captured full score time
is apportioned to completion targets plus replayed continuation tokens; prompt
cost is not separable. It cannot measure intermediate batch or actual
prefix-replay costs. Native runs measure calls including prompt/replay/reset,
decoding and logprob calculations; model load, reference acquisition, policy
bookkeeping and report I/O are excluded from the scoring-time budget. No
native qualification is implied by the replay or mock scorer test.

Results go into a fresh runtime/reports/det12/<run>/trials.jsonl and summary.json.
Each trial is flushed incrementally; incomplete runs retain their trace but
are not resumable. Stdout ends with compact comparison. Keep prior DET11B
captures intact. Native optimization of snapshot/restore, hybrid policy
learning, independent Worker histories, and held-out qualification remain
future gates rather than invented evidence.
