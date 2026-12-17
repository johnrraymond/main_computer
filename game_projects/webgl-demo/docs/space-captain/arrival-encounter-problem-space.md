# Space Captain — Arrival encounters and the Holodeck problem space

Status: governing design direction; not a claim of implemented or qualified gameplay. This document extends the SC29J5 preparation work. It does not replace the evidence or limitations recorded in [SC29J5 preparation](sc29j5-preparation.md).

## 1. The objective

A captain travels through an evolving universe, not through a sequence of authored levels. Arrival at a destination creates the opportunity to encounter places, people, other captains, civilizations, discoveries and events. The captain's decisions can change the trajectory of the ship, the people encountered and the wider civilization simulation.

The Holodeck prepares the captain for possible futures. During travel it projects plausible conditions at the intended destination from the captain's knowledge, generates exercises, and lets the captain practice responding. Clicking Holodeck should generate and launch an executable encounter, not merely display a description, select a camera angle, or retrieve a fixed level. When stationary it can rehearse a plausible local event or hypothetical journey. The player must understand which universe, location and time are hypothetical.

The live arrival and the rehearsal are two executions of the same encounter mechanics. They are not two independent worlds with incompatible physics or political rules. A rehearsal must never commit changes to live state or disclose the actual hidden future.

## 2. What a captain can encounter

Arrival may be routine, beneficial, ambiguous or dangerous. The scenario generator must not assume that every journey ends in an emergency or battle. Ordinary interactions establish the baseline against which exceptional conditions become meaningful.

| Encounter family | Examples | Consequential decisions |
| --- | --- | --- |
| Exploration and discovery | Uncharted world, ruins, scientific anomaly, unfamiliar technology | Survey, land, study, report, protect, claim where lawful, withdraw |
| Port and commerce | Station visit, refuelling, merchant ship, resource exchange, transport opportunity | Trade, provision, negotiate access, accept or decline a contract |
| Rescue and medicine | Distress call, lost expedition, damaged ship, epidemic | Assess risk, assist, evacuate, quarantine, allocate scarce resources |
| Infrastructure and environment | Failing life support, industrial accident, contaminated settlement, natural disaster | Repair, isolate, reroute resources, coordinate assistance, evacuate |
| Social and institutional | Local dispute, political succession, corruption, competing authorities | Investigate, mediate, recognize authority, remain neutral, depart |
| First contact and diplomacy | Unknown civilization, unaligned government, diplomatic invitation | Establish communication, build trust, negotiate cooperation or treaty access |
| Inter-captain competition | Rival explorer, competing merchant, diplomatic rival, disputed discovery | Cooperate, compete, share or withhold information, negotiate, leave |
| Security and conflict | Hostile interception, threat to colony, boarding encounter, coercive rival | Communicate, seek assistance, defend, disengage, negotiate |
| Mixed conditions | Rival diplomatic mission during infrastructure failure; rescue in disputed territory | Balance urgency, resources, objectives, legitimacy and commitments |

These are a taxonomy of situations, not a requirement to implement a separate scripted mission for every row. The goal is to produce many situations from a small set of shared mechanics. Some arrivals should have no special event.

## 3. Other captains are actors, not scenery

Other captains exist and act independently of the focal player. They may be friendly, hostile, neutral, unaffiliated, unknown, or attached to a civilization whose relationship with the player's civilization changes. A rival can become a partner; a friendly captain can disagree on priorities. An individual captain's interests and loyalties are not necessarily identical to their government's objectives.

A captain can arrive before, with, or after another captain. Travel, availability, capability, information, commitments and orders must constrain which actors can plausibly participate. The live universe must determine actual presence; the Holodeck may project alternative plausible arrivals without asserting them as fact. Do not spawn a persistent rival merely because a mission needs one, teleport an existing ship, or invent resources the actor cannot access.

The target actor model distinguishes:

- Individual captain and crew: survival, ship capabilities, assignment, knowledge, disposition, loyalties and personal objectives.
- Government and institutions: authority, resources, commitments, regime security, policy, strategic objectives and ability to authorize agreements.
- Local factions and populations: distinct interests, material needs, legitimacy, influence and capacity to act.
- Independent actors: merchants, explorers, organizations and other entities not necessarily controlled by a major polity.

These are target concepts; extend the native actor model only where a capability is actually missing. Reuse the existing deterministic captain and institutional policy interfaces. A neural policy can improve decisions or express motivations, but cannot bypass the same legal actions or create authoritative facts. A human playing Union should not have to play opposing captains' turns.

## 4. Civilizations, sovereignty and changing alignment

