# BC02D4 — Intelligence, knowledge and session authority

## Admission and architectural scope

This is a disposable implementation tranche, not a production cutover. Apply after BC02D3. No existing viewport routes, deployed services, credentials, or production data are modified. It extends the BC02D3 adapter and its canonical contract surface. Synthetic bearer tokens and test-owner grants are local to that surface. The new driver delegates all prior cases to BC02D3. The catalog covers all 192 endpoints, and production admission remains false. No new Docker services or model downloads are required.

| Endpoint | Implementation | Acceptance boundary |
|---|---|---|
| E31 | Native `ai.rag.artifacts.extract_json_object`, strict pinned JSON source and schema validation | Only the admitted `{name: Text, count: Int}` schema; not arbitrary document extraction |
| E32 | Atomic corpus membership and version updates in BC02D3's SQLite store | 32 scoped documents, each at most 4096 characters; one logical corpus per principal; no external index service |
| E33 | Native `DeterministicRagRetriever` over a temporary corpus made from immutable authorized versions | Exact case-insensitive literal search, ranked by native lexical scorer; no embeddings |
| E39 | Scoped provenance handles, source digest and transformation receipt validation | Extraction/context outputs only, no arbitrary provenance federation |
| E43 | Native `OllamaProvider.chat`, durable terminal job/output and failed receipt | Default acceptance uses a deterministic loopback NDJSON fixture, not real model weights; explicit installed-model probe is separate |
| E49 | Native `ai.context.pack_evidence`, scoped source admission, character budget and assignment-style redaction | Redaction is not general DLP; evidence is not tool authority; budget is content characters, not tokens or serialized bytes |
| E57 | Native `BackendBrowser.call('start')` | Blank-page-only Chromium contexts, no arbitrary URL navigation |
| E61 | Native JPEG screenshot and durable pinned artifact | Frame is captured at creation or resize; only the admitted static blank document |
| E68 | Native context close; stale identifier rejection | Context closure, not proof of browser process exit until adapter teardown |
| S11 | Read existing session, confirm native context remains available | Same service process, independent HTTP clients |
| S12 | Native viewport resize and optimistic version rejection | Blank-page-only, explicit dimensions |

The catalog's `LIVE_PASS` label denotes BC02C's isolated execution mode. E43 is specifically labelled `NATIVE_TRANSPORT_FIXTURE_NOT_MODEL_WEIGHTS`. It is not evidence of actual model inference until the independent installed-model probe succeeds. The browser scenarios require Playwright and a usable Chromium; dependency absence produces a blocked result. The browser binding does not provide OS-level network isolation or arbitrary origin policy, and does not expose navigation, DOM mutation, arbitrary evaluation, downloads or authentication. Browser process-level resources are closed during adapter teardown. The generic fixture `Limits` envelope is not equivalent to enforced CPU/RAM limits. Browser and inference resource enforcement remains outstanding.

## Acceptance commands (repository root)

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_backend_completeness_bc02b.py `
    tests/test_backend_completeness_bc02c.py `
    tests/test_backend_completeness_bc02d.py `
    tests/test_backend_completeness_bc02d2.py `
    tests/test_backend_completeness_bc02d3.py `
    tests/test_backend_completeness_bc02d4.py `
    --junitxml=runtime/reports/backend-discovery/BC02D4-unit.xml
python -u -m tools.backend_completeness_bc02d4 qualify --admit-disposable
```

Expected if prior and new dependencies are present: 44 defined bindings, 43 isolated accepted (including one deterministic model transport fixture), 145 blocked mandatory contracts, four deferred conditional contracts, zero production bindings. `catalog.json` and scenario evidence are retained under `runtime/reports/backend-discovery/BC02D4`. Browser dependency absence may reduce the passing count; qualification does not turn a blocked case into a pass. New unit tests that require Chromium skip on explicit dependency block.

Optional separately admitted actual local inference through E43:

```powershell
python -u -m tools.backend_completeness_bc02d4 probe-model --model "gemma4:26b-a4b-it-q4_K_M" --admit-disposable
```

This contacts only the trusted operator's installed Ollama at 127.0.0.1:11434 (no pull, fallback, remote endpoint or production profile change). It may load the installed model and consume local GPU/RAM. The harness reads its tag digest before and after the request; the fixed prompt is `Reply with the number 42.` The native provider streams its response, and the actual E43 job, pinned output, and receipt are checked. `MODEL_TRANSPORT_PASS` means streaming and identity consistency, not general answer quality; `answer_matches_42` is a separately reported observation. The model digest is a server-reported tag manifest identity, not independent attestation of every loaded weight. The probe uses an extended HTTP client timeout, but the native provider's timeout is a socket timeout, not a hard OS resource budget. Report `model-probe.json` contains hashes and bounded metadata rather than raw generation. The local fixture qualification uses no real model by default. The probe is not required for the regular deterministic acceptance and does not change the production admission status.

## What remains

- E29 external search, E34 semantic search, E35–E37 graph, E40 source watches, E41 general reconstruction: reconcile actual provider, version and access semantics; no synthetic vector results.
- E42 model readiness, E44 remote paid inference, E45 embeddings, E46 routing, E47 structured generation, E48 authorized effectful tool invocation, E50–E55 agent orchestration, E56 configuration mutation: preserve existing authorities and their actual receipts. E56's provisional ConfigAction enum does not express activation/reset. S14 and P32 remain bound; no new production profile authority is introduced. Read-only calculator execution is not equivalent to E48's increment effect experiment.
- E58–E60, E62–E67: browser navigation with origin/subresource policy, actual DOM and script operations, file transfer, authentication and stream lifecycle require native authority extensions. E65 remains conditional. Browser handles do not survive service replacement. Replayed creation/resize after service replacement refuses if the native context is absent. Physical browser side effects and database commit are not a distributed atomic transaction; crash reconciliation and external resource ownership remain unqualified.
- E43 is synchronous in the isolated request. Durable terminal records are committed in a SQLite transaction; this does not establish independent long-running model scheduling or exact-once computation after process loss. The model transport fixture tests incomplete terminal streams, not actual model quality. No automatic fallback.
- Index membership, provenance and terminal inference records use the BC02D3 disposable store. They are not bindings to the production RAG index, production identity, FoundationDB, or existing production conversation store. The trusted fixture owner provisions immutable source/schema/model references, rather than admitting arbitrary paths or models from an HTTP request.

Production mounting, resource enforcement, actual principal authorization and shared authority reconciliation remain mandatory. Continue BC02D5 construction/simulation while tracking these specific outstanding requirements; do not count model fixture or blank-page browser acceptance as production readiness.
