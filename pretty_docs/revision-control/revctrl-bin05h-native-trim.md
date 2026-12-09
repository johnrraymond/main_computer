# BIN0405H — Shared native trim runtime

## Scope and failure evidence

Local candidate a06fa03b170445f5b272328ed7270ddc rebuilt partition 0 and retained 60 worker partitions. Its startup reached `rstrip`, then exited with primitive failure (5081/65536 objects, 1658246/67108864 bytes). The previous extrema fix has been traversed; successful service startup has not yet been established. The old native `rstrip` dispatch only admits bytes with explicit bytes characters. The source-linked regression fails against that old header even with an empty text receiver and `/` argument.

The logged lowered module list, excluding the package initializer, contains 263 zero-argument strip calls, 3 one-argument strip calls and 24 one-argument rstrip calls in the inspected snapshot. The 24 rstrip sites span config, stable_hub, stable_hub_topology, stable_hub_msk, stable_hub_worker_sessions, pinky_reserve_identity and credit_units. Their character arguments are `/`, `=` and `0`. This is a static site inventory, not dynamic coverage of the entire initialization path.

## Correction

Unify the existing `strip`, `strip_chars`, and `rstrip` runtime dispatch. Trim a set of Unicode codepoints for text, or a set of octets for binary. Distinguish Unicode whitespace from ASCII bytes whitespace. Preserve embedded NULs, empty character sets, bytearray type and independent mutable storage. Invalid receiver/character types produce native TypeError. The C runtime additionally implements left-only trim; no Python lowering expansion is included, so this does not claim newly supported source-level lstrip syntax. No application source, lowering, ABI, object-store limit, release metadata or installer changes are made.

The required pre-patch `tools/python3_to_bend2/service_objects.h` SHA-256 is `a70ecb7201ebfed1de308657a397f45e73dc593eea55c3ea13d3f9de704136d6` (BIN0405F). Do not overwrite independent edits. Keep the existing `service_datetime.h` correction.

## Acceptance

Use the existing certified compiler Docker image to run `tests/test_python3_to_bend2_slh_trim.py` and `tests/test_python3_to_bend2_slh_extrema.py`. Expect 7 tests, no skips. Then run `python -u -m tools.native_managed.candidate all` from the repository root. Expect exactly one root partition rebuilt and 60 workers retained; the incumbent receipt reconciliation remains authoritative. Do not use the old candidate to test the new runtime. Preserve historical receipts and artifacts. Do not republish or integrate until live functional acceptance passes. This is a primitive-family correction; further service startup/runtime limitations may remain.
