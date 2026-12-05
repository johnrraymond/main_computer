# Code Editor repository workspace completion

MCA12H3E2-CE2 builds on the accepted repository foundation. The canonical
address is `/applications/code-editor?repo=<relative-root>&file=<relative-file>`.
A missing file parameter resumes the remembered active file; an explicitly empty
file parameter restores the tabs without selecting one. Each repository owns
its own open filenames, order, selected file, expanded directories, editor
positions and retained Terminal address. Embedded addresses do not appear in
the parent URL.

## Ownership and authority

- The directory chooser browses authorized directories below the configured
  workspace; remembered roots are re-resolved before use. An arbitrary folder
  can be opened without Git. A File Explorer file handoff resolves the nearest
  enclosing Git root within the configured workspace, or the configured root
  if none exists. Folder handoffs select the exact authorized folder. The
  shell commits the complete address without an intermediate bare app entry.
- File names and view metadata are profile-local storage, scoped by canonical
  repository identity. They do not grant access. Restore uses the existing
  directory listing and source-read capabilities.
- Recovery drafts store plaintext source and baseline in browser local storage,
  not on the server. A fresh source read must match the baseline before edits
  can be saved. External changes or a read-only source preserve the draft as a
  conflict; no automatic overwrite. Explicit discard removes recovery data.
  Storage failure is surfaced; leaving with unsaved drafts requires successful
  persistence and confirmation. Recovery is not a backup, does not survive
  clearing browser data, and is not a cross-device feature. Sequential stale
  browser writes are refused; the storage check is not atomic cross-tab locking.
- Monaco models include repository identity; cursor and scroll positions are
  stored per file. Directory expansion is re-observed on restoration.
- Terminal restores an existing scoped session only; it never creates sessions,
  reruns commands or republishes retained associations on restore.
- The Revision Control button performs a read-only exact-directory lookup in
  `/api/revision/projects`. It does not register a project, commit, push or
  infer authority. Revision Control's new application UI is not present in the
  source export; a UI deep-link contract remains outstanding.

## Acceptance

Run `python -m pytest -q -s -o addopts= tests/test_mcel_code_editor_workspace_completion.py`
for the focused storage, source route, native host, shell and embedding witnesses.
The separate `tests/test_mcel_code_editor_workspace_completion_http.py` exercises
shell + Explorer + editor across normal HTTP navigation using disposable fixtures.
Neither test suite requires live source mutations or terminal commands.

The patch retains compatibility entry points used by unpromoted fixtures and
incumbent callers; do not interpret this as physical retirement of all legacy
editor APIs. Live Monaco, provider/Aider, Windows terminal and installed-product
acceptance are separate. Split geometry is not persisted by this wave.
