# Homomorphic game inference — experimental frontier

NJHE09I · 14 December 2026 · Space Captain

**The experiment has reduced an eight-choice scoring problem to a weighted sum per choice. The open question is whether that sum preserves the decisions that matter in play.** The current evidence comes from synthetic teachers. The projected 54 ms applies to one proposed encrypted scorer at Qwen3-0.6B's input width. It does not measure an encrypted forward pass through Qwen.

## What moves offline

The objective is to eliminate arithmetic while preserving game utility. Start with a teacher and ask which parts of its behavior the game actually needs. During calibration, run the teacher over representative states, subtract the mean of each state's eight scores and fit a linear map with a bias. Subtracting the same value from all eight scores preserves their ordering.

At decision time the input owner supplies the current vector and a weighted summary of earlier vectors. The frozen fit weights history position t by 1/√t, counting from the oldest position at t = 1 and normalizing the weight vector to unit length. For hidden width h the scorer evaluates

    features = concatenate(current, weighted_history)
    scores   = A × features + b          A has 8 rows and 2h columns

This replaces the teacher's runtime computation for one fixed question. It learns from teacher outputs. NJHE09I has yet to derive an equivalent circuit directly from pretrained weights. Neither language generation nor arbitrary questions are covered.

The distinction matters when the game changes. Two histories with the same weighted summary and current vector must receive identical scores, even if the teacher would choose different actions. A rotation of those features cannot recover information already discarded. Test richer summaries separately from changes of basis.

## What survived compression

[Campaign and reproduction commands](../docker/njhe09i/README.md) · [Scorer and gate](../docker/njhe09i/minimum.py) · [Metrics](../docker/njhe09h/context.py)

Screening froze 1,536 calibration sequences, exponent 0.5 and full width. Confirmation used seeds 62029403 and 62029404 across three shapes and five weight regimes. Each of the 30 cells evaluated 128 sequences and 128 replacements with the current vector fixed. The following values come from the confirmation summary in `runtime/reports/nanojev-he/NJHE09I/report.json`.

| Fit | Pair agreement | Winner agreement | History cosine | Worst cell pair agreement |
|---|---:|---:|---:|---:|
| H uniform baseline | 82.89% | 61.85% | 0.479 | 69.70% |
| I full | 86.48% | 68.44% | 0.644 | 74.83% |
| I half | 85.60% | 66.61% | 0.576 | 74.72% |
| I quarter | 81.84% | 58.49% | 0.291 | 73.58% |
| I eighth | 76.55% | 49.87% | 0.077 | 70.23% |

History cosine measures alignment between teacher and scorer changes in pairwise score margins. Half width lost only 1.82 percentage points of winner agreement but lost 0.068 of history cosine, exceeding the 0.030 tolerance. Full width alone qualified on this grid. Intermediate widths remain open. H used 192 calibration sequences and a different fit, so the gain over H cannot be attributed to history weighting alone.

The 28-layer synthetic group reached just 58.36% winner agreement at full width. Its hidden width was 32 and sequence length was 16. The other groups differ in shape, so this comparison cannot isolate depth.

### When should the winning action change?

A separate diagnostic replayed the confirmation pairs. Of 3,840 pairs, 1,556 changed the teacher's winner. Among those 1,556, the full scorer selected the new winner in 858 cases (55.14%) and got both original and replacement winners right in 366 (23.52%). Half width achieved 776 and 291 respectively. These counts are supplemental and are absent from the standard report.

To reproduce the diagnostic, retain pairs where the teacher argmax differs before and after history replacement. Within that subset count matches after replacement, then count matches at both endpoints. Also measure false switches on the complementary subset. A correct final choice alone does not establish that the scorer recognized the transition.

## How a large encryption penalty can still fit a short decision

[Qwen3-0.6B's configuration](https://huggingface.co/Qwen/Qwen3-0.6B/blob/main/config.json) gives h = 1,024 and 28 layers. At that width the proposed fit has 2,048 inputs, 16,384 weights and eight biases. The experiment has not established that this capacity suffices. Comparing its weight count with the teacher's parameter count cannot establish speedup.

For CKKS with 4,096 usable slots, divide each score's 2,048 terms into four blocks of 512. Pack one block from each of eight rows into each ciphertext, with corresponding rows aligned across all four. Multiply each by its plaintext weights. Add the four products together **before** reducing the rows. This leaves eight rows of 512 partial sums. Nine rotations by powers of two and nine additions reduce each row at its first slot. Add the bias there. No ciphertext–ciphertext product is required for the score calculation. The client chooses the winner after decryption.

| Projected operation | Count | Reference ms each | Subtotal ms |
|---|---:|---:|---:|
| Encode and encrypt | 4 | 4.56 | 18.240 |
| Multiply by plaintext | 4 | 0.366 | 1.464 |
| Rotate | 9 | 3.64 | 32.760 |
| Add ciphertexts | 12 | 0.0353 | 0.424 |
| Decrypt and decode | 1 | 1.14 | 1.140 |
| **Estimated total** | | | **54.028** |

The estimate sums [published Microsoft SEAL CKKS operation medians](https://homomorphicprivacy.com/articles/what-fhe-costs/) at polynomial degree 8,192, assuming each rotation costs the same as a one-slot rotation and the necessary keys are resident. The four-ciphertext schedule is a design extrapolation beyond the NumPy simulation. The estimate excludes feature preparation, key setup, bias, any additional scale management, masking, transport and game integration. Other slots contain intermediate values. If only scores may be disclosed, mask those slots before release and include the cost.

A local single-threaded NumPy microbenchmark of `A @ features + b` on random float64 arrays took a median 2.84 μs across nine runs of 30,000 calls with inputs ready. The projected encrypted arithmetic takes 34.65 ms. Including encoding, encryption, decryption and decoding gives about 54,000 μs. Dividing by 2.84 μs gives roughly **19,000×**. The large ratio and short absolute time coexist because the starting calculation takes microseconds.

This ratio mixes machines, implementations and timing boundaries. It is an illustration, not a measured encryption penalty. The speed relative to unencrypted Qwen remains unknown.

## What would advance the frontier

1. Use the pretrained teacher on held-out Space Captain situations with the same eight choices. Verify that client inputs are available without running the teacher online. Record the cost of any required embedding or history computation.
2. Compare the existing fit, intermediate widths, rotated features and richer history summaries. Charge every online transform to the component that executes it. Track correct reversals, false switches and game outcomes alongside ranking agreement.
3. Run the same fitted scorer in plaintext and CKKS on the same hardware. Measure score error and winner changes near ties separately from approximation errors against the teacher.
4. Time the original plaintext teacher, plaintext scorer and encrypted scorer on identical decisions. Report warm median and p95, cold setup, bytes transferred and end-to-end latency. Include all calls needed for one game decision.

The next claim worth establishing is the cheapest encrypted circuit that preserves acceptable game outcomes. A synthetic gate pass and a projected latency cannot establish that result on their own.
