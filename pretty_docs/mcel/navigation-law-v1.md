# MCEL Navigation Law v1 — architectural target

**Status:** Proposed production contract, experimentally validated in the MCA12H3BC/N reference laboratory; not implemented or certified in production. Baseline: December 2, 2026. The generated repository truth and acceptance evidence remain authoritative for current implementation status.

**Companions:** [Navigation implementation roadmap](../mcel-navigation-roadmap.md) · [Navigation acceptance contract](navigation-acceptance-v1.md) · [MCEL status and roadmap](../mcel-status-and-roadmap.md) · [Authoring principles](../mcel-authoring-principles.md).

## 1. Purpose and design history

Main Computer is a compositional operating environment, not merely a single-page website. Navigation was intentionally left distributed while applications matured: their interactions were needed to discover the correct common abstraction. MCA12H3A inventoried the canonical and legacy applications, while MCA12H3BC and MCA12H3BC-N tested an ontology derived from those interactions. The objective is to corral the ideas already present, not to invent a router and force all applications into it.

Comparative precedents include operating-system file/URI activation (Windows, macOS), intent resolution and task history (Android), resource associations (XDG), workbench editor inputs and locations (Eclipse and VS Code), and mount-independent route composition (microfrontends). Browser history is an integration constraint rather than the source of the ontology. These precedents informed the design; no external framework is selected or required.

The law MUST preserve minimum authoring effort, semantic composition, existing application capability and presentation independence. It MUST extend the existing MCEL contract, registry and shell wherever possible. It does not establish a second application framework, require every application to remain mounted, or require every interaction to become a URL.

## 2. Separate authorities

| Concern | Authority and boundary |
|---|---|
| Application identity and admission | Existing application registry and canonical destination contract |
| Semantic navigation intention | Originating user, application or authorized AI via existing semantic intent infrastructure |
| Destination resolution | Registered capability/association declarations, with domain validation by the receiving application |
| Address, placement and history | One coordinator per governed navigation context; shell owns the outer browser address |
| Instance and mount lifetime | Existing mount and lifecycle runtime, applying retention policy |
| Composition | Host-declared embedding slots, existing layout and presentation contracts |
| Domain state and effects | Application capability ports and resource owner; navigation grants no domain-operation permission |
| Workspace and preferences | Existing domain persistence mechanisms; not implicitly serialized into history |

The coordinator is a logical responsibility, not a requirement for a new independent runtime. An embedded application MUST NOT write the shell's history directly. Standalone hosts legitimately own their own browser navigation. A nested logical navigation context may maintain local history under the coordinator without creating another independent browser-history writer. External website navigation belongs to Browser's external-content boundary; it does not redefine MCEL application routing.

## 3. Ontology

### 3.1 Address and intention

A destination identifies an application (or a resolvable capability), resource kind and resource identity where applicable, a location within the resource or application, and optionally a particular existing instance. Placement specifies where to present the destination; it is request policy rather than permanent resource identity. Stable addresses MUST NOT depend on ephemeral instance IDs, DOM selectors, frame paths or bearer credentials. Instance IDs may constrain a live request, but restoration must resolve them afresh.

The same resource can be opened, revealed in File Explorer, resumed, previewed or opened in a new context. These are intentions, not interchangeable URL mutations. Comparison/split presentation is a possible future operation only where declared by hosts; it is not currently an enrolled production capability.

Illustrative semantic request (not a finalized wire schema):

```json
{
  "action": "open",
  "target": {"kind": "file", "resource": "opaque-authorized-file-reference"},
  "placement": "current",
  "history": "push",
  "reuse": "compatible"
}
```

The laboratory's `Destination` contains `app`, `kind`, `resource`, `location`, `instance`. Its `Request` contains `actor`, `target`, `action`, `placement`, `history`, `reuse`, optional `handoff`, `payload_ref` and source identity. Actor identity in production MUST come from authenticated provenance, not a caller-supplied string. These fields are reference-model vocabulary, not a production ABI.

| Concept | Example | Address/history decision |
|---|---|---|
| Application activation | Desktop → Calculator | Addressable application |
| View navigation | Task Manager → Hardware | Addressable view; preserve compatible mount |
| Resource activation/resolution | File Explorer → spreadsheet or preferred editor | Resource destination plus handler resolution |
| Resource location | Code Editor → file/line; Chat Console → thread | Addressable when supported by declared adapter |
| Instance selection | Terminal → existing session | Resolve stable session; do not confuse with mount ID |
| Workspace selection | Editor tabs, Email account/folder | Addressable only by explicit domain contract |
| Contextual handoff | Chat variables → spreadsheet | Transient delivery separated from resulting address |
| Secondary presentation | MCEL Lab preview, new window | Explicit placement, independent lifecycle policy |
| External navigation | Browser → website | External-content authority |
| Hierarchical movement | File Explorer parent folder | Domain hierarchy, not synonymous with Back |
| Domain control | Worker hub, Wallet network, Astrometric camera | Private state/configuration unless deliberately addressable |
| Domain action | Conductor script execution, workbook write | Not navigation; separate capability admission |

