# REVCTRL-N01 — Repository workspace navigation convergence

Baseline: `main_computer_test-20261205-143012.zip`, rebased in N01A against the exact eleven current files in `REVCTRL-N01-current-source.zip`. N01A changes only the guarded codec anchors to preserve Wallet and SLH navigation extensions; all other original N01 edits apply unchanged. Added codec regression covers both extensions, including invalid addresses.

## Authority and scope

A Revision Control address consists of the existing semantic view route and an optional exact, lowercase 32-hex registered project ID (`project`). Both Python destination validation and the shared JS workspace codec admit the same fifteen paths. A project address is a request to observe the registered resource, not authority to execute a Git operation. Neither a filesystem path, operation ID, digest, approval, nor credential is portable. All existing revision backend routes and authorization boundaries are unchanged.

The shared shell's workspace-address registration owns history and retains the mounted child. The standard addressable-view receiver owns local view delivery; its link projection now accepts an optional host workspace-address function. Revision Control uses that function for every real link and commits selected project changes before changing scope. Direct and traversed addresses resolve the registry, including exact lookup when the project is outside the first inventory page. Missing or inaccessible resources cannot silently select another repository. The address admits an asynchronous read-only resolution; previous project data is cleared and the surface is inert during cross-project restoration.

The 04A operational receiver relocation was missing in the supplied export. N01 restores it while preserving subsequent shared-runtime code. The receiver is independent of tab presentation. Generic optional hooks let an addressable workspace supply its link projection, commit function, departure guard, and navigation groups. The shell's existing history acknowledgement protocol and resource coordinator remain authoritative.

Within a repository, Changes refreshes its observed status on return. It retains its selected paths and loaded pages only if the existing observation token still agrees; otherwise it clears the selection and diff. The status token is not a content digest or write authority. A retained highlighted file receives a fresh precise diff. Explicit refresh or a completed execution invalidates the old selection. Every consequential plan is still prepared and authorized by the revision service. Departure is refused while a consequential request is pending or a reviewed plan awaits approval/discard. The user may explicitly discard a reviewed plan. Neither traversal nor reload replays a mutation.

Repository workspaces and management workspaces are separated in the existing semantic navigation rail. All fifteen stable paths remain; History, Remote, and Groups' existing local inspection subtabs are not separately addressable. Code Editor's observed revision-project lookup exposes a real History link with the exact registry ID. The existing shell addressed-open protocol accepts the Code Editor source only with its current resource/departure guard. No extra repository is created, and no intermediate bare Revision Control history entry is created.

## Remaining boundaries

This patch does not add direct revision-group deep links from Document Editor or Spreadsheet Editor. Group/member selection remains presentation-local; a subsequent shared semantic link binding should carry the exact group identity rather than guess a project or use a new router. Global Operations is still the existing project-scoped operation monitor; Remote's Gitea health remains within its existing workspace. No backend changes, legacy retirement, production permission changes, or managed installer changes are included.

Local evidence includes real DOM/semantic runtime tests with an isolated Python revision dispatcher bridge, actual Git repository observations, shared shell handoff with a synthetic source lease, Python/JS codec parity, launcher registry parity, and receiver and Task Manager source contract tests. The full real-origin browser tests are retained; the local Chromium policy reports ERR_BLOCKED_BY_ADMINISTRATOR on loopback HTTP. The supplied export also omits game manifest assets required to collect the broader Code Editor HTTP suite; those files are not fabricated or patched. Windows real-origin refresh, history traversal and existing selected-commit regression remain required. The shell handoff fixture proves shell admission and projection, not actual Code Editor visual behavior. The tested UI is not a complete installed visual acceptance.

## Application

From the repository root:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL_N01A_navigation_rebase.zip"
python -m tools.revision_control_n01_mount --check
python -m tools.revision_control_n01_mount
python -m pytest -q --confcutdir=tests tests/test_revision_control_navigation_n01.py tests/test_revision_control_revctrl03.py tests/test_revision_control_revctrl04a.py tests/test_mcel_workspace_address_authority.py tests/test_mcel_navigation_contract.py --junitxml=runtime/reports/revision-control/REVCTRL-N01A.xml
```

Restart only the development CLI after acceptance. Guarded mount anchors target the submitted current-source archive; if later shared-runtime work has changed the same anchors, preflight refuses. Do not overwrite the newer source or force a mount. Git Tools remains installed until deliberate production activation/retirement.
