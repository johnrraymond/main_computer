from main_computer.mcel_slh_application import compile_slh_application
# The package binding is the sole execution authority for this contract.
# Reuse the existing repository tests rather than duplicate their assertions.
from tests.test_mcel_slh_canonical_enrollment import (
    test_slh_registered_without_claiming_live_certification,
)
from tests.test_mcel_slh_declared_semantic_updates import (
    test_slh_owns_update_declarations_for_every_tab_and_identity_row,
)
from tests.test_mcel_slh_software_authenticator_ui import (
    test_pair_current_revoke_no_secret_or_code_in_mcel_receipts,
    test_identity_and_role_checks_precede_secrets,
    test_semantic_app_identity_detail_not_notebook,
    test_separate_server_operation_is_wired_only_as_local_post,
    test_otp_route_enforces_local_same_origin_and_no_store,
    test_original_otp_authority_marks_consumed_window_unavailable,
    test_default_authenticator_store_uses_lms_canonical_identity_directory,
    test_locked_enrollment_identity_cannot_display_usable_code,
)


def test_package_acceptance_canonical_operations():
    ir, plan = compile_slh_application()
    assert ir["application"]["appId"] == "slh"
    assert plan["schema"] == "mcel.generated-composition.v1"
    assert not ir["layouts"] and not ir["surfaces"][0].get("htmlBindings")
    effects = {e["id"]: e["risk"] for e in ir["effects"]}
    assert set(effects.values()) == {"external-read", "consequential"}
    for name in ("refresh-identities", "refresh-lifecycle", "read-seh-deployment", "read-organization-enrolled"):
        assert effects[f"effect:{name}.request"] == "external-read"
    for name in ("configure-and-enable-organization", "connect-network-slh", "connect-remote-seh", "seh-deployment-deploy", "organization-delete", "software-authenticator-reveal"):
        assert effects[f"effect:{name}.request"] == "consequential"
