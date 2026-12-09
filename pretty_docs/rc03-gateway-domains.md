# RC03 — Gateway domains

Dev/Unleashed share 8875; Debug owns 28875; Safe owns 38875. Each dedicated domain has separate authority, TLS, document-server secrets, Compose project and process lifecycle. Shared infrastructure is not stopped by the dedicated launcher.

Apply the source changes with `python -m tools.rc03_apply --apply` after applying the ZIP with new_patch.py. The transformation refuses conflicting source hunks and preserves concurrent non-overlapping changes. Source backups are under runtime/reports/rc03-source-apply.

Run `python -u -m tools.mcel_gateway_domain_acceptance` (isolated real TLS), `python -m tools.mcel_gateway_domains source-check` (required source assets), then `python -m tools.mcel_gateway_domains migration` (read-only). Do not stop services or apply migration until the inventory is reviewed. Migration --apply requires every old shared lane stopped, primary updated to RC03, and retains primary keys, sessions and previous policy. Debug/Safe refresh uses normal installer. Explicit select-primary --root PATH --apply changes Dev/Unleashed ownership only while stopped.

No live Windows installation or Docker test was possible in the development environment. The export omitted the original hardened OnlyOffice assets; preflight fails closed if they are absent locally. The isolated TLS acceptance uses disposable certificate-pinned clients, not Windows browser trust. No financial operations. Actual uninstall and concurrent Windows operation remain unverified.
