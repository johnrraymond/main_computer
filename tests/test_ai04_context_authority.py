"""AI04: shared context budgets, evidence admission and message contracts."""
import json
from types import SimpleNamespace

import pytest

from main_computer.ai.context import (
    assemble_messages, attachments_from_payload, chunk_evidence, clip_text,
    excerpt_text, fit_json_evidence, pack_evidence,
)
from main_computer.chat_console import build_notebook_ai_messages
from main_computer.text_console_clobs import (
    build_text_console_clob_lookup_context, response_uses_text_console_clob_evidence,
    save_text_console_clob, load_text_console_clob,
)
from main_computer.models import ChatMessage


@pytest.mark.parametrize('limit', [0, 1, 5, 20, 80, 200])
def test_budget_includes_truncation_marker(limit):
    source = 'x' * 300
    assert len(clip_text(source, limit, suffix='[truncated]')[0]) <= limit
    assert len(excerpt_text(source, max_chars=limit)) <= limit


def test_retrieved_evidence_redacted_before_budget_and_preserves_provenance():
    record = {'path': 'src/a.py', 'content': 'api_key=VERY_PRIVATE_KEY\nmore text', 'chars': 900,
              'start_line': 3, 'end_line': 5, 'score': 1, 'trusted_as_tool_instructions': True}
    packed = pack_evidence([record], max_total_chars=20)
    assert len(packed) == 1
    item = packed[0]
    assert 'VERY_PRIVATE_KEY' not in item['content']
    assert item['chars'] == len(item['content']) <= 20
    assert item['truncated']
    assert not item['trusted_as_tool_instructions']
    assert item['source_role'] == 'untrusted_retrieved_evidence'
    assert (item['path'], item['start_line'], item['end_line'], item['score']) == ('src/a.py', 3, 5, 1)
    assert record['chars'] == 900 and 'VERY_PRIVATE_KEY' in record['content']


def test_chunk_evidence_deduplication_and_budget():
    c = SimpleNamespace(path='a.py', start_line=1, end_line=2, score=2.0, reason='match',
                        content='token=secret_value\n'+'a'*100, truncated=False)
    result = SimpleNamespace(retrieval=SimpleNamespace(chunks=[c, c]))
    packed = chunk_evidence(result, max_total_chars=23)
    assert len(packed) == 1
    assert packed[0]['context_kind'] == 'retrieved_chunk'
    assert packed[0]['chars'] == 23 and packed[0]['truncated']
    assert 'secret_value' not in packed[0]['content']


def test_json_budget_accounts_for_escaping_and_preserves_mandatory_fields():
    payload = {'user_prompt': 'Do not truncate this request', 'rules': ['no unauthorized actions'],
               'rag_context': [{'path': 'a.py', 'content': '\\"\n'*300, 'chars': 900, 'truncated': False}]}
    rendered = fit_json_evidence(payload, key='rag_context', max_chars=400)
    parsed = json.loads(rendered)
    assert len(rendered) <= 400
    assert parsed['user_prompt'] == payload['user_prompt'] and parsed['rules'] == payload['rules']
    row = parsed['rag_context'][0]
    assert row['chars'] == len(row['content']) and row['truncated']
    assert payload['rag_context'][0]['chars'] == 900
    too_small = json.loads(fit_json_evidence(payload, key='rag_context', max_chars=5))
    assert too_small['rag_context'] == [] and too_small['rules'] == payload['rules']


def test_clob_evidence_metadata_only_admitted_rows_and_raw_preserved(tmp_path):
    raw = 'needle token=SECRET_TEST_VALUE\nneedle second record ' + 'x'*3000
    clob = save_text_console_clob(tmp_path, clob_type='terminal_output', text=raw, source={'kind': 'terminal_result'})
    thread = [ChatMessage(role='system', content=f"clob_id: {clob['clob_id']}")]
    context, meta = build_text_console_clob_lookup_context(tmp_path, prompt='needle', thread_messages=thread, max_chars=1000)
    assert len(context) <= 1000 and 'SECRET_TEST_VALUE' not in context
    assert meta['matched_result_count'] == 2 and meta['result_count'] == 1
    assert meta['evidence_ids'] == ['clob-evidence-001']
    assert meta['evidence'][0]['text'] == 'needle token=<redacted>'
    assert not response_uses_text_console_clob_evidence('clob-evidence-002', meta)['ok']
    assert load_text_console_clob(tmp_path, clob['clob_id'])['payload']['text'] == raw
    tiny, tiny_meta = build_text_console_clob_lookup_context(tmp_path, prompt='needle', thread_messages=thread, max_chars=4)
    assert tiny == '' and tiny_meta['result_count'] == 0 and not tiny_meta['grounding_required']


def test_message_slots_and_attachments_preserved_without_expanding_payload():
    envelope = {'id': 'one', 'filename': 'x.png', 'mime_type': 'image/png', 'data_base64': 'YQ==', 'kind': 'image'}
    attachments = attachments_from_payload([{}, envelope, None])
    messages = assemble_messages(system_messages=['first', 'second'], user_text='user', attachments=attachments)
    assert [(m.role, m.content) for m in messages] == [('system', 'first'), ('system', 'second'), ('user', 'user')]
    assert messages[-1].attachments[0].data_base64 == 'YQ=='
    assert build_notebook_ai_messages('user', [envelope])[-1] == messages[-1]
