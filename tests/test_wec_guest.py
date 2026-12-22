import sys

from tools.wec_guest import WecGuestClient


def fake_client():
    return WecGuestClient(command=[
        sys.executable, "-u", "-m", "tools.wec_guest", "--fake"])


def test_guest_round_trip():
    client = fake_client()
    try:
        assert client.health()["runtime"] == "fake"
        gen = client.generate("add 1 to 41")
        assert gen["text"] == "41 + 1 = 42"
        assert client.score_text("add 1 to 41", "41 + 1 = 42")["flagged"] is False
        assert client.score_text("add 1 to 41", "41 + 1 = 43")["flagged"] is True
        assert client.completion_check("add 1 to 41", "41 + 1 = 42")["match"] is True
        assert client.completion_check("add 1 to 41", "41 + 1 = 43")["match"] is False
    finally:
        client.close()
