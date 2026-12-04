import Lean
set_option autoImplicit false
namespace AdversarialHistory

-- Per logical request; every stage carries the same amount and beneficiary.
-- The model describes requirements, not a claimed Python refinement.
structure Economy where
  available : Int
  held : Int
  charged : Int
  earned : Int
  claimed : Int
  batched : Int
  walletPaid : Int
  bridgePaid : Int

def Safe (s : Economy) (funding : Int) : Prop :=
  0 ≤ s.available ∧ 0 ≤ s.held ∧ 0 ≤ s.charged ∧
  s.available + s.held + s.charged = funding ∧ s.earned = s.charged ∧
  0 ≤ s.claimed ∧ s.claimed ≤ s.earned ∧ 0 ≤ s.batched ∧ s.batched ≤ s.claimed ∧
  0 ≤ s.walletPaid ∧ 0 ≤ s.bridgePaid ∧ s.walletPaid + s.bridgePaid ≤ s.batched

inductive Step : Economy → Economy → Prop where
  | reserve (s : Economy) (n : Int) : 0 ≤ n → n ≤ s.available →
      Step s {s with available := s.available - n, held := s.held + n}
  | refund (s : Economy) (n : Int) : 0 ≤ n → n ≤ s.held →
      Step s {s with available := s.available + n, held := s.held - n}
  | charge (s : Economy) (n : Int) : 0 ≤ n → n ≤ s.held →
      Step s {s with held := s.held - n, charged := s.charged + n, earned := s.earned + n}
  | direct (s : Economy) (n : Int) : 0 ≤ n → n ≤ s.available →
      Step s {s with available := s.available - n, charged := s.charged + n, earned := s.earned + n}
  | claim (s : Economy) (n : Int) : 0 ≤ n → s.claimed + n ≤ s.earned →
      Step s {s with claimed := s.claimed + n}
  | batch (s : Economy) (n : Int) : 0 ≤ n → s.batched + n ≤ s.claimed →
      Step s {s with batched := s.batched + n}
  | wallet (s : Economy) (n : Int) : 0 ≤ n → s.walletPaid + s.bridgePaid + n ≤ s.batched →
      Step s {s with walletPaid := s.walletPaid + n}
  | bridge (s : Economy) (n : Int) : 0 ≤ n → s.walletPaid + s.bridgePaid + n ≤ s.batched →
      Step s {s with bridgePaid := s.bridgePaid + n}
  | retry (s : Economy) : Step s s
  | rollback (s : Economy) : Step s s

theorem initial (f : Int) (h : 0 ≤ f) : Safe ⟨f,0,0,0,0,0,0,0⟩ f := by
  simp [Safe, h]

theorem preserves {s t : Economy} {f : Int} (h : Safe s f) (a : Step s t) : Safe t f := by
  cases a <;> simp [Safe] at * <;> omega

inductive History (origin : Economy) : Economy → Prop where
  | nil : History origin origin
  | next {s t : Economy} : History origin s → Step s t → History origin t

theorem history {s t : Economy} {f : Int} (h : Safe s f) (hs : History s t) : Safe t f := by
  induction hs with
  | nil => exact h
  | next _ step ih => exact preserves ih step

theorem no_unbacked_payment {s t : Economy} {f : Int} (h : Safe s f) (hs : History s t) :
    t.walletPaid + t.bridgePaid ≤ t.charged ∧ t.charged ≤ f := by
  have hh := history h hs
  simp [Safe] at hh
  omega

theorem fabricated_earning : ¬ Safe ⟨3,0,2,3,0,0,0,0⟩ 5 := by unfold Safe; decide

theorem duplicated_claim : ¬ Safe ⟨3,0,2,2,4,0,0,0⟩ 5 := by unfold Safe; decide

theorem duplicated_batch : ¬ Safe ⟨3,0,2,2,2,4,0,0⟩ 5 := by unfold Safe; decide

theorem duplicated_payment : ¬ Safe ⟨3,0,2,2,2,2,2,2⟩ 5 := by unfold Safe; decide

-- Abstract authorization is a tuple, not a bearer of arbitrary authority.
structure Authority where
  owner : Nat
  scope : Nat
  generation : Nat
  live : Bool
  deriving DecidableEq

def permits (current presented : Authority) : Prop :=
  current.live = true ∧ presented = current

