import Lean

/-
Source-specific model of the checked SEH admission ledger cutpoints.
The theorem composes the local contracts; interpreting actual C execution as
these contracts is a separate refinement obligation (not an axiom of Lean).
No bound on the number of ledger calls is used.
-/
namespace SEHLedgerComposition
set_option linter.unusedVariables false
set_option maxHeartbeats 1000000

structure Slot where
  len : Nat
  id : List UInt8
  pending : Int
  admin : Int
  bytes : Int

def active (r : Slot) : Int := if r.len = 0 then 0 else 1

def slotValid (r : Slot) : Prop :=
  r.len ≤ 80 ∧ r.id.length = 81 ∧ 0 ≤ r.pending ∧ r.pending ≤ active r ∧
  0 ≤ r.admin ∧ r.admin ≤ active r ∧
  0 ≤ r.bytes ∧ r.bytes ≤ 2097152 * active r

def allValid : List Slot → Prop
  | [] => True
  | r :: rs => slotValid r ∧ allValid rs

def sum (f : Slot → Int) : List Slot → Int
  | [] => 0
  | r :: rs => f r + sum f rs

theorem sum_append (f : Slot → Int) (xs ys : List Slot) :
    sum f (xs ++ ys) = sum f xs + sum f ys := by
  induction xs with
  | nil => simp [sum]
  | cons x xs ih => simp [sum, ih, Int.add_assoc]

theorem sum_frame (f : Slot → Int) (pre post : List Slot) (r : Slot) :
    sum f (pre ++ r :: post) = sum f (pre ++ post) + f r := by
  simp only [sum_append, sum]
  omega

theorem valid_append (xs ys : List Slot) :
    allValid (xs ++ ys) ↔ allValid xs ∧ allValid ys := by
  induction xs with
  | nil => simp [allValid]
  | cons x xs ih => simp [allValid, ih, and_assoc]

theorem active_bounds (r : Slot) : 0 ≤ active r ∧ active r ≤ 1 := by
  unfold active
  split <;> omega

theorem sums_valid (xs : List Slot) (h : allValid xs) :
    0 ≤ sum active xs ∧ sum active xs ≤ (xs.length : Int) ∧
    0 ≤ sum Slot.pending xs ∧ sum Slot.pending xs ≤ sum active xs ∧
    0 ≤ sum Slot.admin xs ∧ sum Slot.admin xs ≤ sum active xs ∧
    0 ≤ sum Slot.bytes xs ∧ sum Slot.bytes xs ≤ 2097152 * sum active xs := by
  induction xs with
  | nil => simp [sum]
  | cons r rs ih =>
    change slotValid r ∧ allValid rs at h
    obtain ⟨hr, hrs⟩ := h
    obtain ⟨_, _, hp0, hp, hd0, hd, hb0, hb⟩ := hr
    obtain ⟨ha0, ha⟩ := active_bounds r
    obtain ⟨a0, a, p0, p, d0, d, b0, b⟩ := ih hrs
    simp only [sum, List.length_cons]
    omega

-- The C lookup loop scans at increasing absolute indices. This relational
-- specification rules out both a later match and a spurious absence.
def firstAt (p : Slot → Bool) (i : Nat) : List Slot → Option Nat
  | [] => none
  | r :: rs => if p r then some i else firstAt p (i + 1) rs

def allMiss (p : Slot → Bool) : List Slot → Prop
  | [] => True
  | r :: rs => p r = false ∧ allMiss p rs

theorem first_none (p : Slot → Bool) (xs : List Slot) (i : Nat) :
    firstAt p i xs = none ↔ allMiss p xs := by
  induction xs generalizing i with
  | nil => simp [firstAt, allMiss]
  | cons r rs ih =>
    cases h : p r <;> simp [firstAt, allMiss, h, ih]

