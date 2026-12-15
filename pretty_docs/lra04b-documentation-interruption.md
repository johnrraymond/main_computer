# LRA04B — Fixed pagination task interruption qualification

This local, manual acceptance exercise extends LRA04A to the period before a
completed LRA03D report exists. It uses only the fixed pagination fixture and
its existing deterministic validator. It is not a general agent runtime.

Run `python -m tools.lra04b_documentation_interruption begin` before manually
running the existing LRA03D documentation smoke. The database records
WAITING_RESULT. If the smoke is interrupted, use `status` to confirm the task
remains incomplete. Check that the previous local smoke has stopped before
manually running it again. If a complete PASS report already exists, use it
instead of repeating inference.

After the smoke finishes, run `python -m tools.lra04b_documentation_interruption
record <report-path>` with the actual LRA03D report path. The exact fixed
prompt, answer, model and qualification fields are validated, and the evidence
and completion marker are stored in one SQLite transaction. Repeating `begin`
or recording the identical report is a no-op once complete. A different report
cannot replace completed evidence. A new exercise requires a new `--db` path
before the subcommand.

Regression tests force process exits before a result exists, before committing
an update, and after committing completion. They use synthetic report fixtures,
not a live interrupted inference. The tool never launches or retries a model,
never modifies source, and does not perform network or paid work. It cannot
recover partial model tokens or prove termination of an external model process.
It does not certify crash recovery for general-purpose autonomous execution,
Hub work, or external side effects. Reports are locally supplied evidence,
not signed runtime attestations.
