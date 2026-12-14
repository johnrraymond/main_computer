# REVCTRL-INT02A / ANTIGIT06 — preservation intent from repository topology

A Git status record identifies an untracked path, not whether the path belongs in the project. The shared Revision Control advisor now obtains the tracked path set from the current index (one read-only `ls-files --cached -z` query) and infers preservation candidates from directory ancestry. The repository root is deliberately not counted as a tracked directory for this inference. Directory boundaries use exact Git path bytes, not textual prefix matches.

- A file directly within a directory containing tracked files is a likely inclusion candidate. Matching tracked file types and changed tracked neighbors add supporting evidence.
- A new subtree within an established tracked directory is also an inclusion candidate, but has weaker structural evidence than an established immediate parent.
- Root-level untracked files and entirely untracked top-level directories are shelf candidates by default. A valid new root-level project file or an entirely new project component may need an operator override.
- Sensitive-looking filenames take precedence and are private preservation review candidates; generated/transient names are shelf or exclusion review candidates, including within tracked directories. These are filename heuristics, not a secret scanner or proof that a file is generated.

The advisory result retains all individual paths, evidence, classifications, and recommendations and adds grouped counts and samples. Bare AntiGit presents groups by likely action; `antigit --verbose` exposes individual recommendations and `antigit --json` exposes the full structured result. The existing Revision Control advice API returns the same result. The GUI has not been modified. No new approval, execution, or preservation mechanism is introduced. No repository clone, content scan, staging, stash, deletion, remote contact, or ignore-file update occurs. Decisions are advisory; review exact selections before authorizing a subsequent operation. Observations are not atomic and ignored content is not enumerated.

Tests qualify the algorithm on small artificial repositories and compare the shared API and CLI results while verifying byte-level source preservation. The index is the evidence authority; a status listing of modified files alone cannot establish the complete tracked directory topology.
