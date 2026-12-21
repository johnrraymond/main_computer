"""NJLV12A. Research-only joint noise embedding and classification through a frozen LM."""
import argparse
import hashlib
import json
import statistics
import time
import uuid
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

from tools import nanojev_native_latent_verification as L
from tools.nanojev_learned_latent_recovery import PROMPTS


class Channel(nn.Module):
    def __init__(self, width, classes, scale):
        super().__init__()
        self.scale = scale
        self.strength = 1.
        self.code = nn.Embedding(classes, width)
        self.combine = nn.Linear(2 * width, width)
        self.predict = nn.Linear(width, classes)
        # Start near the original token embedding. Normalization is fixed.
        with torch.no_grad():
            self.combine.weight[:, :width].copy_(torch.eye(width))
            self.combine.weight[:, width:].copy_(.02 * torch.eye(width))
            self.combine.bias.zero_()

    def forward(self, x, labels):
        code = self.code(labels)[:, None].expand_as(x)
        marked = self.scale * self.combine(torch.cat((x / self.scale, code), -1))
        return marked if self.strength == 1 else torch.lerp(x, marked, self.strength)


def load(a):
    if a.engine == "native":
        from tools import nanojev_qwen_private_verification as N
        L.need(L.file_sha(L.__file__) == N.BASE_SHA, "BASE_SOURCE_DRIFT")
        e = L.Native(a.device, a.threads)
        L.need(e.identity["local_file_sha256"] == N.PINNED_FILES, "PINNED_FILE_HASH_DRIFT")
        return e.model, e, e.identity
    from transformers import Qwen3Config, Qwen3ForCausalLM
    cfg = Qwen3Config(vocab_size=256, hidden_size=96, intermediate_size=192,
                      num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2,
                      head_dim=24, tie_word_embeddings=False)
    model = Qwen3ForCausalLM(cfg).to(a.device)
    return model, None, {"kind": "random_tiny_qwen3", "width": 96, "vocab": 256}


def data(a, engine):
    def encode(s):
        return engine.tok.encode(s, add_special_tokens=False) if engine else list(s.encode())
    def prompt(s):
        return engine.tokenize(s).tolist() if engine else encode(s)
    lines = (a.corpus.read_text(encoding="utf-8-sig").splitlines() if a.corpus else
             PROMPTS["train"] + PROMPTS["calibration"])
    lines = list(dict.fromkeys(s.strip() for s in lines if s.strip()))
    hold = PROMPTS["holdout"][a.offset:a.offset+a.prompts]
    L.need(lines and all(h not in s for h in hold for s in lines), "CORPUS_OR_OVERLAP")
    tokens = encode("\n".join(lines))
    L.need(len(tokens) > a.length, "CORPUS_TOO_SHORT")
    return torch.tensor(tokens, device=a.device), [torch.tensor([prompt(h)], device=a.device) for h in hold]


def sync(device):
    if device == "cuda":
        torch.cuda.synchronize()


