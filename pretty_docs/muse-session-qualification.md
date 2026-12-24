# Muse session qualification (MCA01)

MCA01 asks whether an existing graphical Muse conversation, named by
`https://muse.ai/thread/<uuid>`, can be adopted from Main Computer as a
controllable authenticated session. The model API (`api.meta.ai`) provides
completions; a completion chain is not adoption and must never be reported
as one. Reconstruction of a conversation from history is forbidden.

Current verdict: BLOCKED. The URL parses and the thread identity extracts,
but no documented external transport binds that identity to an authenticated
controllable session, enumerates sessions, submits a turn into the same
graphical conversation, or retrieves its artifacts. `tools/muse_session_smoke.py`
reports this honestly: `--discover` and `--url ... --inspect` are read-only,
and `--next` submits nothing, with or without `--confirm`, until a transport
is qualified. MCA02-MCA05 must not be built around an assumed transport shape
before this gate returns a verdict.
