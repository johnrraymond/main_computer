from main_computer.mcel_email_application import render_email_page


def test_email_native_runtime_mount_source():
    page = render_email_page()
    assert "McelSemanticOperationalRuntime.mount" in page
    assert "McelSemanticEmailPorts.create" in page
    assert "mc-mail-compose-modal" not in page
