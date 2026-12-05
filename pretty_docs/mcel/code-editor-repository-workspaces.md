# Code Editor — repository workspace authority (MCA12H3E2-CE)

A repository is an existing canonical directory under the configured Main Computer workspace, not necessarily a Git worktree. `.` denotes that workspace. The authoritative resolver refuses noncanonical aliases and paths escaping the configured root. Scope identity is derived from the canonical configured workspace and canonical repository path; it conveys no authorization. The root chooser accepts a relative directory address. The backend resolves every scoped request, and the browser port checks returned repository evidence.

## Workspace ownership

- Browser address: `/applications/code-editor?repo=apps%2Fdemo&file=src%2Fmain.js`; `file=` explicitly means no active document. A repository-only address restores the remembered active document. The explicit file takes precedence over remembered active state.
- Local storage: `mcel.code-editor.workspace.v1:<scope>` contains ordered relative open filenames, active filename and the embedded terminal address. No file contents, credentials, or mount leases are stored. Restore re-observes directories and files using the repository-bound port; missing files are not substituted. Local storage is browser-origin/profile-local, not cross-device synchronization.
- Open document buffers: the mounted repository owns the models and drafts. Switching roots or traversing away is refused while a dirty/conflicted tab or a pending operation is present. Source content is not silently discarded or persisted into localStorage. Reload/crash recovery of dirty source is not certified; the browser's beforeunload warning is best effort.
- Embedded Terminal: sessions created from Code Editor are tagged with the repository owner and start at its root. The owner retains a portable terminal session address, not a live lease. No terminal creation or command replay on restoration. Standalone Terminal remains a global roster. This is workspace separation, not a terminal sandbox: explicit commands can change the working directory.
- Aider: active context, archives and activities scoped to the resolved root. The legacy unscoped API is kept for incumbent consumers. Existing global sessions/archives are not silently reassigned to a repository.
- Source writes and reviewed transactions retain exact hash verification, explicit approval and receipt validation. The server's installed new_patch.py is the dry-run verifier even when the selected directory has no new_patch.py.

## Acceptance and remaining work

Run tests/test_mcel_code_editor_repository.py and tests/test_mcel_code_editor_repository_http.py. These use disposable roots, fake Monaco and disposable terminal/Aider IO; the save and reviewed transaction tests use real filesystem writes in temporary directories. The HTTP witness exercises the actual shell and real browser localStorage. The preexisting regression gate is not rerun at each incremental wave.

This wave does not replace the File Explorer open-with handoff (still its incumbent generic Code Editor launch), implement the new Revision Control app, add a graphical directory chooser, persist cursor/scroll/split geometry, or implement durable draft recovery. These remain explicit follow-up work, not implicit certification. Live Windows Monaco, PowerShell, and Aider provider behavior require separate verification.
