# Detector verification: wins, goals, and priority

Updated 2026-12-30. This is the short version of where we stand, so we do not lose sight of what we have proven, what we are aiming at, and what comes next. Related: `nj-veri12-native-detector.md` in this directory.

## The goal

We want checking a worker's response to cost **half** of what generating it cost. That is a verification-to-generation ratio of **0.5**.

A ratio of 1.0 means proving the work costs as much as doing it, which is useless. Below 1.0, checking is cheaper than the work, and then random checking becomes affordable: check one response in ten and a worker who fakes regularly gets caught, because they never know which one you will check. At 0.5 that arithmetic is comfortable rather than marginal.

## Where we are

- **Native version (the fast one): ratio 0.645 at 512 tokens, 0.736 at 128 tokens.** This is our high watermark. It is exact, honest work is accepted, and deliberately corrupted work is rejected at the exact position where it was corrupted.
- **Python version (the trusted one): ratio roughly 0.75 at 128 tokens, estimated.** It proves exactness at every layer boundary, not just at the end, which is why we trust it as the ruler the native version must match.
- The full Python check at 128 tokens went from **26.05 seconds to 10.70 seconds** in one day, and the latest patch should bring it to roughly 9.2 seconds. Setup is another 20-plus seconds, which only stops mattering when the loaded model is reused across many checks. The native version already reuses it.

Exact checking probably bottoms out around 0.6 at realistic lengths. Getting to 0.5 needs the native version's speed, longer responses (which help on their own, because grouping scales and generation does not), and possibly spending the checking budget on the surprising tokens instead of evenly. That last idea trades exactness for statistics and needs fraud testing before anyone trusts it.

## The decision

**Native integration is now the main line of work.** The remaining Python gains are in the 15-percent class. The Python version is the ruler; the native version is where the speed is. Polishing the ruler while the native version lacks our lessons is the wrong use of time.

**Expert chunking is deferred.** We proved grouping expert work four tokens at a time is exact and about 1.6 times faster for that part, and the patch is applied. Carrying that into the native version can wait until we pick it up again. The lesson is recorded below so it is not lost.

## What we have learned

These are the wins. Each one was proven live, not assumed.

- **Grouping has an exactness boundary, and it is not where anyone would guess.** Expert work grouped up to seven tokens at a time is exact. Eight is not. We use four, for margin, because the proof so far covers one layer thoroughly and the rest by the full-model run.
- **Grouped attention is dead.** It is inexact, the error grows layer by layer, and it eventually flips which token gets chosen. It was only about 20 percent faster anyway. Exactness is not a formality.
- **The grouped expert picker lies.** Asked to pick the top experts for a group of tokens, it returns wrong choices after the first token. We pick them ourselves from the exact probabilities instead. A fast version that trusted the picker would be confidently wrong.
- **Most of our early slowness was copying data nobody needed.** Removing those copies, twice over, took the Python check from 26 seconds to about 9 without touching the math. The native version almost certainly has the same waste in places.
- **Placement matters.** The final head is exact on the graphics card and inexact on the processor. One operation only accepts tokens laid out one specific way and crashes otherwise. The pooled attention needs a specific form of the flash operation that the documentation does not describe.
- **The identity saga is resolved.** The native version disagreed with the installed runtime because of an extra beginning-of-sequence token and because separately compiled arithmetic rounds differently. Reusing the installed backend library made it exact. That is why mode 1 is the only qualified native configuration.

## What the native version already has

The inventory was good news. The native version is small, one patch to the underlying engine plus a runner program, and most of our lessons are either already in it or do not apply to it. It already groups the dense math the same way, already reuses the loaded model across checks, and its attention grouping is exact where the Python one was not.

The one big lesson not in it is expert grouping. Right now it does the opposite, splitting expert work one token at a time. That is the transfer target when we pick chunking back up.

Two cheaper things come first, neither needing a rebuild. The native version allows groups of 16 tokens and we have only ever proven 8, so one run tells us whether a whole lever exists. And we have never split out how much of the native check time is prompt preparation versus the actual checking, which decides where the next win is.

## Priority order

1. Native probes on the existing binary: group size 16, and the prompt-preparation versus checking timing split at 128 and 512 tokens.
2. Reconcile the stale backend copy of the native code and verify it against the real tree before touching anything. Working from the wrong copy is a trap we have already identified.
3. Expert chunking in the native version, when we pick it up. This needs a rebuild and a full re-qualification run.
4. Prompt preparation caching, then thread and placement tuning last.

## Pending and owed

- The full Python run at 40 layers and 128 tokens after the chunking patch, confirming it holds across all 30 recurrent layers.
- Exactness at 256 and 512 tokens in the Python version, including the indexer behaviour at longer context.
- Formal qualification remains blocked on two named items: a norm transfer that has not been independently observed, and contract validation. These are observation gaps, not arithmetic failures, and they stay named until closed.
- Authoritative prompt token IDs instead of the current workaround, Worker App parity, a steered-forgery test corpus, and the Smoke Library consolidation.

## The rule that governs all of it

Calculate unrecoverable harm first. Speculative results get no irreversible authority, and stronger evidence is required before finality beyond the recoverable boundary. Suspicion queues a check; only proof punishes. When exactness and speed conflict, exactness wins until a measured fraud comparison says otherwise, and that decision belongs to the user, not to an optimization.
