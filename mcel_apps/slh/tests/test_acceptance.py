from main_computer.mcel_slh_application import compile_slh_application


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
