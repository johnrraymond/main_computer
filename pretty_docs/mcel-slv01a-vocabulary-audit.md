# SLV01A — Semantic vocabulary audit and generated density bridge

Baseline: main_computer-20261223-135816-a3de2002.zip (a3de2002 snapshot label).
This is an incremental vocabulary patch, not the Worker redesign or certification.

## Evidence and scope

The normative V1 vocabulary already exists in mcel-v1-semantic-vocabulary.md.
The paired authoring path (mcel_semantic_html.py, mcel_dsl_compiler.py,
mcel_knowledge/interface_intent.py, workspace_plan.py) is not the Worker
path. Worker explicitly requires JS-only generated composition and rejects
application.html or an authored hierarchy (mcel_worker_application.py).
The JS-only region DSL, P3 synthesis and independent runtime contract therefore
must be considered together. The following audit distinguishes accepted syntax
from demonstrated consumption; acceptance is not a quality proof.

| Axis | Paired path | JS-only generated path at baseline | SLV01A disposition |
| --- | --- | --- | --- |
| Purpose | Closed 10 region purposes; landmark conflict validation; workspace planner distinguishes navigation, controls, status and anchor | Surface-level five goals; legacy region role drives recipe; not ten independent region purposes | Retain existing contracts; no silent role-to-purpose conversion |
| Tasks | Closed 12 task tokens; typed region membership; renderer uses e.g. compute, browse, monitor | P3 derives monitor in selected recipes; renderer may use monitor to schedule observation | Do not add arbitrary task labels to P3 until their consumer cannot manufacture polling or authority |
| Content | Closed 12 kinds; real model/state binding; collection/record/scalar schema compatibility checked | Nodes carry typed state/collection bindings; generated records typically generic output | Typed field projection/interpretation is SLV01B; do not claim arbitrary content kind compatibility |
| Priority | Closed three values; workspace planner selects primary anchor | Validated; named generated task/command/inspection/default/nav regions may retain priority; generic merged recipes use defaults | Existing behavior unchanged; full priority consumption needs composition work |
| Hierarchy | Real parent/ordinal topology and exactly-once ownership | DSL nesting walks descendants but emits flat typed regions; P3 synthesizes flat root | Preserve existing generated authority; hierarchy-aware grouping is SLV01D |
| Relationships | Eight accepted relationship tokens, validated named endpoints; planner preserves authored relations and derives verified dataflow separately | Same eight accepted; P3 orders operational regions using informs, not all eight relation kinds | Reject an unresolved untyped structural-root endpoint at the DSL boundary; no new relation tokens |
| Side | Validated, with some workspace/document layout consumers | Accepted in legacy prefer; generally dropped by P3 | Legacy behavior unchanged; no unsupported docking promise |
| Representation | Closed automatic/tabular/graphical/textual; no general verified consumer found in active generated path | Not accepted by JS-only region | Defer until typed presentation eligibility exists (SLV01B/C) |
| Density | Closed automatic/compact/comfortable; runtime carries data-mcel-density; existing expert computation CSS consumes compact | Previously rejected by JS-only region | Implement the existing density axis end-to-end for intact generated owners |

The audit does not claim each token has a measurable consumer across the four
reference applications. In particular, accepting a preference in HTML does not
by itself demonstrate its application to a generated component.

## Implemented contract

Example (illustrative; no Worker source change):

```js
dsl.surface.region("runtime-observation", {
  role: "inspector", priority: "supporting",
  prefer: {side: "end", density: "compact"},
  children: [runtimeStatus, otherObservations]
})
```

The JS-only DSL and independent canonical IR validator allow a nonempty
preference object with side and/or density. Unknown fields and values fail.
The normalized legacy representation remains prefer (not the paired path's
preferences). Density uses existing paired vocabulary tokens. P3/P1 synthesis
must identify exactly one region with identical node membership before
projecting preferences.density and an authored-density rationale. A split or
merged region refuses synthesis rather than spreading the hint to other tasks.
The browser contract independently checks the set of exact owners and values,
rejecting tampering, injection and omission. Automatic preserves normal styling;
compact and comfortable change only outer region padding in the expert natural
workspace, not typography or control sizes. No preference authored means the
old plan is unchanged. No action, state, timer, permission, or effect is added.

No new vocabulary for disclosure, summary/detail, bounded metrics, or
application-specific HTML/CSS is introduced. New tokens require consumers and
falsifiable tests under the normative V1 contract. This patch deliberately
leaves Worker unmodified until the broader composition and typed-content
changes are independently qualified.

## Verification

Run from repository root:

```powershell
python -m unittest discover -s tests -p test_mcel_slv01a_density.py -v
```

This test uses the actual Worker source as a non-mutating compiler specimen;
also checks the existing four paired app compile paths and a legacy P1
composition. Node checks runtime contract without mounting any capability ports.
An inert Chromium stylesheet specimen (where standalone Chromium is available)
checks actual computed padding and unchanged control height/font size.
It is not a full Worker browser acceptance or proof of responsive layout
quality. A real Worker layout migration and hosted acceptance remain separate.