A local selection, modal, preference or simulation movement MUST NOT become browser history merely because it changes visible state. A modal or tab may be addressable only through an explicit contract.

### 3.2 Identities and relationships

Keep these identities separate: application type; navigation/presentation context; running instance; mount generation; resource binding generation (epoch); durable resource address; and handoff identity. A binding can change while a mount survives. A reused instance is not evidence that a previously issued workbook grant remains valid.

The system maintains distinct structures:

- Containment: a bounded, acyclic tree (forest across independent roots) of admitted parent-instance/binding and child-slot edges.
- Interaction: a graph of requests, capabilities and resource/context bindings; cross-level and cross-window edges may exist without containment.
- Navigation: ordered history per context, plus active destination and focus. The history is not a containment tree or a workspace backup.

The same application type may appear in several distinct instances. The containment tree must not contain cycles; repeated application types are not themselves cycles. Automatic activation cycles must be refused, and explicit recursion must be admitted by declared slots and resource budgets. The model's four-level, twelve-context and 32-instance limits are experimental settings, NOT production limits.

## 4. Normative target invariants

The following requirements are the proposed law for implementation and acceptance. Passing a model test is not production conformance.

| ID | Law | Invariant |
|---|---|---|
| N1 | Semantic intention | Express intended outcomes through typed operations, not frame manipulation or undocumented URL construction. |
| N2 | Destination identity | Resolve stable, validated destinations; unknown, incompatible, ambiguous or stale targets are refused or explicitly resolved by user policy. |
| N3 | Authority | One authoritative coordinator per governed navigation context; embedded MCEL surfaces do not independently mutate outer browser history. |
| N4 | Independence | Navigation, mounting, presentation, domain state and effects remain distinct; private state does not impersonate addressable navigation. |
| N5 | Resolution | Choose compatible applications from declared capability/association contracts and user preference, not a growing caller-specific dispatch table. Domain owners validate resource existence and location. |
| N6 | Continuity | Preserve compatible instances when policy permits; protect dirty active and inactive instances, allow adapter-verified nondestructive moves, and never silently discard work. |
| N7 | Handoff | Distinguish delivery from navigation; identify, correlate and reconcile handoffs, including uncertain outcomes. Duplicate completion is a receipt, not fresh execution. |
| N8 | Restoration | Reconstruct stable destinations without replaying consequential operations; revalidate resources and permissions. Address restoration is not full workspace persistence. |
| N9 | Authorization | Validate provenance and scope at preparation and commitment; navigation, domain read, domain write and execution grants are separate. |
| N10 | Native interoperability | Preserve direct links, standalone operation, native tab/window opening and external-content navigation within their respective authority boundaries. |
| N11 | Containment | Admit nested instances through explicit host slots and scope; a child may request another app, an ancestor or an independent context without assuming placement. |
| N12 | Binding identity | Bind authority to instance, mount generation and resource epoch; revoke stale descendants/callbacks on replacement or rebind, including a new editor for the same resource. |
| N13 | Scoped authority | Delegation is explicit and limited to authorized origin, destination, action, context, placement, slot and applicable handoff/payload; embedding grants no ambient authority. |
| N14 | Descendant continuity | Before destructive close, eviction or rebind, check dirty state throughout affected descendants; retain independent contexts. Dispose descendants in a controlled order. |
| N15 | Recursive admission | Allow explicitly admitted repeated types; reject automatic recursive activation, occupied/incompatible slots, stale parents and over-budget composition. |
| N16 | Context restoration | Restore admitted active address tree and focus with renewed authorization, without reviving old grants, editor tokens, approvals or handoff effects. |

## 5. Transition and delivery protocol

Logical sequence: **request → resolve → prepare → deliver → reconcile/commit → receipt**. The coordinator validates source, target, declared handler, placement and policy; selects an eligible instance or mount plan; verifies dirty-state constraints; checks freshness and authorization again at the transition boundary; and reconciles accepted delivery with the address, active instance and focus.

| Outcome | Meaning |
|---|---|
| Completed | Verified destination admission and navigation commitment |
| Already completed | Prior matching handoff receipt; no second delivery and no assertion of a new navigation |
| Refused | Invalid, incompatible, unauthorized, stale or unsafe request |
| Cancelled | User/adapter cancellation, e.g. dirty-state decision |
| Failed | Known noncompletion; retry policy depends on proven effects |
| Uncertain | Delivery or acknowledgement not established; reconcile before any replay |

