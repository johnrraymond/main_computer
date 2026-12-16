"""Local NanoJev/CLEF structured-solution provider.

This module intentionally has no Hub transport, worker, or settlement integration.
CLEF is not a conversational model; preserve its typed result and checkpoint
metadata without translating arbitrary chat prompts into CLEF questions.
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from main_computer.models import ChatMessage, ChatResponse
from main_computer.providers.base import LLMProvider

CLEF_EVALUATE = "nanojev.clef.evaluate.v1"
CLEF_PAIRWISE = "nanojev.clef.pairwise-batch.v1"
CLEF_CAPABILITIES = (CLEF_EVALUATE, CLEF_PAIRWISE)
CLEF_MODEL = "nanojev-clef"
HE_AFFINE_MODEL = "nanojev-he-affine"
HE_AFFINE_ENCRYPTED = "nanojev.he-affine.encrypted.v1"
HE_AFFINE_SHA = "3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e"
HE_AFFINE_RELEASE = "njhe10j2-affine-20261215"
HE_AFFINE_REPO = "johnrraymond/NanoJev-HE-Affine"
HE_AFFINE_RESIDUAL_MODEL = "nanojev-he-affine-residual"
HE_AFFINE_RESIDUAL_SHA = "fe575fbb9b864c5239d831155ac01950af3a4726dfca340249873356974062e1"
HE_AFFINE_RESIDUAL_RELEASE = "njhe12a-gameplay-residual-20261216"
HE_AFFINE_RESIDUAL_REPO = "johnrraymond/NanoJev-HE-Affine-Residual"
HE_AFFINE_RELEASES = {
    HE_AFFINE_MODEL: (HE_AFFINE_REPO, HE_AFFINE_SHA, HE_AFFINE_RELEASE),
    HE_AFFINE_RESIDUAL_MODEL: (HE_AFFINE_RESIDUAL_REPO, HE_AFFINE_RESIDUAL_SHA, HE_AFFINE_RESIDUAL_RELEASE),
}
CLEF_BASE_URL = "http://127.0.0.1:9765"
MODEL_CATALOG_SCHEMA = "nanojev.model-catalog.v1"
INFERENCE_REQUEST_SCHEMA = "nanojev.inference-request.v1"
INFERENCE_RESULT_SCHEMA = "nanojev.inference-result.v1"


class NanoJevProviderError(RuntimeError):
    """CLEF service failed or its response violated the local provider contract."""


class NanoJevClefProvider(LLMProvider):
    name = "nanojev"
    capabilities = CLEF_CAPABILITIES

    def __init__(self, *, model: str = CLEF_MODEL, base_url: str = CLEF_BASE_URL,
                 timeout_s: float = 600.0) -> None:
        if not isinstance(model, str) or not model.strip() or model != model.strip():
            raise NanoJevProviderError("NanoJev requires an explicit canonical model name")
        self.model = model
        if self.model != CLEF_MODEL:
            raise NanoJevProviderError(f"Unsupported CLEF model: {self.model!r}")
        self.base_url = str(base_url).rstrip("/")
        self.timeout_s = float(timeout_s)
        parsed = urlparse(self.base_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or
                parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path):
            raise NanoJevProviderError("CLEF base URL must be an http(s) origin without credentials or path")
        if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise NanoJevProviderError("Remote CLEF service requires HTTPS")
        if not 0 < self.timeout_s < float("inf"):
            raise NanoJevProviderError("CLEF timeout must be finite and positive")

    def _json(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8") if payload is not None else None
        request = Request(
            self.base_url + path, data=body, method="POST" if body is not None else "GET",
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                # Prevent accidental unbounded reads from an incorrectly configured endpoint.
                raw = response.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024:
                    raise NanoJevProviderError("CLEF response exceeds 16 MiB")
                data = json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read(1000).decode("utf-8", errors="replace")
            raise NanoJevProviderError(f"CLEF {path} HTTP {exc.code}: {detail}") from exc
        except (URLError, OSError, ValueError) as exc:
            raise NanoJevProviderError(f"CLEF {path} transport/JSON failure: {exc}") from exc
        if not isinstance(data, dict) or data.get("ok") is False:
            raise NanoJevProviderError(f"CLEF {path} returned a failure or non-object response")
        return data

    def health(self) -> dict[str, Any]:
        health = self._json("/api/health")
        if (health.get("ready") is not True or
                health.get("model_family") != CLEF_MODEL or
                health.get("model_loaded_once") is not True):
            raise NanoJevProviderError("CLEF service is not ready with a loaded nanojev-clef checkpoint")
        return health

    def discover_models(self) -> dict[str, Any]:
        """Query the running shared backend, not a hardcoded model list.

        Exact checkpoint identity is required before advertising a model or
        accepting a job. An unready/missing model never becomes capacity.
        """
        catalog = self._json("/api/models")
        if catalog.get("schema") != MODEL_CATALOG_SCHEMA or catalog.get("ready") is not True:
            raise NanoJevProviderError("NanoJev returned an unready/invalid model catalog")
        rows = catalog.get("models")
        if not isinstance(rows, list) or not rows:
            raise NanoJevProviderError("NanoJev has no loaded models")
        by_id = {}
        for item in rows:
            if not isinstance(item, dict):
                raise NanoJevProviderError("NanoJev model catalog contains invalid model entries")
            name = item.get("id")
            operations = item.get("operations")
            checkpoint = item.get("checkpoint")
            if (not isinstance(name, str) or not name or name in by_id
                    or item.get("ready") is not True
                    or not isinstance(operations, list) or not operations
                    or len(operations) != len(set(str(op) for op in operations))
                    or not all(isinstance(op, str) and op for op in operations)
                    or not isinstance(checkpoint, dict)):
                raise NanoJevProviderError("NanoJev model catalog is malformed")
            sha = checkpoint.get("release_manifest_sha256")
            if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdefABCDEF" for c in sha):
                raise NanoJevProviderError("NanoJev model catalog lacks checkpoint identity")
            by_id[name] = item
        selected = by_id.get(self.model)
        if selected is None:
            raise NanoJevProviderError(f"Selected model {self.model!r} is not loaded")
        if self.model == CLEF_MODEL and not set(CLEF_CAPABILITIES).issubset(selected["operations"]):
            raise NanoJevProviderError("Loaded CLEF model does not expose its required operations")
        return catalog

    def advertised_market(self) -> dict[str, Any]:
        catalog = self.discover_models()
        selected = next(row for row in catalog["models"] if row["id"] == self.model)
        return {"models": [self.model], "capabilities": list(selected["operations"]),
                "checkpoint_sha256": selected["checkpoint"]["release_manifest_sha256"]}

    def chat(self, messages: Sequence[ChatMessage]) -> ChatResponse:
        raise NanoJevProviderError(
            "NanoJev/CLEF is a structured solution provider, not chat.completions. "
            "Use the structured solve API with kind nanojev.clef.evaluate.v1 or "
            "nanojev.clef.pairwise-batch.v1."
        )

    @staticmethod
    def _result_model(result: dict[str, Any]) -> dict[str, Any]:
        model = result.get("model")
        if not isinstance(model, dict) or model.get("family") != CLEF_MODEL:
            raise NanoJevProviderError("CLEF result did not identify the nanojev-clef model family")
        sha = model.get("release_manifest_sha256")
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdefABCDEF" for c in sha):
            raise NanoJevProviderError("CLEF result lacks a valid checkpoint manifest SHA256")
        if not str(model.get("release_name") or "").strip():
            raise NanoJevProviderError("CLEF result lacks a checkpoint release name")
        return model

    @staticmethod
    def _validate_evaluate(payload: dict[str, Any], result: dict[str, Any]) -> None:
        rows = payload.get("states")
        outputs = result.get("states")
        if not isinstance(rows, list) or not rows or not isinstance(outputs, list) or len(rows) != len(outputs):
            raise NanoJevProviderError("CLEF evaluate result does not match request states")
        by_id = {r.get("id"): r for r in outputs if isinstance(r, dict) and isinstance(r.get("id"), str)}
        requested_ids = [r.get("id") for r in rows if isinstance(r, dict)]
        if (len(by_id) != len(rows) or len(requested_ids) != len(rows)
                or len(set(requested_ids)) != len(rows)
                or set(by_id) != set(requested_ids)):
            raise NanoJevProviderError("CLEF evaluate result contains duplicate or invalid state IDs")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("questions"), dict):
                raise NanoJevProviderError("CLEF evaluate request has invalid states/questions")
            output = by_id.get(row.get("id"))
            if not isinstance(output, dict) or not isinstance(output.get("answers"), dict):
                raise NanoJevProviderError("CLEF evaluate result missing a requested state")
            if set(output["answers"]) != set(row["questions"]):
                raise NanoJevProviderError("CLEF evaluate result omitted or invented question IDs")
            for qid, spec in row["questions"].items():
                answer = output["answers"][qid]
                if not isinstance(answer, dict) or answer.get("type") != spec.get("type"):
                    raise NanoJevProviderError("CLEF evaluate result has a wrong answer type")
                probs = answer.get("probabilities")
                if not isinstance(probs, dict) or not probs:
                    raise NanoJevProviderError("CLEF evaluate result missing candidate probabilities")
                vals = list(probs.values())
                if (not all(isinstance(v, (int, float)) and not isinstance(v, bool) and
                            math.isfinite(v) and 0 <= v <= 1 for v in vals) or
                        abs(math.fsum(vals) - 1) > 1e-5):
                    raise NanoJevProviderError("CLEF evaluate probabilities are not a distribution")
                if spec.get("type") == "choice" and set(probs) != set(spec.get("criteria") or {}):
                    raise NanoJevProviderError("CLEF evaluate candidate IDs do not match request")
                if spec.get("type") == "boolean" and set(probs) != {"false", "true"}:
                    raise NanoJevProviderError("CLEF boolean candidate IDs are invalid")
                if spec.get("type") == "score" and set(probs) != {str(i) for i in range(len(spec.get("criteria") or []))}:
                    raise NanoJevProviderError("CLEF score candidate IDs do not match request")
                if spec.get("type") == "choice" and (answer.get("choice") not in probs or answer.get("value") != answer.get("choice")):
                    raise NanoJevProviderError("CLEF choice does not match candidate IDs")
                if spec.get("type") == "boolean" and not isinstance(answer.get("value"), bool):
                    raise NanoJevProviderError("CLEF boolean answer has invalid value")
                if spec.get("type") == "score" and not isinstance(answer.get("level"), int):
                    raise NanoJevProviderError("CLEF score answer has invalid level")

    @staticmethod
    def _validate_pairwise(payload: dict[str, Any], result: dict[str, Any]) -> None:
        if result.get("schema") != "nanojev.pairwise-batch-result.v1":
            raise NanoJevProviderError("CLEF pairwise result has an unexpected schema")
        questions = payload.get("questions")
        results = result.get("results")
        if not isinstance(questions, list) or not questions or not isinstance(results, list) or len(questions) != len(results):
            raise NanoJevProviderError("CLEF pairwise batch result count mismatch")
        by_id = {r.get("id"): r for r in results if isinstance(r, dict) and isinstance(r.get("id"), str)}
        requested_ids = [q.get("id") for q in questions if isinstance(q, dict)]
        if (len(by_id) != len(questions) or len(requested_ids) != len(questions)
                or len(set(requested_ids)) != len(questions)
                or set(by_id) != set(requested_ids)):
            raise NanoJevProviderError("CLEF pairwise result has duplicate/invalid IDs")
        for question in questions:
            if not isinstance(question, dict):
                raise NanoJevProviderError("CLEF pairwise question must be an object")
            result_row = by_id.get(question.get("id"))
            candidate_ids = {c.get("id") for c in question.get("candidates", []) if isinstance(c, dict)}
            if not isinstance(result_row, dict) or len(candidate_ids) != 2 or result_row.get("choice") not in candidate_ids:
                raise NanoJevProviderError("CLEF pairwise result contains an invalid choice or question ID")
            ordered_ids = result_row.get("candidate_ids")
            probabilities = result_row.get("probabilities")
            if (not isinstance(ordered_ids, list) or len(ordered_ids) != 2 or set(ordered_ids) != candidate_ids
                    or not isinstance(probabilities, list) or len(probabilities) != 2
                    or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                               and math.isfinite(v) and 0 <= v <= 1 for v in probabilities)
                    or abs(math.fsum(probabilities) - 1) > 1e-5):
                raise NanoJevProviderError("CLEF pairwise probabilities/candidates are invalid")

    def evaluate(self, payload: dict[str, Any], *, capability: str) -> dict[str, Any]:
        if capability not in self.capabilities:
            raise NanoJevProviderError(f"Unsupported NanoJev/CLEF capability: {capability!r}")
        if not isinstance(payload, dict):
            raise NanoJevProviderError("CLEF request payload must be a JSON object")
        # Every request selects a loaded model and pins its exact checkpoint.
        catalog = self.discover_models()
        row = next(item for item in catalog["models"] if item["id"] == self.model)
        if capability not in row["operations"]:
            raise NanoJevProviderError("Selected model does not support requested operation")
        expected_sha = row["checkpoint"]["release_manifest_sha256"]
        response = self._json("/api/infer", {
            "schema": INFERENCE_REQUEST_SCHEMA, "model": self.model,
            "operation": capability, "checkpoint_sha256": expected_sha,
            "input": payload,
        })
        if (response.get("schema") != INFERENCE_RESULT_SCHEMA
                or response.get("model") != self.model or response.get("operation") != capability):
            raise NanoJevProviderError("NanoJev executed a different model or operation")
        result = response.get("result")
        if not isinstance(result, dict) or response.get("checkpoint") != result.get("model"):
            raise NanoJevProviderError("NanoJev inference omitted authoritative result evidence")
        model = self._result_model(result)
        if model["release_manifest_sha256"] != expected_sha:
            raise NanoJevProviderError("CLEF checkpoint changed between discovery and execution")
        if capability == CLEF_EVALUATE:
            self._validate_evaluate(payload, result)
        else:
            self._validate_pairwise(payload, result)
        return result

    def solve(self, *, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Return a typed local solution independent of any Hub wire contract.

        Checkpoint identity is self-reported by the CLEF service and checked for
        internal consistency; this is not independent attestation of correctness.
        """
        result = self.evaluate(payload, capability=capability)
        return {
            "schema": "main-computer.nanojev-solution.v1",
            "provider": self.name,
            "model": result["model"],
            "capability": capability,
            "result": result,
        }


