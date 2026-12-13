import Lean
set_option autoImplicit false
namespace StableHubGoverningLaws

-- Authoritative, immutable request identity; values are exact integer credit wei.
structure Intent where
  requester : Nat
  wallet : Nat
  request : Nat
  session : Nat
  worker : Nat
  run : Nat
  partition : Nat
  unit : Nat
  amount : Nat
  maximum : Option Nat
  deriving DecidableEq

def replay (stored submitted : Intent) : Bool := decide (stored = submitted)

theorem replay_exact (a b : Intent) : replay a b = true ↔ a = b := by
  simp [replay]

theorem wallet_conflict (a b : Intent) (h : a.wallet ≠ b.wallet) : replay a b = false := by
  have hn : a ≠ b := fun e => h (congrArg Intent.wallet e)
  simp [replay, hn]

theorem run_conflict (a b : Intent) (h : a.run ≠ b.run) : replay a b = false := by
  have hn : a ≠ b := fun e => h (congrArg Intent.run e)
  simp [replay, hn]

theorem partition_conflict (a b : Intent) (h : a.partition ≠ b.partition) : replay a b = false := by
  have hn : a ≠ b := fun e => h (congrArg Intent.partition e)
  simp [replay, hn]

theorem maximum_conflict (a b : Intent) (h : a.maximum ≠ b.maximum) : replay a b = false := by
  have hn : a ≠ b := fun e => h (congrArg Intent.maximum e)
  simp [replay, hn]

-- Model a single reserved obligation with immutable identity and a one-way lifecycle.
inductive Phase where
  | held | released | charged | claimed | batched | settled
  deriving DecidableEq
structure Obligation where
  intent : Intent
  phase : Phase
  deriving DecidableEq
inductive Action where
  | release | charge | claim | batch | settle
  deriving DecidableEq

def advance (p : Phase) (a : Action) : Phase :=
  match p, a with
  | .held, .release => .released
  | .held, .charge => .charged
  | .charged, .claim => .claimed
  | .claimed, .batch => .batched
  | .batched, .settle => .settled
  | _, _ => p

def step (r : Obligation) (i : Intent) (a : Action) : Obligation :=
  if r.intent = i then {r with phase := advance r.phase a} else r

theorem foreign_intention_inert (r : Obligation) (i : Intent) (a : Action)
    (h : r.intent ≠ i) : step r i a = r := by simp [step, h]

theorem step_identity (r : Obligation) (i : Intent) (a : Action) : (step r i a).intent = r.intent := by
  unfold step
  split <;> rfl

theorem released_inert (r : Obligation) (i : Intent) (a : Action) (h : r.phase = .released) : step r i a = r := by
  cases r with
  | mk intent phase =>
    change phase = .released at h
    subst phase
    unfold step
    split <;> cases a <;> rfl

theorem settled_inert (r : Obligation) (i : Intent) (a : Action) (h : r.phase = .settled) : step r i a = r := by
  cases r with
  | mk intent phase =>
    change phase = .settled at h
    subst phase
    unfold step
    split <;> cases a <;> rfl

inductive History (initial : Obligation) : Obligation → Prop where
  | start : History initial initial
  | next {s : Obligation} (prior : History initial s) (i : Intent) (a : Action) : History initial (step s i a)

theorem history_identity {initial final : Obligation} (h : History initial final) : final.intent = initial.intent := by
  induction h with
  | start => rfl
  | @next state prior i a ih => exact (step_identity state i a).trans ih

theorem history_released {initial final : Obligation} (h : History initial final) (hr : initial.phase = .released) : final = initial := by
  induction h with
  | start => rfl
  | next prior i a ih => rw [ih]; exact released_inert initial i a hr

theorem history_settled {initial final : Obligation} (h : History initial final) (hs : initial.phase = .settled) : final = initial := by
  induction h with
  | start => rfl
  | next prior i a ih => rw [ih]; exact settled_inert initial i a hs

-- Per-obligation economic value, not a global aggregate without identity.
def buckets (r : Obligation) : Nat × Nat × Nat :=
  match r.phase with
  | .held => (0, r.intent.amount, 0)
  | .released => (r.intent.amount, 0, 0)
  | _ => (0, 0, r.intent.amount)
def value (r : Obligation) : Nat := (buckets r).1 + (buckets r).2.1 + (buckets r).2.2

theorem value_exact (r : Obligation) : value r = r.intent.amount := by
  cases r with
  | mk i p => cases p <;> simp [value, buckets]

theorem history_value {initial final : Obligation} (h : History initial final) : value final = value initial := by
  rw [value_exact, value_exact, history_identity h]

-- Claim selectors are normalized sets represented by canonical lists.
-- The empty selector denotes the distinct select-all operation.
def claimReplay (stored submitted : List Nat) : Bool := decide (stored = submitted)
theorem claim_replay_exact (a b : List Nat) : claimReplay a b = true ↔ a = b := by simp [claimReplay]
theorem claim_conflict (a b : List Nat) (h : a ≠ b) : claimReplay a b = false := by simp [claimReplay, h]
theorem select_all_conflict (x : Nat) (xs : List Nat) : claimReplay [] (x :: xs) = false := by simp [claimReplay]

-- Distinct account identities: a debit to one account cannot become a debit to another.
def change (ledger : Nat → Int) (owner : Nat) (delta : Int) : Nat → Int :=
  fun account => if account = owner then ledger account + delta else ledger account

theorem foreign_account_inert (ledger : Nat → Int) (owner other : Nat) (delta : Int)
    (h : other ≠ owner) : change ledger owner delta other = ledger other := by simp [change, h]

theorem owner_exact (ledger : Nat → Int) (owner : Nat) (delta : Int) : change ledger owner delta owner = ledger owner + delta := by simp [change]

#print axioms StableHubGoverningLaws.replay_exact
#print axioms StableHubGoverningLaws.wallet_conflict
#print axioms StableHubGoverningLaws.run_conflict
#print axioms StableHubGoverningLaws.partition_conflict
#print axioms StableHubGoverningLaws.maximum_conflict
#print axioms StableHubGoverningLaws.foreign_intention_inert
#print axioms StableHubGoverningLaws.step_identity
#print axioms StableHubGoverningLaws.released_inert
#print axioms StableHubGoverningLaws.settled_inert
#print axioms StableHubGoverningLaws.history_identity
#print axioms StableHubGoverningLaws.history_released
#print axioms StableHubGoverningLaws.history_settled
#print axioms StableHubGoverningLaws.value_exact
#print axioms StableHubGoverningLaws.history_value
#print axioms StableHubGoverningLaws.claim_replay_exact
#print axioms StableHubGoverningLaws.claim_conflict
#print axioms StableHubGoverningLaws.select_all_conflict
#print axioms StableHubGoverningLaws.foreign_account_inert
#print axioms StableHubGoverningLaws.owner_exact
end StableHubGoverningLaws