The model assumes synchronous simulated adapter outcomes and commit. Production must NOT assume atomicity across browser, application and service boundaries. Correlate operations with stable request/handoff identity, source and target generations, and an authorized immutable payload reference/digest. Recheck permissions and generation before commit. If a destination applies an effect but acknowledgement is lost, preserve uncertainty even if the originating child or parent disappears. A stale acknowledgement cannot redirect the current navigation. Trusted receiver-side or service-side reconciliation is needed to establish what occurred. A completed or uncertain handoff must not be blindly replayed on refresh or Back/Forward; a conflicting reuse of its identity is refused. Durable receipt storage, recovery and retention are open production design tasks, not proven distributed exactly-once semantics.

An addressable destination normally creates or replaces an entry (`push` or `replace`). `none` belongs to non-addressable state or controlled history traversal, not silent changes to the addressable destination. Back/Forward traverse existing entries without pushing new entries. A browser-initiated traversal may already have changed the browser location before the receiving application accepts; implement explicit reconciliation for rejection, cancellation, stale generation or failed restoration. Never declare success solely because the URL changed. Preserve native browser opening gestures and standalone routing. Keep legacy deep links working during migration and distinguish stable query parameters from one-shot import/handoff data; never encode secrets or approvals in ordinary addresses.

## 6. Nested composition: OnlyOffice → Chat Console → spreadsheet

Current source witnesses: `mcel-onlyoffice-programs.js` mounts Chat Console through its embedded interface with linked workbook context; `mcel-onlyoffice-workspace.js` checks selection editor tokens; `mcel-onlyoffice-port.js` invalidates old editor contexts and protects write approval and uncertain write outcomes. `chat-console.js` exports conversation variables through its existing backend operation and opens the returned spreadsheet URL in a new tab. Preserve these working flows before expanding placement.

```text
Main navigation context
  OnlyOffice A (Workbook A, mount g1, binding b1)
    slot chat -> Chat Console B (thread T, binding to A/b1)
      optional admitted spreadsheet slot -> OnlyOffice C (Workbook C)
Independent navigation context
  OnlyOffice D (exported Workbook D)
```

C is a supported conceptual/model case, not an existing production UI. D represents the existing new-tab export behavior. Neither the fact that B originated a request nor its physical parent determines placement. A request can focus an ancestor, open a new resource in an admitted host, open an independent window, or use another supported slot. Unsupported placement must be refused explicitly; do not silently replace a dirty workbook or silently invent split/recursive UI support.

On a resource change A/b1 → A/b2, revoke b1 grants and invalidate bound descendants, pending callbacks and write approvals before exposing b2 as the committed binding. A destructive rebind requires dirty checks for A and affected descendants; a nondestructive location change can retain the existing binding where verified by the adapter. On close, dispose only the owned containment subtree, restore appropriate focus, and preserve independently opened windows and uncertain-delivery records.

Workbook capability example: B may receive a read grant scoped to A/b1 and Workbook A. A separate write grant and explicit approval bound to the exact proposed write digest are required for write admission. The experimental model consumes approval at admission; actual write execution and reconciliation remain domain responsibilities. Navigation permission to Workbook A does not supply either read or write authority. A's resource owner and authorization infrastructure remain authoritative. Cross-context communication must authenticate the sender and validate origin, context, generation, resource scope and payload; a same-origin frame or a client-provided ID is not adequate proof.

An address-tree snapshot can describe stable nested addresses, declared slot identities and focus. Restore in a fresh staged context with renewed admission; publish only a coherent result or report failure. Do not restore credentials, grants, approvals, old mount IDs or transient handoffs from that snapshot. The laboratory snapshot is not a complete browser history, a backup of unsaved content, a durable receipt database or a full inactive-workspace recovery mechanism.

## 7. Implementation boundary and policy

The initial production target retains the existing single primary application mount, with same-instance reuse where the destination contract permits. Independent windows and admitted children have their own lifetimes. Multi-app resident caching remains an optional later policy. Simulated comparison: single retention policy used four mounts and one peak resident instance; retained compatible policy used three mounts and three peak resident instances; both delivered the spreadsheet handoff once. These are not browser performance measurements.

The existing Python `mcel_navigation_contract.py` and destination declarations remain authoritative for present canonical routes and opening modes. Extend them compatibly; do not replace their current query-free canonical destination validation by allowing arbitrary handoff payloads. Keep resource decoding, opening policies and compatibility resolution explicit. Extend the existing Task Manager `registerViewNavigation` / `navigateView` bridge and semantic intent runtime rather than invent another route framework. Production integration may refine the wire representation and policy defaults so long as it preserves these invariants and passes acceptance.

The [roadmap](../mcel-navigation-roadmap.md) records implementation gates and open decisions. The [acceptance contract](navigation-acceptance-v1.md) separates reference proof from actual browser and authenticated product evidence.
