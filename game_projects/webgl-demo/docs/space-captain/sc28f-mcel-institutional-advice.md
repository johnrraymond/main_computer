# SC28F — Institutional advice and actionable captain orders

SC28E exposed native legal orders but did not make the decision intelligible to a human player. SC28F presents the pending institution, its native objective, recommendation, alternatives and immediate consequences before the player commits an order. The six institutions remain separate authorities. The agenda identifies the current institution and completed orders. Selecting a different star narrows the available alternatives; the player can return to all legal orders. Approve recommendation delegates the current order; Replace with selected order consumes the existing one-veto-per-round authority; Delegate rest of round follows the remaining institutional proposals. Replay is read-only.

Advice is explicitly the existing scripted institutional proposal, not an independent strategic forecast or Fast-3. The host previews each legal order once per pending decision by invoking the exact native apply authority on the current uncommitted state. Preview effects are restricted to native observable fields: system stocks, capacity, population, fleet, ownership, damage, projects and blockade; political condition and technology; institutional credits and loyalty; agreements, offers, trade, routes, reconnaissance and orders. The result is immediate only, before the next round tick or rival response. No projected state or receipt is committed by preview. The selected preview's resulting state hash can be compared to the actual committed receipt. No new scoring, invented forecasts, game law or neural inference is introduced.

## Running

`python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open`

`python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test`

Close the previous host before restarting. The browser acceptance uses the actual command controls and native host; in the local development container the test-only HTTP bridge is required because direct browser navigation is blocked. Windows direct navigation still needs live acceptance. The current HUD is omniscient, institutional policies scripted, NPC captains stubbed, and there is no real-time ship control. Connecting the qualified mathematical and Fast-3 intelligence as institutional advisers is a separate required step, not claimed as implemented here.

## Qualification

Five authority tests and 26 browser checks passed, including recommendation visibility, native consequence preview, preview/commit hash equality, nonmutation, map selection, compact live controls, delegation, veto renewal, reload, and 57 native replay transitions. The changes are isolated to the live play shim and host; existing map geometry, MCEL instruments and native law are unchanged.
