"""DET12 scoring backends. Regions are half-open completion token intervals."""
import math
import time


class NativeScorer:
    """Resident teacher-forced scorer; never samples or edits model state.

    Reuse only a contiguous state of the same lane. Backtracking resets and
    replays the exact prefix, including recurrent state. Serial audit lane
    always has a serial completion prefix. Prompt prefill is identical.
    """
    def __init__(self, model, prompt, tokens):
        self.model, self.prompt, self.tokens = model, list(prompt), list(tokens)
        self.end = None
        self.lane = None
        self.row = None

    def __call__(self, lo, hi, batch, audit=False):
        from tools.wec06b_python_model import token_stats
        m = self.model
        if not 0 <= lo < hi <= len(self.tokens) or not 1 <= batch <= m.batch_size:
            raise ValueError("invalid scoring region or batch")
        batch = 1 if audit else batch
        lane = "audit" if audit else "screen"
        t = time.perf_counter()
        replay = prompt_work = 0
        if self.end != lo or self.lane != lane:
            m.reset()
            self.row = m.prefill(self.prompt)
            prompt_work = len(self.prompt)
            # Prefix work is explicitly charged, not counted as evidence.
            for i in range(0, lo, batch):
                chunk = self.tokens[i:min(i + batch, lo)]
                self.row = m.decode(chunk)[-1]
                replay += len(chunk)
        values = []
        for i in range(lo, hi, batch):
            chunk = self.tokens[i:min(i + batch, hi)]
            rows = m.decode(chunk, all_logits=len(chunk) > 1)
            for token, row in zip(chunk, [self.row] + rows[:-1]):
                values.append(token_stats(row, token)["log_probability"])
            self.row = rows[-1]
        self.end, self.lane = hi, lane
        if len(values) != hi - lo or not all(map(math.isfinite, values)):
            raise RuntimeError("incomplete or nonfinite region scores")
        return values, time.perf_counter() - t, prompt_work, replay


class ReplayScorer:
    """Two measured endpoints only; intermediate batch behavior NOT measured.
    Cost proxy apportions whole-capture time by completion work, including
    replay. Prompt cost is inseparable in DET11B; this is not native timing.
    """
    def __init__(self, rec):
        self.serial = rec["capture"]["1"]
        self.coarse = rec["capture"]["64"]
        self.n = len(self.serial["logprobs_nats"])
        self.end = self.lane = None

    def __call__(self, lo, hi, batch, audit=False):
        lane = "audit" if audit else "screen"
        arm = self.serial if audit or batch == 1 else self.coarse
        replay = 0 if self.end == lo and self.lane == lane else lo
        self.end, self.lane = hi, lane
        cost = arm["seconds"] * (hi - lo + replay) / self.n
        return arm["logprobs_nats"][lo:hi], cost, 0, replay