theorem first_some (p : Slot → Bool) (xs : List Slot) (i k : Nat)
    (h : firstAt p i xs = some k) :
    ∃ pre r post, xs = pre ++ r :: post ∧ k = i + pre.length ∧
      p r = true ∧ allMiss p pre := by
  induction xs generalizing i k with
  | nil => simp [firstAt] at h
  | cons r rs ih =>
    cases hr : p r with
    | true =>
      have hik : i = k := by simpa [firstAt, hr] using h
      exact ⟨[], r, rs, rfl, by simp [hik], hr, trivial⟩
    | false =>
      have hh : firstAt p (i + 1) rs = some k := by
        simpa [firstAt, hr] using h
      obtain ⟨pre, chosen, post, heq, hk, hm, hpre⟩ := ih (i + 1) k hh
      refine ⟨r :: pre, chosen, post, ?_, ?_, hm, ⟨hr, hpre⟩⟩
      · simp [heq]
      · simp only [List.length_cons]
        omega

def slotMatches (id : List UInt8) (n : Nat) (r : Slot) : Bool :=
  decide (r.len = n ∧ r.id.take n = id.take n)

def lookup (id : List UInt8) (n : Nat) (xs : List Slot) : Option Nat :=
  if n = 0 ∨ 80 < n then none else firstAt (slotMatches id n) 0 xs

theorem lookup_refines (id : List UInt8) (n : Nat) (xs : List Slot) :
    (lookup id n xs = none ↔ (n = 0 ∨ 80 < n) ∨ allMiss (slotMatches id n) xs) ∧
    (∀ k, lookup id n xs = some k →
      ∃ pre r post, xs = pre ++ r :: post ∧ k = pre.length ∧
        slotMatches id n r = true ∧ allMiss (slotMatches id n) pre) := by
  by_cases bad : n = 0 ∨ 80 < n
  · simp [lookup, bad]
  · constructor
    · simpa [lookup, bad] using first_none (slotMatches id n) xs 0
    · intro k hk
      have h : firstAt (slotMatches id n) 0 xs = some k := by simpa [lookup, bad] using hk
      simpa using first_some (slotMatches id n) xs 0 k h

-- The admission scan starts at zero and maintains a first-empty index and
-- exact pending/admin sums. The model uses Option for C's -1 sentinel.
def empty (r : Slot) : Bool := decide (r.len = 0)
def pendingContribution (r : Slot) : Int := if r.len = 0 then 0 else r.pending
def adminContribution (r : Slot) : Int := if r.len = 0 then 0 else r.admin

def keep (old next : Option Nat) : Option Nat :=
  match old with
  | none => next
  | some k => some k

def scan (i : Nat) (p d : Int) (free : Option Nat) : List Slot → Int × Int × Option Nat
  | [] => (p, d, free)
  | r :: rs =>
    scan (i + 1) (p + pendingContribution r) (d + adminContribution r)
      (if empty r then keep free (some i) else free) rs

theorem scan_exact (xs : List Slot) (i : Nat) (p d : Int) (free : Option Nat) :
    scan i p d free xs =
      (p + sum pendingContribution xs, d + sum adminContribution xs,
        keep free (firstAt empty i xs)) := by
  induction xs generalizing i p d free with
  | nil => cases free <;> simp [scan, sum, firstAt, keep]
  | cons r rs ih =>
    cases h : empty r <;> cases free <;>
      simp [scan, h, ih, sum, firstAt, keep, Int.add_assoc]

theorem valid_scan_counts (xs : List Slot) (h : allValid xs) :
    sum pendingContribution xs = sum Slot.pending xs ∧
    sum adminContribution xs = sum Slot.admin xs := by
  induction xs with
  | nil => simp [sum]
  | cons r rs ih =>
    change slotValid r ∧ allValid rs at h
    obtain ⟨hr, hrs⟩ := h
    obtain ⟨_, _, hp0, hp, hd0, hd, _, _⟩ := hr
    obtain ⟨ip, ia⟩ := ih hrs
    by_cases hz : r.len = 0
    · have hzeroP : r.pending = 0 := by
        simp [active, hz] at hp
        omega
      have hzeroD : r.admin = 0 := by
        simp [active, hz] at hd
        omega
      simp [sum, pendingContribution, adminContribution, hz, hzeroP, hzeroD, ip, ia]
    · simp [sum, pendingContribution, adminContribution, hz, ip, ia]

