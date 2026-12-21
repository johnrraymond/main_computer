# NJLV12A joint recovery through frozen Qwen3

This standalone NanoJev research tool builds on the NJLV02A native loader,
NJLV10A pinned file checks and NJLV12 prompt sets. No production routing or
receipt acceptance changes. Keep the earlier negative results for comparison.

## Run from nanojev

The short native CPU pilot uses the installed Qwen3-0.6B snapshot.

```powershell
python -u -m tools.nanojev_joint_recovery --engine native --steps 100 --batch 2 --length 16 --prompts 4 --repeats 1 --new-tokens 6
```

The four-class diagnostic adds a clean-distribution KL penalty and lowers the
learning rate. This changes several variables, so differences cannot be
attributed to any single one. Pick a fresh file for each saved channel.

```powershell
python -u -m tools.nanojev_joint_recovery --engine native --classes 4 --steps 48 --batch 2 --length 16 --lr .00008 --kl 4 --prompts 4 --repeats 2 --new-tokens 6 --save-channel "$env:TEMP\njlv12a-pilot.safetensors"
python -u -m tools.nanojev_joint_recovery --engine native --classes 4 --load-channel "$env:TEMP\njlv12a-pilot.safetensors" --offset 4 --prompts 4 --repeats 4 --new-tokens 6
```

To train with more data, supply --corpus pointing to UTF-8 plain text,
one document per line. Reserve held-out prompts outside the corpus. The tool
checks literal overlap, without semantic deduplication. It draws random
contiguous windows from the joined corpus. The built-in 20 short texts are
only a smoke test. The fixture uses byte IDs and a randomly initialized tiny
Qwen3. Its language quality is meaningless.

Example larger training schedule for a separate experiment on CUDA,
subject to local memory and time. The full head uses FP32. --checkpoint uses
non-reentrant activation checkpointing on the base transformer. Reduce
--length if necessary. --accumulate multiplies effective batch size.

```powershell
python -u -m tools.nanojev_joint_recovery --engine native --device cuda --checkpoint --corpus .\training.txt --classes 100 --length 256 --batch 1 --accumulate 64 --steps 500 --weight 3.5 --lr .0005
```

## Design and interpretation

Adapted from Pal et al., arXiv:2602.17223, section 5 and appendix F.
The code trains a class embedding, a linear projection of concatenated token
and class features, and a linear classifier. The language and classification
cross-entropies backpropagate through all frozen layers. Optional KL is
KL(clean || marked). Initialization uses an identity token block and small
class block with fixed scale normalization. Gradient clipping is enabled.
Qwen, the pilot corpus, scale, seed, clipping, optional KL and decoding
evaluation differ from the published Llama experiment. Deterministic seeds
are public for reproducibility. The worker sees embeddings. Neither privacy
nor non-transferability is provided by this experiment.

During training one label is reused across all positions of a window.
During evaluation, prompt marks only the initial embeddings. Every marks
the prompt and each subsequent token fed back to the transformer. The
worker runs cached greedy inference and the requester applies the full head
to returned final states. For every, the requester receives a token ID and
returns a marked embedding for each additional step. Byte counts include
FP32 prompt and response states and these additional exchanges. Network,
serialization, setup and offline training are excluded from requester
compute. Use local control timings, not cross-machine ratios.

Pooled means argmax after averaging class logits. All_positions requires the
right label at every generated position. Preserved requires exact clean greedy
token equality. Joint requires pooled and preserved on the same sample.
Strict_joint requires all_positions and preserved. Head_match checks only
self-consistency. Control_match teacher-forces the returned tokens against
the clean model. Clean_hit measures the same pooled classifier on an
unmarked response. Labels cycle over the known classes. Counts for repeated
prompts and classes are correlated. --strength is an evaluation-only linear
interpolation from 0 (clean) to 1 (trained). Freeze settings before measuring
fresh prompts. None of the rates is a forgery probability.

Reports are under runtime/reports/nanojev-latent/NJLV12A. If training fails
after initialization the report retains the latest progress. A saved channel
contains only the learned modules. Keep it local. CPU tests use
python -m unittest discover -s tests -p test_nanojev_joint_recovery.py -v
