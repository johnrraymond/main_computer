# BA08C — Configurable Byzantine simulation

Run the existing disposable, deterministic guide-command experiment using:

```powershell
python -u -m tools.byzantine_agent_smoke --run --open --bz=2,3:4
```

The interactive simulation defaults to `2:4`. `2:NA` retains an undetected fault; `none` runs a clean control; `"--bz=2:4;7:10"` schedules independent fault groups. Each group uses its own disposable Worker wallet. Positions refer to logical guide results on their first execution, not chronological event numbers or retry counts. Discovery occurs after the designated logical checkpoint. Groups must be ordered and non-overlapping, use positions 1–15, and number at most four. These limits belong to the existing fifteen-operation fixture, not the conversation or checkpoint display.

The schedule selects initial faulty Worker routing and when verification is eligible. The Monitor independently compares actual settled receipts to reference results. A verified mismatch excludes the Worker through the existing Hub authority, reassesses its earlier receipts, and causes the Agent to restore the earliest invalidated checkpoint's parent. The simulation retains real branch history and evidence. No scheduled fault directly invalidates the ledger or fabricates a browser checkpoint. An `NA` fault does not trigger correction; the independent final evaluator can reject the completed workspace. Execution completion and workspace acceptance are distinct.

The timeline grows only as checkpoint and rollback observations arrive. Historical checkpoints remain selectable, rejected descendants remain visible, and each subsequent recovery gets its own branch. The legacy headless qualification retains its original 6:9 schedule and acceptance checks. Agent Live (RAG V4) is still the separate read-only investigation lane; this fixture does not claim to give it a writable QEMU workspace or arbitrary-task execution.

Host-side tests exercise the real Agent/ledger/Monitor code with directory and reference bridge doubles; they do not constitute native QEMU, Hub or Btrfs qualification. Use the interactive simulation on the target host to obtain that evidence.
