from main_computer.mcel_email_application import compile_email_application


def test_email_uses_generated_navigation():
    ir, plan = compile_email_application()
    assert not ir.get("layouts")
    assert any(r["recipe"] == "navigation" for r in plan["regions"])