theorem scan_refines (xs : List Slot) (h : allValid xs) :
    scan 0 0 0 none xs = (sum Slot.pending xs, sum Slot.admin xs, firstAt empty 0 xs) := by
  obtain ⟨hp, hd⟩ := valid_scan_counts xs h
  simp [scan_exact, keep, hp, hd]

structure State where
  slots : List Slot
  total : Int

def safe (s : State) : Prop :=
  s.slots.length = 64 ∧ allValid s.slots ∧
  sum active s.slots ≤ 64 ∧ sum Slot.pending s.slots ≤ 16 ∧
  sum Slot.admin s.slots ≤ 8 ∧ sum Slot.bytes s.slots ≤ 8388608 ∧
  s.total = sum Slot.bytes s.slots

-- The mathematical preconditions of the selected-record C harness, including
-- the bound on the unmodified 63-record aggregate.
def localPre (rest : List Slot) (old : Slot) (total : Int) : Prop :=
  slotValid old ∧ 0 ≤ sum active rest ∧ sum active rest < 64 ∧
  0 ≤ sum Slot.pending rest ∧ sum Slot.pending rest ≤ sum active rest ∧
  0 ≤ sum Slot.admin rest ∧ sum Slot.admin rest ≤ sum active rest ∧
  0 ≤ sum Slot.bytes rest ∧ sum Slot.bytes rest ≤ 2097152 * sum active rest ∧
  sum Slot.pending rest + old.pending ≤ 16 ∧
  sum Slot.admin rest + old.admin ≤ 8 ∧
  total ≤ 8388608 ∧ total = sum Slot.bytes rest + old.bytes

theorem pre_from_full (pre post : List Slot) (old : Slot) (total : Int)
    (h : safe ⟨pre ++ old :: post, total⟩) : localPre (pre ++ post) old total := by
  obtain ⟨hlen, hv, ha, hp, hd, hb, ht⟩ := h
  have hv' : allValid pre ∧ (slotValid old ∧ allValid post) := by
    simpa only [valid_append, allValid] using hv
  obtain ⟨hpre, hold, hpost⟩ := hv'
  have hrest : allValid (pre ++ post) := (valid_append pre post).2 ⟨hpre, hpost⟩
  obtain ⟨a0, a, p0, p, d0, d, b0, b⟩ := sums_valid (pre ++ post) hrest
  change (pre ++ old :: post).length = 64 at hlen
  simp only [List.length_append, List.length_cons] at hlen
  have h63 : (pre ++ post).length = 63 := by
    simp only [List.length_append]
    omega
  rw [h63] at a
  change sum Slot.pending (pre ++ old :: post) ≤ 16 at hp
  change sum Slot.admin (pre ++ old :: post) ≤ 8 at hd
  change sum Slot.bytes (pre ++ old :: post) ≤ 8388608 at hb
  change total = sum Slot.bytes (pre ++ old :: post) at ht
  rw [sum_frame] at hp hd hb ht
  exact ⟨hold, a0, by omega, p0, p, d0, d, b0, b, hp, hd, by omega, ht⟩

-- These are exactly the aggregate and slot-validity postconditions checked
-- on the arbitrary selected record and the rest summary by CBMC.
def localPost (rest : List Slot) (new : Slot) (total : Int) : Prop :=
  slotValid new ∧ sum active rest + active new ≤ 64 ∧
  sum Slot.pending rest + new.pending ≤ 16 ∧
  sum Slot.admin rest + new.admin ≤ 8 ∧
  sum Slot.bytes rest + new.bytes ≤ 8388608 ∧
  total = sum Slot.bytes rest + new.bytes

