# MCA12H3E1b — Native workbook/chat enrollment

## Scope and authority

Requires the applied E1a pilot and E1a history correction. No scheduler, Theme,
Form, Chrome, sparkle, external editor deployment, or backend capability change.
The existing shell owns the resource coordinator. The OnlyOffice workspace is a
root lease; the actual `MainComputerChatConsole.mountEmbedded` controller is a
child in the declared `workbook-chat` slot. Registration is deferred until a
staged destination becomes the active shell document; a directly opened
canonical child must enroll before continuing. Standalone hosts retain native
behavior. Root identity is workspace/document identity; workbook binding is the
port's current editor token and selected workbook. Each replacement chat receives
a fresh child lease. This is not a claim that recursive workbook mounts exist.

## Lifecycle and capability boundaries

The child checks the live workbook token, host epoch and attachment. Replacing
or retiring the resource releases the child and its controller/listeners; the
shared coordinator's `release` operation is exact to the owning lease, even if
the domain binding has already expired. `close` is still the policy-gated
navigation operation; release is notification of an already-ending lifetime.
Persisted page exit does not dispose the operational runtime. Explicit and
permanent teardown invalidate the child before the parent. Old controller and
code-import callbacks cannot be reused after rebind. Code import also checks
its original linked thread, and still uses the existing program save authority.
No navigation lease authorizes workbook writes or comments. The enrolled
adapters intentionally refuse generic resource delivery; existing workbook
read/write and approval protocols remain the domain authorities.

## Unknown save state and explicit consent

The isolated external editor host does not expose durable clean-state evidence
in the available source export. Readiness, absence of an operation, and accepted
force-save commands do not prove persistence. For enrolled workspaces an open
editor is therefore an unknown save state, not clean. Program drafts/proposals
and in-flight notebook evaluations also participate in the departure decision.
A programmatic destructive shell transition refuses while state is protected.
An ordinary trusted shell launcher click may request explicit consent to leave
an unknown workbook or draft, but cannot override busy descendants. Confirmed
workbook selection and reload use the same conservative guard. A refusal occurs
before collection selection is mutated. Existing save and approval paths are
unchanged. Native beforeunload protection is best-effort and browser-controlled;
it is not a durability guarantee or protection against crashes/forced teardown.

Refused same-document Back/Forward traversal asks the browser Navigation API to
traverse to the last committed entry key. It never pushes a replacement history
entry to manufacture a successful navigation. Unavailable/failed restoration is
reported as uncertain. Full HTTP witness is separate from isolated acceptance.

## Acceptance

`tests/test_mcel_nested_navigation_enrollment.py`: actual generated shell,
File Explorer, OnlyOffice and embedded Chat Console; mocked API and external
editor, and isolated history transport. Four cases: rebind/disposal and stale
snippet rejection; unknown save state/explicit consent; running child evaluation
refuses leave; refused history recovery without writes. `tests/test_mcel_nested_navigation_http.py`
exercises actual browser history and native consent on HTTP with the same isolated
API/editor fixtures. Reports are generated in `runtime/reports/mcel_navigation_nested_http/`.
The shared gate floor is 133. No live Document Server or durable-save acceptance.

## Remaining obligations

- E1c: authenticate and reconcile durable operation receipts, including the
  existing Chat Console variable-export-to-new-tab workflow. Existing export
  transport is unchanged in E1b. Do not confuse export URL dispatch with import
  completion or add automatic replay.
- Stable portable workbook/thread address restoration; never serialize tokens.
- External editor bridge save-state evidence and live dirty-state tests.
- Real HTTP history refusal/restoration on supported browsers, and complete
  combined infrastructure acceptance; runtime/live domain proofs separately.
- Remaining app convergence and removal of superseded navigation writers only
  after those paths are certified.
