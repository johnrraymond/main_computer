# NJLV22 online prefix perturbation pilot

Run in nanojev on the NJLV21 research tree with the pinned local Qwen3-0.6B CPU dependencies. Choose a fresh private scratch directory.

    python -u -m tools.nanojev_chain_capture ../runtime/chain22
    python -u -m tools.nanojev_chain_screen ../runtime/chain22

The scratch directory contains a disposable plaintext requester key, raw states and token IDs for offline scoring. Keep it private and remove it after evaluation. This local simulation offers no process isolation, deployment or security qualification.

For each of 64 greedy predictions the requester derives a 1024-sign vector from the run key, random per-request nonce, prompt IDs, budget and reported prefix. It adds and subtracts a 0.5% relative RMS perturbation on the current input embedding. Only the last prompt position is altered at prefill. After token 64 an extra paired step consumes that token for terminal evidence. Each branch has its own cached trajectory. If outputs diverge the requester simulation continues using the plus prefix, and acceptance requires both branches agree, with no premature EOS. Full vocabulary argmax IDs are captured during generation. Reordered rows reuse their recorded head results, since the head acts independently at each position. The requester independently replays both full heads for each original and alternate test pair and requires exact correspondence.

The detector removes final normalization gain from paired differences and measures cosine similarity to the corresponding input direction. Thresholds are frozen on eight calibration prompts. The mean must exceed every calibration wrong-key mean. Every position and the extra terminal score must meet the corresponding honest calibration floors. No clean state enters the detector. A clean trajectory measures exact token preservation only. Eight separate regression prompts are used for evaluation.

The offline edits move whole paired states and corresponding tokens. The screen deliberately excludes the trivial comparison against the already streamed IDs to isolate the watermark. The online alternate case uses another context from the batch and obtains the next legitimate challenge from the original requester based on the alternate prefix. No detector feedback or key access is provided. Two counterfactual sessions start with the same nonce for the comparison, without sharing responses. This models a generator reporting a different answer from the outset.

Application payload assumes two FP32 states per step, one streamed uint32 ID per generated token, prompt IDs once and 128 packed sign bytes per challenge. Excludes protocol overhead. CPU timings exclude network and model loading. Head replay is reported separately. A client retaining streamed IDs can detect subsequent edits directly. That alone gives no guarantee of correct inference. An honest screen failure supplies no evidence of intent.
