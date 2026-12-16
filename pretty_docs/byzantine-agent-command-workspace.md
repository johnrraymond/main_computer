# BA05UI01 — Conversation-first command workspace

The December 15 Space Captain command bridge (`mcel-space-captain-bridge.js` and its question surface) provides the design precedent: compact navigation, a dominant primary instrument, a distinct contextual action rail, semantic accent colors, and bounded scroll ownership. The Agent adopts these presentation principles without importing the game's simulation or creating a second application runtime.

## Semantic presentation

- Use the generated MCEL Agent mount and existing semantic regions, fields, intents and operation receipts. The layout is scoped to `data-mcel-semantic-operational="byzantine-agent"`; other apps retain their existing presentation.
- Display campaign status in a compact strip, title and mode selectors on one desktop command bar, and operation receipts in a compact bottom disclosure. The conversation fills the left track. Existing interactive decision controls and replay navigation occupy the right track, independently of conversation height. On narrow viewports the same controls reflow below the conversation.
- Give the primary Next action a prominent teal accent; the optional arithmetic review action remains visually distinct when available. Disabled/hidden states remain owned by the existing host/runtime. No new action, authority or operation is introduced.
- Preserve the existing trust and verification color meanings, visible result status and numeric meters. Use readable chat typography, differentiated request/reply surfaces, and collapsible provenance/visibility/eligibility details. Original values remain inspectable in the message and expanded instrument view; no inference, trust calibration, or authorization changes.
- Keep the latest selected request in view when following it rather than blindly scrolling to the end of metadata. Historical scrolling remains available. The conversation panel is the sole scrolling ancestor of its messages; the independent replay rail and expanded receipts may scroll if needed.

## Qualification

On the supplied 20261215-132609 repository snapshot, a generated MCEL page at 1272 × 585 initially allocated only 78 px to the conversation scroll panel. The revised layout allocated 406 px at that same viewport. The new Chromium test checks the first selected request and response are visible, the decision is to their right, the navigation is not a scroll container, provenance remains accessible, Next advances the experiment, setup values survive navigation, and the compact layout remains usable at 650 × 800. Existing interactive/speed-run/replay browser tests are retained.

This is a presentation-only patch to the shared semantic instrument CSS and renderer (Agent-scoped), with an additive test and this document. The supplied source snapshot is at BA05E, not the later WEC05BE checkpoint integration. The patch intentionally does not replace any Agent smoke host or application source files changed by WEC05BE. WEC05BE's actual checkpoint-specific browser behavior needs verification on the user's integrated tree. No change to Hub, fixture evaluation, journal, model execution, financial accounting or trust policy.

Run from repository root on Windows PowerShell with the existing Chromium test environment:

```powershell
$env:BA_BROWSER_TEST = '1'
$env:BA_BROWSER_TRANSPORT = 'fixture'
python -m pytest -q --confcutdir=tests tests/test_byzantine_agent_command_workspace.py tests/test_byzantine_agent_experiments.py -k 'browser or command_workspace'
```