Civilizations are not just hostile targets or allies assigned at world creation. The universe should support civilizations that are independent and unaligned, as well as those aligned with a major power or coalition. Unknown is an observer's information state, not a diplomatic stance. Unclaimed territory is not an independent civilization. A neutral government can have active trade relationships without a military alliance. An alliance does not imply annexation, obedience, shared ownership or agreement on every question.

Relationships should be persistent, directed where appropriate, and capable of changing through actual events. Relevant dimensions include recognition, access rights, trade, trust, grievances, security cooperation, hostility and formal commitments. Use explicit conditions for agreements, authorized parties, obligations and implementation; a favorable conversation alone must not create a binding treaty. Alliance proposals may be refused, countered, fulfilled, broken or superseded. Distinguish a captain's ability to negotiate from institutional authority to ratify and enforce an agreement.

For example, Union arrives at an independent mining civilization. Another civilization's captain is already seeking privileged access to its ore production. The local government wants security and independence, the merchants want broader markets, a local faction opposes foreign military access, and Union wants a cooperative relationship. Both captains have limited resources and knowledge. If the colony suffers a power shortage, assistance may affect trust and negotiating leverage; it does not guarantee an alliance. If an agreement is signed and implemented, actual port permissions, trade flows, obligations or strategic options change in the 4X universe. Competing actors can respond through their own policy and legitimate actions.

The current Origins starting law is narrower: three home civilizations and initially unowned, unpopulated frontier systems (see [SC29H2](sc29h2_open_frontier.md)). It is not evidence of an existing procedurally generated independent-civilization or dynamic alliance system. Independent inhabited systems, contact, negotiated alignment and institutional ratification require explicit native capability discovery and, where absent, implementation. Never reinterpret an empty frontier system as a populated independent civilization merely to satisfy a scenario template.

## 5. Composition and causality

An encounter is a bounded projection of an evolving situation, not a story pasted on top of the universe. Compose it from compatible parts:

| Dimension | Required information |
| --- | --- |
| Place | Actual system and environment identity; geometry, access, connectivity, available scene assets |
| Actors | Participants, location, capacity, authority, relationships, information and objectives |
| Conditions | Resources, damage, infrastructure, hazards, opportunities, ongoing activity |
| Event law | Preconditions, triggering changes, causal dependencies and evolution over time |
| Interventions | Legal actions at strategic, delegated or first-person scale, with costs and effects |
| Outcomes | Success, partial success, failure, withdrawal, unresolved conditions and wider consequences |

The same location can support commercial negotiations, a political dispute, a rescue or an ordinary visit. A damaged generator may disable ventilation, leading to declining oxygen, restricted intervention time and competing evacuation priorities. An infrastructure shortage may also affect the willingness of a government to accept trade or security cooperation. Compound scenarios should arise from compatible dependencies rather than arbitrary stacking of crises.

Start with the smallest set of native mechanics and scene capabilities that can support a real encounter. Candidate environments include starships, stations, settlements, industrial sites and unexplored planetary surfaces. Their availability is a design goal, not a claim that the current scene runtime implements all five. Prefer shared mechanics and parameterized assets over a new engine or parallel simulation for each environment.

## 6. Mathematical generation, uncertainty and viability

The generator consumes the captain's observation and the known travel plan (or an explicitly hypothetical local context), projects to the relevant arrival horizon, enumerates compatible event/actor combinations, and checks each against legal actions, resource balances, timing, geometry, information and authority. It must distinguish facts known to the captain from uncertain hypotheses and simulator-only truth. An unseen rival can be represented as a plausible hypothetical type or conditional event; its true location or secret objective must not leak from the live simulator.

Mathematical viability is not just shortest-path solvability. A rescue needs reachable people, suitable equipment and sufficient time; diplomacy needs an authorized counterpart, mutually feasible offers and a response model; cooperation needs real commitments and capacity. Where a scenario has a solvable objective, demonstrate a legal executable trajectory to at least one acceptable outcome. An impossible rescue or unwinnable negotiation can still be a useful exercise if withdrawal, mitigation or accepting loss is the real objective; do not claim that requesting help establishes rescue or that offering an alliance secures one. Reject unsupported action/effect combinations and distinguish blocked generation from a deliberately adverse scenario.

Rank candidate exercises by likelihood where calibrated evidence exists, consequence severity, preparation value, uncertainty and relevance to current decisions. Until probabilities and learning gains are measured, label rankings as heuristic or constraint-based rather than statistical predictions. Include routine cases, plausible alternatives, and high-consequence contingencies. Avoid repeatedly presenting the same three cases with superficial changes. Seeded generation and reproducible receipts should make outcomes auditable.

