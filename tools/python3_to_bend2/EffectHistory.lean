import Lean
set_option autoImplicit false
namespace EffectHistory

-- Abstract serialized resource and ledger effects. The witness campaign
-- checks selected production transitions against these conservation laws.
-- No theorem here assumes that all Python executions refine this model.
structure State where
  available : Int
  held : Int
  records : Int
  queued : Int
  inFlight : Int
  reserved : Int

def Inv (s : State) (total cap : Int) : Prop :=
  0 ≤ s.available ∧ 0 ≤ s.held ∧ s.available + s.held = total ∧
  s.records = s.held ∧ 0 ≤ s.queued ∧ 0 ≤ s.inFlight ∧
  s.reserved = s.queued + s.inFlight ∧ s.reserved ≤ cap

inductive Step (cap : Int) : State → State → Prop where
  | hold (s : State) (n : Int) : 0 ≤ n → n ≤ s.available →
      Step cap s {s with available := s.available - n, held := s.held + n, records := s.records + n}
  | release (s : State) (n : Int) : 0 ≤ n → n ≤ s.held →
      Step cap s {s with available := s.available + n, held := s.held - n, records := s.records - n}
  | offer (s : State) (n : Int) : 0 ≤ n → s.reserved + n ≤ cap →
      Step cap s {s with queued := s.queued + n, reserved := s.reserved + n}
  | dispatch (s : State) (n : Int) : 0 ≤ n → n ≤ s.queued →
      Step cap s {s with queued := s.queued - n, inFlight := s.inFlight + n}
  | finish (s : State) (n : Int) : 0 ≤ n → n ≤ s.inFlight →
      Step cap s {s with inFlight := s.inFlight - n, reserved := s.reserved - n}
  | discard (s : State) (n : Int) : 0 ≤ n → n ≤ s.queued →
      Step cap s {s with queued := s.queued - n, reserved := s.reserved - n}
  | retry (s : State) : Step cap s s
  | rollback (s : State) : Step cap s s

theorem initial (total cap : Int) (ht : 0 ≤ total) (hc : 0 ≤ cap) :
    Inv ⟨total,0,0,0,0,0⟩ total cap := by
  simp [Inv, ht, hc]

theorem preserves {s t : State} {total cap : Int} (h : Inv s total cap) (step : Step cap s t) :
    Inv t total cap := by
  cases step <;> simp [Inv] at * <;> omega

inductive History (cap : Int) (origin : State) : State → Prop where
  | nil : History cap origin origin
  | next {t u : State} : History cap origin t → Step cap t u → History cap origin u

theorem history {s t : State} {total cap : Int} (h : Inv s total cap) (steps : History cap s t) :
    Inv t total cap := by
  induction steps with
  | nil => exact h
  | next _ step ih => exact preserves ih step

-- Explicit algebraic counterexamples for the missing effects. They are
-- independent of the concrete Python mutation witnesses in the other file.
theorem missing_hold_record_violates : ¬ Inv ⟨2,1,0,0,0,0⟩ 3 2 := by unfold Inv; decide

theorem lost_release_violates : ¬ Inv ⟨3,0,0,0,0,1⟩ 3 2 := by unfold Inv; decide

theorem premature_release_violates : ¬ Inv ⟨3,0,0,0,1,0⟩ 3 2 := by unfold Inv; decide

-- Destination identity, not just the presence of an admissible tunnel.
def sendTarget (selected : Option Nat) (owner : Nat) : Option Nat :=
  if selected = some owner then selected else none

theorem send_uses_owner (selected : Option Nat) (owner delivered : Nat)
    (h : sendTarget selected owner = some delivered) :
    delivered = owner ∧ selected = some owner := by
  by_cases hsel : selected = some owner
  · simp [sendTarget, hsel] at h
    exact ⟨h.symm, hsel⟩
  · simp [sendTarget, hsel] at h

theorem absent_refused (owner : Nat) : sendTarget none owner = none := by
  simp [sendTarget]

-- One earning/batch: a wallet credit and an external payout request are
-- mutually exclusive. Retrying or rolling back does not create a new claim.
structure PayoutState where
  wallet : Int
  bridgeClaims : Int

def Exclusive (s : PayoutState) : Prop :=
  0 ≤ s.wallet ∧ 0 ≤ s.bridgeClaims ∧ s.wallet + s.bridgeClaims ≤ 1

inductive PayoutStep : PayoutState → PayoutState → Prop where
  | credit (s : PayoutState) : s.wallet = 0 → s.bridgeClaims = 0 →
      PayoutStep s {s with wallet := 1}
  | bridge (s : PayoutState) : s.wallet = 0 → s.bridgeClaims = 0 →
      PayoutStep s {s with bridgeClaims := 1}
  | retry (s : PayoutState) : PayoutStep s s
  | rollback (s : PayoutState) : PayoutStep s s

theorem payout_initial : Exclusive ⟨0,0⟩ := by unfold Exclusive; decide

theorem payout_preserves {s t : PayoutState} (h : Exclusive s) (step : PayoutStep s t) :
    Exclusive t := by
  cases step <;> simp [Exclusive] at * <;> omega

inductive PayoutHistory (origin : PayoutState) : PayoutState → Prop where
  | nil : PayoutHistory origin origin
  | next {t u : PayoutState} : PayoutHistory origin t → PayoutStep t u → PayoutHistory origin u

theorem payout_history {s t : PayoutState} (h : Exclusive s) (steps : PayoutHistory s t) :
    Exclusive t := by
  induction steps with
  | nil => exact h
  | next _ step ih => exact payout_preserves ih step

theorem double_payout_violates : ¬ Exclusive ⟨1,1⟩ := by unfold Exclusive; decide

#print axioms initial
#print axioms preserves
#print axioms history
#print axioms missing_hold_record_violates
#print axioms lost_release_violates
#print axioms premature_release_violates
#print axioms send_uses_owner
#print axioms absent_refused
#print axioms payout_initial
#print axioms payout_preserves
#print axioms payout_history
#print axioms double_payout_violates
end EffectHistory
