# LRA04C — Reusable review records

LRA04A/B demonstrated fixed-fixture checkpoint persistence. This stage generalizes
recordkeeping to multiple bounded documentation reviews. Existing databases and
fixture tools remain unchanged. The review database is not an execution engine.

State: WAITING_RESULT -> REVIEW_PENDING -> COMPLETE or REJECTED. An unfinished
review may be CANCELLED. The brief and submitted result are immutable and bound
to SHA-256 digests. Exact replay is idempotent. Each state transition is a SQLite
transaction. Digests detect accidental modification, not malicious database edits.

Use `python -m tools.lra04c_review_lifecycle begin pagination-review "Review the pagination example"`
then `status pagination-review` with the same module. After manually inspecting
or obtaining a result, use `record pagination-review "page_count(21, 10) == 3"`.
After independently checking the arithmetic, use `approve pagination-review "Checked 21 items at 10 per page: 3 pages"`.
Use `list` for all records. `reject` and `cancel` require a decision note.
The default database is runtime/reports/agents/LRA04C/reviews.sqlite3.

Approval is a human decision, not proof of independent automated verification.
No source files are modified; the tool does not invoke inference, run commands,
dispatch remote work, automatically retry, or discover new tasks. An interrupted
external workload must be handled separately. This qualifies reusable local
review state, not a general autonomous execution runtime.
