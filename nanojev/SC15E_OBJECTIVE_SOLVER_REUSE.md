# SC15E — Objective solver reuse

## Scope

Diagnostic only. Preserve SC14B installed-route flow, SC13A legal order and tick authority, SC15B authorization/receipts/checkpointing, SC15D objective representation. No change to existing files, game laws, valuation, neural prompt or autonomous planner. Energy to the existing fabricator (polity 2, system 15) only. No strategic selection claim.

## Search

At the actual scheduled commerce slot, obtain the exact legal keys. Enumerate simple domestic producer-to-target paths (at most four hops), union missing legal route orders, and evaluate the overlay with the existing SC14B nominal flow function. An overlay is not a legal game state and is never sent to apply/tick. Search limits: five missing route orders, 256 nominal evaluations per case, 1024 paths. Prefer a witness with fewer missing orders, break ties deterministically. This is a bounded greedy witness search, not an exhaustive optimal flow solver; absence of a witness does not prove impossibility. Existing routes, shared capacity, fees, other local demands and resource interactions are evaluated by the existing flow authority. Every actual order is rechecked when its institutional slot occurs. No automatic replanning or rollback.

Test the exact SC13B historical decision 90 first. If no witness, separately test the SC15C final state, after its diagnostically forced two-route installation, advanced to the commerce slot by legal waits. This is a committed-state extension, not a win at the original root. Offline archived final-state rows are reproduced exactly using the real SC14B flow code and a fixture supplying recorded production/demand values; a nominal three-order extension is found. The actual live root and later legal keys are still to be checked.

## Execution and evidence

Once a nominal witness exists, authorize diagnostically (not strategic selection). Reuse the SC15B stage machine and legal receipts. Interrupt once at the second commerce slot, resume at the following slot (for realizations with more than one order). All other actors wait. Keep the undertaking active if the next order is illegal or the operating predicate is not satisfied. Observe actual authoritative economic ticks after installation. Require three consecutive ticks with full nominal coverage, positive energy reserve at least the next nominal demand, nondecreasing energy stock, increasing parts stock, no fleet/population loss, maintained ownership and no blockade. Restrict the evidence predicate to a non-energy-producing fabricator with no incoming parts routes; this is a conservative operating proxy, not exact per-route shipment accounting, proof of full nominal consumption, or a guarantee of indefinite sustainability. A failure of this predicate is not proof that a network cannot work. Completion is bounded to the observed witness, not future turns.

Record all actions, ticks, lifecycle controls, full states, and receipts in sealed SC15B checkpoints; independently replay them. Run a separate wait-only control from the exact same root for the same number of ticks. Report search work/time, game RPCs, installation, physical sample flags, control, and replay. Zero model calls. Distinguish NO_NOMINAL_WITNESS, INCOMPLETE_EXECUTION, PASS_SOLVER_EXECUTION_PHYSICAL_UNPROVEN and PASS_OPERATING_WITNESS. If failure occurs, preserve failure.json and any preceding records. Unknown reversal costs remain unknown.

## Commands

From main_computer apply with new_patch.py. From nanojev run:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC15E-$stamp"
python -u -m tools.nanojev_sc15e_solver_smoke `
    --math "$env:USERPROFILE\Downloads\SC13B-20261209-170148.zip" `
    --sc15c "$env:USERPROFILE\Downloads\SC15C-20261209-201929.zip" `
    --root "$base"
```

Package even on failure. Requires SC15A–D and their dependencies already applied; the game laboratory is not included in the NanoJev source archive. Offline tests exercise real SC14B flow with synthetic and recorded row fixtures, and SC15B executor receipts/observation. They do not execute the native game laboratory.
