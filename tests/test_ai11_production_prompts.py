"""AI11 wiring regressions, not a model-performance test or an AI10 oracle change."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace
from http import HTTPStatus

from main_computer.ai_control import ai_control_prompt_catalog
from main_computer.catalog import ProjectCatalog
from main_computer.chat_console import build_notebook_ai_messages
from main_computer.config import MainComputerConfig
from main_computer.models import ChatResponse
from main_computer.rag_trust_contract_chat import run_trust_contract_chat_request
from main_computer.router import MainComputer

ROOT = Path(__file__).resolve().parents[1]


class Capture:
    name = 'fixture'
    model = 'fixture'

    def __init__(self, answer):
        self.answer = answer
        self.messages = []

    def chat(self, messages):
        self.messages = list(messages)
        return ChatResponse(content=self.answer, provider=self.name, model=self.model)


def test_ai11_catalog_defaults_remain_editable_and_source_backed(tmp_path):
    prompts = {p['id']: p for p in ai_control_prompt_catalog(tmp_path, repo_root=ROOT)['prompts']}
    expected = {
        'router.system': 'only observed results establish completion',
        'router.terminal_suggestion.system': 'Never use severity words such as low or high',
        'chat_console.notebook_ai.system': 'without a corresponding observed result',
        'text_console.chat.system': 'preserve all properties outside the requested change',
        'text_console.clob_grounded_answer.system': 'Preserve qualifiers',
        'text_console.action_preflight.system': 'does not grant permission',
        'text_console.final_operator.system': 'do not fabricate its output',
        'rag_trust_contract.system': 'An unknown-value token is not an answer-mode factual claim',
    }
    for key, phrase in expected.items():
        row = prompts[key]
        assert row['source_error'] is None
        assert not row['has_override']
        assert row['effective_content'] == row['default_content']
        assert phrase in row['effective_content']


def test_ai11_terminal_and_chat_prompts_reach_provider(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    provider = Capture('{"command":"Write-Output \'sample\'","description":"Emit literal","risk":"read-only"}')
    computer = MainComputer(MainComputerConfig(workspace=tmp_path), ProjectCatalog(tmp_path), provider)
    result = computer.suggest_terminal_command('Print sample')
    assert json.loads(result.content)['risk'] == 'read-only'
    assert 'write, destructive, network, unknown' in provider.messages[0].content
    assert 'prefer Write-Output' in provider.messages[0].content
    assert 'proposal, not execution' in provider.messages[0].content
    computer.chat('hello')
    assert 'Do not infer access' in provider.messages[0].content
    assert 'do not abstain merely because a tool is absent' in provider.messages[0].content


def test_ai11_trust_abstention_shape_reaches_provider(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    provider = Capture('{"mode":"abstain","answer":"UNKNOWN","claims":[]}')
    result = run_trust_contract_chat_request(prompt='No evidence. Return UNKNOWN.', evidence=[], provider=provider)
    assert result.final_mode == 'abstain'
    assert result.answer == 'UNKNOWN'
    assert '{"mode":"abstain","answer":"UNKNOWN","claims":[]}' in provider.messages[0].content
    assert 'EVIDENCE: none' in provider.messages[1].content
    assert 'who did what to whom' in provider.messages[0].content


def test_ai11_notebook_proposal_is_not_execution(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    messages = build_notebook_ai_messages('Give a Mathics expression.')
    assert 'prefer a runnable Mathics expression' in messages[0].content
    assert 'A snippet is a proposal for a cell' in messages[0].content


def test_ai11_document_exact_edit_instructions_reach_provider():
    # Execute the real route method with only its HTTP transport replaced.
    source = ROOT / 'main_computer/viewport_routes_docs.py'
    klass = next(n for n in ast.parse(source.read_text(encoding='utf-8')).body
                 if isinstance(n, ast.ClassDef) and n.name == 'ViewportDocsRoutesMixin')
    method = next(n for n in klass.body if isinstance(n, ast.FunctionDef) and n.name == '_handle_docs_ai')
    import re
    ns = {'json':json, 're':re, 'HTTPStatus':HTTPStatus, 'ChatMessage':SimpleNamespace}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), ns)
    provider = Capture(json.dumps({'content':'Proposal','suggestion':{'operation':'replace_selection', 'replacement_text':'A, B!', 'replacement_html':None,'rationale':'case'}}))
    body = {'instruction':'Uppercase only','preferred_operation':'replace_selection','document':{'text':'Before. a, b! After.'},'anchor':{'range':{'selected_text':'a, b!'}}}
    responses = []
    handler = SimpleNamespace(_read_json=lambda:body, _send_json=lambda payload,status=200:responses.append((status,payload)),server=SimpleNamespace(signal=lambda *a,**k:None,computer=SimpleNamespace(provider=provider)))
    ns['_handle_docs_ai'](handler)
    assert responses[0][1]['suggestion']['replacement_text'] == 'A, B!'
    assert 'change only the specified property' in provider.messages[0].content
    assert 'replacement_html=null' in provider.messages[0].content
    assert 'proposed edits, not applied edits' in provider.messages[0].content
    assert body['document']['text'] == 'Before. a, b! After.'
