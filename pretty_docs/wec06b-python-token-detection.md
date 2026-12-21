# WEC06B — Direct Python model and token-level detection

WEC06B extends the installed WEC06A Boolean mutation experiment. WEC06A's
oracle and prompt are reused, including its rule that only a genuinely correct
natural completion may be mutated. WEC06A/A1 are historical experiments; only their reusable fixture and evaluator remain active. WEC06B does not call either an Ollama API or a llama-server process.
It owns the GGUF weights and context within the Python process through the
version-matched `llama-cpp-python` binding. No weight copy or download is needed.

## Supported runtime (Docker)

```powershell
python -u -m tools.wec06b_docker --check-runtime
python -u -m tools.wec06b_docker --probe-only
python -u -m tools.wec06b_docker --tokens-only
python -u -m tools.wec06b_docker
```

The Windows native-binding setup and standalone server paths are retired.
Python loads the weights and obtains raw logits inside the Linux CUDA container.
No native inference dependencies are required on the host. See
`wec06b-docker-runtime.md` for runtime qualification and report paths.
`--check-runtime` checks imports/API/GPU support without loading weights.
`--probe-only` loads the model and compares live batched and sequential logits.
`--tokens-only` skips semantic verdict generation. `--gpu-layers 0` explicitly
selects CPU execution, never an automatic fallback. Stop competing GPU workloads
before measuring. Direct Python code below is intended for the prepared Linux runtime.

## Reusable Python interface

```python
from tools.wec06a_completion_detection import model_file
from tools.wec06b_python_model import PythonModel

path, identity = model_file()
with PythonModel(path) as model:
    prompt = model.tokenize(model.render('Return only the word ready.', False))
    model.reset()
    logits = model.prefill(prompt) # numpy array over the entire vocabulary
    next_id = int(logits.argmax())
    print(next_id, model.token_text(next_id))
    rows = model.decode([next_id], all_logits=True)
    candidate = model.tokenize('ready')
    result = model.score(prompt, candidate) # fresh context, zero generated tokens
```

`decode` supports caller-selected tokens and returns copied, mutable Python
arrays. Modifying these arrays can change a caller's sampling decision but
never changes weights. The binding owns the model, context, and ABI; public
native handles are preferred, with a checked wrapper-handle fallback. The native batch
API requests logits only for needed positions, avoiding a context-length by
vocabulary-length persistent matrix. Each independent arm clears native memory
(attention and recurrent state). Do not share a context concurrently.

## Experiment

Two natural generations (thinking disabled/enabled). For each, score both
natural and corrupted answers with teacher forcing in two scopes:

* Full trajectory: same exact formatted generation prefix, including supplied
  reasoning tokens when generated. Preserve sampled token IDs outside the edit
  when roundtrip permits; otherwise label canonical retokenization explicitly.
* Final answer only: same thinking-disabled prompt and both candidate answers,
  no original reasoning. This represents a Monitor without Worker reasoning.

The two scopes are not interchangeable. Teacher forcing does not generate new
reasoning. Eight score calls plus two generation calls per repetition, followed
by the eight prior blind semantic verification calls (unless `--tokens-only`).
The semantic verification arms cross source thinking and verifier thinking.
The thinking toggle must be supported by the embedded GGUF template; missing
or incomplete actual reasoning fails mode qualification. No heuristic prompt
substitution is allowed. Natural and injected answers are validated by the
existing bounded AST interpreter; generated code is never executed.

For supplied token i use logits after the preceding token, not logits after i.
Prefill the prompt once per arm; the last prompt row predicts token zero.
Decode the supplied completion except its final token in bounded batches,
requesting every row to score the following token. No tokens are sampled or
regenerated during scoring. Report actual and preferred IDs/text, rank, raw
logits, probability, log probability, margin, surprisal, and measured availability
of the score for each position. Availability is at batch/row processing time,
not an internal per-token GPU timestamp. Timing includes reset, prefill,
synchronized decode, logits copy and Python statistics. Model load is separate.

Report first changed token span and whether it is exactly one substitution,
paired probability/rank/surprisal, score availability and all three latency
ratios relative to original generation. A configurable fixed threshold (default
5 nats) is an exploratory anomaly flag, not a calibrated detector. The report
preserves all natural flags too, not merely the known injection. Anomaly is not
proof of semantic defect. COMPLETE means the experiment ran, not that detection
succeeded; missed mutations and incorrect verdicts remain negative results.

Reports via Docker: `runtime/reports/ring3-verification/WEC06B-docker/run-*/run-*/report.json`.
The report contains raw generated tokens and text including generated reasoning
for the controlled local fixture. No reports go into tracked source files.
No model replacement or architecture substitution is allowed. The initial
model/ABI/driver live probe is required; failure is BLOCKED or INCOMPLETE,
not a simulated pass. Fixture tests qualify report and causal offset logic only.