instance (current presented : Authority) : Decidable (permits current presented) :=
  inferInstanceAs (Decidable (current.live = true ∧ presented = current))

theorem no_foreign_owner (c p : Authority) (h : permits c p) : p.owner = c.owner := by
  rw [h.2]

theorem no_foreign_scope (c p : Authority) (h : permits c p) : p.scope = c.scope := by
  rw [h.2]

theorem no_stale_generation (c p : Authority) (h : permits c p) : p.generation = c.generation := by
  rw [h.2]

theorem no_revoked_authority (c p : Authority) (h : c.live = false) : ¬ permits c p := by
  simp [permits, h]

def fence (c p : Authority) : Authority :=
  if permits c p then {c with live := false} else c

theorem foreign_fence_inert (c p : Authority) (h : p ≠ c) : fence c p = c := by
  have hn : ¬ permits c p := fun hp => h hp.2
  simp [fence, hn]

theorem stale_fence_inert (c p : Authority) (h : p.generation ≠ c.generation) : fence c p = c := by
  apply foreign_fence_inert
  intro he
  exact h (congrArg Authority.generation he)

theorem fence_never_resurrects (c p : Authority) (h : c.live = false) : (fence c p).live = false := by
  simp [fence, no_revoked_authority c p h, h]

-- Exact intent binding includes reservation identity on retries. A prior
-- receipt alone does not authorize a mismatched request.
structure Intent where
  account : Nat
  request : Nat
  session : Nat
  worker : Nat
  amount : Nat
  reservation : Nat
  deriving DecidableEq

def replay (prior presented : Intent) : Bool := decide (prior = presented)

theorem replay_binds_reservation (p q : Intent) (h : replay p q = true) : p.reservation = q.reservation := by
  have he : p = q := of_decide_eq_true h
  exact congrArg Intent.reservation he

theorem changed_reservation_rejected : replay ⟨1,2,3,4,5,6⟩ ⟨1,2,3,4,5,7⟩ = false := by decide

-- Model of the immutable intent of a newly committed financial receipt.
structure ReceiptIntent where
  account : Nat
  wallet : Nat
  request : Nat
  session : Nat
  run : Nat
  worker : Nat
  beneficiary : Nat
  amount : Nat
  unit : Nat
  reservation : Option Nat
  partition : Nat
  maxPrice : Option Nat
  deriving DecidableEq

def receiptReplay (committed presented : ReceiptIntent) : Bool :=
  decide (committed = presented)

theorem receipt_exact_intent (c p : ReceiptIntent) (h : receiptReplay c p = true) : c = p := by
  exact of_decide_eq_true h

theorem receipt_identical (c : ReceiptIntent) : receiptReplay c c = true := by
  simp [receiptReplay]

theorem receipt_conflicting_intent (c p : ReceiptIntent) (h : c ≠ p) : receiptReplay c p = false := by
  simp [receiptReplay, h]

theorem receipt_beneficiary_binding (c p : ReceiptIntent) (h : receiptReplay c p = true) : c.beneficiary = p.beneficiary := by
  exact congrArg ReceiptIntent.beneficiary (receipt_exact_intent c p h)

theorem receipt_wallet_binding (c p : ReceiptIntent) (h : receiptReplay c p = true) : c.wallet = p.wallet := by
  exact congrArg ReceiptIntent.wallet (receipt_exact_intent c p h)

theorem receipt_hold_binding (c p : ReceiptIntent) (h : receiptReplay c p = true) : c.reservation = p.reservation := by
  exact congrArg ReceiptIntent.reservation (receipt_exact_intent c p h)

#print axioms initial
#print axioms preserves
#print axioms history
#print axioms no_unbacked_payment
#print axioms fabricated_earning
#print axioms duplicated_claim
#print axioms duplicated_batch
#print axioms duplicated_payment
#print axioms no_foreign_owner
#print axioms no_foreign_scope
#print axioms no_stale_generation
#print axioms no_revoked_authority
#print axioms foreign_fence_inert
#print axioms stale_fence_inert
#print axioms fence_never_resurrects
#print axioms replay_binds_reservation
#print axioms changed_reservation_rejected
#print axioms receipt_exact_intent
#print axioms receipt_identical
#print axioms receipt_conflicting_intent
#print axioms receipt_beneficiary_binding
#print axioms receipt_wallet_binding
#print axioms receipt_hold_binding
end AdversarialHistory
