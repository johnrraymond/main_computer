# Model Boundary

Start here: [Agent and RAG Overview](agent-rag-overview.md)

The model boundary owns transport and structured-output behavior. It does not own path safety, grounding truth, artifact promotion, approval, or live mutation.

## Shared provider surface

Primary files:

```text
main_computer/models.py
main_computer/providers/base.py
main_computer/providers/ollama.py
main_computer/providers/openai_provider.py
main_computer/providers/hub.py
main_computer/chat_ai_subprocess.py
```

`main_computer/models.py` defines provider-neutral messages and responses. Provider implementations translate those values to Ollama, OpenAI, or Hub transport behavior.

## High-level operations

- **Call model** — Submit messages and return provider-neutral content plus metadata.
- **Call structured model** — Request JSON or another schema-defined payload.
- **Stream model** — Emit content deltas, timing, thinking state, and completion data.
- **Repair output** — Retry malformed JSON or invalid schemas under a bounded budget.
- **Critique output** — Use a separate stage to identify unsupported or unsafe claims.
- **Record call** — Persist provider, model, prompt hashes, timing, tokens, and lineage.
- **Classify failure** — Distinguish transport, timeout, parse, schema, grounding, policy, and task failure.
- **Validate trust claims** — Prevent model statements from becoming deterministic authority.

## Structured-output path

```text
host builds bounded prompt
→ provider call
→ raw response retained
→ JSON extraction
→ schema validation
→ deterministic policy validation
→ bounded repair when allowed
→ explicit terminal status
```

A parseable JSON object may still be unsupported, unsafe, stale, or outside scope.

## Diagnostic harnesses

```text
main_computer/rag_json_repair_smoke.py
main_computer/rag_ollama_stream_patch_smoke.py
main_computer/rag_ollama_stream_route_matrix_smoke.py
main_computer/rag_smoke_test_ollama_streaming.py
tests/test_ollama_provider.py
tests/test_chat_ai_subprocess_streaming.py
```

These exercise malformed JSON repair, Ollama generate/chat routes, streaming behavior, thinking metadata, and subprocess event translation.

## Failure taxonomy

- **Transport failure** — request could not complete.
- **Provider rejection** — provider returned an error.
- **Timeout/cancel** — operation stopped before a complete response.
- **Parse failure** — response could not be decoded.
- **Schema failure** — decoded output violates the expected shape.
- **Grounding failure** — claims do not match exact evidence.
- **Policy failure** — output requests disallowed authority or scope.
- **Task failure** — valid output did not satisfy the requested end state.

Only the last four layers can establish whether a model result is useful for the operation.

## LRA02D–J — External result admission

The Engineering Agent may disclose only explicitly reviewed public source bytes matching a host-owned manifest; an extension or Git tracking alone is not public authorization. Its outbound payload contains the approved source, canonical path, operation, packet ID and bounded response contract. It does not contain local roots, credentials, mission memory or budget. Do not treat this mechanism as secret detection: the operator must verify actual publication and review all disclosed bytes. A source change or manifest change requires renewed authority.

Inbound result fields have no operational authority. The Bastion verifies exact source facts and emits a host-built projection; neither Worker self-attestation nor verified literal source facts establish broader semantic correctness. Raw responses remain in quarantine. No external output is executed or allowed to determine spending. The current isolated component is not a public API or host compromise boundary; trusted deployment and requester binding are still required.

## Provenance

- Source snapshot: `main_computer_test-20260730-145547.zip`
- Evidence status: source-inspected documentation.
- Model-backed verification: not run for documentation generation.
- Authority rule: mounted implementation and focused tests override this guide when they disagree.

## Institutional-agent admission boundary (LRA02A–C)

Worker output and reviewer ballots remain untrusted even after transport success, structural checks or agreement. The existing digest smoke must not use host-generated defaults as Worker evidence or imply authority over settlement. See [Byzantine RAG and Ring 3](byzantine-rag-ring3.md#lra02ac-fail-closed-reference-boundaries). No unverified text or suggestion is eligible for autonomous work admission. The production quarantine, deterministic evidence-verification and knowledge-admission integration remain open; the reference correction is not production Bastion certification.
