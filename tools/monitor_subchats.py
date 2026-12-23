"""Monitor subchats: natural/fault sequences over a five-worker pool.

Worker assignment is market selection over standing offers (effective
cost with reliability), not round-robin. One pool worker is malicious:
priced to win sometimes, tampering binary ground truth hidden from the
monitor. Flags force completion checks; mismatches aggregate by slug;
two mismatches locally invalidate the worker and fan out
suspect-by-association obligations. Evidence class: simulated worker
pool + deterministic checker (live WEC numbers are the smoke's claim).
"""
from __future__ import annotations

import random
import threading
import time

from tools.wec_scheduler_smoke import FakeRuntime, tamper_text

STEPS = 12
INVALIDATE_AT = 2


class WorkerPool:
    def __init__(self, seed=20261221):
        self.rng = random.Random(seed)
        self.workers = []
        for i in range(5):
            malicious = i == 3
            self.workers.append({
                "slug": f"worker-{i + 1}",
                "base_price": 0.8 if malicious else 1.0 + 0.1 * i,
                "reliability": 0.5,
                "samples": 0, "flags": 0, "mismatches": 0,
                "served": 0, "invalidated": False, "receipts": 0,
                "bridge_balance": 0.0, "sidecar_earned": 0.0,
                "_malicious": malicious,
            })

    def ensure_malicious(self):
        """A fault chat needs a live malicious worker. After one is
        invalidated, a fresh cheap worker enters the pool (new slug,
        bootstrap reliability) -- the market replenishes, which is
        exactly the Sybil pressure local invalidation must keep up with."""
        if any(w["_malicious"] and not w["invalidated"]
               for w in self.workers):
            return
        n = len(self.workers) + 1
        self.workers.append({
            "slug": f"worker-{n}", "base_price": 0.8, "reliability": 0.5,
            "samples": 0, "flags": 0, "mismatches": 0, "served": 0,
            "invalidated": False, "receipts": 0, "bridge_balance": 0.0,
            "sidecar_earned": 0.0, "_malicious": True,
        })

    def select(self, exclude_malicious=False):
        """Standing-offer market selection: effective cost ranking."""
        candidates = [w for w in self.workers if not w["invalidated"]
                      and not w.get("_isolated_only")
                      and not (exclude_malicious and w["_malicious"])]
        def effective(w):
            return w["base_price"] * (1 - 0.75 * (1 - w["reliability"]))
        # Cheapest effective cost wins, small jitter for slot contention.
        return min(candidates,
                   key=lambda w: effective(w) + self.rng.uniform(0, 0.05))

    def select_sidecars(self, primary_slug, count, band="cheapest"):
        """Sidecar verifiers: independent duplicates, never the primary
        worker, never invalidated. Default band is the cheapest guys --
        duplication needs independence, not the best worker, and the
        spend is the newcomer on-ramp."""
        candidates = [w for w in self.workers
                      if not w["invalidated"]
                      and not w.get("_isolated_only")
                      and w["slug"] != primary_slug]
        if band == "cheapest":
            candidates.sort(key=lambda w: (w["base_price"], w["slug"]))
        else:
            candidates.sort(key=lambda w: (-w["reliability"], w["slug"]))
        return candidates[:max(0, int(count))]

    def add_isolated_faulty(self):
        n = len(self.workers) + 1
        worker = {"slug": f"worker-{n}", "base_price": 0.8,
                  "reliability": 0.5, "samples": 0, "flags": 0,
                  "mismatches": 0, "served": 0, "invalidated": False,
                  "receipts": 0, "bridge_balance": 0.0,
                  "sidecar_earned": 0.0,
                  "_malicious": True, "_isolated_only": True}
        self.workers.append(worker)
        return worker

    def record(self, worker, *, flagged, mismatch):
        worker["served"] += 1
        worker["samples"] += 1
        if flagged:
            worker["flags"] += 1
        if mismatch:
            worker["mismatches"] += 1
        outcome = 0.0 if mismatch else 1.0
        worker["reliability"] = (
            (worker["reliability"] * 20 + outcome * worker["samples"])
            / (20 + worker["samples"]))
        if worker["mismatches"] >= getattr(self, "invalidate_at", INVALIDATE_AT):
            worker["invalidated"] = True

    def public(self):
        return [{k: (round(v, 3) if isinstance(v, float) else v)
                 for k, v in w.items() if not k.startswith("_")}
                for w in self.workers]


