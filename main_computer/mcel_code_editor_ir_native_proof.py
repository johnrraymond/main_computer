"""Retired host-bound proof entry point. The canonical paired-source application
has a different intent/effect contract. Do not certify it with eight-intent evidence.
"""
class CodeEditorIrNativeProofError(RuntimeError):
    pass


def run_code_editor_ir_native_intent_proof(*, repo, record, acceptance=None,
        observation=None, headed=False, node_probe_runner=None, browser_probe_runner=None):
    if getattr(record, "app_id", None) != "code-editor":
        raise CodeEditorIrNativeProofError("Wrong package for Code Editor proof")
    if browser_probe_runner is not None:
        raise CodeEditorIrNativeProofError("Production Code Editor proof does not accept substituted browser truth")
    raise CodeEditorIrNativeProofError(
        "RETIRED_HOST_BOUND_PROOF: use tools.mcel_code_editor_real_write_acceptance "
        "and tools.mcel_code_editor_functional_parity_frob for scoped canonical acceptance; "
        "full IR-native certification requires a new evidence contract.")
