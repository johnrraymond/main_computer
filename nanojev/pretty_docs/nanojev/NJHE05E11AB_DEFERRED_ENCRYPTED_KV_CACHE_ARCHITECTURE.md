# NJHE05E11A/B — Deferred encrypted KV-cache architecture

Decision recorded: 2026-12-11.

## Disposition

E11A (packing density) and E11B (stage-major resident scheduling) are retained design requirements for the wider encrypted KV-caching architecture, not immediate standalone implementation tasks. Both exploit shared cryptographic work rather than reduce the intrinsic cost of a single encrypted inference. Do not block E11C on either. No implementation or new acceptance run is authorized by this record. They are understood mechanisms, not claims of live qualification at the proposed scale.

## Qualified starting point

NJHE05E8 qualified canonical GPU program reuse across four identical squaring operations. NJHE05E10 returned `PASS_BATCH_THROUGHPUT` in `runtime/reports/nanojev-he/NJHE05E10/resume-20261211T225923568681Z-e30bd9/report.json`. The isolated Coarse3 attention circuit processes two distinct four-token requests under one cryptographic context in 32,768 slots (feature width 4,096, eight token lanes). Both input orders passed. Mean warm batch latency 98.686 s; amortized 49.343 s/request; wall throughput gain 2.03725x against serial warm singles. Thirteen bootstraps per batch; 15 warm loads and three canonical resident hits. Selected main/bootstrap register profile 2048/2048. The wider backbone and production security remain unqualified.

## E11A — Packing density (DEFERRED)

Use the natural isolated attention feature width of 16 heads × 128 dimensions = 2,048. Investigate 2,048 × 16 lanes instead of 4,096 × 8 lanes in the same 32,768-slot ciphertext. For four tokens per request this gives a proposed capacity of four independent requests rather than two. Reconstruct layout-dependent rotations, broadcasts, masks, reductions, causal masking and output extraction. Preserve per-request semantics and the existing numerical gates. Confirm independent requests in different lane orders, no cross-request contamination, no intermediate decryption, and resource consumption on the actual GPU. This layout is a candidate for isolated attention, not a proven universal layout for all backbone operators or longer contexts. Same-key batching is not multi-key computation. Target: four requests in the current ciphertext capacity without proportional increase in bootstrap work; no speed or capacity claim beyond the E10 evidence until measured.

## E11B — Stage-major resident execution (DEFERRED)

Replace the batch-major schedule (load stage, execute batch, release, repeat for every batch) with stage-major scheduling (load one stage, execute eligible ciphertext groups through that resident program, then release before advancing to the next stage). Preserve canonical artifact and context identity, public constants, input/output level contracts and request-specific ciphertext state. Use bounded queues, backpressure and memory limits; no simultaneous residency of multiple GPU programs is assumed. Test 1, 2, 4, 8 and 16 ciphertext groups progressively, stopping at the first resource or correctness limit; report the highest confirmed capacity rather than extrapolating. Compare matched serial controls using actual wall latency, per-request completion latency, aggregate throughput, load counts, peak GPU/host memory and accuracy. E8 proves same-program reuse within one request; cross-batch stage-major scheduling is still unqualified. Do not confuse amortized cost with individual completion time.

## Integration with encrypted KV caching

The larger scheme serves repeated inference when a game-state prompt changes only in part. Reuse valid per-layer encrypted K/V for unchanged causal prefixes; recompute the affected suffix after the earliest changed token or position. Cache identity must include model/checkpoint and adapter identity, exact prefix and positions, attention configuration, packing layout, cryptographic context/key domain, and compatible level/scale metadata. Never reuse stale K/V or transfer encrypted state across incompatible contexts. Packing and stage-major scheduling are complementary execution mechanisms, not themselves KV caching. Integrate them with cache-aware request grouping, bounded residency and invalidation rather than adding independent competing scheduling systems. Validate cached-vs-uncached numerical parity and repeated-game-turn throughput before admitting the combined architecture. No production security claim follows from same-context laboratory execution.

## Active work

Proceed directly to NJHE05E11C: operation-level ciphertext depth and scale accounting, avoidable refresh elimination and bootstrap-count reduction on the qualified control. Retain existing cryptographic parameters and numerical acceptance; target fewer than 10 bootstraps, with five or fewer as a later research objective, not a guarantee. Resume E11A/B when implementing the wider encrypted KV-caching and scheduling architecture. Do not require completion of E11A/B before E11C or treat them as abandoned.
