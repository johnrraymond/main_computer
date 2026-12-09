# MCEL live Chrome apply/unapply contract

Each chrome registers one mount-local cleanup routine before applying its treatment. The Unified Presentation Controller calls the outgoing chrome's `unapply(root)` before invoking the incoming chrome. Only an explicit `status: "unapplied"` permits the transition. Failed disposals remain retryable; a failed outgoing cleanup forbids incoming application. Failed incoming mounts roll back their own resources. Direct apply callers enforce the same cleanup gate. The compatibility `clear(root)` delegates to `unapply` and throws on failure.

TNG and Vulcan own their private cleanup implementations: stylesheets, markers, CSS variables and priorities, decoration, observers, listeners, animation resources and material state. Shared document resources are reference counted. Unapplication restores prior application markers and does not restructure the application. Detached HTML composition is outside this live lifecycle. Worker compatibility styling is a separate issue. Reload the browser after updating the scripts.

Run `python -m pytest -q tests/test_mcel_chrome_unapply_contract.py` for isolated lifecycle acceptance.