theorem post_to_full (pre post : List Slot) (old new : Slot) (before after : Int)
    (h : safe ⟨pre ++ old :: post, before⟩)
    (hlocal : localPost (pre ++ post) new after) :
    safe ⟨pre ++ new :: post, after⟩ := by
  obtain ⟨hlen, hv, _, _, _, _, _⟩ := h
  obtain ⟨hn, ha, hp, hd, hb, ht⟩ := hlocal
  have hv' : allValid pre ∧ (slotValid old ∧ allValid post) := by
    simpa only [valid_append, allValid] using hv
  obtain ⟨hpre, _, hpost⟩ := hv'
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · simpa only [List.length_append, List.length_cons] using hlen
  · exact (valid_append pre (new :: post)).2 ⟨hpre, hn, hpost⟩
  · change sum active (pre ++ new :: post) ≤ 64
    rw [sum_frame]
    exact ha
  · change sum Slot.pending (pre ++ new :: post) ≤ 16
    rw [sum_frame]
    exact hp
  · change sum Slot.admin (pre ++ new :: post) ≤ 8
    rw [sum_frame]
    exact hd
  · change sum Slot.bytes (pre ++ new :: post) ≤ 8388608
    rw [sum_frame]
    exact hb
  · change after = sum Slot.bytes (pre ++ new :: post)
    rw [sum_frame]
    exact ht

-- Source selection uses the actual request, first match, and first free
-- slot. This is the cutpoint's control-level interpretation, not C syntax.
inductive Request where
  | reserve (id : List UInt8) (n : Nat) (admin : Bool)
  | authenticate (id : List UInt8) (n : Nat)
  | charge (id : List UInt8) (n : Nat) (amount : Int)
  | uncharge (id : List UInt8) (n : Nat) (amount : Int)
  | release (id : List UInt8) (n : Nat)

def selected : Request → List Slot → Option Nat
  | .reserve id n _, xs =>
      if n = 0 ∨ 80 < n then none
      else if (lookup id n xs).isSome then none
      else firstAt empty 0 xs
  | .authenticate id n, xs => lookup id n xs
  | .charge id n _, xs => lookup id n xs
  | .uncharge id n _, xs => lookup id n xs
  | .release id n, xs => lookup id n xs

theorem selected_has_frame (req : Request) (xs : List Slot) (k : Nat)
    (h : selected req xs = some k) :
    ∃ pre r post, xs = pre ++ r :: post ∧ k = pre.length := by
  cases req with
  | reserve id n admin =>
    by_cases bad : n = 0 ∨ 80 < n
    · simp [selected, bad] at h
    · cases seen : (lookup id n xs).isSome with
      | true => simp [selected, bad, seen] at h
      | false =>
        have hf : firstAt empty 0 xs = some k := by
          simpa [selected, bad, seen] using h
        obtain ⟨pre, r, post, he, hk, _, _⟩ := first_some empty xs 0 k hf
        exact ⟨pre, r, post, he, by simpa using hk⟩
  | authenticate id n =>
    obtain ⟨pre, r, post, he, hk, _, _⟩ := (lookup_refines id n xs).2 k h
    exact ⟨pre, r, post, he, hk⟩
  | charge id n amount =>
    obtain ⟨pre, r, post, he, hk, _, _⟩ := (lookup_refines id n xs).2 k h
    exact ⟨pre, r, post, he, hk⟩
  | uncharge id n amount =>
    obtain ⟨pre, r, post, he, hk, _, _⟩ := (lookup_refines id n xs).2 k h
    exact ⟨pre, r, post, he, hk⟩
  | release id n =>
    obtain ⟨pre, r, post, he, hk, _, _⟩ := (lookup_refines id n xs).2 k h
    exact ⟨pre, r, post, he, hk⟩

-- Exact successful record transformations, with the guards from the pinned
-- C functions. Invalid/absent/over-budget requests take the refusal step.
-- ID-copy tail and full zeroing on release are represented explicitly.
def copiedId (input old : List UInt8) (n : Nat) : List UInt8 :=
  input.take n ++ old.drop n

def zeroSlot : Slot := ⟨0, List.replicate 81 0, 0, 0, 0⟩

