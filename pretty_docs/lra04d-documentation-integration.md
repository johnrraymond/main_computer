# LRA04D — Fixed documentation execution integration

The existing local LRA03D Worker smoke is explicitly invoked once and its fixed
pagination result is checked by LRA04A's deterministic verifier before recording
it in the LRA04C review database. The result contains the correction, local report
path and report SHA-256 digest. Manual review is still required for completion.

Run `python -u -m tools.lra04d_documentation_integration run`.
Use `python -m tools.lra04d_documentation_integration status` to inspect the state.
If the report was completed but the handoff was interrupted, use
`python -m tools.lra04d_documentation_integration collect`. This does not invoke
the model. After independent human review, use
`python -m tools.lra04c_review_lifecycle approve pagination-worker-integration "Verified pagination arithmetic"`.

The fixed attempt directory is retained to prevent duplicate execution; existing
attempts are not automatically relaunched. Logs are under
`runtime/reports/agents/LRA04D/pagination-worker-integration/`. The original report
is retained by LRA03D. A report digest is an integrity reference, not proof against
malicious local edits. No production changes, arbitrary prompts, external tools,
source modifications, paid work, or general-purpose autonomous execution are added.
Live inference interruption and orphaned subprocess cleanup are not qualified.
