"""Audit remainder duty ledger: live join 1.

Scripts arrive with total branchpoint uncertainty. Checked
uncertainty closes remainder. Duty cycle order: current first,
paranoia threshold factor 0.1, largest remainder over threshold,
idle backfile. Remainder always quantified.
"""


class AuditDutyLedger:
    def __init__(self, threshold=1.0):
        self.threshold = threshold
        self.scripts = {}

    def arrive(self, script_id, total_uncertainty, paranoia=False,
               current=False):
        self.scripts[script_id] = {
            "id": script_id, "total": float(total_uncertainty),
            "checked": 0.0, "remainder": float(total_uncertainty),
            "paranoia": bool(paranoia), "current": bool(current),
            "closed": float(total_uncertainty) <= 0.01,
        }
        return self.scripts[script_id]

    def check(self, script_id, closes_fraction=0.6):
        script = self.scripts[script_id]
        closed = script["remainder"] * closes_fraction
        script["checked"] += closed
        script["remainder"] -= closed
        if script["remainder"] <= 0.01:
            script["checked"] += script["remainder"]
            script["remainder"] = 0.0
            script["closed"] = True
        return script

    def total_remainder(self):
        return sum(s["remainder"] for s in self.scripts.values()
                   if not s["closed"])

    def effective_threshold(self, script):
        return self.threshold * (0.1 if script["paranoia"] else 1.0)

    def next_target(self):
        open_scripts = [s for s in self.scripts.values()
                        if not s["closed"]]
        if not open_scripts:
            return None
        current = [s for s in open_scripts if s["current"]]
        if current:
            return max(current, key=lambda s: s["remainder"])
        over = [s for s in open_scripts
                if s["remainder"] > self.effective_threshold(s)]
        pool = over or open_scripts
        return max(pool, key=lambda s: (
            s["paranoia"], s["remainder"]))

    def run_cycles(self, budget_per_cycle=3, max_cycles=100):
        timeline = []
        for cycle in range(max_cycles):
            if self.total_remainder() <= self.threshold and all(
                    s["closed"] for s in self.scripts.values()):
                break
            for _ in range(budget_per_cycle):
                target = self.next_target()
                if target is None:
                    break
                self.check(target["id"])
            timeline.append({
                "cycle": cycle,
                "total_remainder": self.total_remainder(),
                "closed": sum(1 for s in self.scripts.values()
                              if s["closed"]),
                "open": sum(1 for s in self.scripts.values()
                            if not s["closed"]),
            })
            if all(s["closed"] for s in self.scripts.values()):
                break
        return timeline
