# ONLYOFFICE
The paired MCEL application owns workbook inventory, selection, creation, upload, save, status, reload and explicit selected-cell code attachment. The external Document Server owns spreadsheet editing. The privileged MCEL page must never load Document Server JavaScript; only the isolated HTTPS editor origin may receive configuration via the existing origin-, source- and channel-bound protocol. Existing authenticated workbook APIs, storage, document keys, callback JWT, revision fencing and durable journal remain authoritative. A force-save request is not a durable-save receipt. Switching workbooks must serialize editor lifecycle operations. The Advanced pane provides the shared embedded Chat Console and code comments, not arbitrary execution on the application origin. Browser acceptance with the actual Document Server is required before certifying runtime parity.

## OO01 workbook capability contract
The internal MCEL `read-workbook` intent accepts `operation` (`getSelection`, `getWorksheets`, `getCell`, `getRange`, `getWorkbookSnapshot`) and a JSON-object `query` string. Cell and range reads use `{sheet, range}`; other reads use `{}`. The result is JSON in `state:workbook-capability-result`, containing `{workbook, editorToken, result}`. Reads return live editor data, not downloaded XLSX bytes. Full used-range snapshots fail closed at 32 sheets, 4096 cells, or the bounded response budget; they never silently truncate. `apply-workbook-writes` accepts a JSON `request` containing `{workbook, editorToken, approved: true, writes:[{sheet,cell,kind,value,expected:{value,formula}}]}`. Writes are capped at 128 unique destinations; formula writes are explicit and expected values/formulas are checked before mutation. Approval must come from a trusted caller after user review; the OO02 UI is not part of OO01. The token fences the admitted editor instance/selection; expected values provide optimistic conflict detection, not a multi-cell transactional guarantee. A timeout or partial/unknown write outcome requires editor reload and verification, not automatic retry. Force-save remains separate from durable receipt.

### OO01B native plugin transport
The Community Edition plugin uses the local SDK and the certified OO01A autostart registration. The isolated host binds a private MessageChannel to the unique same-origin plugin descendant in its own editor tree. The plugin accepts binding only from its actual isolated host ancestor with matching channel. The host checks the plugin document identity before dispatch and receipt. Fixed validated commands are serialized with Asc.scope and callCommand; writes and comments require the admitted edit permission and trigger native recalculation. No commercial connector or arbitrary caller-supplied JavaScript is supported. The MCEL parent continues to enforce workbook/editor tokens and explicit approval for write batches. A command timeout or uncertain mutation requires reload and verification. The OO01A read-only probe remains for regression checks.

Run offline tests: `python -m pytest -q --confcutdir=tests tests/test_mcel_onlyoffice_oo01.py tests/test_mcel_onlyoffice_oo01_host_integration.py tests/test_mcel_onlyoffice_oo01a.py`. After deployment, run `python -m tools.mcel_onlyoffice_oo01_acceptance --authorize-disposable-writes --transport-only` for OO01B, and omit `--transport-only` for the complete OO01C battery. No historical Spreadsheet output files are read or modified.

## OO02 / OO03 programmable workbook and Chat Console
Native XLSX remains authoritative. The authenticated program API stores only cell code definitions and linked thread IDs in `.programs/` alongside managed workbooks, revision-fenced and atomically replaced. Definitions are bound to a named sheet and explicit cell address; automatic relocation on row/column insertion, renaming or deletion is not claimed. Code workers receive bounded live snapshots and execute in an opaque-origin disposable iframe, with no application-origin access. JavaScript uses no network; Python retains its existing external runtime dependency. BASIC uses pinned wwwBASIC 1.0.2 provisioned locally by `python -m tools.install_onlyoffice_basic_runtime` (npm registry package integrity is checked and its license retained); the runtime is delivered as inert data and evaluated only inside the opaque worker with no network access. BASIC worksheet functions are `GETNUMBER(ref$)`, `GETCELL(ref$)` (numeric), `GETCELL$(ref$)` (text); use `CALL SETCELL(ref$, value)`, `CALL WRITE(ref$, value)`, `CALL WRITERANGE(ref$, json$)`, `CALL SETRESULT(value)` for proposals. `CALL SPREADSHEET_ATTACH(ref$, source$)` proposes code attachment. Actual compiler compatibility requires the installed-package and live acceptance checks. Run trusted code only. Worker output is untrusted data, never markup or an editor command. The user reviews writes, then the native plugin checks target values/formulas and dependency guards in the same command before mutations. No automatic retries of uncertain writes. Scalar and rectangular writes are supported; generated code attachments have a separate explicit metadata approval and revision check. Code attachment and workbook mutation are not a shared transaction. Chat snippets are imported and persisted with history; AI context is an explicit selected-range prompt and the user starts inference in the existing notebook. A new workbook gets a distinct linked conversation; variable exports create native XLSX files with native numbers/booleans and literal text (never exported as formulas). No legacy output files are migrated.

