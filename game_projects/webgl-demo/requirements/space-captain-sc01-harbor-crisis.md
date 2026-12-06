# SC01 — Harbor Crisis: interconnected gameplay prototype

Status: isolated mock; not a production capability claim. Retain SC00 and all its tests. SC01 introduces pressure and competing objectives rather than additional graphics complexity.

## Intended player experience

The captain receives a distress report about a relief freighter. Harbor's life support will fail after 12 turns. A raider wants cargo and a patrol blocks the port. The player must decide whether to preserve the convoy, rescue the crew, secure replacement supplies, investigate the patrol orders, negotiate or risk combat. Success in one objective need not imply success in the others.

## Authority and rules

- Five locations, symmetric jump routes with displayed fuel costs. Each order consumes one turn. Fuel, credits, shield and hull are finite.
- The raider advances its boarding clock without the player's presence. A shield-powered jammer buys one turn. The raider evaluates a bribe using a simple local profit/risk formula. Two scenario variants change its risk tolerance and the authenticity of the patrol orders.
- The freighter may proceed independently after rescue from the threat. The player can explicitly escort it. Rescue of crew abandons cargo; alternate life-support supplies can be bought at Depot.
- Patrol credentials are not disclosed until the player decodes orders at Relay. Authentic credentials require paid inspection; forged orders can be challenged. No secret scenario fields enter the public observation.
- At Harbor, physically present relief cargo can be delivered only after clearance. The station requires at least two units; delivery on turn 12 precedes the failure check. When the station is saved, the player may conclude the operation. The mock terminates by turn 14 at the latest.
- If forgery has been discovered, after relief the player can publish the evidence or submit it under seal for a payment. These outcomes set different persistent next objectives. They are narrative hooks only: the next adventure is not yet implemented.
- The browser is a projection of `observe`; orders are legal actions exposed by the core. A replay stores scenario identity and accepted actions, then reconstructs state without trusting arbitrary imported world data. Replays expose scenario identity for testing.

## Acceptance

From repository root:

```powershell
node .\game_projects\webgl-demo\tools\gameplay-prototype\crisis\smoke.js
Start-Process (Resolve-Path .\game_projects\webgl-demo\tools\gameplay-prototype\crisis\index.html).Path
```

The smoke verifies eleven scenarios, including combat, alternate supplies, negotiation, rescue, authentic vs forged orders, missed deadline, refused payment, jamming, knowledge/authority, branching political consequences and deterministic replay. It writes an inspectable trace under `runtime/reports/space-captain-crisis/`. The original SC00 smoke remains available. Browser interaction is separately exercised in preparation, not inferred from Node tests.

## What to learn from playtesting

Can the player identify several objectives, understand the time pressure, weigh dissimilar losses and decide whether to investigate or act? Does the outcome feel earned? Would the player follow the next objective? Test without a walkthrough. Revise the scenario if the obvious route dominates; avoid adding technology merely to make the prototype larger.

## Limits

Discrete turns, illustrative prices, fixed deadlines, symbolic map and contact list, deterministic simplified combat and decision policies. The patrol is a rule-based obstacle, not a full autonomous faction. No production runtime, live NanoJev, physical ship geometry, campaign persistence beyond deterministic replay, or human engagement qualification. All constants and scenario outcomes are proposed design choices, not measured game balance. The prototype is intentionally separate from the existing SC00 implementation and can be removed without affecting production.
