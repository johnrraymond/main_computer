# WS09F — Final hosted integration acceptance

**Final status update (2026-12-10):** WS10A passed the actual authenticated post-cutover acceptance (39 passed, 0 failed, 0 skipped). The native app is operationally retired. [Final closure](ws10-closure.md) supersedes earlier pending-cutover statements below; historical requirements and evidence boundaries remain recorded.

Purpose: verify the promoted Web Studio in the actual authenticated Main Computer desktop, using the already certified publication, runtime and Revision Control mechanisms. This is not another publisher implementation. The native Website Builder remains available; WS10 is a separate, explicitly authorized retirement.

## Execution

On the running Main Computer checkout, using the existing trusted HTTPS gateway and `tools.mcel_functional_auth` disposable session contract:

```powershell
$env:MCEL_WS09F_HOSTED = "1"
python -m pytest -q -s --confcutdir=tests `
    tests/test_mcel_web_studio_ws09f.py `
    --junitxml=runtime/reports/web-studio/WS09F-hosted.xml
```

Without opt-in, only three local guard/driver tests execute. The hosted lane requires the current patched server (restart through the existing operator procedure if needed), the established proof file and trusted TLS, Docker availability for the local plan's read-only port preflight, and the registered containing repository for `hub-site`. It assumes that repository is the current installation checkout, as established by the WS09E diagnostic. It does not register or unlock repositories, create Git history or relax production protection. No host override, TLS exception, simulated HTTP response, backend bridge or HTML injection is used in the hosted lane. The offline driver regression alone uses an isolated handler bridge.

## Gates

- Actual authenticated desktop and canonical Web Studio mount; existing site inventory.
- Create an exactly named disposable `ws09f-<run>` website through the management controls; open exact address. The existing create/archive authority updates the associated local platform registration and generated configuration as usual. No runtime starts.
- Edit only disposable CSS through the actual source form. Observe refusal of non-consensual shell departure while the draft is dirty; confirm the saved source did not change. Save through the actual production route, then verify persisted source.
- Use existing presentation controller calls (as in WS09C5) to transition between Civic/Vulcan and Machine/TNG, restore the original theme/chrome, and confirm the draft contents survive. This exercises the real hosted presentation law, not the physical keyboard/menu gesture.
- Inspect runtime and publishing via actual controls. Verify a read-only local publication plan; never execute it. The D9E1 five-revision remote publication remains the live execution witness.
- Switch applications using the existing shell selection authority; verify the real disposal callback, released runtime/presentation ownership and independent Revision Control mount. Exercise browser Back, Forward and Refresh and re-open the saved source.
- Select `hub-site`, resolve the registered exact scope, locate a bounded clean tracked file with a differing historical blob (read-only local Git), then use the actual Web Studio history handoff and Revision Control history/restoration forms. Verify a reviewed plan, discard without approval, and compare HEAD, index and file digest. No existing website file is modified. Missing clean historical candidate, locked repository, unsupported conversion or admission refusal is a real blocker, not a reason to manufacture a history witness.
- Return to Web Studio, verify unchanged `hub-site` source revision; archive only the disposable fixture through its actual management control; verify final disposal, legacy launcher retained and disposable session revoked.

## Boundaries

The hosted request guard allows same-origin reads, one exact create/save/archive for the disposable identity, one read-only local publication plan and one exact `hub-site` restoration-plan submission. All other browser writes, including approval/execution, Git publication, CMS setup and Coolify mutation, are refused. The independent authentication helper handles its own challenge, verification and revocation. The harness never substitutes route responses. It does not assert no background operations elsewhere in Main Computer: it observes its own fresh browser context and explicitly checks the relevant incumbent source and Git invariants.

On success, the disposable site is archived (not hard-deleted); normal archival evidence is retained. On failure, any fixture remains available for inspection and no automatic retry/recreation occurs. Review the exact report before retrying. A plan or creation request is not replayed automatically. The test reports stage and gates under `runtime/reports/web-studio/WS09F/<run>/report.json`; no proof, cookie, source bytes or credential data is recorded. `PASS_HOSTED_WEB_STUDIO` is printed only after all gates and session revocation succeed.

This is a focused hosted witness, not full independent-writer concurrency, arbitrary content/CMS recovery, local/dev composed runtime publication, AI-provider qualification, or native removal certification. The existing residual requirements ledger governs those boundaries. Do not interpret a local/isolated regression as a hosted PASS; do not retire the incumbent before evaluating the actual hosted result and remaining product decisions.

## WS09F1 — Publication inspection sequencing

The first hosted run (`f49ddc17e797485d`) passed authenticated desktop, canonical mounting, fixture creation, draft veto, production save, and reversible chrome/theme. It failed at `inspect-publishing` settlement. Independent authenticated GET requests to open, runtime and publishing subsequently returned HTTP 200 with matching saved revisions. The configuration presentation binding automatically dispatches `inspect-publishing` when its tab is entered without current publishing evidence. The old harness immediately clicked the same operation, creating a potential overlap with the port's existing single-operation guard. The original failure did not record the exact receipt reason, so the overlap is a supported diagnosis rather than a proven historical cause.

The corrected driver observes dispatch and settlement before selecting the tab, waits for the automatic operation if dispatched, and clicks the explicit inspection control only if no automatic dispatch occurred. It requires the returned site and revision to match the selected saved source, and includes the actual semantic receipt on a failed settlement. The isolated driver exercises delayed publication inspection and checks that both tab-entry and already-visible manual inspection each make exactly one request. No production code, authorization policy, or write guard is changed.

Local corrected harness: 3 passed, 1 skipped (hosted opt-in). The next hosted execution uses a fresh disposable identity and leaves the failed fixture available for inspection; it does not repeat any Coolify deployment. Archive the previous disposable fixture separately through the normal management UI if no longer needed.

## WS09F4 — Test isolation and canonical fixture bytes

The operator's WS09F3 hosted run `16ae96d19d8a4be3` passed the restoration review (without approval or execution), unchanged Git and incumbent file, return navigation, fixture archive and final disposal. The final firewall assertion nevertheless failed on two refused POST requests to `/api/applications/email`. The desktop activity provider independently issues an exact `read-start` request with nested `status` action when the desktop opens. The harness now continues to abort that exact same-origin, top-level request, recording it separately as a suppressed desktop observation. All other unexpected same-origin requests still fail acceptance; no Email request, poll, or mutation is newly authorized. The original log did not record payloads, so the next run must verify that the requests match this narrow classification.

Four line-ending tests also failed on Windows because the shared disposable website fixture committed native CRLF starter HTML before introducing explicit text attributes. The fixture now writes canonical LF bytes for the two tracked website files before committing, and verifies the resulting Git blobs. A regression injects CRLF starter bytes explicitly. This preserves the production refusal of noncanonical historical blobs; it does not change Git configuration or production website generation.

No operational source changed. Run WS09F, WS09F2 and WS09F3 together again against the running corrected server. The hosted test still requires every gate, no unexpected blocked requests and successful session revocation. The earlier archived fixture remains archived; the next run uses a new disposable identity.