## OO04 / OO05 system integration
File Manager classifies XLSX, XLS, CSV and TSV files as spreadsheets owned by ONLYOFFICE. The canonical link carries the observed root identifier and relative path; the user explicitly accepts the handoff. The backend re-resolves the file using the existing File Manager root boundary. A managed XLSX opens directly; outside files are imported as uniquely named native copies, without modifying the source or migrating any historical workbook. Direct imports support the same four formats. XLS uses the local signed Document Server conversion API and an expiring, server-bound capability to exactly the source bytes; no remote URLs are supplied by the browser. CSV/TSV import supports UTF-8 (with optional BOM) and BOM-marked UTF-16, types only unambiguous numbers, preserves leading zeros and treats formula-like text literally. CSV export from the MCEL header exports a bounded selected range of live values, escaping formula-like strings. Native editor export remains available for other ranges/formats. New blank XLSX generation has no legacy Spreadsheet dependency. ONLYOFFICE is the sole spreadsheet application. The original Spreadsheet application, routes, grid/formula engine, and legacy-only tests are retired; no compatibility reader or data migration is required. Run `python -m tools.mcel_onlyoffice_oo04_oo05_acceptance --authorize-disposable-writes` to run integration plus the certified OO01 and OO02/03 batteries. Add `--live-ai` to include real model inference. Structural worksheet relocation of code definitions remains unsupported.

## Structured requirements

```mcel-region
id: onlyoffice.region.workbook
app: onlyoffice
status: specified
region: Native workbook workspace
role: isolated-editor-composition
responsibility: Compose workbook inventory and selection, isolated Document Server editor, Advanced pane with shared Chat Console and code comments, saved revision history and activity.
```

```mcel-requirement
id: onlyoffice.requirement.editor-authority
app: onlyoffice
status: specified
type: safety
aspect: authorization
object: Authenticated workbook and admitted editor
requirement: Preserve isolated HTTPS editor origin, authenticated workbook APIs, document keys, callback JWT, revision fencing and durable journal. Privileged MCEL pages never load Document Server JavaScript. Workbook mutation requires explicit reviewed approval.
acceptance: Bound reads and writes by existing OO01 limits; enforce origin, source, channel and editor-token checks, expected values and dependency guards. Serialize editor switches; reload and verify uncertain mutations without automatic retry. Saved revision inspection, confirmed group checkpoints and historical copy preserve existing Revision Control authority.
```

```mcel-intent
id: onlyoffice.intent.apply-workbook-writes
app: onlyoffice
status: specified
intent: Apply reviewed writes through the admitted workbook editor
risk: remote-mutation
requires: Trusted approval after user review, matching workbook and editor token, at most 128 unique destinations, expected values and formulas and existing dependency guards.
produces: Existing workbook mutation result; timeout or partial or unknown outcome requires editor reload and verification, never automatic retry.
```

```mcel-finding
id: onlyoffice.finding.durable-save-evidence
app: onlyoffice
status: open
aspect: evidence
severity: info
problem: A force-save request is not a durable-save receipt; isolated checks do not establish actual Document Server runtime parity.
desired_behavior: Require durable persistence evidence and browser acceptance with the actual Document Server; reload and verify uncertain mutations.
```

```mcel-use-case
id: onlyoffice.use-case.programmable-workbook
app: onlyoffice
status: specified
type: roadmap-use-case
primary_object: Workbook
user_goal: Create, import, edit, program and save native workbooks.
acceptance: Native XLSX remains authoritative; supported imports preserve original sources. Bounded live reads, opaque-origin code workers and explicitly reviewed writes retain their existing guards. Code attachment has separate approval and revision checking; no shared transaction or automatic code relocation is claimed.
```
