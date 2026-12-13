# REVCTRL-BIN03A — Binaries Publish Preparation

**Publication update:** BIN03B1 supersedes the historical signing design in this document. Use [Official GitHub publication](revctrl-bin03b-signed-publication.md) for the current keyless, verified-preparation-only workflow. Independent checksum authority is deferred.

**BIN06 closure (2026-12-12):** The current operator procedure is
[Official GitHub publication](revctrl-bin03b-signed-publication.md#prepare-and-publish--current-operating-procedure).
The later retained/published-origin, automatic selection, approval and draft
reconciliation sections below supersede historical BIN03A-only examples and
state names. `safe-2` preparation and repeated verification passed with zero
build/proof stages; repeated preparation copied zero binaries. The distribution
campaign is closed for scoped native testing. See [live acceptance](revctrl-bin04-bin05-managed-native-acceptance.md#bin06-closure--safe-2-live-acceptance).

## Boundary

Main Computer source remains in `main_computer`. The official binary origin is now `https://github.com/johnrraymond/mc_binaries`, and the local distribution checkout is the sibling `../mc_binaries/`. No GitHub repository creation, commit, push, tag, signing, release upload, Gitea synchronization or service startup is performed by this phase. The old BIN02 direct publish operation is deliberately disabled until BIN03B can authorize publication of this exact prepared revision. Receiver Auto Update remains on by default; preparation requires the operator to turn it off explicitly. No publishing credential or signing key is needed for preparation.

BIN03A is a host-side orchestration layer over the existing Py2Bend Docker and governing-law campaigns. It does not change the compiler, proofs, acceptance criteria or service controllers. SEH uses `law_seh.run` (full campaign); SLH uses `law_slh.run` (full current-source native build, excluding Temporal). The container-local adapter records a unique run identity. The existing certified Docker backend runs the adapter with the established Linux toolchain; the host requires its matching successful Docker receipt, the governing-law receipt, source-integrity checks, and the actual ELF digest. SLH's existing component-level exact-recipe reuse is preserved. A proof-only, source-only, new-laws-only, failed or unrelated native build is not enough.

## Operating commands

Apply BIN03A after BIN02 from the Main Computer source root using `new_patch.py`. Run the targeted pytest acceptance below before any expensive build. Restart the viewport/CLI to surface the changed origin and preparation status in Revision Control.

```powershell
cd "$env:USERPROFILE\main_computer"
python -m tools.revision_official_binaries auto-update off
python -m tools.native_distribution inventory
```

Only the actual native input envelope must be committed and clean; unrelated repository work may remain dirty or staged. If inventory or preparation reports `PREPARATION_SOURCE_DIRTY`, it exits nonzero and emits `BIN03A_GIT_COMMIT_PUSH_COMMAND`, using the same explicit-path, `git commit --only`, success-guarded `git push origin HEAD` renderer as the Hub and SEH harnesses. The generated PowerShell command selects the actual source root. The blocked CLI run prints the retry instruction and report path first, then a blank line and the standalone `BIN03A_GIT_COMMIT_PUSH_COMMAND` block as its final output. No JSON dump follows it or duplicates it. The detailed JSON remains in the operation report. Review every path before copying it into PowerShell; the full list and command are retained in the operation report. It excludes changes outside the current conservative source envelope, even if already staged. Unmerged or unsupported changes and missing required source inputs require manual resolution before the harness can emit a command. The command publishes source only; preparation itself neither commits nor pushes, and does not require remote connectivity or independently verify a successful source push. Do not blindly stage runtime state or secrets. Unrelated application, contract, installer, email-engine, and documentation work outside the input envelope can remain uncommitted; the current HEAD is recorded when preparation completes. Do not edit the source while preparing; the Docker mount is read-only to the guest, not immutable against host edits. The source and toolchain are rechecked before and after the build and before activation.

After a successful inventory (or when inventory reports a missing/stale toolchain, which preparation can provision using the existing certified Docker mechanism):

```powershell
python -m tools.native_distribution prepare
python -m tools.native_distribution verify
```

The required result is `PREPARED_NOT_PUBLISHED` from both commands. A local `mc_binaries` Git repository is initialized on branch `main` if the sibling does not exist or is empty. Its origin is set to the coded GitHub destination; a pre-existing repository must already have the correct fetch and push origin. No clone or network operation against that repository is performed. An existing nonempty nonrepository directory, incorrect origin, redirected destination, or tracked binary payload is refused. A local GitHub repository must be established separately before the second phase.

## Freshness and build reuse

BIN03A3 replaces the original repository-wide pathspecs with the incumbent Py2Bend `coolify.discover` SEH and Stable Hub module closures, the named deployment contract files, explicit toolchain context, compiler/proof namespace and fixtures, and literal governing-law source pins. Both Git status and byte fingerprinting use that same scope. The compiler's explicit Hub deployment and SEH deployment declaration files are inputs even when edits are to other functions in those files. The unrelated `contracts/`, `docker/gofer-atomic/`, desktop application presentation, Revision Control implementation, installer, and unrelated test trees are not blanket inputs. Actual Hub public configuration files and specific proof fixtures remain relevant. A newly imported module enters the discovered scope, and missing required inputs or invalid discovery fail closed. Campaign source pins outside the committed scope are refused rather than admitted under an unrelated HEAD.

### BIN03A4 — Make-like preparation and historical adoption

The Git preflight still uses the reviewed union of native inputs; it does not admit unrelated contract, Gofer, installer or desktop changes. Each target has a separate content key derived from the incumbent deployment closures. Explicit shared proof inputs, compiler and toolchain inputs remain shared, including the transitive application imports of joint proof roots *within the admitted native scope*. This is deliberately conservative, not a proof of a minimal independent dynamic dependency closure. In particular the joint adversarial law gates can make a change in one service relevant to both. Compiler source files are unchanged by BIN03A4.

Inventory is read-only with respect to the executable cache and distribution repository. It prints `CURRENT`, `ADOPTABLE`, or `NEEDS_BUILD` for each target, the target input count/hash, `planned_campaigns`, and the result for every retained legacy law report. A legacy report is accepted only when its successful full governing-law campaign, native executable digest and evidence chain match current inputs; its exact report path must appear in a successful Docker run's LAW summary with the current certified image and matching guest/host exit results. An incomplete or proof-only run is not enough. A matching current toolchain image binds the three Docker context files; the distribution adapter introduced after the old direct campaign is not required in historical pins (it did not execute in that campaign). All other target input fingerprints must be present and match; no missing historical source hash is filled from today's file. The report records current committed source equivalence for an adopted binary, not a claim that the old build recorded that commit. Incomplete coverage may prevent adoption even when the ELF itself is unchanged; this is a reason for an audit, not permission to bypass verification. Raw reports remain local.

```powershell
python -m tools.native_distribution inventory
python -m tools.native_distribution prepare --no-build
python -m tools.native_distribution verify
```

Run inventory first. `prepare --no-build` cannot provision a toolchain or launch a compiler; it refuses before creating a destination when any required campaign remains missing. Normal `prepare` emits its plan before launching only the missing or invalidated campaigns. Successful completed campaigns remain reusable after failure of another target. Retained whole-campaign receipts reuse all proof/native gate results when the target's complete content key and actual evidence still match. On an invalidated campaign the incumbent law runner still governs proof verification and linking. SLH's existing B03V9/B03V6 exact-recipe object cache and historical emitter certificates are retained; BIN03A4 does not yet add arbitrary per-proof-stage cache reuse within a changed campaign or alter the compiler's own object invalidation policy. No live compiler performance claim is made.

Preparation checks a destination asset's expected size and hash before copying. For a repeated identical preparation the counters `work.campaigns_executed` and `work.binaries_copied` must both be zero; the pointer is not rewritten. Unrelated HEAD changes preserve the original equivalent prepared manifest and commit instead of forcing a new revision. Missing/corrupted managed binaries or evidence at the current digest are restored atomically from the verified retained build; damaged manifest identity, redirected paths, incorrect Git origin, and tracked executable payloads remain refused. A genuinely new paired manifest has a new self-contained directory, so an unchanged partner ELF may need copying into that new directory. No hardlinks share mutable bytes between revisions. More fine-grained storage deduplication is not claimed.

## Prepared repository contract

```
mc_binaries/
  .git/
  .gitignore                    # new checkout only
  prepared.json                 # atomic pointer to complete local preparation
  prepared/
    .gitignore                  # excludes ELF payloads from ordinary Git history
    <sha256-of-draft-manifest>/
      manifest.json             # canonical unsigned preparation manifest
      seh-linux-x86_64          # actual ELF; Git-ignored release payload
      slh-linux-x86_64
      seh-verification.json     # bounded public evidence summary
      slh-verification.json
```

The draft is schema `mc.revision.binary-preparation.v1`, not an official signed BIN02 release. It records an equivalent committed source revision and current input fingerprint, toolchain identity, individual build commit, ELF/evidence hashes, sizes and admission. Full raw proof/compilation reports remain local under `runtime/reports`; the staged evidence uses whitelisted fields and exact report digests rather than copying all raw logs, host paths, or credentials. The original local evidence must be retained for verification and any subsequent publication. The preparer copies and verifies both payloads and evidence before atomically replacing `prepared.json`; an interrupted or failed prepare never replaces the previous pointer. Content-addressed directories are retained; only exact verified restoration of missing or damaged managed payload bytes is permitted. `verify` reads the pointed-to manifest, checks every byte, reobserves the source and toolchain, and requires the expected retained build receipts and evidence. The preparation pointer is not the remote release channel and is not an execution authorization.

Only scoped native testing is admitted. Native ELF header/hash checks, governing-law reports, current-source emission, and differential gates do not establish universal compiler correctness or production service certification. The receiver requires the separate official release manifest (v2); the prepared output cannot itself be pulled as a release.

## Publication phase boundary

BIN03B will consume the exact verified preparation and recheck freshness, assign the official sequence/tag, construct the official release manifest, associate the prepared metadata with the intended `mc_binaries` Git commit, and support explicit manual commit/push/release publication with remote release inventory reconciliation. BIN03B1 implements those operations; independent readback is deferred. The two ELF payloads are excluded from ordinary Git history because large binaries are better delivered as release assets; metadata and public evidence are available to commit in the publication phase. Do not manually push this unsigned draft as a certified release. Gitea mirroring of GitHub release assets and native Safe Mode execution are separate remaining integration work. A prior signed cache for the old proposed repository name is not silently reauthorized or reset.

## Reports and acceptance

- `runtime/reports/native-distribution/operations/run-*/report.json`: every inventory, preparation and verify invocation (including blockers and cancellation).
- `runtime/reports/native-distribution/campaigns/<run-id>/`: full law output and adapter receipt.
- `runtime/reports/py2bend_docker/run-*/report.json`: incumbent Docker receipts.
- `runtime/reports/native-distribution/cache/<name>/<build-key>.json`: exact reusable per-artifact build receipt.
- `runtime/reports/native-distribution/latest.json`: last successful preparation, not a live readiness claim.

The existing Binaries workspace observes the last local preparation and commands through its status operation. CLI owns the long-running preparation in this patch, so a browser disconnect cannot truncate a compiler campaign. Publish remains disabled pending BIN03B. Local tests use real Git and filesystem operations with simulated costly Docker campaign receipts; live builds and GitHub publication were not exercised in the patch-authoring environment.

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_native_distribution_bin03a.py `
    tests/test_revision_official_binaries.py `
    tests/test_revision_binary_revisions.py `
    tests/test_revision_control_revctrl03.py::test_native_package_and_route_contract `
    --junitxml=runtime/reports/revision-control/REVCTRL-BIN03A4.xml
```


## BIN03A4A — Retained evidence and source-only executable equivalence

Run from the Main Computer checkout after applying the patch:

```powershell
python -m tools.native_distribution audit-retained
```

The audit is diagnostic only. It verifies the existing certified image without provisioning, inventories the committed input envelope, and checks historical adoption against real law receipt shapes. A LAW-SEH stage is a compact status/expected/report reference, not an embedded native B01/B02 report. Full law admission still requires all the real stage statuses and matching nested reports; partial/new-laws-only runs are never admitted. For SLH, recorded source hashes in the successful nested B03 source-law source audit, proof provenance, adversarial inventory and native FDB fixture are recovered rather than demanding that every hash appear in the outer law receipt. Contradictory or stale pins are refused. The actual B03 reference test paths are explicitly included in the preparation envelope; the nine reviewed explanatory text records (listed in `INERT_DOCUMENTS`) are excluded, not arbitrary compiler documentation or executable proof examples. No undocumented missing historical fingerprint is filled in from current bytes.

If adoption remains blocked, the existing source-only `b03d_compile.run` (SLH, without Temporal) or the isolated SEH `stage_seh` + `project_attempt` emitter regenerates the exact service input. The audit compares raw emitted Bend hashes and sizes against each retained service build. For a byte-identical SLH translation it additionally invokes the incumbent `b03v6.verify_plan` structural/runtime/partition verifier, checks the manifest, driver, component input/runtime assets, C/object hashes, recorded compiler/clang/objcopy identities, image and optimized-emitter certificate references, and linked ELF. It discovers standalone B01/B02 SEH runs for diagnosis even if the full law campaign did not pass. A standalone SEH report or byte-identical emitted code does not establish that the old native runtime was identical; the audit cannot independently reconstruct SEH's historical companion archive from its ELF. No native executable is run by the audit.

The audit writes `runtime/reports/native-distribution/retained-audits/run-*/report.json` and a concise CLI summary plus the usual operation report. It does not write cache freshness receipts or a distribution pointer, sign, publish, compile Bend to C, compile C, link, or rerun mathematical proof gates. `BYTE_IDENTICAL` distinguishes unchanged emitted input from incomplete historical verification. `RETAINED_RECIPES_AND_BYTES_MATCH` refers to local retained input/recipe/byte agreement, not independent recompilation, universal refinement or current operational certification. If proof or other provenance gaps remain, `NOT_ADMITTED` is intentional. The report identifies stage statuses, missing fingerprints and next diagnostic action; the `prepare --no-build` admission gate remains strict. Do not run unrestricted preparation merely because historical admission is blocked. Review which proof/acceptance inputs require refresh and which ELF components are actually invalidated first. Automatic proof-only refresh and adoption based on reconstructed equivalence are not yet enabled for incomplete historical reports. The source/recipe comparison does not in itself refresh old proof evidence.

## BIN03A4B — Selective completion and durable stage receipts

The retained audit on the publisher's machine established byte-identical SLH Bend source (17,499,934 bytes) and 61 matching retained component recipes, but did **not** admit the existing binary or certify a live service. SEH's retained complete native candidate has different emitted source. The original LAW-SEH new-law-only run did not execute the current proof, adversarial, Python-wire or native acceptance stages. The original LAW-SLH outer summary omitted source-law/adversarial stages, but its nested B03V6 full-build report includes them. A missing historical fingerprint does not imply machine-code drift.

Preparation now schedules completed stage receipts, not one monolithic law run per missing executable. The isolated Docker image remains the compiler/proof execution authority. The original law/probe functions are invoked directly; the SEH Python-wire probe has been factored out of `law_seh.run` without changing its test logic. The host records the exact source input map, stage implementation hashes, image/context, expected status and upstream receipts. The guest checks those inputs before and after executing the stage, hashes its report, retained proof/model files and executable (when present), and emits a completion seal. A hit additionally requires an exact successful Docker report, matching guest and container exit records, seal, report and output hashes. Successful stages survive a blocked or interrupted later stage. A partially completed stage without a passing Docker completion is not a cache hit. No receipt is relabeled as a successful earlier execution. Existing B03V9 component recipes/cache checks remain the native compiler authority.

Stage plan:

- SEH: new laws, current systematic SEH proofs, shared adversarial laws, Python-wire probe, incumbent B01/B02 native build and scoped acceptance.
- SLH: new laws, B03 source-law/reference-test gate, the same shared adversarial stage, current source-only emission, retained ELF validation. A native reconstruction requires explicit authorization if retention is refused.

The native SEH stage and SLH source/retention stages use the discovered service deployment closures, compiler inputs and fixtures rather than the shared application-proof census. An actual shared dependency invalidates both. Exact reviewed law-only models/orchestration are excluded from native stage keys unless the compiler's static import closure enrolls them. The proof stages conservatively retain the target proof envelope, and shared adversarial evidence includes the actual adversarial census inputs. This is not a proven minimal per-proof-case dependency graph. The new stage adapter and proof-only orchestration refactor may require an ordinary scoped Git preflight commit. Do not commit unrelated files simply to make this harness pass.

Retained SLH admission requires the original successful same-image LAW-SLH Docker receipt or a prior sealed successful incremental full-build stage. It compares current emitted Bend with the retained translation, confirms the nested V9/full build receipt agreement, checks all required B03V6 native/partition/source/adversarial gates, current native compiler and SDK fixture fingerprints, component/bridge/driver/object hashes, optimized emitter certificate chain, actual certified-image stock compiler identities, exact driver/link commands, missing-component negative control, and linked ELF/negative actual-entry-guard digest. Fresh source-law/adversarial stages supply current proof admission independently. Initial migration conservatively refreshes proof gates where the older evidence does not bind the new stage recipe; it does not invent missing historical inputs. Proof verification may compile/execute small isolated proof witnesses; this is distinct from compiling or linking the full SLH service ELF. The actual full service remains NOT_SERVICE_CERTIFIED. No financial live service or deployment is started.

Use ordinary preparation (not `--no-build`, which intentionally executes **no** outstanding stage, including proof refresh):

```powershell
python -m tools.native_distribution prepare
```

If Git preflight blocks, review the standalone scoped commit/push command, execute it only if the listed source changes are intended, then rerun the same command. On any proof/acceptance failure, stop and inspect the stage report. If SLH retention is refused, `PREPARATION_SLH_REBUILD_AUTHORIZATION_REQUIRED` is emitted; the default operation does not initiate the full SLH build. Only after review, if a full rebuild is necessary, the operator may explicitly run `python -m tools.native_distribution prepare --allow-slh-rebuild`. The incumbent V9 native path then uses verified component reuse and its original mandatory full-build proof/probe gates; those nested gates are not independently replaced by this scheduler. No guarantee of zero re-execution within an invalidated individual incumbent campaign is made. Missing/corrupt cached objects remain subject to the incumbent native cache's integrity policy.

Durable evidence: `runtime/reports/native-distribution/stage-runs/<stage-key>/<run-id>/request.json` and `stage.json`, original stage payload reports and exact `runtime/reports/py2bend_docker/run-*/report.json`/`console.log`. The stage receipt for source-only SLH emission uses the incumbent `runtime/reports/python3_to_bend2_b03d/distribution-<run-id>` location, so an explicitly authorized native rebuild can consume it. The pair campaign aggregate is `runtime/reports/native-distribution/campaigns/<run-id>/campaign.json`. Only after every required stage passes does the existing freshness cache and atomic prepared-pair pointer advance. The public evidence's law-report digest identifies the aggregate and its Docker digest binds the stage Docker receipt digests; these are scoped evidence, not a fabricated direct LAW-SEH/LAW-SLH execution or service certification.

Inspect the emitted `BIN03A4B STAGE_PLAN`, `STAGE_EXECUTE`, `STAGE_REUSED`, and `CAMPAIGN_PASS` lines, the final `stage_actions`, `native_build_stages_executed`, `slh_full_elf_build_executed`, `proof_stages_executed` and `binaries_copied`. On unchanged repetition the stage/build/proof/copy work counters must be zero; hashing existing evidence is still necessary. When the first preparation succeeds:

```powershell
python -m tools.native_distribution verify
python -m tools.native_distribution prepare --no-build
```

Neither preparation nor verification signs, commits, pushes or publishes the executable repository. The command still respects receiver mode. BIN03B owns publication.

Local tests exercise actual Git, stage receipt identities, console seal, output tampering, stage failure/resume, proof-only and independent service invalidation, SLH retention guard, explicit fallback authorization, unchanged preparation, old receipt contracts, and distribution regression fixtures. Expensive native/proof Docker stages are simulated for these tests; the current publisher's real proof/native execution and actual retained binary adoption remain live acceptance requirements.


## BIN06D/E — Independent artifact selection

The existing preparation authority now resolves each executable independently.
Omitting selections uses the common discovery planner shared by inventory and
preparation. Its precedence is: a verified current ordinary cache or enrolled
local retained admission (multiple distinct eligible origins require explicit
selection), then adoptable legacy evidence, then previously verified published
selections for the current inputs, then the latest complete official release.
A historical admission whose recorded source/toolchain identity differs is
not a candidate. A current invalid admission or ambiguous current origin
blocks rather than falling back. A confirmed source mismatch in the latest
published candidate makes it ineligible; other remote verification failures
block. A first-build empty official repository must be confirmed by a
successful empty release listing, not inferred from a 404. The existing
incremental build policy handles genuinely missing artifacts when building is
permitted. Peer-bound evidence cannot trigger a speculative build of its
missing exact peer. The planner does not search arbitrary older release tags;
select a historical tag explicitly if the latest release is incompatible.

Ordinary operation is `inventory`, `prepare --no-build`, `verify` using
`python -m tools.native_distribution`. No operator-supplied hashes or receipt
paths are required once the artifacts have been admitted. `--slh-build` and
`--seh-build` explicitly select the ordinary build/cache policy for either
service, including first release or offline builds (both flags bypass official
discovery). These do not force recompilation of valid ordinary cache entries.

`--slh-admission` and `--seh-admission` select an exact validated local receipt
under `runtime/reports`; `--slh-release` and `--seh-release` select a published
Safe Mode tag. Optional corresponding `--slh-release-digest` and
`--seh-release-digest` pins identify the expected official manifest SHA-256.
These options apply to `inventory` and `prepare`; use `--no-build` for a purely
retained/published pair. A failed explicit selection never falls back to a
different artifact or a native build. The old historical-report existence guard
is removed; ordinary releases do not require deleting research evidence.

Each origin uses the same existing prepared directory, manifest and publication
verification path. Ordinary build keys are unchanged. Selected retained or
published keys additionally bind the exact receipt or official manifest digest,
executable digest, source revision, current target fingerprint and toolchain
identity. The existing cache records the origin, and `verify` resolves that
exact cache entry; it does not choose the latest artifact for the same source.
A current ordinary build-cache receipt is itself selectable for either service.
Special retained-qualification schemas must have an explicitly enrolled trusted
validator; the ELF07F adapter is the only special production validator in this
patch. Arbitrary receipt JSON is not admission. Future qualification adapters
can use the same interface without changes to staging or publication.

For published reuse, the existing official GitHub reader verifies the specified
release manifest and downloads only the selected executable and verification
evidence when the local release cache is missing or damaged. The verification
bytes and original source revision are preserved. The historical source commit
must exist locally, its deployment input declarations and discovered service
Git tree inputs must match current committed source, and the current native
input envelope must still be clean and bound to the prepared manifest. This is
not a claim of identical historical checkout bytes, compiler versions or
universal dynamic dependency coverage. Verification rechecks the official remote
manifest against the pinned digest each time; no offline trust in a freely
editable cache manifest is granted. Inventory can retrieve verified official assets into the existing release
cache, but cannot alter receiver activation, admission receipts, build
cache receipts or the prepared pointer, and never provisions or compiles.
Its console output summarizes the selected origins and planned campaigns;
full fingerprints and historical diagnostics remain in the operation report.

A retained qualification may constrain its tested peer's identity. Such a
constraint is checked before preparing the pair and again during verification,
including when recognized retained evidence is reused from an official release.
Mixed origins without a paired qualification claim are not newly pair-certified
by preparation. Native compilation/provisioning, source commits, release
metadata commits, publication and production promotion remain distinct. With
both artifacts explicitly selected from admitted or published origins, there
is no toolchain provisioning; `--no-build`
additionally refuses any missing ordinary campaign. The incumbent certified
local toolchain and current input snapshot remain prerequisites.

The ELF07F + safe-1 SEH procedure in `docs/py2bend/bin06c-retained-slh-admission.md` records the historical admission. For ordinary future releases use the current operator procedure linked above.

### Source publication recovery

`publisher-check` and `publish` use the same existing source-origin verifier.
There is no preliminary manual Git audit. When a required source commit or
observed remote HEAD is unavailable locally, the verifier prints
`BIN03B_GIT_CORRECTIVE_COMMAND` (a fetch of the observed official default
branch) and `BIN03B_RETRY_COMMAND`. Copy the entire corrective command in
PowerShell, then the retry command. A retry of `publish` preserves its reviewed
approval. A fetch may not recover a commit that is absent from the official
history; an unresolved commit still blocks publication.

When a required revision is locally available but unpublished, the verifier
suggests a normal fast-forward push only if the exact required commit can be
pushed and every outgoing commit is a required revision in the reviewed plan.
Every changed path must be within the existing native-source envelope. This
conservative policy intentionally blocks intermediate commits not named by the
plan, even when they might be related. A later local branch tip, unrelated
worktree changes, merges, divergent history and changes outside the enrolled
scope are not automatically published. The suggested command checks the origin
URLs, observed default branch and HEAD again immediately before pushing the
exact commit refspec. It never requests force or changes the checked-out branch.
Ordinary Git fast-forward enforcement still applies; publication preflight
rechecks source provenance after recovery. If no safe recovery is established,
the failure identifies the blocker rather than issuing a speculative push.

These are operator commands, not automatically executed Git writes. No change
to the executable preparation manifest, release approval, metadata staging or
receiver protocol is involved.

### Automatic sequence and preflight approval (BIN06F2)

The ordinary CLI does not require manually transferring a sequence or digest:

```powershell
python -m tools.revision_official_binaries stage-prepared --admit-scoped-testing
# Execute the generated metadata commit/push command.
# Return to the Main Computer checkout.
python -m tools.revision_official_binaries publisher-check
python -m tools.revision_official_binaries publish
```

Automatic sequence allocation observes the official binary repository's main
branch, release and tag inventory, local metadata directories and tags, and
receiver high-water mark. It refuses if the local metadata checkout does not
include the observed official main, or if a different preparation is already
staged and unpublished. An existing staged pointer for the same preparation
is reused unless a higher sequence exists. Allocation is not a reservation;
incumbent commit, preflight and tag-reservation checks still apply. Explicit
`--sequence` remains available for exceptional operations.

Successful `publisher-check` stores the exact reviewed plan and approval
locally in the existing native-distribution publication report directory.
It performs no remote writes. Plain CLI `publish` is the operator's explicit
authorization to publish that plan, not a request to automatically approve
whatever is currently staged. A failed new preflight invalidates the saved
receipt. Missing, malformed or stale receipts refuse publication. Publication
revalidates the prepared artifacts, staged metadata, commit, remote provenance
and remote release state, retaining the existing interruption journal. A plain
retry can resume the same approved plan without copying a checksum. The
explicit digest option and HTTP/browser explicit approval contract remain
unchanged. A preflight run before this patch must be repeated once to save the
new receipt. Scope acknowledgement, manual mode and production-promotion
boundaries remain unchanged.

### Draft creation reconciliation (BIN06F3)

A successful draft creation response supplies a release ID. Retain the ID in
 the existing publication journal before the next remote inspection. If the
 authenticated list does not yet show the reviewed tag, query the exact release
 ID and verify its tag, publication marker, and reserved metadata commit. A
 different ID or marker is a conflict; never overwrite, retag, or delete.

`publisher-check` reports remote release state, reserved tag presence, and
 asset count. A previous `CREATE_DRAFT` operation with an uncertain outcome
 must be reconciled before another draft creation is permitted. Older journals
 may lack a release ID: in that case the authenticated list must expose the
 matching reviewed draft. If it does not, refuse with
 `BINARY_PUBLICATION_DRAFT_UNRESOLVED` and retain the previous journal. Do not
 restage or allocate another sequence to bypass the uncertainty.

Run `publisher-check` and, only after successful reconciliation, `publish`.
 Both commands manage release IDs and approval identities internally.
 Simulated remote and local Git regression coverage does not prove live
 GitHub draft visibility or publication.
