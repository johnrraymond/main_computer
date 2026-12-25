# WEC native backend

Backends: `native` (Ollama coherent libraries, direct batched logits,
preferred after qualification), `legacy-server` (llama-server HTTP,
historical baseline and reference), `legacy-python` (binding libraries).
Native failure never silently falls back. Reports record backend.
Qualify: `python -u -m tools.wec_guest --audit-native-qualify` (0.6B,
CPU+CUDA, sequential vs batched, batch boundary, misalignment control).
Then `--audit-direct-probabilities-smoke`, then
`--audit-direct-thinking-probabilities` for 35B.
