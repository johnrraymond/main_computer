"""Bounded live RAG conversation; no model output is executed or admitted as fact."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import threading
import time
import uuid

CORPUS = tuple('pretty_docs/' + name + '.md' for name in (
    'agent-rag-overview', 'agent-rag-operations', 'agent-rag-module-map',
    'agent-runtime-and-recovery', 'agent-rag-evaluation', 'ba07-engineering-agent-handoff',
    'byzantine-agent-requirements', 'byzantine-agent-functionality', 'byzantine-agent-modules',
    'byzantine-agent-qualification', 'lra04d-documentation-integration', 'lra05b-unified-acceptance'))
MODEL = 'qwen4:35b-a3b-q4_K_M'
MAX_ATTEMPTS = 2
DEADLINE_SECONDS = 3600


def rag_config(scope, mode=None):
    """Actual Muse API when a real key is saved/env; else local Ollama."""
    try:
        from main_computer.providers.muse_canon import api_key_status
        key = api_key_status()
    except Exception:
        key = {'present': False, 'source': 'missing'}
    if mode == 'ollama':
        pass
    elif mode == 'api-key' or (key.get('present') and key.get('source') in {'MUSE_CANON_API_KEY', 'saved-file'}):
        return {'workspace': str(scope), 'provider': 'muse-canon',
                'model': 'muse-wonder-1.0', 'fallback': False}
    return {'workspace': str(scope), 'provider': 'ollama', 'model': MODEL,
            'ollama_base_url': 'http://127.0.0.1:11434',
            'ollama_timeout_s': 1800.0, 'fallback': False}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def evidence_ok(result, manifest):
    payload = result.get('repair_payload') or {}
    retrieved = set(result.get('retrieved_context_paths') or [])
    citations = payload.get('citations') or []
    return (result.get('ok') is True and result.get('status') == 'completed'
            and (result.get('quality') or {}).get('sufficient') is True
            and payload.get('action') == 'answer' and bool(payload.get('answer'))
            and not any((payload.get('files'), payload.get('commands'), result.get('written_paths'), result.get('proposed_paths')))
            and bool(citations) and retrieved <= set(manifest)
            and all(isinstance(c, dict) and c.get('path') in retrieved for c in citations))


class Activity:
    def __init__(self, mission, attempt):
        self.mission, self.attempt = mission, attempt

    def record(self, **event):
        # Do not forward raw model streams, private thinking, or stderr. The
        # existing subprocess owner retains its own logs and full evidence.
        data = event.get('data') or {}
        kind = str(data.get('rag_type') or event.get('kind') or '')
        if kind in {'model_stream', 'subprocess_stderr'}:
            return event
        title = str(event.get('title') or 'RAG activity')[:160]
        status = str(event.get('status') or 'observed')[:40]
        self.mission.observe(self.attempt, title, status)
        return event


class AgentLive:
    def __init__(self, root, repo, manager=None):
        self.root, self.repo = Path(root), Path(repo).resolve()
        self.manager = manager
        self.lock = threading.RLock()
        self.thread = None
        self.closed = False
        self.stop_requested = threading.Event()
        self.state = {'status': 'idle', 'events': [], 'scope': list(CORPUS), 'run_id': None}
        self.directory = None
        self.mode = 'auto'

    def _persist(self):
        if self.directory is None:
            return
        tmp = self.directory / 'mission.tmp'
        with tmp.open('w', encoding='utf-8') as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)
            f.flush()
            import os
            os.fsync(f.fileno())
        tmp.replace(self.directory / 'mission.json')

    def _event(self, kind, title, status, **extra):
        with self.lock:
            self.state['events'].append({'id': len(self.state['events']) + 1, 'kind': kind,
                'title': title, 'status': status, 'at': time.time(), **extra})
            self._persist()

    def observe(self, attempt, title, status):
        with self.lock:
            if len(self.state['events']) >= 500 or self.state['status'] != 'running':
                return
            # Progress is coalesced in the UI by phase identity, not by time.
            self._event('activity', title, status, attempt=attempt)

    def control(self, action, prompt=None):
        with self.lock:
            if action == 'status':
                return copy.deepcopy(self.state)
            if self.closed:
                raise ValueError('Laboratory is closing')
            if action == 'cancel':
                if self.state['status'] == 'running':
                    self.stop_requested.set()
                    self.state['cancel_requested'] = True
                    self._persist()
                return copy.deepcopy(self.state)
            if action != 'start' or type(prompt) is not str or not 1 <= len(prompt.strip()) <= 4096:
                raise ValueError('Provide a read-only question or review objective (1–4096 characters)')
            if self.thread is not None and self.thread.is_alive():
                raise ValueError('A live mission is already active')
            run_id = 'ba08b-' + uuid.uuid4().hex
            self.directory = self.root / run_id
            self.directory.mkdir(parents=True, exist_ok=False)
            self.stop_requested.clear()
            self.state = {'run_id': run_id, 'status': 'running', 'events': [], 'scope': list(CORPUS),
                          'started_at': time.time(), 'max_attempts': MAX_ATTEMPTS,
                          'deadline_seconds': DEADLINE_SECONDS, 'cancel_requested': False}
            self._event('user', 'User', 'submitted', text=prompt.strip())
            self.thread = threading.Thread(target=self._run, args=(prompt.strip(),), daemon=False)
            self.thread.start()
            return copy.deepcopy(self.state)

    def _run(self, prompt):
        outcome, answer = 'blocked', 'Live RAG did not produce an eligible review. Inspect the mission evidence.'
        done = threading.Event()
        timed_out = threading.Event()
        def watch():
            deadline = time.monotonic() + DEADLINE_SECONDS
            while not done.wait(.25):
                if time.monotonic() >= deadline:
                    timed_out.set(); self.stop_requested.set()
                if self.stop_requested.is_set() and self.manager is not None:
                    self.manager.stop(thread_id=self.state['run_id'], reason='BA08B cancellation or deadline')
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            from main_computer.chat_ai_subprocess import ChatAISubprocessManager
            from main_computer.ai.rag.orchestration import RagAssistedThinkingV4Policy
            from main_computer.chat_ai_subprocess import policy_to_payload
            scope = self.directory / 'scope'
            manifest = {}
            for name in CORPUS:
                source = self.repo / name
                if source.resolve() != source or not source.is_file():
                    raise ValueError('Approved document unavailable')
                data = source.read_bytes()
                if len(data) > 512 * 1024:
                    raise ValueError('Approved document exceeds limit')
                target = scope / name
                target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
                manifest[name] = digest(data)
            (self.directory / 'scope.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            self._event('activity', 'Approved document snapshot', 'completed', count=len(manifest))
            if self.manager is None:
                self.manager = ChatAISubprocessManager()
            policy = RagAssistedThinkingV4Policy(max_retrieval_rounds=3, docker_enabled=False,
                verify_before=False, verify_after=False, web_search_enabled=False, vision_enabled=False,
                auto_apply=False, allowed_write_paths=(), json_repair_validate_with_docker=False)
            query = ('Read-only documentation review. Answer the user objective using only the supplied '
                     'document snapshot. Cite actual repository-relative evidence paths. Distinguish '
                     'documented requirements from implemented or qualified behavior. Do not propose '
                     'files, commands, external actions or permissions. User objective:\n' + prompt)
            for attempt in range(1, MAX_ATTEMPTS + 1):
                if self.stop_requested.is_set():
                    break
                self._event('activity', 'RAG V4 investigation', 'running', attempt=attempt)
                run_id = f'{self.state["run_id"]}-{attempt}'
                result = self.manager.run(command={'mode':'rag_assisted_thinking_v4', 'run_id':run_id,
                    'prompt':query, 'repo_dir':str(scope), 'output_root':str(self.directory/'rag'),
                    'policy':policy_to_payload(policy), 'lab_local_temperature_zero':True,
                    'config':rag_config(scope, self.mode)}, thread_id=self.state['run_id'],
                    log_file=self.directory/f'attempt-{attempt}.log', activity_bus=Activity(self, attempt),
                    cwd=self.repo, max_local_concurrency=1).get('result') or {}
                (self.directory/f'attempt-{attempt}.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
                self._event('activity', 'RAG V4 investigation', str(result.get('status') or 'failed'), attempt=attempt)
                if self.stop_requested.is_set():
                    break
                if any(digest((scope/name).read_bytes()) != value for name,value in manifest.items()):
                    raise ValueError('Document snapshot changed')
                payload = result.get('repair_payload') or {}
                if evidence_ok(result, manifest):
                    self._event('activity', 'Evidence-path and read-only gate', 'passed', attempt=attempt)
                    outcome, answer = 'review_pending', payload['answer']
                    break
                if (payload.get('action') in {'request_clarification','abstain'} or payload.get('files')
                    or payload.get('commands') or result.get('proposed_paths') or result.get('written_paths')):
                    answer = 'The RAG request requires clarification, abstained, or exceeded the read-only scope. No action was applied.'
                    break
                if result.get('status') != 'completed' or result.get('ok') is not True:
                    break
                self._event('activity', 'Evidence insufficient', 'withheld', attempt=attempt)
                query += '\nRe-examine the original objective; the prior review did not satisfy the evidence-path gate. Retrieve supporting passages and provide a grounded answer or abstain.'
        except Exception as exc:
            self._event('activity', 'Live RAG execution failed', 'failed', error_type=type(exc).__name__)
        finally:
            done.set(); watcher.join()
            with self.lock:
                if self.stop_requested.is_set():
                    outcome, answer = ('blocked', 'Mission time budget exhausted.') if timed_out.is_set() else ('cancelled', 'Mission cancelled; prior evidence retained.')
                self.state['status'] = outcome
                self._event('assistant', 'Agent', outcome, text=answer,
                            assurance='Evidence paths checked; semantic correctness not independently verified' if outcome=='review_pending' else 'Not qualified',
                            evidence_paths=[c['path'] for c in payload['citations']] if outcome=='review_pending' else [])

    def close(self):
        with self.lock:
            self.closed = True
            if self.thread and self.thread.is_alive():
                self.stop_requested.set()
            thread = self.thread
        if thread:
            thread.join(timeout=10)
