# SC29D — Knowledge-filtered early-game map

SC29C replay is the baseline. This is a presentation change, not a change to the native engine, receipts, intelligence faculties or scenario.

## Default origins map

- `Map view: Known systems` displays only the selected civilization's native observation systems and lanes at the current frame. The discovery selector changes that civilization. Initial selection is its home system.
- A detected signal has an identity/location, not an inferred system type, owner or stock. A visit reveals the recorded owner; a survey exposes only the measured native fields. Unknown quantities are omitted, not displayed as zero. Survey values are recorded observations, not current foreign telemetry.
- The selected civilization's captain, route and fuel remain visible. Other captains' coordinates are not supplied by the civilization's current native observation contract; even contact does not authorize their continuous tracking.
- `Map readouts` independently enables fleet, population, capacity, ore, energy, food, parts and equipment. All are initially off. The existing glyph renderer accepts per-system known field subsets, retaining its unboxed glyphs and native anchors. All/Clear controls do not change discovery or the separate Overlay selection. The default overlay is Ownership. Numeric overlays in known view also use observed fields only.
- The system inspection uses the same observation, even when rewinding or switching civilizations. Strategic overlays lacking native observation data are suppressed in known view.
- `Full observer` restores all native systems, routes and captains. Enable All readouts to restore the SC29C dense glyph display. Discovery rings still indicate the selected civilization's knowledge. The established-game presentation is unchanged.

## Scope

This is a visual knowledge filter for a standalone experimental replay, **not** a security boundary. The replay payload, explicitly labeled observer journal and civilization comparison instruments remain omniscient. Live player-perspective authorization requires a separate native data-access contract. No stock values, surveys or contact outcomes have been invented for the UI.

## Run

From the repository root, apply with `python new_patch.py "$env:USERPROFILE\Downloads\MCEL_SC29D_knowledge_filtered_map.zip"`.

Generate a fresh replay: `python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --origins --clocks 16 --open`.

Or use `--run --open --source-report <completed SC29A/SC29B report.json>` to reconstruct the previous native journal.

Browser acceptance covers the default minimal map, all eight independent metric toggles, known-only glyph subsets, signal inspection, exact native captain coordinates, all three perspectives, clock and transition playback, rewinding, observer restoration and compact-width layout. It does not claim early intelligence qualification or live graphical origins control.
