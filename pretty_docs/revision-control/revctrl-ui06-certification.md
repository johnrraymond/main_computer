# REVCTRL-UI06 — Comprehensive certification

UI06 exercises the source-bound Revision Control application, prior semantic and publication contracts, native navigation, and the common presentation lifecycle. It does not add an application-specific renderer, new navigation mechanism, or security authority.

## Run

From the main_computer checkout in the project's virtual environment:

```powershell
python -m tools.revision_control_ui06_acceptance
```

The default run executes the visual, semantic, publication, presentation and navigation suites. `--suite` may be repeated to run selected suites for diagnosis; a selected-only run is not complete certification. Reports, JUnit XML, logs, screenshots and the HTML gallery are written to `runtime/reports/revision-control/REVCTRL-UI06/<run-id>/`. Failures and skips are surfaced; the overall status is not a pass if any suite failed, skipped tests, or was omitted. Screenshots are for human inspection, not a substitute for functional checks.

## Responsive correction

The shared collection-scroll rule is scoped to a mode with exactly one visible region. Multi-region working units retain workspace scrolling instead of forcing the collection region to shrink against neighboring forms. This preserves the stationary heading and internal record scrolling contract in genuinely single-collection views.

## Evidence boundary

The gallery exercises all authored views and their native subviews at 390, 768 and 1560 pixels, then checks publication review, queued execution and completed presentation, including the Machine/Civic themes and TNG/Vulcan chrome transitions. Its transport is isolated and its result is not proof of a live remote push. Publication regression tests exercise disposable repositories and prior contracts. No production publication is requested by this runner. Windows acceptance and human review of the actual UI remain required; a live authorized GitHub push is a distinct acceptance step.
