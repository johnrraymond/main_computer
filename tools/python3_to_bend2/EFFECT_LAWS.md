# SEH and Stable Hub Lean effect-law acceptance (B03S)

Run from the main_computer root:

    python -m tools.python3_to_bend2.proof_effects_lean

The existing self-provisioning certified Docker backend runs the command
without direct WSL, live service deployment, network access or native service
compilation. The existing SEH and Stable Hub proof campaigns remain intact.
The new combined command runs their Lean allocator and arithmetic books as
well as the new effect laws; it does not repeat the separate BendTT campaigns.

## Acceptance scope

`LEAN_EFFECT_LAWS_SCOPED_OK` requires all of:

* Current source observations match the independent expected effects.
* Each of eight source mutations has at least one explicit observed violation.
  Lean proves inequalities on the actual and expected effect records; missing
  mutation targets, surviving mutants and execution errors block acceptance.
* The 12 abstract transition/history and counterexample theorems check in Lean.
* The original six source-linked allocator theorems and twelve source-linked
  Stable Hub arithmetic laws check, with their existing source-context rules.
* Three earlier arithmetic mutants have positive existential counterexample
  proofs, rather than relying on the checker failing a purported theorem.
* The precise theorem inventory is audited for approved axioms. `sorryAx`,
  unapproved axioms, diagnostics, missing audits and failed exit codes block OK.
* Service source, fixtures, prior proof inputs and harness are unchanged.

The observations include selected versus actual destination, refusal with
no send, FIFO and in-flight/shared reservation accounting, release after
close/failure/overflow, hold-record correspondence, repeated reservation and
release, insufficient balance, rollback and forced optimistic conflicts,
wallet versus bridge payout and conflicting payout retry keys.

The production checks execute exact source text in private Python module
namespaces against isolated fixtures. Mutation experiments edit only in-memory
copies. The transaction rollback fixture and the pre-existing optimistic FDB
fake model external semantics; no actual database or funds are touched.

Finite source execution and kernel proof of the resulting concrete witnesses
are NOT a universal proof of the Python implementation. The independently
stated abstract model proves invariant preservation across arbitrary finite
histories of its declared transitions, not every Python scheduler interleaving.
Live FDB refinement, external effects, all critical operations beyond these
five families, and full source-to-model refinement remain open. This command
cannot promote any production service.

Reports and generated `.lean` files, checker stdout/stderr, actual and expected
numeric effect records, counterexamples, source hashes and kernel audits are
saved under `runtime/reports/py2bend_lean_effects/<run-id>/`.

`--source-only` is a development diagnostic and cannot emit a kernel OK.
