# LRA04A — Fixed documentation checkpoint and recovery

LRA03D qualified one benign local documentation task. LRA04A establishes durable
storage and resumable processing for that completed result. This is a narrow
local acceptance stage, not certification of a general-purpose agent runtime.

The SQLite database at `runtime/reports/agents/LRA04A/documentation.sqlite3`
stores an immutable copy of the report and its SHA-256 digest, a checkpoint,
the independently checked fixed pagination correction, and a final receipt.
Each transition commits atomically. Replaying a completed transition is a no-op;
replacing the evidence for an existing job is rejected. No model output is
executed. The source and documentation remain unchanged.

Commands (from the repository root):

```powershell
python -m pytest -q --confcutdir=tests tests/test_lra04a_documentation_recovery.py
python -m tools.lra04a_documentation_recovery capture <LRA03D-report-path>
python -m tools.lra04a_documentation_recovery resume --steps 1
python -m tools.lra04a_documentation_recovery status
python -m tools.lra04a_documentation_recovery resume
```

Recovery after a process exit is tested both before and after committing a
checkpoint. The database is the durable result; no separate receipt file needs
to be synchronized with it. Reusing the same report is safe. For a different
report, use a different `--db` path before the subcommand.

Limitations: stored evidence is locally supplied and is not a signed runtime
attestation. The test validates fixed arithmetic and the recorded report fields.
No live inference is repeated. Recovery of an in-flight inference, distributed
execution, external effects, Hub settlement, and generic autonomous execution
are not implemented or qualified by this stage. No claim of exactly-once
external work is made. SQLite process-crash recovery is tested; hardware/power
failure durability is not independently measured.
