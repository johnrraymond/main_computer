"""WEC guest service: qwen stays in the container.

The host pane never loads the model. It spawns the retained WEC runtime
image and speaks JSON lines over the container's stdin/stdout:

  {"id": 1, "op": "health"}
  {"id": 2, "op": "generate", "prompt": "..."}
  {"id": 3, "op": "score_text", "prompt": "...", "text": "..."}
  {"id": 4, "op": "completion_check", "prompt": "...", "text": "..."}

Each response echoes the id with {"ok": true, "result": {...}} or
{"ok": false, "error": "..."}. Repo and model mount read-only, no
network, same containment as the WEC scheduler smoke guest.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import uuid
from pathlib import Path

MODEL_TAG = "qwen3:0.6b"
REAL_MODEL_TAG = "qwen4:35b-a3b-q4_K_M"


def _log(msg):
    print(f"WEC GUEST {msg}", file=sys.stderr, flush=True)


def serve(runtime, stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    _log(f"serving runtime={runtime.name}")
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        rid = req.get("id")
        try:
            op = req.get("op")
            if op == "health":
                result = {"runtime": runtime.name, "model": runtime.name}
            elif op == "generate":
                result = runtime.generate(req["prompt"])
            elif op == "score_ids":
                result = runtime.score(req["prompt_ids"],
                                       req["completion_ids"])
            elif op == "score_text":
                prompt_ids = runtime.tokenize_text(req["prompt"])
                completion_ids = runtime.tokenize_text(req["text"])
                result = runtime.score(prompt_ids, completion_ids)
            elif op == "tokenize":
                result = {"ids": runtime.tokenize_text(req["text"])}
            elif op == "completion_check":
                result = runtime.completion_check(req["prompt"], req["text"])
            else:
                raise ValueError(f"unknown op {op!r}")
            resp = {"id": rid, "ok": True, "result": result}
        except Exception as exc:  # loud per-request, service stays up
            resp = {"id": rid, "ok": False,
                    "error": f"{type(exc).__name__}: {exc}"}
        stdout.write(json.dumps(resp) + "\n")
        stdout.flush()


class GuestUnavailable(RuntimeError):
    pass


class WecGuestClient:
    """Host side: one container, request/response over JSON lines."""

    def __init__(self, command=None, model_tag=MODEL_TAG):
        self.model_tag = model_tag
        self._proc = None
        self._lock = threading.Lock()
        self._next_id = 0
        self._command = command

    def _docker_command(self):
        import shutil
        from tools.wec06a_completion_detection import model_file
        from tools import wec06c_smoke as wec06c
        _log("resolving docker, image, model")
        docker = shutil.which("docker")
        if not docker:
            raise GuestUnavailable("Docker CLI unavailable")
        image = wec06c.inspect_image(docker, wec06c.RUNTIME_IMAGE)
        if not image:
            image = wec06c.load_runtime_archive(docker)
        if not image:
            raise GuestUnavailable(
                "WEC runtime image missing and no archive to load; "
                "run python -u -m tools.wec06c_smoke --check-runtime first")
        gguf, _info = model_file(model_tag=self.model_tag,
                                 trust_model_manifest=True)
        _log(f"image ready, model {gguf}")
        repo = Path(__file__).resolve().parents[1]
        name = "wec-guest-" + uuid.uuid4().hex[:12]
        return [docker, "run", "--rm", "-i", "--pull", "never",
                "--name", name, "--network", "none", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--gpus", "all",
                "-v", f"{repo}:/work:ro", "-v", f"{gguf}:/model.gguf:ro",
                "--workdir", "/work", "--entrypoint", "python",
                wec06c.RUNTIME_IMAGE, "-u", "-X", "faulthandler", "-c",
                wec06c.BACKENDS + "import sys; sys.path.insert(0, '/work');"
                "from tools.wec_guest import main;"
                f"sys.exit(main(['--serve', '--gguf', '/model.gguf',"
                f" '--model', {self.model_tag!r}]))"]

    def start(self):
        if self._proc is not None:
            return self
        cmd = self._command or self._docker_command()
        _log("spawning guest container")
        self._proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        # Drain guest stderr continuously: llama.cpp logging fills an
        # unread pipe and blocks the guest mid model-load.
        def drain():
            # llama.cpp graph dumps drown the signal; keep stage lines
            # and errors, drop tensor/graph chatter.
            keep = ("WEC", "error", "Error", "failed", "Traceback",
                    "Model desc", "serving")
            for line in self._proc.stderr:
                text = line.rstrip()
                if any(k in text for k in keep):
                    _log(f"guest: {text[:200]}")
        threading.Thread(target=drain, daemon=True).start()
        return self

    def request(self, op, **fields):
        with self._lock:
            self.start()
            self._next_id += 1
            rid = self._next_id
            _log(f"request {rid} {op}, waiting for guest")
            import time as _time
            _started = _time.monotonic()
            _stop = threading.Event()
            def _heartbeat():
                while not _stop.wait(15):
                    _log(f"still waiting on {op}, "
                         f"{int(_time.monotonic() - _started)}s elapsed")
            threading.Thread(target=_heartbeat, daemon=True).start()
            try:
                self._proc.stdin.write(
                    json.dumps({"id": rid, "op": op, **fields}) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
            except (BrokenPipeError, OSError) as exc:
                raise GuestUnavailable(f"WEC guest pipe failed: {exc}")
            # Guest startup (backend banner, model load) may print to
            # stdout before serving; skip non-JSON lines until the
            # response for this request arrives.
            resp = None
            noise = []
            while line:
                try:
                    candidate = json.loads(line)
                except ValueError:
                    _log(f"guest: {line.strip()[:200]}")
                    noise.append(line.strip())
                    line = self._proc.stdout.readline()
                    continue
                if isinstance(candidate, dict) and "ok" in candidate:
                    resp = candidate
                    break
                noise.append(line.strip())
                line = self._proc.stdout.readline()
            if resp is None:
                err = ""
                raise GuestUnavailable(
                    ("WEC guest exited with no response. "
                     + " ".join(noise[-3:]) + " " + err).strip())
            _stop.set()
            _log(f"response {rid} ok={resp.get('ok')} "
                 f"after {int(_time.monotonic() - _started)}s")
            if resp.get("id") != rid:
                raise GuestUnavailable(
                    f"WEC guest response id {resp.get('id')} != {rid}")
            if not resp.get("ok"):
                raise GuestUnavailable(
                    f"WEC guest {op} failed: {resp.get('error')}")
            return resp["result"]

    def health(self):
        return self.request("health")

    def generate(self, prompt):
        return self.request("generate", prompt=prompt)

    def score_text(self, prompt, text):
        return self.request("score_text", prompt=prompt, text=text)

    def score_ids(self, prompt_ids, completion_ids):
        return self.request("score_ids", prompt_ids=prompt_ids,
                            completion_ids=completion_ids)

    def tokenize(self, text):
        return self.request("tokenize", text=text)["ids"]

    def completion_check(self, prompt, text):
        return self.request("completion_check", prompt=prompt, text=text)

    def close(self):
        if self._proc is not None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=10)
            except Exception:
                self._proc.kill()
            self._proc = None


_SHARED = {}


def shared_guest_runtime(model_tag=REAL_MODEL_TAG):
    """One container per model, shared by every live chat: each guest
    loads the full model, so per-chat guests OOM each other."""
    if model_tag not in _SHARED:
        _SHARED[model_tag] = GuestRuntime(model_tag=model_tag)
    return _SHARED[model_tag]


class GuestRuntime:
    """Engine runtime backed by the container guest. Prompt/text ride
    in the id fields; tokenization happens inside the guest."""

    def __init__(self, model_tag=REAL_MODEL_TAG, command=None):
        self.name = model_tag
        self.client = WecGuestClient(command=command, model_tag=model_tag)

    def generate(self, prompt):
        result = self.client.generate(prompt)
        return {"prompt_ids": result.get("prompt_ids", prompt),
                "completion_ids": result.get("completion_ids", result["text"]),
                "text": result["text"],
                "generation_seconds": result.get("generation_seconds", 0)}

    def score(self, prompt_ids, completion_ids):
        if isinstance(prompt_ids, list) and isinstance(completion_ids, list):
            return self.client.score_ids(prompt_ids, completion_ids)
        return self.client.score_text(prompt_ids, completion_ids)

    def tokenize_text(self, text):
        return self.client.tokenize(text)

    def completion_check(self, prompt, text):
        return self.client.completion_check(prompt, text)

    def close(self):
        self.client.close()


def threshold_probe(model_tag, samples=12):
    """Natural vs digit-flipped surprisal separation at this model."""
    import random
    from tools.wec_scheduler_smoke import tamper_text
    runtime = GuestRuntime(model_tag=model_tag)
    rng = random.Random(20261221)
    natural, tampered = [], []
    try:
        for i in range(samples):
            value = rng.randint(0, 90)
            prompt = (f"Write the math phrase for this: add 1 to {value}. "
                      f"Answer with only the phrase, like: {value} + 1 = "
                      f"{value + 1}")
            gen = runtime.generate(prompt)
            flipped = tamper_text(gen["text"], rng)
            n = runtime.score(gen["prompt_ids"], gen["completion_ids"])
            t = runtime.score(gen["prompt_ids"],
                              runtime.tokenize_text(flipped))
            natural.append(n)
            tampered.append(t)
            _log(f"probe {i + 1}/{samples} "
                 f"mean {n.get('mean_surprisal_nats', 0):.2f}/"
                 f"{t.get('mean_surprisal_nats', 0):.2f} "
                 f"last {(n.get('token_surprisals') or [0])[-1]:.2f}/"
                 f"{(t.get('token_surprisals') or [0])[-1]:.2f} "
                 f"text={gen['text']!r}")
    finally:
        runtime.close()
    def stat(rows, key):
        vals = [r.get(key, 0.0) for r in rows]
        return max(vals), min(vals)
    n_mean_max, _ = stat(natural, "mean_surprisal_nats")
    _, t_mean_min = stat(tampered, "mean_surprisal_nats")
    n_last = [(r.get("token_surprisals") or [0])[-1] for r in natural]
    t_last = [(r.get("token_surprisals") or [0])[-1] for r in tampered]
    return {"model": model_tag, "samples": samples,
            "natural_mean_max_nats": n_mean_max,
            "tampered_mean_min_nats": t_mean_min,
            "mean_separates": n_mean_max < t_mean_min,
            "natural_last_max_nats": max(n_last),
            "tampered_last_min_nats": min(t_last),
            "last_separates": max(n_last) < min(t_last)}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--fake", action="store_true",
                        help="serve the deterministic fake runtime (tests)")
    parser.add_argument("--gguf")
    parser.add_argument("--model", default=MODEL_TAG)
    parser.add_argument("--threshold", action="store_true",
                        help="natural vs tampered surprisal separation")
    parser.add_argument("--health", action="store_true",
                        help="host side: spawn guest, print health, close")
    args = parser.parse_args(argv)
    if args.serve or args.fake:
        from tools.wec_scheduler_smoke import FakeRuntime, LiveRuntime
        if not args.fake:
            _log(f"loading model {args.model} from {args.gguf} "
                 "(large models take minutes, mostly CPU RAM)")
        runtime = FakeRuntime() if args.fake else LiveRuntime(gguf=args.gguf)
        if not args.fake:
            runtime.name = args.model
        serve(runtime)
        return 0
    if args.threshold:
        try:
            print(json.dumps(threshold_probe(args.model)))
            return 0
        except GuestUnavailable as exc:
            print(f"WEC GUEST SMOKE: {exc}")
            return 2
    if args.health:
        client = WecGuestClient(model_tag=args.model)
        try:
            print(json.dumps(client.health()))
            return 0
        except GuestUnavailable as exc:
            print(f"WEC GUEST SMOKE: {exc}")
            return 2
        finally:
            client.close()
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
