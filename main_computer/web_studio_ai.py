"""WS08A: proposal-only adapter to the existing generated website editor.
No model-supplied filesystem paths, provider endpoints, or live writes are admitted.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from threading import BoundedSemaphore, Event, Lock
from uuid import uuid4

from main_computer.website_mutation_authority import authority, MutationRecoveryError
from main_computer.website_project_manifest import (
    WebsiteProjectError, WebsiteRevisionConflict, _PROJECT_LOCK,
    _require_website_revision, load_website_project, MAX_TEXT_FILE_BYTES, websites_root,
)
from main_computer.website_builder_generated_editor_pipeline import run_generated_editor_pipeline

FILES = {'index.html': 'html', 'style.css': 'css', 'script.js': 'js'}
BATCH_FILES = {**FILES, 'builder.json': 'builder'}
ACTIVE = {}
ACTIVE_LOCK = Lock()

def cancel(root, site, request_id):
    if not isinstance(request_id, str) or not re.fullmatch(r'[a-f0-9]{32}', request_id):
        raise WebsiteProjectError('Exact AI request identity required')
    with ACTIVE_LOCK:
        event = ACTIVE.get((Path(root).resolve(), site, request_id))
        if event is not None:
            event.set()
    return {'cancel_requested': event is not None, 'provider_interrupted': False}

def _builder_edit(before, after):
    old, new = json.loads(before), json.loads(after)
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise WebsiteProjectError('Builder proposal must preserve object structure')
    visual = {'blocks', 'components', 'styles'}
    if {k:v for k,v in old.items() if k not in visual} != {k:v for k,v in new.items() if k not in visual}:
        raise WebsiteProjectError('Builder proposal may change visual blocks, components and styles only')

# Bound local inference concurrency without holding the shared project lock.
SLOT = BoundedSemaphore(1)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def propose(root, site, body, config):
    keys = set(body) - {'request_id'}
    batch = keys == {'site_id', 'revision', 'tasks'}
    if (not batch and keys != {'site_id', 'revision', 'prompt'}) or not isinstance(body.get('revision'), str) or not body['revision']:
        raise WebsiteProjectError('Exact saved revision and AI request required')
    def valid_prompt(text):
        return isinstance(text, str) and 0 < len(text.strip()) and len(text) <= 8000
    if batch:
        tasks = body['tasks']
        if (not isinstance(tasks, list) or not 1 <= len(tasks) <= len(BATCH_FILES)
                or not all(isinstance(t, dict) and set(t) == {'field','prompt'} and isinstance(t['field'], str)
                           and t['field'] in BATCH_FILES.values() and valid_prompt(t['prompt']) for t in tasks)
                or len({t['field'] for t in tasks}) != len(tasks) or sum(len(t['prompt']) for t in tasks) > 8000):
            raise WebsiteProjectError('Provide distinct admitted file tasks with a total of 1–8000 prompt characters')
    else:
        if not valid_prompt(body['prompt']):
            raise WebsiteProjectError('Prompt of 1–8000 characters required')
        tasks = [{'field': None, 'prompt': body['prompt']}]
    request_id = body.get('request_id', uuid4().hex)
    if not isinstance(request_id, str) or not re.fullmatch(r'[a-f0-9]{32}', request_id):
        raise WebsiteProjectError('Exact AI request identity required')
    model = str(getattr(config, 'model', '') or '').strip()
    if not model:
        raise WebsiteProjectError('Configure the server inference model before requesting a proposal')
    url = str(getattr(config, 'ollama_base_url', '') or 'http://127.0.0.1:11434').rstrip('/')
    if not url.endswith('/api/generate'):
        url += '/api/generate'
    timeout = min(600, max(1, float(getattr(config, 'ollama_timeout_s', 600) or 600)))
    think = getattr(config, 'ollama_think', False)
    think_mode = 'omit' if think is None else 'true' if think is True else 'false'
    if not SLOT.acquire(blocking=False):
        raise WebsiteProjectError('Website AI proposal already running; try after completion')
    key = (Path(root).resolve(), site, request_id)
    event = Event()
    with ACTIVE_LOCK:
        ACTIVE[key] = event
    def check_cancel():
        if event.is_set():
            raise WebsiteProjectError('AI proposal cancelled; no result admitted')
    try:
        with authority(root):
            project = load_website_project(root, site)
            _require_website_revision(project, body['revision'])
            if project.path != websites_root(root).resolve() / site:
                raise WebsiteProjectError("Website directory alias is not admitted for AI authoring")
            original = {}
            admitted = BATCH_FILES if batch and any(t['field']=='builder' for t in tasks) else FILES
            for name in admitted:
                path = project.path / name
                if path.is_symlink() or not path.resolve().is_relative_to(project.path.resolve()):
                    raise WebsiteProjectError('Website source escaped project')
                if path.is_file():
                    if path.stat().st_size > min(MAX_TEXT_FILE_BYTES, 200_000):
                        raise WebsiteProjectError('Website source exceeds the AI review limit')
                    original[name] = path.read_bytes()
                    original[name].decode('utf-8')
        if not original:
            raise WebsiteProjectError('No admitted website source files')
        proposal_id = uuid4().hex
        # Private, temporary pipeline workspaces are removed at the end of the
        # request. No site manifest, database, assets, credentials or other site
        # is copied. The existing pipeline performs its own scoped grounding,
        # validation, full-file promotion, packaging and dry run.
        with tempfile.TemporaryDirectory(prefix='web-studio-ai-') as temp:
            work = Path(temp)
            snapshot = work / 'source'
            snapshot.mkdir()
            for name, data in original.items():
                (snapshot / name).write_bytes(data)
            result = {'site_id': site, 'revision': body['revision'], 'proposal_id': proposal_id,
                      'model': model, 'live_write': False}
            replacements = []
            for i, task in enumerate(tasks):
                check_cancel()
                target = next((name for name, field in admitted.items() if field == task['field']), None)
                if batch and target not in original:
                    raise WebsiteProjectError('Requested artifact does not exist in the saved project')
                prompt = task['prompt']
                if batch:
                    prompt = ('Explicit batch target: ' + target + '. Edit only this existing file. '
                              'Other files are context, not edit targets.\nCurrent file instruction:\n' + prompt)
                output = work / ('result-' + str(i) if batch else 'result')
                report = run_generated_editor_pipeline(
                    repo=Path(root).resolve(), site_id=site, site_root=snapshot,
                    user_prompt=prompt, output_dir=output, model=model,
                    ollama_url=url, timeout_seconds=timeout, terminal_num_predict=3000,
                    grounding_num_predict=1600, patch_num_predict=9000, format_mode='schema',
                    think_mode=think_mode, max_index_files=len(admitted), max_index_file_chars=12000,
                    excerpt_context_lines=8, max_evidence_chars=12000, private_dry_run=True,
                    cancellation_check=check_cancel,
                )
                check_cancel()
                if report.get('ok') is not True:
                    raise WebsiteProjectError('Generated editor did not produce an accepted result: ' + str(report.get('failed_stage') or 'unknown stage'))
                state = report.get('terminal_state')
                result['terminal_state'] = state
                if state == 'promotable_edit_artifact':
                    promotion = report.get('promotion') or {}
                    name = promotion.get('target_file')
                    if (name not in original or (batch and name != target) or report.get('changed_files') != [name]
                            or (report.get('dry_run') or {}).get('ok') is not True or report.get('live_write') is not False):
                        raise WebsiteProjectError('Generated proposal exceeds admitted source scope or lacks dry-run evidence')
                    replacement = Path(promotion.get('replacement_file') or '')
                    if not replacement.resolve().is_relative_to(output.resolve()) or replacement.is_symlink() or not replacement.is_file():
                        raise WebsiteProjectError('Generated replacement escaped private workspace')
                    if replacement.stat().st_size > min(MAX_TEXT_FILE_BYTES, 200_000):
                        raise WebsiteProjectError('Generated replacement exceeds review limit')
                    after = replacement.read_bytes()
                    if (digest(original[name]) != promotion.get('before_sha256') or digest(after) != promotion.get('after_sha256')
                            or after == original[name]):
                        raise WebsiteProjectError('Generated replacement integrity mismatch or no change')
                    if name == 'builder.json':
                        _builder_edit(original[name], after)
                    change = dict(field=admitted[name], before=original[name].decode('utf-8'), after=after.decode('utf-8'), dry_run=True)
                    replacements.append(change)
                    if not batch:
                        result.update(change)
                elif not batch and state in {'grounded_info_answer', 'non_edit_clarify', 'non_edit_plan'}:
                    answer = report.get('answer')
                    if not isinstance(answer, str) or not answer.strip() or len(answer) > 200_000:
                        raise WebsiteProjectError('Generated editor did not return a bounded answer')
                    result.update(answer=answer)
                else:
                    raise WebsiteProjectError('Every explicit batch task must produce a validated edit')
            if batch:
                result.update(terminal_state='promotable_edit_artifact', changes=replacements, dry_run=True)
        # Refuse results generated from a stale project. A later change is
        # independently refused at draft admission and ordinary CAS save.
        with authority(root):
            _require_website_revision(load_website_project(root, site), body['revision'])
        check_cancel()
        return result
    finally:
        with ACTIVE_LOCK:
            ACTIVE.pop(key, None)
        SLOT.release()
