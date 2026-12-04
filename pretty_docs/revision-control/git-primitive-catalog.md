# REVCTRL-02A3 — Internal execution primitive catalog

Names are proposed typed module methods, not shell commands or public endpoints. Each accepts validated server-resolved repository/worktree, typed refs/paths, and necessary authorization/lock context; returns structured result, evidence and normalized failure. Git argument arrays are constructed internally, never concatenated from user commands. Use safe literal path handling, controlled environment, no uncontrolled hooks/config/executable/credential input. Preserve established project security hooks; do not bypass them to make tests pass.

| IDs | Module family and primitives | Unit/differential witnesses |
|---|---|---|
| G01–G05 | boundary.resolve; repository.probe; repository.init; identity.read; identity.set_local | parent/nested/worktree/broken/unborn; initialize only authorized root; config change only local |
| G06–G10 | state.read_refs; state.read_index; state.read_worktree; changes.diff; selection.resolve | exact OIDs, stages, raw bytes/digests, rename/deletion/binary/untracked, literal paths |
| G11–G15 | index.stage_paths; index.stage_patch; index.untrack; index.unstage; commit.create | selected staged content verified, unrelated state preserved or safe refusal, hook failures, exact tree/parents |
| G16–G20 | history.walk; history.read_commit; history.read_blob; history.compare; history.search | scope filter, merge parents, historical rename limitations, binary digest, bounded result |
| G21–G25 | refs.create_branch; refs.switch; refs.create_tag; refs.delete; refs.reflog | expected old ref, worktree occupancy, explicit destructive permission, recovery evidence |
| G26–G30 | recovery.capture; recovery.verify; recovery.restore; shelf.create; shelf.apply | staged/unstaged/untracked distinctions, checksum, partial failure, conflict and safe refusal |
| G31–G35 | integration.merge; integration.cherry_pick; integration.rebase; integration.abort; integration.revert | explicit base/ref, conflicts retained, abort scoped, no history rewrite unless approved |
| G36–G40 | remote.read; remote.set; remote.fetch; remote.push; remote.compare_refs | redaction, expected destination/ref and outgoing reachability, reject non-fast-forward by default, unknown remote outcomes reconcile |
| G41–G45 | gitea.status; gitea.provision; gitea.lifecycle; gitea.mirror; gitea.inspect_protection | established daemon, disposable namespace, credentials redacted, failure and cleanup |
| G46–G50 | patch.inspect; patch.preview; patch.apply; archive.plan; archive.execute | existing patch format, manifest/digest, strict-root, archive branch preservation, no unrelated mutations |
| G51–G55 | exclusions.read; exclusions.write; security.scan; security.verify; security.configure | exact lines, policy version, no raw secrets, unavailable is not clean |
| G56–G60 | worktree.list; worktree.add; worktree.remove; submodule.inspect; submodule.update | shared common-dir locking, no deletion of dirty work, external network explicit |
| G61–G65 | artifact.persist; artifact.read; operation.journal; lock.acquire; lock.release | crash durability, bounded reads, lock contention and canonical identity, recovery |
| G66–G70 | editor.saved_receipt; editor.read_version; editor.materialize; editor.compare_adapter; editor.history_metadata | native editor fences, immutable blob and format, safe restoration, ONLYOFFICE historical change artifact fidelity |
| G71–G75 | registry.read; registry.write; policy.evaluate; changeset.persist; remote.read_release_metadata | versioned state, explicit scopes, no implicit scans, no unattended MC commits |

Ranges denote consecutive IDs in listed order, not a count of existing implementation. Advanced methods are design candidates, not all MVP. Generic console/shim operations from R10 require explicit disposition and separate governed Terminal/advanced execution; raw user Git command is never an ordinary intent. Reuse independent modules only after verifying no dependency on GitToolsService or legacy panel orchestration. Every primitive has direct disposable-fixture tests before semantic composition; use independent Git inspection as oracle and compare untouched paths/refs/config. Gitea tests must use an existing disposable target, not start production infrastructure implicitly.