def train(model, channel, tokens, a, progress):
    optimizer = torch.optim.AdamW(channel.parameters(), lr=a.lr)
    model.requires_grad_(False).eval()
    body = model.model
    if a.checkpoint:
        body.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        body.train()
        L.need(model.config.attention_dropout == 0, "DROPOUT")
    history = []
    start = time.perf_counter()
    for step in range(1, a.steps + 1):
        optimizer.zero_grad(set_to_none=True)
        sums = torch.zeros(3, device=a.device)
        for _ in range(a.accumulate):
            starts = torch.randint(len(tokens)-a.length, (a.batch, 1), device=a.device)
            seq = tokens[starts + torch.arange(a.length+1, device=a.device)]
            labels = torch.randint(a.classes, (a.batch,), device=a.device)
            clean_emb = model.get_input_embeddings()(seq[:, :-1])
            if a.kl:
                with torch.no_grad():
                    ref = body(inputs_embeds=clean_emb, use_cache=False, return_dict=True).last_hidden_state
                    probs = model.get_output_embeddings()(ref).softmax(-1)
            emb = channel(clean_emb, labels)
            hidden = body(inputs_embeds=emb, use_cache=False, return_dict=True).last_hidden_state
            scores = channel.predict(hidden)
            target = labels[:, None].expand(-1, a.length)
            fingerprint = F.cross_entropy(scores.flatten(0, 1), target.reshape(-1))
            logits = model.get_output_embeddings()(hidden)
            language = F.cross_entropy(logits.flatten(0, 1), seq[:, 1:].reshape(-1))
            loss = language + a.weight * fingerprint
            if a.kl:
                alignment = F.kl_div(logits.log_softmax(-1), probs, reduction="batchmean")/a.length
                loss = loss + a.kl * alignment
                del probs, ref, alignment
            loss = loss / a.accumulate
            loss.backward()
            with torch.no_grad():
                sums += torch.stack((language, fingerprint, (scores.argmax(-1)==target).float().mean()))
            del logits, hidden, scores, loss, language, fingerprint, emb
        norm = nn.utils.clip_grad_norm_(channel.parameters(), 1., error_if_nonfinite=True)
        if step == 1:
            for module in (channel.code, channel.combine, channel.predict):
                L.need(module.weight.grad is not None and module.weight.grad.norm().item() > 0, "NO_GRADIENT")
        optimizer.step()
        if step in (1, a.steps) or step % max(1, a.steps//10) == 0:
            lm, ce, acc = (sums/a.accumulate).tolist()
            history.append(dict(step=step, language_ce=lm, class_ce=ce, train_accuracy=acc,
                                grad_norm=float(norm), seconds=time.perf_counter()-start))
            progress(history)
    if a.checkpoint:
        body.gradient_checkpointing_disable()
    model.eval()
    L.need(all(p.grad is None and not p.requires_grad for p in model.parameters()), "BASE_GRAD")
    return history


@torch.inference_mode()
def generate(model, channel, ids, label, mode, budget, eos):
    cache, states, output = None, [], []
    request_ms = 0.
    request_bytes = 0
    for i in range(budget):
        cur = ids if not i else ids.new_tensor([[output[-1]]])
        marked = mode == "every" or (mode == "prompt" and i == 0)
        if marked:
            sync(ids.device.type)
            start = time.perf_counter()
            x = channel(model.get_input_embeddings()(cur), label)
            # On each extra exchange the worker supplies the previous token ID.
            request_bytes += x.numel()*x.element_size() + (4 if i else 0)
            sync(ids.device.type)
            request_ms += 1000*(time.perf_counter()-start)
        else:
            x = model.get_input_embeddings()(cur)
        out = model.model(inputs_embeds=x, past_key_values=cache, use_cache=True, return_dict=True)
        cache = out.past_key_values
        L.need(cache is not None, "MISSING_CACHE")
        h = out.last_hidden_state[:, -1]
        states.append(h)
        t = model.get_output_embeddings()(h).argmax(-1).item()
        output.append(t)
        if t in eos:
            break
    return output, torch.cat(states), request_ms, request_bytes


@torch.inference_mode()
def evaluate(model, channel, prompts, a, eos):
    rows = []
    head = model.get_output_embeddings()
    for j, ids in enumerate(prompts):
        clean, clean_h, _, _ = generate(model, channel, ids, None, "clean", a.new_tokens, eos)
        for repeat in range(a.repeats):
            label = ids.new_tensor([(j*a.repeats + repeat) % a.classes])
            for mode in a.modes:
                tt, h, enc, sent = generate(model, channel, ids, label, mode, a.new_tokens, eos)
                sync(a.device)
                start = time.perf_counter()
                scores = channel.predict(h)
                pred = scores.argmax(-1)
                pooled = scores.mean(0).argmax().item()
                sync(a.device)
                extract = 1000*(time.perf_counter()-start)
                start = time.perf_counter()
                derived = head(h).argmax(-1).tolist()
                head_ms = 1000*(time.perf_counter()-start)
                # Teacher-force the actual returned continuation on the original prompt.
                start = time.perf_counter()
                seq = torch.cat((ids, ids.new_tensor([derived[:-1]])), 1)
                direct_h = model.model(input_ids=seq, use_cache=False, return_dict=True).last_hidden_state
                checked = head(direct_h[0, -len(derived):]).argmax(-1).tolist()
                direct_ms = 1000*(time.perf_counter()-start)
                correct = pred == label
                recovered = pooled == label.item()
                same = derived == clean
                rows.append(dict(mode=mode, prompt=j, trial=repeat, tokens=len(tt),
                    class_correct=int(correct.sum()), first=bool(correct[0]), all_positions=bool(correct.all()),
                    pooled=recovered, preserved=same, joint=same and recovered,
                    strict_joint=same and bool(correct.all()), head_match=derived==tt,
                    control_match=checked==derived,
                    clean_hit=channel.predict(clean_h).mean(0).argmax().item()==label.item(),
                    encode_ms=enc, extract_ms=extract, head_ms=head_ms, direct_ms=direct_ms,
                    requester_compute_ms=enc+extract+head_ms, payload_bytes=sent+h.numel()*h.element_size(),
                    exchanges=len(tt) if mode=="every" else 1,
                    token_bytes=4*(ids.shape[1]+len(tt))))
    return rows


def summarize(rows):
    result = {}
    for mode in sorted(set(r["mode"] for r in rows)):
        rr = [r for r in rows if r["mode"]==mode]
        result[mode] = dict(samples=len(rr),
            token_accuracy=sum(r["class_correct"] for r in rr)/sum(r["tokens"] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("first","all_positions","pooled","preserved","joint",
                                                "strict_joint","head_match","control_match","clean_hit")},
            medians={k:statistics.median(r[k] for r in rr) for k in
                     ("encode_ms","extract_ms","head_ms","requester_compute_ms","direct_ms",
                      "payload_bytes","exchanges","token_bytes")})
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", choices=["native","fixture"], default="native")
    p.add_argument("--device", choices=["cpu","cuda"], default="cpu")
    p.add_argument("--modes", nargs="+", choices=["prompt","every"], default=["prompt","every"])
    p.add_argument("--checkpoint", action="store_true")
    p.add_argument("--corpus", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--load-channel", type=Path, help="Evaluate an existing local channel without retraining")
    p.add_argument("--offset", type=int, default=0, help="Start index in held-out prompt set")
    p.add_argument("--strength", type=float, default=1., help="Evaluation only, interpolate from clean to marked")
    p.add_argument("--save-channel", type=Path, help="Optional local safetensors export of learned modules")
    for name, default in dict(classes=100, steps=100, batch=2, accumulate=1, length=32,
                              new_tokens=12, prompts=8, repeats=2, threads=4, seed=12021).items():
        p.add_argument("--"+name.replace("_","-"), type=int, default=default)
    p.add_argument("--lr", type=float, default=.0005)
    p.add_argument("--kl", type=float, default=0., help="Optional KL penalty against clean next-token distributions")
    p.add_argument("--weight", type=float, default=3.5)
    a = p.parse_args()
    path = a.output or L.ROOT/"runtime/reports/nanojev-latent/NJLV12A"/uuid.uuid4().hex/"report.json"
    report = dict(schema="nanojev.njlv12a.joint.v1", status="RUNNING", security_qualified=False,
                  production_admitted=False, privacy_backend_used=False, completion_binding_proven=False,
                  source_sha256=L.file_sha(__file__), torch=torch.__version__,
                  args={k:str(v) if isinstance(v,Path) else v for k,v in vars(a).items()},
                  scope="HONEST_RECOVERY_ONLY", transport="FP32_PAYLOAD_ONLY_NO_NETWORK_OR_SERIALIZATION")
    print("NJLV12A REPORT", path, flush=True)
    L.save(path, report)
    try:
        L.need(2<=a.classes<=4096 and 0<=a.offset<8 and 1<=a.prompts<=8-a.offset and 0<=a.strength<=1 and min(a.steps,a.batch,a.accumulate,
               a.length,a.new_tokens,a.threads,a.repeats)>0 and 0<a.lr<1 and 0<=a.kl<1e4 and 0<a.weight<1e4, "ARGUMENTS")
        torch.set_num_threads(a.threads)
        torch.manual_seed(a.seed)
        model, engine, report["model"] = load(a)
        model.requires_grad_(False).eval()
        tokens, prompts = data(a, engine)
        report["training_corpus_tokens"] = len(tokens)
        report["corpus_sha256"] = hashlib.sha256(tokens.cpu().numpy().tobytes()).hexdigest()
        scale = model.get_input_embeddings().weight[:2048].square().mean().sqrt().item()
        channel = Channel(model.config.hidden_size, a.classes, scale).to(a.device)
        def progress(history):
            report["training"] = history
            L.save(path, report)
            print("NJLV12A TRAIN", history[-1], flush=True)
        if a.load_channel:
            from safetensors import safe_open
            L.need(a.save_channel is None, "CHOOSE_LOAD_OR_SAVE")
            with safe_open(str(a.load_channel), framework="pt", device="cpu") as f:
                meta = f.metadata()
                L.need(int(meta["classes"]) == a.classes and
                       json.loads(meta["model"]) == report["model"].get("revision", a.engine) and
                       abs(float(meta["scale"])-scale)<1e-6, "CHANNEL_IDENTITY")
                channel.load_state_dict({k:f.get_tensor(k) for k in f.keys()}, strict=True)
            report["channel_sha256"] = L.file_sha(a.load_channel)
        else:
            train(model, channel, tokens, a, progress)
        channel.strength = a.strength
        if a.save_channel:
            from safetensors.torch import save_file
            L.need(not a.save_channel.exists(), "CHANNEL_PATH_EXISTS")
            save_file(channel.state_dict(), str(a.save_channel), metadata={
                "scale":str(scale), "classes":str(a.classes), "source":report["source_sha256"],
                "model":json.dumps(report["model"].get("revision", a.engine))})
            report["channel_sha256"] = L.file_sha(a.save_channel)
        rows = evaluate(model, channel, prompts, a, engine.eos if engine else set())
        report.update(rows=rows, summary=summarize(rows),
                      status="NATIVE_RESEARCH_ONLY" if engine else "FIXTURE_ONLY")
        print(json.dumps(report["summary"], indent=2))
    except Exception as exc:
        report.update(status="BLOCKED_OR_FAILED", error=repr(exc))
        raise
    finally:
        L.save(path, report)
        print("NJLV12A", report["status"], "REPORT", path, flush=True)


if __name__ == "__main__":
    main()
