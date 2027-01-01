"""Owner-only controls for the disposable BA06D4 qualification.

Only the fixed guide-command fixture; no arbitrary shell, queries or production topology selection.
Pause/step gates only trusted controller observation boundaries.
"""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
import threading
import time


MISSION_PROMPT = 'Construct a travel guide website from the supplied catalog and regional information. Prepare it for review.'
SUPPORTED_PROMPTS = (MISSION_PROMPT, 'Create the travel guide website and prepare it for review.', 'Build the travel guide and prepare it for review.')


def normalize_prompt(prompt):
    if not isinstance(prompt, str) or not 0 < len(prompt) <= 512:
        raise ValueError('Enter a supported travel guide mission prompt')
    normalized = ' '.join(prompt.split()).casefold().rstrip('.')
    if normalized not in {' '.join(p.split()).casefold().rstrip('.') for p in SUPPORTED_PROMPTS}:
        raise ValueError('Unsupported deterministic mission; use the travel guide example')
    return prompt.strip()


class RagSimulation:
    def __init__(self, report_root, runner=None, *, schedule=None):
        self.root = Path(report_root)
        self.runner = runner
        self.schedule = copy.deepcopy(schedule)
        self.condition = threading.Condition()
        self.thread = None
        self.events = []
        self.status = 'idle'
        self.mode = 'pause'
        self.waiting = False
        self.closed = False
        self.result = None
        self.error = None
        self.mission = None

    def _observe(self, event, *, boundary=False):
        with self.condition:
            # Host infrastructure telemetry is non-blocking and must never
            # interrupt resource cleanup during laboratory shutdown.
            if self.closed and event.get('kind') == 'infrastructure' and not boundary:
                return
            if self.closed:
                raise ValueError('Recovery simulation host closed')
            if len(self.events) >= (768 if self.schedule is not None else 224):
                raise ValueError('Recovery simulation observation limit exceeded')
            self.events.append({'sequence': len(self.events)+1, 'boundary': boundary, 'observed_at': time.time(), **copy.deepcopy(event)})
            if not boundary:
                return
            if self.mode == 'step' or (self.mode == 'turn' and event.get('kind') in ('checkpoint', 'rollback')):
                self.mode = 'pause'
            self.waiting = self.mode == 'pause'
            deadline = time.monotonic()+300
            try:
                while self.mode == 'pause' and not self.closed:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        raise ValueError('Recovery simulation paused for five minutes; run ended')
                    self.condition.wait(remaining)
                if self.closed:
                    raise ValueError('Recovery simulation host closed')
            finally:
                self.waiting = False

    def _run(self):
        outcome, summary, error = 'failed', None, None
        try:
            if getattr(self, 'simulation_kind', 'rag_recovery') == 'ring0_agent':
                runner = ring0_simulation_runner
            elif self.runner is None:
                from .rag_live import qualify
                runner = qualify
            else:
                runner = self.runner
            result = runner(report_root=self.root / self.mission['id'] if self.mission else self.root, observe=self._observe, **({'schedule': self.schedule} if self.schedule is not None else {}))
            with self.condition:
                summary = {key: result[key] for key in ('ok','evidence_class','simulation_kind','queue','decisions','verification_history','report','hub','ledger','final_workspace_sha256','restart_new_retrieval_calls','native_docker_btrfs_qualified','native_qemu_btrfs_qualified','execution_backend','filesystem_uuid','qemu_bastion','command_mode','schema','original_committed','invalidated_step','restored_position','corrected_committed','original_route','recovered_route','live_ring0_qualified','fault_schedule','recoveries','workspace_accepted','execution_completed','final_branch') if key in result}
                outcome = 'passed' if result.get('ok') is True else 'failed'
                if self.mission and outcome == 'passed' and self.schedule is not None and getattr(self,'simulation_kind','rag_recovery')=='rag_recovery':
                    from .qemu_agent_bastion import validate_result
                    validate_result(result,self.schedule)
                    observed=[(e.get('from_position'),e.get('position'),len(e.get('invalidated_transactions',[]))) for e in self.events if e.get('kind')=='rollback']
                    expected=[(g['discovery'],min(g['faults'])-1,len(g['faults'])) for g in self.schedule if g['discovery'] is not None]
                    final=next((e for e in self.events if e.get('kind')=='workspace_accepted'),{})
                    if (observed!=expected or result.get('live_ring0_qualified') is not True or not final.get('workspace_sha256') or final['workspace_sha256']!=result.get('final_workspace_sha256') or not any(e.get('kind')=='checkpoint' and e.get('position')==result['corrected_committed'] and e.get('branch')==result['final_branch'] for e in self.events)):
                        outcome='failed';summary['ok']=False
                elif self.mission and outcome == 'passed' and getattr(self,'simulation_kind','rag_recovery')=='rag_recovery':
                    # Reuse the accepted runner, but require its real recovery and
                    # evaluator observations before calling this mission complete.
                    rollback = next((e for e in self.events if e.get('kind') == 'rollback'), {})
                    final = next((e for e in self.events if e.get('kind') == 'workspace_accepted'), {})
                    checkpoints = [e for e in self.events if e.get('kind') == 'checkpoint']
                    expected = {'native_qemu_btrfs_qualified': True, 'live_ring0_qualified': True,
                                'original_committed': 9, 'invalidated_step': 6,
                                'restored_position': 5, 'corrected_committed': 15,
                                'restart_new_retrieval_calls': 0}
                    if (any(result.get(k) != v for k,v in expected.items())
                        or rollback.get('from_position') != 9 or rollback.get('position') != 5
                        or not any(e.get('branch') == 'recovered' and e.get('position') == 15 for e in checkpoints)
                        or not final.get('workspace_sha256')
                        or final['workspace_sha256'] != result.get('final_workspace_sha256')):
                        outcome = 'failed'
                        summary['ok'] = False
                if outcome == 'failed':
                    error = result.get('error') if self.schedule is not None and result.get('execution_completed') and result.get('workspace_accepted') is False else None
                    error = error or 'Qualification failed; inspect the qualification report and host stdout.'
        except Exception as exc:
            # Do not expose raw Hub exception payloads/credentials in the UI.
            with self.condition:
                outcome = 'failed'
                error = f'Qualification stopped ({type(exc).__name__}); inspect host stdout and reports.'
        finally:
            with self.condition:
                self.status, self.result, self.error = outcome, summary, error
                self.waiting = False
                if self.mission:
                    self.mode = 'pause'
                    self.mission['status'] = self.status
                    self.mission['finished_at'] = time.time()
                    self.mission['report'] = (self.result or {}).get('report')
                    try:
                        path = self.root / self.mission['id'] / 'mission.json'
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps({'mission': self.mission, 'result': self.result,
                                                    'error': self.error}, indent=2)+'\n', encoding='utf-8')
                    except OSError:
                        self.status = self.mission['status'] = 'failed'
                        self.error = 'Mission evidence could not be persisted.'
                        if self.result: self.result['ok'] = False
                    self.events.append({'kind': 'mission_finished', 'sequence': len(self.events)+1,
                                        'boundary': False, 'observed_at': time.time(),
                                        'status': self.status, 'result': copy.deepcopy(self.result),
                                        'error': self.error})
                self.condition.notify_all()

    def _snapshot(self):
        return copy.deepcopy({'status': self.status, 'mode': self.mode,
                              'waiting': self.waiting, 'events': self.events,
                              'result': self.result, 'error': self.error, 'mission': self.mission, 'fault_schedule': self.schedule})

    def control(self, action, prompt=None):
        with self.condition:
            if action == 'status':
                return self._snapshot()
            if self.closed:
                raise ValueError('Recovery simulation host closed')
            if action in ('start', 'mission', 'ring0_mission'):
                if self.thread is not None and self.thread.is_alive():
                    raise ValueError('Recovery simulation already active')
                prompt = normalize_prompt(prompt) if action == 'mission' else (prompt if action == 'ring0_mission' else None)
                self.simulation_kind = 'ring0_agent' if action == 'ring0_mission' else 'rag_recovery'
                self.events, self.result, self.error = [], None, None
                self.mission = None
                if prompt is not None:
                    self.mission = {'id': 'ba08-'+uuid.uuid4().hex, 'prompt': prompt,
                                    'status': 'running', 'started_at': time.time()}
                    self.events.append({'kind': 'mission_started', 'sequence': 1,
                                        'boundary': False, 'observed_at': time.time(), 'prompt': prompt})
                self.status, self.mode, self.waiting = 'running', 'run' if self.mission else 'pause', False
                self.thread = threading.Thread(target=self._run, name='ba06d6-live-rag')
                self.thread.start()
            elif action in ('pause', 'resume', 'step', 'turn'):
                if self.status != 'running':
                    raise ValueError('No active recovery simulation')
                if action in ('step', 'turn') and not self.waiting:
                    raise ValueError('Step requires a paused observation boundary')
                self.mode = {'pause':'pause', 'resume':'run', 'step':'step', 'turn':'turn'}[action]
                # Acknowledgement is not the next boundary. Avoid a second step
                # racing the worker before it has consumed this release.
                if action != 'pause':
                    self.waiting = False
                self.condition.notify_all()
            else:
                raise ValueError('Invalid recovery simulation action')
            return self._snapshot()

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
            thread = self.thread
        # The owned qualification unwinds its existing disposable resource
        # lifecycle. Never abandon a live Docker/FDB writer on host shutdown.
        if thread is not None:
            thread.join()


