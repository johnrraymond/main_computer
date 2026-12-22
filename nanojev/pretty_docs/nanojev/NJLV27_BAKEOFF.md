# NJLV27: accountability technique bake-off

Research only. Run from nanojev; bare command, no arguments.

    python -u -m tools.nanojev_accountability_bakeoff

JSON + HTML graphs land under runtime/reports/nanojev-latent/NJLV27/;
the HTML path is printed in full.

Arithmetic over measured inputs, not a new experiment: 840 cells and
exactly one bad cell (NJLV24/25), gradient attacker ~14 evaluations,
cell opening 8.47 MB per 16 cells (NJLV23), aggregate opening 29.2 MB
int16 (NJLV26; int8 precision insufficient), teacher-forced baseline
283 ms / 144 B (NJLV11B), WEC surprisal 66/66 detected with 0/174 false
flags in monitor-agent live runs (digit-flip tamper shape only;
same-model blind spots unmeasured).

Techniques compared on detection per cheat, defender bytes/compute,
and deterrence stake multiple (1/detection): cell random-16, cell
tail-1, cell decision-column, aggregate residual, exhaustive
teacher-forced, response-sample re-execution at 2% and 10%,
replication sampled 10%, WEC surprisal + forced completion check.

Kill criterion, pre-registered: a technique survives only if detection
per defender cost beats the teacher-forced baseline by 10x at a
plausible stake. Response-level sampling is the reframing under test:
concentrate the verification budget on sampled responses exhaustively
instead of spreading it across cells in every response.
