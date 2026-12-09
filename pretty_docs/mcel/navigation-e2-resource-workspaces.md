# MCA12H3E2 — Resource workspace convergence (wave 1)

Baseline: main_computer_test-20261203-160141.zip with the accepted MCA12H3 workspace address authority applied. Production modifications are guarded against the exact reconstructed source; no edits to concurrently maintained SLH or Email code. This is an application migration wave, not a universal navigation certification.

## Enrolled addresses and conservation

| Application | Canonical address components | Restore authority | Excluded from URL |
| --- | --- | --- | --- |
| File Explorer | `root`, optional `directory`, `search`, `preview` | Root inventory; observed ancestor directories; search and preview reads | Unsubmitted form text, tree expansion, unpreviewed row selection, handoff IDs, permissions |
| Document Editor | `document` (library-relative path, `new:<32 hex>`, or empty for explicit scratchpad); absent denotes unbound workspace | Library inventory and exact candidate draft/read authority; existing dirty guard | Canvas content, unsaved edits, revision/token, AI instructions and proposals, scroll position (no stable anchor contract yet) |
| Terminal | `session` (existing roster identity); absent denotes initial roster | Authenticated session list; no command execution or session creation by restore | Commands, history contents, credentials, scrollback, process authority |

File Explorer restores directories through the existing gated `enter-directory` intent, never by authorizing a URL-supplied directory directly. Preview is bound to an observed file in the restored listing/search. A missing root or directory is reported, not replaced with an unrelated default. Search controls and current directory display are restored. Document uses the accepted open/create receipt to commit the exact current document identity and reopens without writes. The existing coordinator refuses departure while document content is dirty or a request is pending. Terminal does not create a session on canonical empty-roster startup; New terminal is an explicit action. Legacy isolated noncanonical host tests and Code Editor's embedded terminal keep their prior initialization policy until that application's migration. Existing session selection is local and does not issue commands. Session IDs are not authorization.

The shared shell conserves an already-active non-Task-Manager workspace on launcher reveal; shell URL projection clears all enrolled address fields via the shared codec rather than a hardcoded list. Existing browser history semantics are used, with document and file explorer reconstruction by native-frame replacement and terminal restoration by existing live roster selection.

## Remaining application inventory (source-declared candidates, not certified)

| Application | Candidate address state | Special constraints |
| --- | --- | --- |
| Code Editor | source directory, active source path, document/library tab, component-document selection; independently owned dock/terminal addresses | Preserve dirty buffers and pending Aider/review authority; no replay of writes; reconcile multiple tabs and embedded terminal associations; File Explorer non-spreadsheet handoff must carry exact file identity |
| Calculator | mode, submitted expression and graph bounds | Restore pure computation only; symbolic/model requests must not automatically replay; own embedded helper chat relationship |
| Email | account, folder, message, reader/mail view, search or pagination if supported | No message flag, send, provider connection, credential or compose replay; identity/account scope validation |
| Wallet | wallet-hub/history-hub choice, selected wallet, history filter and record identity | Never replay connect, add, authorization, transfer or retry; preserve network/authority separation |
| Worker | selected network, worker view, observed identity | Hub selection may have persistence/operational consequences; restoration must not authorize employment, connect, enroll or change policies |
| SLH | selected target (local/network/remote-seh), observed identity, controller/peer resource and view | No lifecycle, enrollment, credential, pin or remote authorization replay; coordinate with concurrent cleanup |

Task Manager, OnlyOffice and Chat Console are covered by the earlier accepted address witness. Nonsemantic registry apps are outside this E2 wave. No claims about their migration are made here.

## Acceptance

Apply the guarded installer with `python -m tools.mcel_resource_workspace_convergence_apply --check` and then without `--check`. Run `python -m pytest -q -o addopts= tests/test_mcel_workspace_convergence_resources.py tests/test_mcel_workspace_convergence_resources_http.py tests/test_mcel_resource_activation_http.py`. The real HTTP witness is required on the user's machine: Chromium blocks HTTP navigation in the build environment. The isolated witness substitutes only initial URL and history transport; it uses actual generated hosts, capability requests, codec and runtime. Run `python -m tools.mcel_mount_acceptance` (new floor 169), and rerun the preceding three-app workspace smoke. Existing Document layout glass clipPath assertion failed on both pre-patch and patched baselines, unchanged. Live backend, cross-profile resource persistence and real Document Server certification remain separate.
