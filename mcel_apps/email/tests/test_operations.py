from main_computer.mcel_email_application import compile_email_application


def test_email_send_is_consequential():
    ir, _ = compile_email_application()
    intents = {x["id"]: x for x in ir["intents"]}
    assert intents["intent:send"]["risk"] == "consequential"
    assert intents["intent:inventory"]["risk"] == "external-read"
    assert intents["intent:enroll"]["risk"] == "consequential"