inductive Effect (rest : List Slot) : Request → Slot → Int → Slot → Int → Prop where
  | reserve (old : Slot) (before : Int) (input : List UInt8) (n : Nat) (admin : Bool)
      (emptySlot : old.len = 0) (positive : 0 < n) (bounded : n ≤ 80)
      (inputSize : input.length = 81) (pendingCap : sum Slot.pending rest < 16)
      (adminCap : admin = true → sum Slot.admin rest < 8) :
      Effect rest (.reserve input n admin) old before ⟨n, copiedId input old.id n, 1, if admin then 1 else 0, old.bytes⟩ before
  | authenticate (old : Slot) (before : Int) (id : List UInt8) (n : Nat) (occupied : 0 < old.len) :
      Effect rest (.authenticate id n) old before {old with pending := 0} before
  | charge (old : Slot) (before amount : Int) (id : List UInt8) (n : Nat) (occupied : 0 < old.len)
      (nonnegative : 0 ≤ amount) (streamCap : amount ≤ 2097152 - old.bytes)
      (aggregateCap : amount ≤ 8388608 - before) :
      Effect rest (.charge id n amount) old before {old with bytes := old.bytes + amount} (before + amount)
  | uncharge (old : Slot) (before amount : Int) (id : List UInt8) (n : Nat) (occupied : 0 < old.len)
      (nonnegative : 0 ≤ amount) (owned : amount ≤ old.bytes) :
      Effect rest (.uncharge id n amount) old before {old with bytes := old.bytes - amount} (before - amount)
  | release (old : Slot) (before : Int) (id : List UInt8) (n : Nat) (occupied : 0 < old.len) :
      Effect rest (.release id n) old before zeroSlot (before - old.bytes)

theorem copiedId_length (input old : List UInt8) (n : Nat)
    (hi : input.length = 81) (ho : old.length = 81) (hn : n ≤ 80) :
    (copiedId input old n).length = 81 := by
  simp only [copiedId, List.length_append, List.length_take, List.length_drop, hi, ho]
  have hle : n ≤ 81 := by omega
  simp [Nat.min_eq_left hle] <;> omega

