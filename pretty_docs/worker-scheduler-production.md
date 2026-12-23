# Worker Scheduler Production Implementation

## What exists
- Slot bookkeeping: `main_computer/worker_slot_scheduler.py`
  admit/grow/release/advertisement/invariants, 49 held + 1 open.
- Market advertisement normalization and suffix math:
  `main_computer/worker_market.py`.
- Hub suffix selection and durable advertisement persistence.
- Smoke: `tools/worker_slot_scheduler_smoke.py` PASS on user tree
  2026-12-22, including ready-token advertisement, long-session
  suffix, cache time plot, non-colluding strategy bake-off.
- Hub lab session seam PASS live 2026-12-22:
  beam union advertisers(session), baseline eligibility,
  blacklist excluded, whitelist protected, suffix pricing.

## Measured numbers (qwen4:35b-a3b-q4_K_M, 2026-12-22)
- Prefill p(C)=aC+bC^2, a=2.972ms/token, b=4.77e-9.
  619 tok 3.17s, 9159 tok 27.44s, 18260 tok 55.65s,
  36460 tok 114.76s.
- Decode t(C)=t0+alpha*C, t0=135ms, alpha=2.86us/context-token.
- Caching 9000 ready tokens saves ~27s/request;
  20000 ready saves ~61s/request.
- Long chats benefit most; average saving depends on hit rate.
- Mixed population sim: cachers win more work and earn more
  than defectors at every cacher fraction; defecting loses share.
  Caching is individually preferred, no subsidy needed.

## What to build
1. Cache retention policy in worker runtime:
   preserve sessions >=1000 tokens, long sessions first;
   idle hold 16-30 min; busy release smallest/lowest-value first;
   generating session never evicted.
2. Advertisement updates: ready tokens + prefix hash per session,
   cap ~100 advertised sessions, update on grow/evict/expire,
   Hub ingestion of live advertisements.
3. Maximum-earnings preset: worker chooses preset, scheduler
   sets preserve threshold, idle hold, advertised cap, base/dial
   from calibration and sim; advanced override fields.
4. Native KV reuse: worker inference runtime must actually reuse
   cached prefix; verify time-to-first-token matches claimed
   suffix; lying about cache is fraud, blackball path.
5. Requester controls: baseline reliability, price ceiling,
   speed-vs-cost preference; beam search union advertisers(session),
   filter baseline/eligibility/blacklist, price suffix, pick min.
6. Eviction by value: expected return probability x win
   probability x price minus opportunity cost; release when
   marginal value below opportunity cost.
7. Diagnostics: loud logs, no silent failures, advertisement
   age, eviction reasons, cache hit/miss, time saved realized.

## UI dials (plain English)
- Worker: earn as much as possible (preset) or advanced:
  how long to keep chats, how many chats to advertise, price.
- Requester: minimum reliability, maximum price,
  speed matters more than cost (toggle).

## Proof owed
- Live worker advertisement ingestion in Hub lab.
- Native KV reuse timing vs claimed suffix.
- Best-response sweep with seeds/error bars for optimal claim.
- Real return intervals, occupancy, locality from live traffic.
- Memory cost of holding sessions at scale.

## Boundaries
- Smoke proves bookkeeping and modeled incentives, not native
  KV reuse or global optimum.
- Price function in sims is modeled; re-derive from live market.
- Calibration measured to 36460 tokens; extrapolation beyond
  is unproven.
