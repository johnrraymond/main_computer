# REVCTRL-02A3 — Comparative capability disposition

This records design candidates from the preceding comparative survey, not new hands-on verification or automatic MVP expansion. Existing R/P/S parity remains mandatory. Add C IDs without renumbering. Required means incorporate into target requirements; advanced/deferred/delegated means explicit decision before implementation, not silent deletion of legacy functionality.

| ID | Capability / precedent | Disposition | Semantic contract and witness |
|---|---|---|---|
| C01 | Commit graph (GitKraken) | required | I20/G16–17: graph includes all parents, scoped reachability and pagination |
| C02 | Hunk/line selection (Tower) | advanced | I03/G12: exact base+patch, unrelated selected/unselected bytes preserved, binary refused |
| C03 | Named pending change sets (Perforce) | required | I19/G74: persisted base/selection, stale conflict, no automatic commit |
| C04 | Amend, revert, cherry-pick, rebase | advanced | I17/I20/G31–35; distinguish new commit from history rewrite, explicit authorization, conflict recovery |
| C05 | Named checkpoints/tags | required | I18/G23: verify immutable target and separate tag publication |
| C06 | Reflog recovery | advanced | I20/G25: candidate discovery, recover without destructive rewrite |
| C07 | Authorship and history search | required | I12/G16–20: file-scoped query, author/date/path, merge/rename ambiguity explicit |
| C08 | Worktrees/submodules | advanced | I21/G56–60: common-dir lock, nested boundary, no dirty deletion |
| C09 | Native editor history (ONLYOFFICE) | required integration investigation | I12/I13/G66–70: verify saved version, authorized old document content and change artifacts; fallback compare/open only if supported |
| C10 | History across rename | open | stable object ID, authorized path mapping; test rename and delete/recreate, no unproven identity inference |
| C11 | Retention/named preservation (Nextcloud) | open | retention for automatic revisions vs Git reachability; no implicit history rewrite or GC |
| C12 | Large binary content (LFS/annex) | investigate | capability/readiness, content availability and format, no automatic repository conversion |
| C13 | Remote protections/releases (Gitea) | advanced | inspect protections; governed updates, tags/releases separate from push; no bypass |
| C14 | Remote events/webhooks | deferred | authenticated event binding, deduplication, no writes from untrusted webhook |
| C15 | Issues/wiki/CI/pull requests | delegated | navigation/integration to Gitea, not recreate hosting suite; preserve any actual incumbent operation |
| C16 | Local saved versions vs Git history (VS Code, Office) | required | distinguish save, commit, push, snapshot and named checkpoint; native editor fence preserved |

Public documentation references from prior survey (not re-fetched for this local source audit): GitHub Desktop https://docs.github.com/en/desktop ; GitKraken https://help.gitkraken.com/ ; Tower https://www.git-tower.com/help/ ; VS Code https://code.visualstudio.com/docs/sourcecontrol/overview ; ONLYOFFICE https://api.onlyoffice.com/docs/docs-api/ ; Gitea https://docs.gitea.com/ ; Perforce https://help.perforce.com/ ; Nextcloud https://docs.nextcloud.com/ . Product comparison is illustrative; implementation must be justified by actual user requirements, not feature accumulation.

ONLYOFFICE integration investigation: document callbacks and native history APIs are editor-owned. Preserve callback authentication, save fencing and saved receipt. Investigate storing immutable content plus `history` metadata and `changesurl` artifacts, with authorized version retrieval for `onRequestHistory`/`onRequestHistoryData` and `setHistoryData`. Do not promise native change rendering for arbitrary Git commits absent compatible artifact metadata; use editor-supported version opening/comparison fallback. Test document and spreadsheet separately, including failed callback, stale save and restored content. No callback route or existing editor UI changes in this patch.