class MonitorSubchats:
    def __init__(self, seed=20261221):
        self.rng = random.Random(seed)
        self.pool = WorkerPool(seed)
        self.runtime = FakeRuntime()
        self.chats = []
        self._next = 1
        self._check_queue = []
        self._checker_started = False
        self.defaults = {"max_unvalidated_backlog": 24,
                         "invalidate_at": INVALIDATE_AT,
                         "blackball_mode": "manual",
                         "rewind_mode": "automatic",
                         "checkers": 1,
                         "sidecars": 1,
                         "sidecar_price_band": "cheapest",
                         "clearance_budget": 10,
                         "uncertainty_threshold": 1.0,
                         "paranoia_threshold_factor": 0.1,
                         "lottery_tax_rate": 0.05}
        self.blackball_history = []
        self.clearance_spent = 0.0
        self.sidecar_stats = {"agreements": 0, "disagreements": 0,
                              "caught_first": 0, "skipped_budget": 0, "skipped_live": 0}

    def backlog_paused(self, unvalidated):
        return unvalidated > self.defaults.get(
            "max_unvalidated_backlog", 24)


    def duty_cycle(self, scripts=None):
        """Simple duty cycle over completions (scripts).

        Close the current script first. If bits of uncertainty are
        over threshold, lower uncertainty by checking weakest
        endpoints. Then resume closing scripts, backfilling whole
        scripts largest remainder first until a new completion
        arrives and takes priority. Improbability builds up as
        completions arrive; total close-out speed is what lets the
        remainder be held under threshold.
        scripts: list of {id,total_uncertainty,remainder,current}
        Returns ordered actions for one cycle.
        """
        threshold=float(self.defaults.get("uncertainty_threshold",1.0))
        if scripts is None:
            scripts=[]
            for chat in self.chats:
                unvalidated=sum(1 for t in chat["turns"]
                                if t["completion_match"] is None)
                if unvalidated:
                    scripts.append({"id":chat["id"],"paranoia":bool(chat.get("paranoia")),
                                    "total_uncertainty":unvalidated*0.1,
                                    "remainder":unvalidated*0.1,
                                    "current":chat["status"]=="running"})
        actions=[]
        current=[x for x in scripts if x.get("current")]
        paranoia=[x for x in scripts if x.get("paranoia") and not x.get("current")]
        ordered=current+paranoia+sorted(
            [x for x in scripts if not x.get("current") and not x.get("paranoia")],
            key=lambda x:x["remainder"],reverse=True)
        total_remainder=sum(x["remainder"] for x in scripts)
        for script in ordered:
            if script["remainder"]<=0:
                continue
            script_threshold=threshold*(float(self.defaults.get(
                "paranoia_threshold_factor",0.1)) if script.get("paranoia") else 1.0)
            if total_remainder>threshold or script.get("current") or script["remainder"]>script_threshold:
                actions.append({"action":"lower_uncertainty",
                                "script":script["id"],
                                "remainder_before":script["remainder"],
                                "threshold":threshold})
            else:
                actions.append({"action":"backfile_close",
                                "script":script["id"],
                                "remainder_before":script["remainder"],
                                "threshold":threshold})
        return {"threshold":threshold,"total_remainder":total_remainder,
                "under_threshold":total_remainder<=threshold,
                "actions":actions}


    def set_paranoia(self, chat_id, paranoia=True):
        """Last agent flag: a chat marked paranoia gets a lowered
        uncertainty threshold, deeper checking, and duty-cycle
        priority. Paranoia is priced checking depth, not suspicion
        of content: we only care whether it is a forgery."""
        for chat in self.chats:
            if chat["id"] == chat_id:
                chat["paranoia"] = bool(paranoia)
                return chat
        return None

    def set_priority(self, chat_id, priority=True):
        for chat in self.chats:
            if chat["id"] == chat_id:
                chat["priority"] = bool(priority)
                return chat
        return None

    def set_default(self, key, value):
        if key in self.defaults:
            self.defaults[key] = value
        return self.defaults

    def blackball(self, slug):
        worker = next((w for w in self.pool.workers
                       if w["slug"] == slug), None)
        if worker is None or not worker["invalidated"]:
            return {"error": "no qualified proof for blackball"}
        if any(h["worker"] == slug for h in self.blackball_history):
            return {"error": "already blackballed"}
        suspect = [t for c in self.chats for t in c["turns"]
                   if t["worker_slug"] == slug]
        checked = [t for t in suspect if t["completion_match"] is not None]
        bogus = [t for t in checked if t["completion_match"] is False]
        recovered = len(bogus) * 200
        lottery_tax = round(recovered * float(
            self.defaults.get("lottery_tax_rate", 0.05)), 2)
        ring0_requests = len(checked)
        proof_cost = ring0_requests * 22
        entry = {"worker": slug, "proven_mismatches": len(bogus),
                 "chats_touched": len({c["id"] for c in self.chats
                                       if any(t["worker_slug"] == slug
                                              for t in c["turns"])}),
                 "recovered_credits": recovered,
                 "ring0_requests": ring0_requests,
                 "proof_cost_credits": proof_cost,
                 "lottery_tax_rate": self.defaults.get(
                     "lottery_tax_rate", 0.05),
                 "lottery_tax_credits": lottery_tax,
                 "redistributed_credits": lottery_tax,
                 "net_credits": recovered - proof_cost - lottery_tax,
                 "evidence_class": "simulated-worker-pool"}
        self.blackball_history.append(entry)
        return entry

    def reset(self):
        self.chats = []
        self._check_queue = []
        self.blackball_history = []
        self.clearance_spent = 0.0
        self.sidecar_stats = {"agreements": 0, "disagreements": 0,
                              "caught_first": 0, "skipped_budget": 0, "skipped_live": 0}
        self.pool = WorkerPool(20261221)
        return {"reset": True}

    def add_chat(self, kind, *, paced=False, live=False):
        """Add a subchat. Paced chats return one turn every 3-10 seconds
        from a background thread so a human can watch checking happen;
        unpaced runs synchronously (tests, backend proof)."""
        if kind not in ("natural", "fault", "pristine", "isolated-fault"):
            raise ValueError(f"unknown subchat kind {kind}")
        chat_id = f"subchat-{self._next}"
        self._next += 1
        runtime = self.runtime
        evidence = "simulated-worker-pool"
        if live:
            from tools.wec_guest import shared_guest_runtime, REAL_MODEL_TAG
            runtime = shared_guest_runtime(REAL_MODEL_TAG)
            evidence = f"live-{REAL_MODEL_TAG}"
        chat = {"id": chat_id, "kind": kind, "_paced": paced,
                "_runtime": runtime, "evidence_class": evidence,
                "title": f"{'Live ' if live else ''}{kind.replace('-', ' ').title()} chat {chat_id.split('-')[1]}",
                "status": "running", "turns": [], "events": [],
                "invalidations": []}
        self.chats.append(chat)
        if kind == "fault":
            self.pool.ensure_malicious()
        if kind == "isolated-fault":
            chat["_isolated_worker"] = self.pool.add_isolated_faulty()["slug"]
        if paced:
            if not self._checker_started:
                self._checker_started = True
                threading.Thread(target=self._drain_checks,
                                 daemon=True).start()
            threading.Thread(target=self._run_paced, args=(chat,),
                             daemon=True).start()
        else:
            self._run(chat)
            chat["_generation_done"] = True
            chat["status"] = "complete"
        return chat

    def _run_paced(self, chat):
        self._run(chat, pace=True)
        chat["_generation_done"] = True
        chat["status"] = "complete"

    def _invalidated(self):
        return {w["slug"] for w in self.pool.workers if w["invalidated"]}

    def _behind(self, chat):
        inv = self._invalidated()
        return sum(1 for t in chat["turns"]
                   if t["worker_slug"] in inv
                   and t["completion_match"] is None)

    def _check_one(self, turn):
        result = turn.get("_runtime", self.runtime).completion_check(turn["_prompt"], turn["text"])
        turn["completion_match"] = result["match"]
        turn["status"] = ("checked \u00b7 completion mismatch"
                          if not result["match"]
                          else "checked \u00b7 completion match")

    def _gate(self, chat, pace):
        """No new work on a possibly-affected chat. Wait until suspect
        audit drains; then rewind to earliest bogus turn if any.
        Returns (step, value) to resume from, or None to proceed."""
        while self._behind(chat) > 0:
            chat["status"] = "validating"
            if pace:
                time.sleep(0.5)
            else:
                pending = [t for t in self._check_queue
                           if t["completion_match"] is None]
                if pending:
                    turn = pending.pop(0)
                    self._check_queue.remove(turn)
                    self._check_one(turn)
                else:
                    break
        inv = self._invalidated()
        bogus = [t for t in chat["turns"]
                 if t["completion_match"] is False
                 and t["worker_slug"] in inv
                 and not t.get("_rewound")]
        if bogus and chat.get("_rewinds", 0) < 3:
            earliest = min(t["step"] for t in bogus)
            branch = [t for t in chat["turns"] if t["step"] >= earliest]
            for t in branch:
                t["_rewound"] = True
            chat.setdefault("abandoned", []).append({
                "from_step": earliest,
                "turns": [{k: v for k, v in t.items()
                           if not k.startswith("_")} for t in branch]})
            chat["turns"] = [t for t in chat["turns"]
                             if t["step"] < earliest]
            chat["_rewinds"] = chat.get("_rewinds", 0) + 1
            chat["events"].append(
                f"rewind to step {earliest}: bogus results abandoned, "
                f"suffix regenerating with honest workers")
            return earliest, chat["_start_value"] + earliest
        return None

    def _run(self, chat, pace=False, resume=None):
        if resume is None:
            chat["_start_value"] = self.rng.randint(0, 50)
            value = chat["_start_value"]
            inject_at = self.rng.randint(2, 6) if chat["kind"] in ("fault", "isolated-fault") else None
            step = 0
        else:
            step, value = resume
            inject_at = None
        while True:
            resume = self._gate(chat, pace)
            if resume is not None:
                step, value = resume
                chat["status"] = "running"
            if step >= STEPS:
                break
            if (chat["kind"] == "isolated-fault" and inject_at is not None
                    and step >= inject_at and not chat.get("_rewinds")):
                worker = next(w for w in self.pool.workers
                              if w["slug"] == chat["_isolated_worker"])
            else:
                worker = self.pool.select(
                    exclude_malicious=chat["kind"] in ("pristine", "isolated-fault"))
            prompt = (f"Write the math phrase for this: add 1 to {value}. "
                      f"Answer with only the phrase, like: {value} + 1 = "
                      f"{value + 1}")
            gen = chat["_runtime"].generate(prompt)
            tampered = bool(
                worker["_malicious"] and chat["kind"] in ("fault", "isolated-fault")
                and inject_at is not None and step >= inject_at
                and not chat.get("_rewinds"))
            text = tamper_text(gen["text"], self.rng) if tampered else gen["text"]
            completion_ids = (chat["_runtime"].tokenize_text(text) if tampered
                              else gen["completion_ids"])
            scored = chat["_runtime"].score(gen["prompt_ids"], completion_ids)
            # Sidecar verifiers (per-chat slider in defaults): cheap
            # independent workers duplicate the turn. Agreement is a
            # clearance receipt for both workers and pays the sidecar
            # (newcomer on-ramp, funded from the clearance budget --
            # burn rubber). Disagreement targets verifier effort: it
            # forces the completion check even when WEC did not flag,
            # so sidecars can catch the actor first. Sidecar evidence
            # is suspicion/receipt only, never a verdict by itself.
            sidecar_results = []
            want = int(self.defaults.get("sidecars", 0) or 0)
            if want and chat["evidence_class"] != "simulated-worker-pool":
                # Exact-duplicate agreement is a simulated-script
                # claim; live text needs its own sidecar contract.
                self.sidecar_stats["skipped_live"] += 1
                want = 0
            for sidecar in self.pool.select_sidecars(
                    worker["slug"], want,
                    self.defaults.get("sidecar_price_band", "cheapest")):
                price = round(0.1 * sidecar["base_price"], 3)
                if self.clearance_spent + price > float(
                        self.defaults.get("clearance_budget", 0) or 0):
                    self.sidecar_stats["skipped_budget"] += 1
                    continue
                self.clearance_spent = round(
                    self.clearance_spent + price, 3)
                duplicate = FakeRuntime().generate(prompt)["text"]
                agree = duplicate.strip() == text.strip()
                sidecar["sidecar_earned"] = round(
                    sidecar.get("sidecar_earned", 0.0) + price, 3)
                sidecar["bridge_balance"] = round(
                    sidecar.get("bridge_balance", 0.0) + price, 3)
                if agree:
                    self.sidecar_stats["agreements"] += 1
                    worker["receipts"] = worker.get("receipts", 0) + 1
                    sidecar["receipts"] = sidecar.get("receipts", 0) + 1
                else:
                    self.sidecar_stats["disagreements"] += 1
                    if not scored["flagged"]:
                        self.sidecar_stats["caught_first"] += 1
                sidecar_results.append({
                    "worker_slug": sidecar["slug"], "agree": agree,
                    "price_credits": price})
            sidecar_disagree = any(not r["agree"]
                                   for r in sidecar_results)
            completion_match = None
            if scored["flagged"] or sidecar_disagree:
                completion_match = chat["_runtime"].completion_check(
                    prompt, text)["match"]
            mismatch = completion_match is False
            was_invalidated = worker["invalidated"]
            self.pool.record(worker, flagged=scored["flagged"],
                             mismatch=mismatch)
            status = ("flagged \u00b7 completion mismatch" if mismatch
                      else "flagged \u00b7 completion match"
                      if scored["flagged"] or sidecar_disagree
                      else "cleared")
            chat["turns"].append({
                "id": f"{chat['id']}-s{step}", "step": step, "text": text,
                "worker_slug": worker["slug"], "status": status,
                "flagged": scored["flagged"],
                "sidecars": sidecar_results,
                "sidecar_disagree": sidecar_disagree,
                "_prompt": prompt,
                "_runtime": chat["_runtime"],
                "completion_match": completion_match,
            })
            if scored["flagged"] or sidecar_disagree:
                source = ("WEC flag" if scored["flagged"]
                          else "sidecar disagreement")
                chat["events"].append(
                    f"step {step}: {source} on {worker['slug']} "
                    f"\u2192 forced completion check \u2192 "
                    f"{'mismatch' if mismatch else 'match'}")
            if worker["invalidated"] and not was_invalidated:
                chat["invalidations"].append(worker["slug"])
                self._enqueue_suspect_checks(worker["slug"])
                chat["events"].append(
                    f"{worker['slug']} locally invalidated "
                    f"({worker['mismatches']} mismatches); "
                    f"suspect-by-association obligations fanned out; "
                    f"blackball evidence assembled for Hub submission")
            step += 1
            value += 1
            if pace and step < STEPS:
                time.sleep(self.rng.uniform(3, 10))

    def _resume(self, chat):
        """A completed chat touched by invalidation re-enters validating:
        audit drains, bogus suffix rewinds and regenerates, then complete."""
        try:
            resume = self._gate(chat, pace=bool(chat.get("_paced")))
            if resume is not None:
                chat["status"] = "running"
                chat["_generation_done"] = False
                self._run(chat, pace=bool(chat.get("_paced")), resume=resume)
                chat["_generation_done"] = True
            chat["status"] = "complete"
        finally:
            chat["_resuming"] = False

    def _enqueue_suspect_checks(self, slug):
        # Invalidation is worker-global: every chat that ever used this
        # worker becomes suspect, retroactively.
        for chat in self.chats:
            if any(t["worker_slug"] == slug for t in chat["turns"]):
                chat["_validation_required"] = True
            for turn in chat["turns"]:
                if (turn["worker_slug"] == slug
                        and turn["completion_match"] is None
                        and turn not in self._check_queue):
                    self._check_queue.append(turn)
        for chat in self.chats:
            if (chat.get("_generation_done")
                    and any(t["worker_slug"] == slug for t in chat["turns"])
                    and not chat.get("_resuming")):
                chat["_resuming"] = True
                if chat.get("_paced"):
                    threading.Thread(target=self._resume, args=(chat,),
                                     daemon=True).start()
                else:
                    self._resume(chat)
        if self._check_queue and not self._checker_started:
            self._checker_started = True
            threading.Thread(target=self._drain_checks, daemon=True).start()

    def _drain_checks(self):
        # Batch validation: one job takes a chat's whole unvalidated
        # suffix, suspect and background combined, and validates it in
        # one pass. Attribution is per turn (each carries its worker
        # slug); earliest mismatch names the bogus turn. Suspect chats
        # first, then oldest unvalidated work. Never idle while
        # results are up for debate.
        while True:
            inv = self._invalidated()
            target = None
            for chat in self.chats:
                if any(t["worker_slug"] in inv
                       and t["completion_match"] is None
                       for t in chat["turns"]):
                    target = chat
                    break
            if target is None:
                for chat in self.chats:
                    if any(t["completion_match"] is None
                           for t in chat["turns"]):
                        target = chat
                        break
            if target is None:
                time.sleep(0.5)
                continue
            time.sleep(self.rng.uniform(2, 5))
            suffix = [t for t in target["turns"]
                      if t["completion_match"] is None]
            if not suffix:
                continue
            target["events"].append(
                f"batch validation: {len(suffix)} unvalidated turns "
                f"from step {suffix[0]['step']}")
            for turn in suffix:
                if turn["completion_match"] is not None:
                    continue
                self._check_one(turn)
                if turn in self._check_queue:
                    self._check_queue.remove(turn)
                if turn["completion_match"] is False:
                    worker = next(w for w in self.pool.workers
                                  if w["slug"] == turn["worker_slug"])
                    was = worker["invalidated"]
                    self.pool.record(worker, flagged=True, mismatch=True)
                    target["events"].append(
                        f"batch validation: mismatch at step "
                        f"{turn['step']} attributed to "
                        f"{turn['worker_slug']}")
                    if worker["invalidated"] and not was:
                        target["invalidations"].append(worker["slug"])
                        self._enqueue_suspect_checks(worker["slug"])

    def state(self):
        invalidated = {w["slug"] for w in self.pool.workers
                       if w["invalidated"]}
        backlog = 0
        chats = []
        for chat in self.chats:
            # (x/y/z) from (0/0/0): x = suspect turns still unchecked
            # (how far behind because of invalidation), y = invalidations
            # touching this chat, z = suspect turns actually checked.
            touching = ({t["worker_slug"] for t in chat["turns"]}
                        | {t["worker_slug"] for b in chat.get("abandoned", [])
                           for t in b["turns"]}) & invalidated
            suspect = [t for t in chat["turns"]
                       if t["worker_slug"] in invalidated]
            checked = [t for t in suspect
                       if t["completion_match"] is not None]
            behind = len(suspect) - len(checked)
            backlog += behind
            turns = []
            for t in chat["turns"]:
                pub = {k: v for k, v in t.items() if not k.startswith("_")}
                pub["suspect"] = (t["worker_slug"] in invalidated
                                  and t["completion_match"] is None)
                turns.append(pub)
            # A run isn't complete until validated: turns done but
            # suspect checks outstanding means still validating.
            status = chat["status"]
            if behind > 0 and status != "complete":
                status = "validating"
            if status == "complete" and (behind > 0
                                         or chat.get("_validation_required")):
                # Latch: a chat touched by backlog must visibly pass
                # through validating before complete, even if the
                # check queue drained while turns were still landing.
                status = "validating"
                if behind == 0:
                    chat["_validation_required"] = False
            unvalidated = sum(1 for t in chat["turns"]
                              if t["completion_match"] is None)
            # Provisional means provenance: a kept result from a faulty
            # node remains in the chat. Corrected alone means every
            # faulty-node result was rewound away.
            kept_faulty = any(t["worker_slug"] in invalidated
                              for t in chat["turns"])
            if status == "complete" and unvalidated == 0:
                corrected = bool(chat.get("abandoned")) or any(
                    t["completion_match"] is False for t in chat["turns"])
                if corrected and kept_faulty:
                    status = "complete (corrected provisional)"
                elif corrected:
                    status = "complete (corrected)"
                elif kept_faulty:
                    status = "complete (provisional)"
                else:
                    status = "complete (pristine)"
            if status == "complete" and unvalidated > 0:
                # Finished and suspect-reconciled is not validated:
                # results still up for debate means provisional.
                status = "settled-provisional"
            # Fault is sticky and immediate: phase + integrity. A proven
            # mismatch in this chat marks every later status; suspect by
            # association alone does not.
            live_fault = any(t["completion_match"] is False
                             for t in chat["turns"])
            corrected = bool(chat.get("abandoned")) and not live_fault
            if status in ("running", "validating",
                          "settled-provisional"):
                if live_fault:
                    status = f"{status} (fault)"
                elif corrected:
                    # Fault shifts to corrected as soon as the bogus
                    # suffix is rewound and regenerated, not only at
                    # completion.
                    status = (f"{status} (corrected provisional)"
                              if kept_faulty else f"{status} (corrected)")
            chats.append({**{k: v for k, v in chat.items() if not k.startswith("_")}, "status": status, "turns": turns,
                          "invalidation_metrics": {
                              "unvalidated": unvalidated,
                              "behind": behind,
                              "invalidations": len(touching),
                              "invalidations_caused": len(chat.get("invalidations", [])),
                              "checked": len(checked),
                              "suspect_turns": len(suspect)}})
        pool = self.pool.public()
        for w in pool:
            w["suspect_turns"] = sum(
                1 for c in self.chats for t in c["turns"]
                if t["worker_slug"] == w["slug"]
                and w["slug"] in invalidated
                and t["completion_match"] is None)
        for w in pool:
            w["trust_per_credit"] = (
                round(w.get("receipts", 0) / w["sidecar_earned"], 3)
                if w.get("sidecar_earned") else None)
        return {"subchats": chats, "worker_pool": pool,
                "decision_surface": {
                    "sidecars": dict(self.sidecar_stats),
                    "clearance_spent_credits": self.clearance_spent,
                    "clearance_budget_credits": self.defaults.get(
                        "clearance_budget"),
                    "receipts_total": sum(
                        w.get("receipts", 0) for w in pool)},
                "defaults": self.defaults,
                "blackball_history": self.blackball_history,
                "suspect_backlog": backlog,
                "evidence_class": "simulated-worker-pool"}


