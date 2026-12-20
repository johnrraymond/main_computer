# Byzantine Scheduler MCEL app

Operations learned from the BS01 backend (`main_computer/byzantine_scheduler`,
`main_computer/byzantine_ledger`); layout mapped through
`tools/mcel_byzantine_scheduler_layout_oracle.py`, authored before admission.

Views: chats, obligations, findings, remedies, policy. Provisional state
visible wherever chats show (AD12). Findings show strength and scope, never
a bare verdict (AD05). Marking grants eligibility only (AD06); validation
before regeneration; regeneration requires scoped consent (budget, expiry,
max uses); neural suspicion never blackballs (AD07/BS01N). Budget amounts
are integer minor units as decimal strings, never floats.

Backend status: deterministic foundation and composition proven; Hub live
seam exercised in disposable lab. This package is not admitted to production
navigation. Next proof: dev-loop scenario with fake capability contracts
scored against the layout oracle, then FLOG in the real shell.

## Action interplay
- mark-questionable -> chat becomes suspect, obligation created, findings
  view gains scoped entry; marking alone authorizes no remedy (AD06).
- validate-work -> finding with property/scope/strength recorded; clean
  validation clears suspect for that scope only (AD05), adverse finding
  escalates obligation priority, never auto-blackballs (AD07).
- grant-consent -> remedy becomes executable within budget/expiry/max-uses;
  regeneration creates new branch, abandoned branch preserved.
- update-policy preset/window -> obligations reprioritized, questioning
  window recomputed from delivery ticks; provisional state stays visible.
