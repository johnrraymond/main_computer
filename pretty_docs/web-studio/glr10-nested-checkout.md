# GLR10 — Independent website checkout in the unified installation

Great Library lives at `runtime/websites/great-library/` in the unified Main Computer checkout. It is an independent Git repository, not a Git submodule or a tracked directory of Main Computer. The existing parent ignore policy must exclude it. Native websites retain Main Computer Git ownership.

The installation-scoped GLR08 binding may point to an independently owned checkout's `great-library-runtime/` package under `runtime/websites/`, subject to Git boundary and ignore checks and the existing runtime contract/source digest validation. Other in-tree package locations remain refused. External absolute package locations remain supported.

The unified workspace controller retains `Backend-Frontend/` as the logical owner in patch archives, resolving it to the nested checkout. Status, export, patch and undo continue to resolve both repositories separately. Existing synchronization behavior is unchanged.

This relocation does not convert the legacy React/Django repository into a Web Studio site manifest, enable the visual editor for it, or change its deployment topology. It does not restart or migrate running deployments. No automatic Git registration, commits, pushes or merges are implied. Stop development processes before relocating; rebuild any generated environments containing old absolute paths if necessary.

An existing manifest-only `great-library` Web Studio registration is preserved byte-for-byte in the nested checkout and retained in the upgrade report backup. The local `site.json` is excluded from the Great Library Git index by `.git/info/exclude`; it is installation state, not source. No other destination content is accepted. The registration does not certify the current deployment or make the React/Django project editable.

GLR09 publishing-plugin work remains halted. GLR08 runtime admission remains authoritative.