-- Discharge the abstract local contracts from the operation guards and exact
-- field updates, rather than assuming the desired full-state invariant.
theorem effect_post {rest : List Slot} {req : Request} {old new : Slot} {before after : Int}
    (h : Effect rest req old before new after) (hpre : localPre rest old before) :
    localPost rest new after := by
  cases h with
  | reserve old before input n admin he hn h80 hi hpCap haCap =>
    obtain ⟨hv, ra0, ra, rp0, rp, rd0, rd, rb0, rb, hp, hd, hb, ht⟩ := hpre
    obtain ⟨hl, hid, p0, p, d0, d, b0, b⟩ := hv
    simp [active, he] at p d b
    have hid' := copiedId_length input old.id n hi hid h80
    have nz : n ≠ 0 := by omega
    cases admin with
    | false =>
      simp [localPost, slotValid, active, nz, hid'] <;> omega
    | true =>
      have had := haCap rfl
      simp [localPost, slotValid, active, nz, hid'] <;> omega
  | authenticate old before id n ho =>
    obtain ⟨hv, ra0, ra, rp0, rp, rd0, rd, rb0, rb, hp, hd, hb, ht⟩ := hpre
    obtain ⟨hl, hid, p0, p, d0, d, b0, b⟩ := hv
    have nz : old.len ≠ 0 := by omega
    simp [active, nz] at p d b
    simp [localPost, slotValid, active, nz, hid] <;> omega
  | charge old before amount id n ho ha hs hg =>
    obtain ⟨hv, ra0, ra, rp0, rp, rd0, rd, rb0, rb, hp, hd, hb, ht⟩ := hpre
    obtain ⟨hl, hid, p0, p, d0, d, b0, b⟩ := hv
    have nz : old.len ≠ 0 := by omega
    simp [active, nz] at p d b
    simp [localPost, slotValid, active, nz, hid] <;> omega
  | uncharge old before amount id n ho ha hs =>
    obtain ⟨hv, ra0, ra, rp0, rp, rd0, rd, rb0, rb, hp, hd, hb, ht⟩ := hpre
    obtain ⟨hl, hid, p0, p, d0, d, b0, b⟩ := hv
    have nz : old.len ≠ 0 := by omega
    simp [active, nz] at p d b
    simp [localPost, slotValid, active, nz, hid] <;> omega
  | release old before id n ho =>
    obtain ⟨hv, ra0, ra, rp0, rp, rd0, rd, rb0, rb, hp, hd, hb, ht⟩ := hpre
    obtain ⟨hl, hid, p0, p, d0, d, b0, b⟩ := hv
    simp [localPost, slotValid, active, zeroSlot] <;> omega

-- Full array frame, not just equality of an arbitrary scalar summary.
-- Every nonselected record remains the identical record in the same order.
def zeros : Nat → List Slot
  | 0 => []
  | n + 1 => zeroSlot :: zeros n

theorem zeros_length (n : Nat) : (zeros n).length = n := by
  induction n with
  | zero => rfl
  | succ n ih => simp [zeros, ih]

theorem zeros_valid (n : Nat) : allValid (zeros n) := by
  induction n with
  | zero => trivial
  | succ n ih => simp [zeros, allValid, slotValid, zeroSlot, active, ih]

theorem zeros_sum (f : Slot → Int) (h : f zeroSlot = 0) (n : Nat) :
    sum f (zeros n) = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => simp [zeros, sum, h, ih]

def initial : State := ⟨zeros 64, 0⟩

theorem initial_safe : safe initial := by
  unfold safe initial
  rw [zeros_length, zeros_sum active (by rfl),
      zeros_sum Slot.pending (by rfl), zeros_sum Slot.admin (by rfl),
      zeros_sum Slot.bytes (by rfl)]
  exact ⟨rfl, zeros_valid 64, by decide, by decide, by decide, by decide, rfl⟩

-- The exact successful local effects and unchanged refusals are composed
-- over the full array. Refusals are a safety overapproximation (any request
-- may stutter); this is not a proof of successful progress or exact refusal.
-- The mapping of actual C execution to Step still
-- needs a mechanized C semantics/refinement theorem.
inductive Step : State → State → Prop where
  | refusal (s : State) : Step s s
  | update (req : Request) (pre post : List Slot) (old new : Slot) (before after : Int)
      (chosen : selected req (pre ++ old :: post) = some pre.length)
      (h : Effect (pre ++ post) req old before new after) :
      Step ⟨pre ++ old :: post, before⟩ ⟨pre ++ new :: post, after⟩

theorem step_safe {s t : State} (h : Step s t) (hs : safe s) : safe t := by
  cases h with
  | refusal s => exact hs
  | update req pre post old new before after chosen he =>
    exact post_to_full pre post old new before after hs
      (effect_post he (pre_from_full pre post old before hs))

inductive Reachable : State → Prop where
  | initial : Reachable SEHLedgerComposition.initial
  | advance {s t : State} : Reachable s → Step s t → Reachable t

theorem reachable_safe {s : State} (h : Reachable s) : safe s := by
  induction h with
  | initial => exact initial_safe
  | @advance previous next hreach hstep ih => exact step_safe hstep ih

-- Connect the concrete-array invariant to the already accepted abstract
-- theorem's actual state type and safety predicate, not a duplicate name.
def abstractState (s : State) : SEHLedger.LedgerState :=
  ⟨sum active s.slots, sum Slot.pending s.slots, sum Slot.admin s.slots, s.total⟩

theorem full_refines_abstract (s : State) (hs : safe s) :
    SEHLedger.ledgerSafe (abstractState s) := by
  obtain ⟨hlen, hv, ha, hp, hd, hb, ht⟩ := hs
  obtain ⟨a0, a, p0, p, d0, d, b0, b⟩ := sums_valid s.slots hv
  unfold SEHLedger.ledgerSafe abstractState
  dsimp
  omega

theorem history_refines_abstract {s : State} (h : Reachable s) :
    SEHLedger.ledgerSafe (abstractState s) :=
  full_refines_abstract s (reachable_safe h)

#print axioms SEHLedgerComposition.lookup_refines
#print axioms SEHLedgerComposition.first_some
#print axioms SEHLedgerComposition.scan_refines
#print axioms SEHLedgerComposition.pre_from_full
#print axioms SEHLedgerComposition.post_to_full
#print axioms SEHLedgerComposition.selected_has_frame
#print axioms SEHLedgerComposition.effect_post
#print axioms SEHLedgerComposition.reachable_safe
#print axioms SEHLedgerComposition.history_refines_abstract
end SEHLedgerComposition
