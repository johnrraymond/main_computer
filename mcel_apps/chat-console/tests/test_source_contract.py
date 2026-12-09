from pathlib import Path
from main_computer.mcel_chat_console_host import compile_chat_console
ROOT = Path(__file__).resolve().parents[3]
def test_chat_console_source_contract():
    ir = compile_chat_console(ROOT)
    assert ir['application']['appId'] == 'chat-console'
    assert len(ir['surfaces']) == len(ir['layouts']) == 1
    assert ir['surfaces'][0]['id'] == 'surface:chat-console.application'
    assert not any(ir[k] for k in ('capabilities','intents','effects'))
