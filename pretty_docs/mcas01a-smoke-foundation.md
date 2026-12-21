# MCAS01A — Smoke qualification foundation

Canonical entry point: `python -u -m tools.mc_agent_handoff_smoke`.
All subsequent MCAS patches extend this controller.

| Stage | Responsibility |
|---|---|
| A | Environment discovery |
| B | Native skill installation and discovery |
| C | Local inference connectivity |
| D | Recipe contract |
| E | Workspace provisioning |
| F | Codex requester |
| G | Antigravity requester |
| H | Local worker execution |
| I | Independent verification |
| J | Receipt correlation |
| K | Candidate packaging |
| L | Failure handling |
| M | Consolidated reporting |

Options: `--doctor`, `--selftest`, `--live`, `--codex`, `--agy`, `--stage H`, `--benchmark`.
Exit codes: 0 complete qualification; 1 failure; 2 incomplete or blocked.
Reports are persisted after every stage under `runtime/reports/mc-agent-handoff/`.
Executable discovery is not provider qualification. Skill file existence is not native invocation. Worker claims are not independent evidence. Fixture acceptance is not live inference acceptance.
This foundation implements discovery, skill inventory, reporting and regression tests only. No AI providers are invoked. Remaining stages intentionally report BLOCKED.
