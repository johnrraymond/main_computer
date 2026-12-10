# WS09F3 — Explicit line-ending restoration

## Observed failure

Hosted WS09F2 progressed beyond installation authorization and inventory limits to `UNSUPPORTED_CONTENT_CONVERSION`. The operator's read-only diagnostic identified `runtime/websites/hub-site/blog/index.html` at historical revision `f65ef80b38be60b6cc18cf8433fcfe55827d086e`. Its effective attributes were `text=set`, `eol=lf`; the index and working tree both reported LF. Filter, working-tree-encoding, ident, and crlf were unspecified. System Git configuration reported `core.autocrlf=true`; the revision service intentionally excludes system/global configuration.

## Correction

Only digest-bound website restoration in a protected installation admits explicit `text` with `eol=lf` or `eol=crlf`, provided all other conversion attributes are inactive. Canonical LF text blobs are rendered deterministically as destination working-tree bytes; HEAD cleanliness, candidate size and hash, backup, execution, and recovery use those working-tree bytes. Historical blob identity remains separately recorded. No external filter or Git checkout is invoked. Ambiguous or noncanonical conversion inputs (including `text=auto`, embedded CR or NUL in normalized text) fail closed. The existing local automatic-conversion prohibition remains unchanged; this is not general Git conversion support. System/global Git settings are not imported or modified.

The effective explicit line-ending policy is bound to the plan and reobserved before mutation and recovery. Installation protection, index/HEAD preservation, dirty-file and path guards, and the WS09F2 inventory budgets are retained. Other revision operations are unchanged.

## Acceptance

Eight targeted tests cover LF and CRLF working restoration with real Git blobs, unrelated file and index preservation, four disallowed conversions, dirty destination and ambiguous policy refusal, and changed attributes after approval. Combined regression with WS09F2, WS09E1, WS07, REVCTRL02B3, and production protection tests: 57 passed, 1 skipped (opt-in live scoped navigation). Hosted WS09F remains pending; no production website has been restored by this patch's tests.
