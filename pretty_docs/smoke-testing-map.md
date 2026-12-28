# Smoke testing map — which smoke answers which question

"Smoke" in this repository is a naming convention for runnable
experiments, not a registry: hundreds of `*smoke*.py` files exist across
`tools/`, `main_computer/`, `tests/`, `scripts/`, `nanojev/`, and
`game_projects/`. Names collide across domains, so search by the
question, not by the word you have in mind. This map is the index;
per-experiment docs in `pretty_docs/` remain the authority for each
experiment's own contract.

## Verification and monitoring (the confusing cluster)

Two unconnected verification systems live here. WEC measures how fast
and how accurately a check detects corruption. The byzantine Monitor
decides which settled work gets checked, in what order, with what
consequence. No code path joins them yet; check speed/detection do not
feed dispatch or sampling policy.

| Question | Entry point | Command |
| --- | --- | --- |
| How much faster is checking than generating? Does a check detect a corrupted completion? | `tools/wec06c_smoke.py` (WEC06C; `--semantic` adds semantic-verdict battery, `--bakeoff` runs WEC07AB detection comparison) | `python -u -m tools.wec06c_smoke` |
| Can exact native checkpoint restoration and independent parallel replay validate a greedy completion? | `tools/nj_veri10_smoke.py` (NJ_VERI10B; standalone research, optimized native graph unqualified) | `python -u -m tools.nj_veri10_smoke --live` |
| Does the Monitor dispatch correctly (priority burst 3, one-in-four Routine reservation, pause/resume/configure, no duplicate dispatch)? | `tools/byzantine_agent_monitor.py` library + repo tests; deterministic exercise also runs as phase1 of the canon probe | `python -m pytest tests/test_byzantine_agent_monitor.py` |
| Does monitored work settle and blackball correctly through a real disposable Hub? | phase10 of `tools/stable_hub_lab/canon_smoke_alpha.py`, or the byzantine head in Ring 0 mode | `python -m tools.stable_hub_lab.canon_smoke_alpha --probe --hub` |
| Ring 0 pass lifecycle alone? | `tools/stable_hub_ring0_smoke.py` | `python -m tools.stable_hub_ring0_smoke` |
| Does the deviation metric separate honest from cheater answers? | `audit_deviation` in `tools/stable_hub_lab/canon_smoke_alpha.py` (single seam; phase4/phase9 call it) | deterministic `python -m tools.stable_hub_lab.canon_smoke_alpha --probe` |
| Head/UI conduct (Agent, Monitor, Bastion panes)? | `tools/byzantine_agent_smoke.py` MCEL head | `python -m tools.byzantine_agent_smoke --run --ring0-worker --monitor-workers 1 --open` |
| Canon consumability (reference conversion)? | `tools/stable_hub_lab/canon_smoke_alpha.py` phase9 / canon seat in the head | `python -m tools.stable_hub_lab.canon_smoke_alpha --probe --live-ai` |
| Raw qwen provider healthy through the Ollama service? | `tools/qwen4_local_smoke.py` | `python -m tools.qwen4_local_smoke` |

Live requirements differ and must not be blurred:

- WEC06C loads the raw GGUF directly from the local Ollama store inside
  Docker (Linux, GPU). No Ollama service is contacted and no API key is
  used. Report: `runtime/reports/ring3-verification/WEC06C/run-*/`.
  Generation time Tg is reported against natural check Tn and
  True-to-False mutant check Tu, with ratios. See
  `pretty_docs/wec06c-smoke.md`.
- The Monitor is a library with no CLI; its default adapter needs
  enrolled Ring 0 workers. Conduct proof today is the repo tests plus
  the deterministic exercise phase; there is no standalone monitor CLI.
- Canon deterministic probe needs nothing; `--live-ai` uses an API key
  or Ollama fallback plus RAG; `--hub` needs Docker/FDB. A fallback
  answer is marked `canon=False` and is never the reference.
- Three harnesses answer to "raw qwen" with the same model: WEC06C
  (raw GGUF, no Ollama service), `qwen4_local_smoke` (Ollama service
  provider), and canon `--live-ai` fallback (Ollama via the canon
  provider seam). State which one a result came from.

Naming traps: `canon_smoke_alpha.py` contains the monitor exercise,
the deviation seam, and Hub monitoring, so "monitor smoke" searches
land there; `byzantine_agent_smoke.py` contains a canon seat, so
"canon smoke" searches land there too.
`nanojev/tools/smoke_nanojev_byzantine_agent_v*.py` is a NanoJev
benchmark, unrelated to the byzantine Monitor.
`tools/mcel_p2_monitoring_frob.py` is UI monitoring, not the Monitor.

## Other domains

| Question | Entry point | Command |
| --- | --- | --- |
| MCEL app behavior right (state/surface/style/geometry/parity)? | `main_computer/mcel_dev_loop.py` claim ledger; `tools/mcel_app_prove.py` semantic-runtime gate | `python -m main_computer.mcel_dev_loop --app calculator --scenario mode-switch --json` |
| Hub/Temporal/Besu infrastructure healthy? | `scripts/smoke_*`, run_lab | per `ENVIRONMENT.md` and `pretty_docs/stable-hub-lab-runbook.md` |
| Script-conversion economy simulation? | `tools/stable_hub_lab/script_conversion_smoke.py` | `python -m tools.stable_hub_lab.script_conversion_smoke` |
| RAG, NanoJev, game, mother/coolify/qemu experiments? | domain-local `*smoke*` files under their own trees | per that domain's docs; no cross-domain index beyond this map |

## Rules that apply to every smoke

- A smoke test is an experiment that can fail; failures are the map.
  Scope is end to end, never shrunk to guarantee success.
- Never run live AI without an explicit flag asking for it. Default
  deterministic/assumed answers must be labeled as such, never blurred
  with live, canon, fallback, or RAG sources.
- Emit logging steps with timestamp, step, status, elapsed, and
  `where=<repo path>`; progress on stderr, machine-readable result on
  stdout or in the report file.
- Bound everything: deadlines, caps, timeouts. Report partial SMOKE
  with `where=` instead of hanging silently. Never walk the real tree
  unpruned; exclude `.venv`, `.git`, `node_modules`, `runtime/`,
  caches, artifact dirs, hidden dirs, and Python files over 2 MB.
- After a run, audit it: per-phase result, what it proves, what it
  does not prove, failure modes, calibration, next probe. A PASS is
  scenario evidence only, not certification of the whole system.