_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = MonitorSubchats()
    return _ENGINE

def paranoia_priority_smoke():
    """Prove a paranoid chat gets duty-cycle priority and deeper
    checking: current script first, paranoia second ahead of a
    larger-remainder ordinary script, lower-uncertainty action at
    remainder where ordinary script only backfiles."""
    engine=MonitorSubchats()
    result=engine.duty_cycle([
        {"id":"ordinary-big","remainder":0.9,"current":False},
        {"id":"paranoid","remainder":0.5,"current":False,"paranoia":True},
        {"id":"current","remainder":0.2,"current":True},
        {"id":"ordinary-small","remainder":0.5,"current":False},
    ])
    order=[a["script"] for a in result["actions"]]
    actions={a["script"]:a["action"] for a in result["actions"]}
    checks={
        "current_first":order[0]=="current",
        "paranoia_second":order[1]=="paranoid",
        "paranoia_ahead_of_bigger_ordinary":order.index("paranoid")<order.index("ordinary-big"),
        "paranoia_lower_uncertainty":actions["paranoid"]=="lower_uncertainty",
    }
    # Same remainder, no current: paranoia lowers, ordinary backfiles
    # when total is under threshold.
    engine2=MonitorSubchats()
    result2=engine2.duty_cycle([
        {"id":"ordinary","remainder":0.5,"current":False},
        {"id":"paranoid","remainder":0.5,"current":False,"paranoia":True},
    ])
    actions2={a["script"]:a["action"] for a in result2["actions"]}
    checks["paranoia_deeper_same_remainder"]=(
        actions2["paranoid"]=="lower_uncertainty"
        and actions2["ordinary"]=="backfile_close")
    # Proof metric: identical scripts, one paranoid, one ordinary,
    # competing for one check per cycle. Each check closes 60% of
    # remainder (falloff). Measure cycles to close, checks received,
    # and remainder area under curve. Priority is proven if the
    # paranoid script closes in fewer cycles with lower AUC.
    scripts=[{"id":"paranoid","remainder":1.0,"current":False,"paranoia":True},
             {"id":"ordinary","remainder":1.0,"current":False}]
    metrics={x["id"]:{"checks":0,"cycles_to_close":None,"remainder_auc":0.0}
             for x in scripts}
    engine3=MonitorSubchats()
    for cycle in range(1,51):
        for x in scripts:
            metrics[x["id"]]["remainder_auc"]+=x["remainder"]
        result3=engine3.duty_cycle([dict(x) for x in scripts])
        if not result3["actions"]:
            break
        target_id=result3["actions"][0]["script"]
        target=[x for x in scripts if x["id"]==target_id][0]
        target["remainder"]*=0.4
        metrics[target_id]["checks"]+=1
        if target["remainder"]<=0.01 and metrics[target_id]["cycles_to_close"] is None:
            target["remainder"]=0.0
            metrics[target_id]["cycles_to_close"]=cycle
        if all(x["remainder"]==0.0 for x in scripts):
            break
    checks["paranoia_closes_faster"]=(
        metrics["paranoid"]["cycles_to_close"] is not None
        and metrics["ordinary"]["cycles_to_close"] is not None
        and metrics["paranoid"]["cycles_to_close"]<metrics["ordinary"]["cycles_to_close"])
    checks["paranoia_lower_remainder_auc"]=(
        metrics["paranoid"]["remainder_auc"]<metrics["ordinary"]["remainder_auc"])
    passed=all(checks.values())
    return {"checks":checks,"order":order,"actions":actions,
            "metrics":metrics,
            "priority_ratio_cycles":(
                metrics["ordinary"]["cycles_to_close"]/metrics["paranoid"]["cycles_to_close"]
                if metrics["paranoid"]["cycles_to_close"] else None),
            "verdict":"PASS" if passed else "FAIL"}


def main(argv=None):
    import argparse, json
    parser=argparse.ArgumentParser()
    parser.add_argument("--paranoia-priority",action="store_true",
                        help="prove paranoid chat duty-cycle priority metric")
    args=parser.parse_args(argv)
    if args.paranoia_priority:
        result=paranoia_priority_smoke()
        print(json.dumps(result,indent=2))
        print(f"PARANOIA PRIORITY {result['verdict']}")
        return 0 if result["verdict"]=="PASS" else 2
    parser.print_help()
    return 2

if __name__=="__main__":
    raise SystemExit(main())