## 7. One universe, two scales of action

The 4X simulation governs the persistent strategic situation. The first-person environment gives the captain a local means of acting in it. Strategic options may include coordinating a response remotely, delegating to crew, landing personally, negotiating, or declining intervention. Entering a 3D encounter should be warranted by the situation; a routine trade need not become an FPS mission.

A generated first-person scene must bind to the same actors, location, resources, time and objectives as the strategic encounter. For live play, accepted actions and elapsed simulation time flow through existing native authority and receipts. Loss of the ship, mission failure, resource consumption or political commitments cannot be ignored when returning to the bridge. A rehearsal uses isolated hypothetical state and produces a training receipt only. Both modes should apply the same causal action semantics, while preserving their different commitment rules.

The existing gameplay-pack runtime and scene adapters are the intended execution surface. Reuse validated commands and existing assets; do not allow generated JavaScript direct access to the live campaign, renderer internals, filesystem or network. A neural model may propose a compatible scenario composition, dialogue, personality or presentation using a constrained contract. It is not the authority on physics, inventory, legal orders, diplomatic commitments or final outcomes. The current opening-shuttle pack and main-ship bay command harness demonstrate limited capabilities, not general procedural scene execution.

## 8. Holodeck preparation and qualification

The rehearsal lifecycle is: observe -> project -> compose -> verify -> compile -> execute -> grade -> retain evidence. Clicking Holodeck runs this lifecycle on demand. Generation during travel may offer preparation relevant to the destination. Generating another scenario should vary meaningful conditions or actor objectives, not only wording. Rehearsal is optional, and the live event is neither guaranteed to occur nor required to match the exercise. No knowledge of hidden live events should be obtained by rehearsing repeatedly.

The current SC29J5 preparation implementation generates damaged-return, rescue-diversion and compound navigation exercises using the focal captain's observed graph, fuel and supply constraints. Its direct generation path compiles strategic decision graphs into pack handlers and grades results without committing a campaign order. The 100-seed smoke reported 1,700 journeys, 5,100 exercises and 138,609 states with zero neural calls; preparation benefit was explicitly unmeasured. The three families do not constitute broad arrival generation. The existing browser smoke is not proof of autonomous 3D scene generation. Native Windows click-to-play qualification remains separate from the mathematical results.

The next implementation should be driven by playable vertical slices and evidence rather than speculative framework construction. First audit native state/commands, observation boundaries and existing scene adapters against this document. Then select a supported physical encounter and a multi-actor interaction that materially changes strategic options. Add the minimum shared mechanics needed to execute them. Expand to independent civilization and alliance encounters only with real native identity, authority, negotiation and persistent consequence support. For each slice, qualify the actual click-to-generation-to-execution path, not only generated metadata or a command harness.

Acceptance should establish that:

- The same authoritative entities and causal mechanics underpin live and rehearsed encounters, with reproducible generation and no hidden-state leakage or rehearsal mutation.
- Routine, adverse, beneficial and multi-actor futures are genuinely distinct, feasible and reachable under their stated assumptions.
- Other captains act independently; competing objectives, changing circumstances and player decisions produce materially different outcomes. Diplomatic agreements affect real access, obligations or capabilities when implemented, rather than just a label.
- A playable scenario executes through the normal game surface; any 3D claim is demonstrated in an actual rendered scene with functioning objectives, interactions and consequences.
- Live execution produces validated native receipts; failure and partial success remain meaningful, and replay verifies state and resource invariants.
- Preparation benefit is measured on held-out situations by comparing matched captain policies with no rehearsal, briefing and executed rehearsal. Report mission outcomes, losses, resources, decision quality and uncertainty, not just generation count.
- Retained trajectories contain observation, scenario seed/identity, actions, outcomes and source identity suitable for later NanoJev residual training. Training and evaluation cases remain separate; no learned-benefit claim follows merely from collecting data.

The existing preparation smoke remains a useful navigation regression. It must not be promoted into evidence of broad arrival, diplomatic, first-person or learning qualification until those capabilities have been demonstrated.

## 9. Non-goals

Do not create a second authoritative universe, a large catalog of hardcoded missions, or a new general-purpose game engine as a prerequisite. Do not replace mathematical or native legal-action constraints with narrative assertions. Do not add a speculative diplomacy layer that cannot execute in the live 4X simulation. Do not mistake generation volume, a successful request for assistance, or a rendered description for proof of a viable playable scenario. Preserve the independent game export boundary: game-owned documentation and implementation stay under `game_projects/`; changes to shared authorities or NanoJev require separate justification.
