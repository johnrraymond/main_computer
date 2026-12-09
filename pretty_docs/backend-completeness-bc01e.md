# BC01E — Complete approved-scope backend catalog

## Scope

The approved registry contains 75 technology candidates (68 approved additions and seven retained baseline mechanisms) and W01–W80. The catalog is complete with respect to that registry, not an exhaustive survey of all possible software or evidence of architectural completeness. Keep all discovered Coolify incumbents as incumbent finalists. Do not infer production admission from a candidate's registration or local PASS evidence.

The BC01C/BC01D source and reports remain authoritative for executable experiments. The coordinator adds 48 proposed candidate-specific qualification contracts; 27 existing candidate probes are executable. There are seven composition contracts; COMP01 and COMP02 are executable. The remaining composition contracts are proposed, not implemented. No new images or deployments are required to generate the catalog.

Each proposed contract specifies a logical fixture, mechanism type and observable acceptance assertions. Dependencies and exact versions remain unresolved until implementation. Security, licensing, production deployment and managed bake-in certification remain independent gates. The Gofer, FoundationDB and Directus baseline contracts do not invalidate prior acceptance from other campaigns; prior evidence needs an explicit linkage before it is represented in this catalog.

## Commands

From the main_computer root:

```
python -m tools.backend_completeness_bc01e catalog
python -m tools.backend_completeness_bc01e list
```

Catalog reports are written to `runtime/reports/backend-discovery/BC01E/<run>/catalog.json`. The catalog distinguishes latest recorded outcomes, historical PASS evidence, partial or older check coverage, ready probes and unimplemented probes. A later FAIL never disappears behind an older PASS. A latest PASS matching all currently named check IDs is not an attestation that the test source, image, deployment or security configuration is unchanged; use explicit repeat certification after changes.

To run remaining executable probes whose latest observation does not pass all named checks:

```
python -u -m tools.backend_completeness_bc01e sweep
```

`--all` repeats all implemented probes. `--candidate ray` selects only Ray. `--pull` permits missing-image downloads and required SDK fixture builds. The coordinator never invokes an unimplemented probe and reports incomplete scope as `INCOMPLETE` with nonzero exit status. For a successful run of a single implemented candidate, use explicit `--candidate` selection. No requirement to rerun previous successful tests to generate the catalog.

```
python -u -m tools.backend_completeness_bc01e compose --all
```

This repeats implemented compositions; unimplemented compositions remain in the sweep report as such. Canonical BC01C/BC01D run reports are retained and referenced from BC01E sweep reports. Resource guards default to 20 GiB free on host and daemon filesystem and 4 GiB of distinct image footprint per case. These are free-space checks, not reservations. The older C runner is guarded before execution; the existing D runner retains its own guards. Docker image cleanup is never automatic. No Coolify writes or production promotion are performed. Managed bake-in requirements are cataloged but not implemented by this patch.

## Acceptance

Run the existing BC01 through BC01D2 tests plus `tests/test_backend_completeness_bc01e.py`. Catalog-only generation is read-only with respect to existing backend services; it writes only its new report. Unit verification exercises fixtures and mocked dispatch; live Docker dispatch remains subject to operator execution.
