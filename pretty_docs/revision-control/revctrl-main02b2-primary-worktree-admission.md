# REVCTRL-MAIN02B2 — Primary checkout with linked worktrees

The primary repository's ordinary `.git/worktrees` administration directory is not a separate common directory or an alternate object store. The primary checkout may publish an explicitly approved revision even when it owns linked worktrees. The publication scratch repository does not follow the linked worktrees' `gitdir` pointer files or select their branches, indexes or working files.

The existing direct-metadata, symlink/reparse-point, metadata budget, shallow-history and alternate-store checks remain in force. Selecting a linked checkout with a `.git` pointer file remains unsupported. This change applies to the shared remote transport; it does not enable destructive branch or checkout operations previously restricted for worktree-owning repositories.

The canonical Revision Control API returns specific reasons for the remaining unsupported metadata conditions. The MAIN02B1 acceptance runner records those bounded reasons without copying arbitrary server error text.

Acceptance: `python -m pytest -q --confcutdir=tests tests/test_revision_control_main02b2.py tests/test_revision_control_main02b1.py tests/test_revision_control_main02b.py tests/test_revision_control_main02a.py`.

After restart, run `python -m tools.revision_main02b_live_acceptance --confirm-lock-cycle`. This exercises planning only, restores the original lock state and does not commit or push. Actual production publication requires explicit approval in Revision Control.
