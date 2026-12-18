# WEC06A — Shared Boolean mutation fixture (historical experiment)

WEC06A/A1 introduced the natural-versus-corrupted completion experiment. The
standalone llama-server runner is retired; WEC06B Docker is the supported
runtime. The earlier standalone and Windows-native trials are not qualified
neural timing results. Existing reports are retained.

```powershell
python -u -m tools.wec06b_docker --probe-only
python -u -m tools.wec06b_docker
```

`tools/wec06a_completion_detection.py` remains the shared model manifest and
SHA-256 resolver, prompt, AST oracle, exact Boolean mutation, blind-verdict
prompt, parser and paired timing summaries. Generated code is not executed.
The natural answer must pass all 21 inputs before mutation; the injected
answer must have a semantic counterexample. No canned substitution is allowed.
Only correctly classified matched pairs qualify for speedup ratios; misses,
false alarms and unqualified calls remain visible.

See `wec06b-python-token-detection.md` and `wec06b-docker-runtime.md` for the
active experiment protocol, thinking controls, token scoring and reports.
