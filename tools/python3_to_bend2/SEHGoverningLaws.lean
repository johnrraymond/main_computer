import Lean
set_option autoImplicit false
namespace SEHGoverningLaws

-- Independent abstract authorization contract. The observations of JSON shape,
-- proof type and cryptographic verification must be provided by the runtime.
def authAccept (object proofType signature : Bool) : Bool :=
  object && proofType && signature

theorem auth_exact (object proofType signature : Bool) :
    authAccept object proofType signature = true ↔
      object = true ∧ proofType = true ∧ signature = true := by
  cases object <;> cases proofType <;> cases signature <;> decide

theorem nonobject_refused (p v : Bool) : authAccept false p v = false := by rfl

theorem bad_signature_refused (o p : Bool) : authAccept o p false = false := by
  cases o <;> cases p <;> rfl

-- One stream; identity is immutable over its live history. Scope is none for
-- primary and some laboratory ID otherwise. Generation represents a specific
-- authenticated tunnel, not a registry slot reused by a later tunnel.
structure Stream where
  scope : Option Nat
  generation : Nat
  live : Bool
  pending : Bool
  deriving DecidableEq

inductive Op where
  | data | authenticate | retire
  deriving DecidableEq

def step (s : Stream) (scope : Option Nat) (generation : Nat) (op : Op) : Stream :=
  if s.live = true ∧ scope = s.scope ∧ generation = s.generation then
    match op with
    | .data => s
    | .authenticate => {s with pending := false}
    | .retire => {s with live := false, pending := false}
  else s

theorem foreign_scope_inert (s : Stream) (scope : Option Nat) (g : Nat) (op : Op)
    (h : scope ≠ s.scope) : step s scope g op = s := by
  simp [step, h]

theorem stale_generation_inert (s : Stream) (scope : Option Nat) (g : Nat) (op : Op)
    (h : g ≠ s.generation) : step s scope g op = s := by
  simp [step, h]

theorem retired_inert (s : Stream) (scope : Option Nat) (g : Nat) (op : Op)
    (h : s.live = false) : step s scope g op = s := by
  simp [step, h]

theorem identity_preserved (s : Stream) (scope : Option Nat) (g : Nat) (op : Op) :
    (step s scope g op).scope = s.scope ∧ (step s scope g op).generation = s.generation := by
  unfold step
  split <;> cases op <;> exact ⟨rfl, rfl⟩

theorem owner_retires (s : Stream) (h : s.live = true) :
    (step s s.scope s.generation .retire).live = false ∧
    (step s s.scope s.generation .retire).pending = false := by
  simp [step, h]

theorem owner_authenticates (s : Stream) (h : s.live = true) :
    (step s s.scope s.generation .authenticate).pending = false := by
  simp [step, h]

-- Universal safety over arbitrary finite serial histories of this model.
-- Not a proof that Python threads linearize or that a timer is scheduled.
inductive History (initial : Stream) : Stream → Prop where
  | start : History initial initial
  | advance {s : Stream} (prior : History initial s) (scope : Option Nat) (g : Nat) (op : Op) :
      History initial (step s scope g op)

theorem history_identity {initial s : Stream} (h : History initial s) :
    s.scope = initial.scope ∧ s.generation = initial.generation := by
  induction h with
  | start => exact ⟨rfl, rfl⟩
  | @advance state prior scope g op ih =>
    have hs := identity_preserved state scope g op
    exact ⟨hs.1.trans ih.1, hs.2.trans ih.2⟩

theorem history_retired {initial s : Stream} (h : History initial s)
    (dead : initial.live = false) : s = initial := by
  induction h with
  | start => rfl
  | advance prior scope g op ih =>
    rw [ih]
    exact retired_inert initial scope g op dead

-- Public readiness is a projection of primary publication only. No claim
-- about timing, diagnostics authorization, TLS cryptography or side channels.
def publicReady (primary : Bool) (_labCount _payloadBytes : Nat) : Bool := primary

theorem public_ready_noninterference (primary : Bool) (a b c d : Nat) :
    publicReady primary a b = publicReady primary c d := by rfl

#print axioms SEHGoverningLaws.auth_exact
#print axioms SEHGoverningLaws.nonobject_refused
#print axioms SEHGoverningLaws.bad_signature_refused
#print axioms SEHGoverningLaws.foreign_scope_inert
#print axioms SEHGoverningLaws.stale_generation_inert
#print axioms SEHGoverningLaws.retired_inert
#print axioms SEHGoverningLaws.identity_preserved
#print axioms SEHGoverningLaws.owner_retires
#print axioms SEHGoverningLaws.owner_authenticates
#print axioms SEHGoverningLaws.history_identity
#print axioms SEHGoverningLaws.history_retired
#print axioms SEHGoverningLaws.public_ready_noninterference
end SEHGoverningLaws