class NanoJevModelClient(NanoJevClefProvider):
    """Generic typed model selector for any head the *running service* lists.

    This extends the HTTP/checkpoint contract without claiming that an
    unimplemented NanoJev head exists. CLEF retains its stricter typed result
    validation through NanoJevClefProvider.
    """
    def __init__(self, *, model: str, base_url: str = CLEF_BASE_URL,
                 timeout_s: float = 600.0) -> None:
        from main_computer.model_execution_contract import model_id
        selected = model_id(model)
        super().__init__(model=CLEF_MODEL, base_url=base_url, timeout_s=timeout_s)
        self.model = selected

    def advertised_market(self) -> dict[str, Any]:
        if self.model in HE_AFFINE_RELEASES:
            raise NanoJevProviderError("HE-Affine is local research only; not marketplace capacity")
        return super().advertised_market()

    def score_encrypted(self, readouts: list[dict[str, Any]], *, checkpoint_sha256: str | None = None) -> dict[str, Any]:
        if self.model not in HE_AFFINE_RELEASES:
            raise NanoJevProviderError("Encrypted affine scoring requires explicit affine or residual model selection")
        repo, digest, release = HE_AFFINE_RELEASES[self.model]
        if not isinstance(readouts, list) or not 1 <= len(readouts) <= 128:
            raise NanoJevProviderError("Encrypted affine requires 1..128 readouts")
        ids = set()
        for row in readouts:
            if (not isinstance(row, dict) or set(row) != {"id", "prompt", "arm"}
                    or not isinstance(row["id"], str) or not 1 <= len(row["id"]) <= 128 or row["id"] in ids
                    or not isinstance(row["prompt"], str) or not 1 <= len(row["prompt"]) <= 32768 or not row["prompt"].strip()
                    or row["arm"] not in ("neutral", "plus", "minus")):
                raise NanoJevProviderError("Invalid encrypted affine readout")
            ids.add(row["id"])
        catalog = self.discover_models()
        selected = next(item for item in catalog["models"] if item["id"] == self.model)
        cp = selected["checkpoint"]
        expected = cp["release_manifest_sha256"]
        if (selected["operations"] != [HE_AFFINE_ENCRYPTED] or selected.get("research_only") is not True
                or cp.get("family") != self.model or cp.get("repo_id") != repo
                or cp.get("model_sha256") != digest or cp.get("release_name") != release
                or cp.get("production_admitted") is not False
                or (checkpoint_sha256 is not None and expected != checkpoint_sha256)):
            raise NanoJevProviderError("Encrypted affine release/operation identity mismatch")
        envelope = self._json("/api/infer", {"schema": INFERENCE_REQUEST_SCHEMA, "model": self.model,
            "operation": HE_AFFINE_ENCRYPTED, "checkpoint_sha256": expected, "input": {"readouts": readouts}})
        result = envelope.get("result")
        if (envelope.get("schema") != INFERENCE_RESULT_SCHEMA or envelope.get("model") != self.model
                or envelope.get("operation") != HE_AFFINE_ENCRYPTED or envelope.get("checkpoint") != cp
                or not isinstance(result, dict) or result.get("execution") != "ckks"
                or result.get("clear_fallbacks") != 0 or result.get("physical_backbone_forwards") != 0
                or not isinstance(result.get("readouts"), list) or len(result["readouts"]) != len(readouts)):
            raise NanoJevProviderError("Invalid encrypted affine execution receipt")
        for sent, received in zip(readouts, result["readouts"]):
            if (not isinstance(received, dict) or received.get("id") != sent["id"] or received.get("arm") != sent["arm"]
                    or not isinstance(received.get("raw_margin"), (int, float)) or isinstance(received["raw_margin"], bool)
                    or not math.isfinite(received["raw_margin"])):
                raise NanoJevProviderError("Invalid encrypted affine readout receipt")
        return {"schema": "main-computer.nanojev-solution.v1", "provider": self.name, "model": cp,
                "capability": HE_AFFINE_ENCRYPTED, "result": result}

    def solve(self, *, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self.model in HE_AFFINE_RELEASES:
            if capability != HE_AFFINE_ENCRYPTED or not isinstance(payload, dict) or set(payload) != {"readouts"}:
                raise NanoJevProviderError("HE-Affine supports only its encrypted readout operation")
            return self.score_encrypted(payload["readouts"])
        if not isinstance(payload, dict) or not payload:
            raise NanoJevProviderError("NanoJev operation requires a nonempty native input")
        catalog = self.discover_models()
        selected = next(item for item in catalog["models"] if item["id"] == self.model)
        if capability not in selected["operations"]:
            raise NanoJevProviderError("Requested operation not offered by selected NanoJev model")
        expected_sha = selected["checkpoint"]["release_manifest_sha256"]
        envelope = self._json("/api/infer", {
            "schema": INFERENCE_REQUEST_SCHEMA, "model": self.model,
            "operation": capability, "checkpoint_sha256": expected_sha,
            "input": payload,
        })
        model = envelope.get("checkpoint")
        result = envelope.get("result")
        if (envelope.get("schema") != INFERENCE_RESULT_SCHEMA
                or envelope.get("model") != self.model
                or envelope.get("operation") != capability
                or not isinstance(model, dict)
                or model.get("family") != self.model
                or model.get("release_manifest_sha256") != expected_sha
                or not isinstance(result, dict)
                or result.get("model") != model):
            raise NanoJevProviderError("NanoJev result model/operation/checkpoint does not match request")
        if not str(model.get("release_name") or "").strip():
            raise NanoJevProviderError("NanoJev result omitted checkpoint release name")
        return {"schema": "main-computer.nanojev-solution.v1",
                "provider": self.name, "model": model,
                "capability": capability, "result": result}
