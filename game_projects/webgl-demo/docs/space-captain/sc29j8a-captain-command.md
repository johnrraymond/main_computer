# SC29J8A | Captain command

A captain now makes ship and institutional decisions from a common profile. Each rival owns its own policy instance for the session. The human retains their own civilization. The engine grants each side the same role-specific decision opportunities, costs and turn schedule. Orders still go through Session.perform, the original native authority and the normal journal. No commands are added. With the switch omitted, SC29I remains in charge.

## Play and tune

From the repository root, launch the normal game with the add-on enabled.

    python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --captain-ai --open

Run a paired comparison at full speed.

    python -u -m game_projects.space_captain.tools.mcel_space_captain_command_lab
    python -u -m game_projects.space_captain.tools.mcel_space_captain_command_lab --profiles game_projects/space_captain/captain_frontier.json

Copy captain_profiles.json to another file under game_projects/space_captain and pass that path after --captain-ai for live play or --profiles for the lab. Restart to reload. Array positions follow polity IDs 0, 1 and 2. The focal profile is idle. Change --polity to rotate the human seat. Names and weights are experimental defaults.

| Input | Intervention |
| --- | --- |
| Observation | Local unrest increases reform and relief preference. Own conditional survival changes influence institutional ranking. Known depots constrain travel. |
| Memory | Repeated scouting and travel lose value. Pact feedback updates the weight of future bids. Set memory to zero to remove these direct bonuses and penalties. |
| Goals | Add points by native institutional order kind. On reserve-safe exploration, discovery and revisit reward unknown and known systems respectively. Range adds points per travel tick. |
| Culture | The named culture supplies shared preferences by order kind or destination familiarity. |
| Personality | Curiosity favors research, reconnaissance, new destinations and sites scouted by the civilization. Caution discourages attacks, raids, breaking pacts and expensive travel. |

SC29I contributes a two-point recommendation bonus. Ties favor the baseline and then native order. Ship operations retain SC29I recommendations except when choosing between exploration destinations with return reserves. The captain scores institutional alternatives including legally offered orders outside the local economic forecast. Those lack forecast deltas. Alternatives with projected survival declines over 10 or security declines over 15 against waiting are screened unless recommended by SC29I. These are heuristic risk tolerances. Unknown preference names have no effect. Keep weights modest and inspect decisions before drawing conclusions.

## Evidence and limits

The lab runs matching native seeds. The human seat uses an SC29I stand-in in both arms. The baseline and treatment can diverge immediately. For a local comparison inspect decisions.json. Each AI decision records the native choices, SC29I recommendation, score terms, screened choices and winners after individually removing each direct scoring term. Pivotal counts can overlap. They do not erase prior history, observations used in safety decisions or SC29I's own observation processing.

The separate partner probe isolates the memory update. A simulated responder changes after round eight. Only the policy's chosen offer receives feedback. The comparison freezes memory in the second arm. The probe supplies explicit outcomes. In live play a pending offer is assessed only after a subsequent legal opportunity reveals a pact or another negotiation. A renewed opportunity cannot distinguish expiry from rejection. No hidden intentions are read. Memory resets with the campaign.

Read report.json under runtime/reports/space-captain/SC29J8A-command. Compare population loss, shortages, production, agreements, orders and final polities across matched pairs. Metrics cover the whole universe. PASS establishes legal execution, role coverage and replay. It makes no claim of superior strategy, neural learning or human-like intelligence.

    python -m unittest game_projects.space_captain.tests.test_captain_command
