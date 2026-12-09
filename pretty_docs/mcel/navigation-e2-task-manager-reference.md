# MCA12H3E2-TM — Task Manager reference application

## Scope

This is a targeted convergence patch, not a rewrite of Task Manager or an
expansion of the scheduler. Task Manager's canonical paired DSL, 19 intents,
three capability authorities, effect schemas, capability port and backend
service are unchanged. The reference application has five addressable views;
its three Operations subtabs, filters, process selection and schedule selection
remain local state, not additional browser destinations. No new domain effects
are authorized by navigation.

The 20261203-141436 export contains the E1c installer and gate floor but ten
E1c-guarded production sources are still at their pre-application fingerprints.
The development checkout was reconciled with the already-accepted E1c guarded
installer before cross-application regression. E2-TM contains only the eleven
changed files relative to that accepted baseline, plus new tests/documentation.
It does not reissue or modify the E1c receipt authority.

## One addressable transition path

The Python navigation contract owns the canonical five-view route table.
The host validates the ordered route names against the authored view state and
view intent enums and default. At mount the generic operational runtime
validates the route projection (one addressable view intent in the current v1
contract, complete unique local paths). A direct URL seeds that declared view
state; it does not dispatch a fresh command or append history.

Ordinary link clicks, the backing selector, and public `app.execute` all
execute the same view intent. Its addressable binding submits a typed request
using the current document-bound registration. Only the acknowledged receiver
applies the renderer-local transition. The shell owns history; a refused or
uncertain response cannot become an independent child navigation. The same
binding owns standalone local address writes after local acknowledgement.
Modified clicks still belong to the browser. The receiver restoration path
applies local view state without recursively requesting navigation. Competing
reentrant requests refuse. A history failure after delivery is surfaced as a
failed operational receipt with `view-navigation-uncertain` reason, while the
shell preserves its explicit uncertain receipt; no automatic replay or
manufactured rollback. The view-only WindowProxy compatibility API is retired.

## View freshness is not authority freshness

The interruption test exposed a separate production defect: changing a view
advanced the same epoch used to invalidate identity-bound capability requests.
A consequential request already dispatched under the current authority could
therefore succeed but its response would be silently discarded. The runtime
now has a separate addressable-view epoch. A view change still invalidates
obsolete reads and operations not yet admitted to invocation. After invocation,
an already-attempted consequential operation is not superseded merely because
the operator visited a different addressable view. The existing resource and
identity freshness checks remain in force. This change does not add durable
receipts for Task Manager or certify recovery after closing the application.
The backend's existing request IDs and authority rules remain unchanged.

## Retirement and retention

Removed three unused four-view route helpers from `dom-bindings/navigation.js`
(`normalizedTaskNotebookTab`, `taskNotebookTabFromPath`, `taskManagerTabPath`),
759 bytes of source. The retained launcher prefix is byte-identical. Removed
`mcel-applications-shell.js`'s `navigateView(child,path)` compatibility adapter;
production requests must use the registration-bound typed operation.
Historical source strings/decoding hints in the concern/element catalog and
older installer proofs are not live route implementations and are retained.

The following six assets remain reachable through MCEL Lab/specimen tooling:
`task-manager-mcel.js`, `mcel-task-manager-notebook-bridge.js`,
`mcel-task-manager-notebook-candidate-ir.js`, `mcel-task-manager-tab-witness.js`,
`mcel-task-manager-process-contract.js`, and `mcel-supercut-packs-task-manager.js`.
The Lab uses TaskManagerMcel, the notebook candidate/bridge, and the Supercut
registry uses its domain pack. The bridge consumes the process contract and
witness. These are not the canonical Task Manager runtime. Removing them from
all legacy hosts requires a separate Lab dependency migration. Do not purge
these files solely because their names mention Task Manager.

## Reference migration standard for subsequent applications

1. Read the canonical paired application package and identify its existing
   domain intents and capabilities. Keep them unchanged unless a reproduced
   defect requires a targeted change.
2. Identify addressable view state separately from local filters, selections,
   drafts, resource identity and authority. Declare a complete canonical route
   projection only for genuine browser destinations.
3. Use the shared semantic runtime's acknowledged view binding; do not add
   click-specific history writers, alternate public view setters, or duplicate
   route tables. Initialize from an admitted address without redispatch.
4. Preserve same-application mount and presentation identities. Explicitly
   prove timer/listener disposal and stale-read arbitration. View transitions
   cannot trigger domain commands or lose already-attempted outcomes solely
   because the current view changed.
5. Identify actual consumers before physical retirement. Keep independent
   Lab/parity oracles and genuine domain adapters. Record what remains and why.
6. Test declared route authority, direct deep links, UI/programmatic agreement,
   native modified links, browser history, stale/reentrant refusal, pending
   operations, lifecycle and functional parity. Run shared regressions before
   claiming convergence. Certify real HTTP separately from in-memory transport.

## Verification boundaries

The permanent shared infrastructure floor is 159 (148 + 11). The existing full
Task Manager functional runner also includes the new reference suite; smoke
profile includes its source-authority check. The complete shared infrastructure
campaign and hosted/real Windows mutation acceptance were not run here.

The actual HTTP shell witness is blocked at Page.goto by the environment's
Chromium administrator policy. It now exercises link, public intent and backing
selector, followed by Back/Forward/refresh. Run it on the installed Windows
checkout. The legacy expanded desktop test cannot collect here because the
export omits game_projects/webgl-demo/game.json. Independent desktop oracle pins
already differed for base.css, navigation.js and applications.html on the
unmodified export; these pins have intentionally not been rebaselined. The
retired helper suffix was removed without changing the launcher prefix. Two
historical generated P3 process tests fail on the unchanged baseline because
they still expect a nested selection button. They are reported, not suppressed.

## Apply

Use `python new_patch.py <archive>` from the main_computer root, then
`python -m tools.mcel_task_manager_reference_apply --check` and
`python -m tools.mcel_task_manager_reference_apply`. The installer rejects
unexpected source changes before editing, preserves CRLF, and is idempotent.
No live service control or repository deletion beyond the stated code removal
is performed by the installer. Restart the application after applying.
