# BIN0405J — Native HTTP header alias dispatch

## Evidence

BIN0405I candidate `3b93ba172c9b4c639729b68f2a3ee2a2` rebuilt partition zero, retained 60 workers and linked. Its verified ELF SHA-256 is `ad310807b4e8b52ece31972d5f53e2c4a67e9c3cd4b1a8181a9ef1e288e3433b`. The managed FoundationDB transaction passed. The first health request failed at `items`, dispatch stage, with `argc=1 arg0=5998:OBJECT:1`. The preceding frame trace records `put:headers` and `get:headers` with the same object identity. This is consistent with `StableHubHandler.parse_request()` invoking `validate_http_headers(self.headers, policy)` in `hub_resource_limits.py`. Readiness was not certified.

The compiler-generated `_Py3HTTPHeaders` class stores the ordered header rows. The HTTP source adapters rewrite explicit `self.headers.items/get/get_all` expressions to private native method names, but a helper receiving the same object as a parameter emits generic `items`, `get` and (with the URL domain admitted) `url_get_all`. Generic dictionary primitives cannot handle that object. The outbound URL dispatcher also reserves the latter command. The linked fixture with an external helper reproduces these emitted operation names and the synthetic class tag.

## Correction

Add receiver-specific shared runtime dispatch for the generated `._Py3HTTPHeaders` class-tag suffix. Validate the row list and string pair structure. Match the existing generated `_native_items` implementation by returning a fresh list with the same immutable tuples. Reuse `so_http_headers` for first-match and all-match lookup, preserving case-insensitive matching, ordering, duplicate rows and caller fallback values. Accept both emitted `url_get_all` and `get_all` operation spellings at the runtime boundary; no claim that every Python call form is lowered in every compiler profile. Dispatch before the outbound URL adapter so inbound headers are not refused there. Other object types, ordinary dictionaries, and outbound HTTP behavior retain existing dispatch. No conversion to dictionaries, no bypass of HTTP admission checks, no change to application or lowering source, no object capacity increase. This is a targeted compatibility extension for compiler-generated HTTP wrappers, not general Python method resolution.

## Baseline

- `tools/python3_to_bend2/service_objects.h` (BIN0405I): `326495afb3e20a3728f49b4a868cbc8324294aff97d4a52bebb6605062c831c7`
- `tools/python3_to_bend2/service_http.h`: `76df4a8fb89bd61a693b3a756e5fa5ef8f8fc341bf617e06010d7e0c6a918705`

## Validation and continuation

Local selected tests: 3 passed, 6 deselected. Native C differential against Python email.message.Message, linked helper emission, and existing real loopback HTTP wire test. Negative controls include invalid row structure and unrelated object refusal. Verify actual managed candidate independently; expected partition zero rebuild and 60 reused workers, not yet executed for this patch. No publication, production promotion, installer changes, or SEH rebuild. Full startup and functional acceptance remain pending.