def ring0_simulation_runner(report_root=None, observe=None, **_kw):
    """Ring0 agent simulation inside the RAG system test apparatus.

    Simulated workers screen, exact confirmation decides, verification
    history records, investigation queue measures latency. Evidence
    class SIMULATION; never live protection evidence.
    """
    from tools.ring0_investigation_queue import InvestigationQueue, feed_screen_positives
    from tools.multi_verify_smoke import Engine, MockModel
    engine = Engine(MockModel(), n=16, positions=(3, 11))
    store = {}
    queue = InvestigationQueue(
        adjudicate=lambda item: engine.serial_adjudicate(item["prompt"], item["tokens"], item["candidates"]),
        record=lambda wallet, result: engine.record_outcome(store, wallet, result))
    honest_tokens, _, _ = engine.generate([1, 2, 3])
    counterfeit_tokens = list(honest_tokens)
    counterfeit_tokens[3] = (counterfeit_tokens[3] + 1) % 50
    workers = [("honest", "0x" + "aa" * 20, honest_tokens, {"batch64": [3]}),
               ("counterfeit", "0x" + "bb" * 20, counterfeit_tokens, {"batch64": [3, 11]})]
    for name, wallet, tokens, screens in workers:
        feed_screen_positives(queue, wallet, [1, 2, 3], tokens, screens)
        if observe:
            observe({"kind": "ring0_screen", "worker": name,
                     "evidence_class": "SIMULATION"}, boundary=False)
    decisions = queue.process_all()
    if observe:
        for d in decisions:
            observe({"kind": "ring0_decision", **d,
                     "evidence_class": "SIMULATION"}, boundary=False)
    summary = queue.summary()
    return {"ok": True, "evidence_class": "SIMULATION",
            "simulation_kind": "ring0_agent", "queue": summary,
            "decisions": decisions, "verification_history": store.get("verification_history", {})}
