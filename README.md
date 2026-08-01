# Fantasy Helper

Fantasy Helper is a personal fantasy-football data and rankings project. The
current deliverable is the **Free Agent Rankings Table (FART)** for RK Dynasty.
The local dashboard and data pipeline are implemented; hosted multi-computer
deployment is not implemented yet.

## Documentation hierarchy

1. **Machine state** (`00_admin/*.json`, `02_system/database/*`, especially
   `source_status.json`) wins for live counts, paths, and timestamps.
2. **[FART_PROJECT.md](FART_PROJECT.md)** is the primary fresh-chat handoff:
   settled formulas, non-negotiable boundaries, failure-safety rules, dead ends,
   and implementation status. Read it before proposing product or pipeline work.
3. **[fantasy-helper-project-summary.md](fantasy-helper-project-summary.md)** is
   earlier broad product direction. Prefer `FART_PROJECT.md` when the two
   conflict on implementation status or pipeline detail.
4. **This README** is human onboarding and the launcher index.

## Current state

The repository contains a local FART dashboard with a read-only ranking grid
and validated current-roster replacement, canonical Sleeper
projections, RK Our Score, canonical
DynastyProcess dynasty rankings, independent source-status persistence, a
source-neutral player registry and crosswalk, RK League Tycoon roster matching
and availability, canonical all-player ranks, a canonical free-agent FART
dataset, an in-dashboard single-current-roster upload workflow, and an optional
ESPN depth-chart enrichment pipeline. Independent Sleeper, DynastyProcess, and
Boone refresh controls plus sequential Update All orchestration are available
in the dashboard. The player scoring inspector exposes every applied projection
component, league rule, point result, approximation, and exclusion. Hosted
deployment is not implemented yet.

## Local Python environment

The virtual environment is intentionally stored outside OneDrive:

```text
%LOCALAPPDATA%\venvs\fantasy-helper
```

Create or update it with:

```text
INSTALL.cmd
```

Launch the local dashboard with:

```text
RUN_DASHBOARD.cmd
```

## Active utilities

- `UPDATE_SLEEPER_PROJECTIONS.cmd`: refresh Sleeper projections, calculate RK
  Our Score, preserve last-successful data on failure, and rebuild the player
  crosswalk
- `UPDATE_DYNASTYPROCESS_RANKINGS.cmd`: refresh and cache DynastyProcess
  rankings, calculate RK Dynasty ECR, preserve last-successful data on failure,
  refresh availability, and rebuild the player crosswalk
- `IMPORT_RK_ROSTER.cmd`: import the newest RK League Tycoon player export and
  derive roster/free-agent availability
- `UPDATE_BOONE_RANKINGS.cmd`: discover the current Boone positional pages,
  capture and validate all four ranking tables, preserve last-successful data
  on failure, refresh availability, and rebuild the player crosswalk
- `PARSE_BOONE_RANKINGS.cmd`: safely re-promote the cached Boone capture
- `BUILD_PLAYER_CROSSWALK.cmd`: re-promote cached Boone data and rebuild the
  durable player registry, source crosswalk, and FART rankings
- `BUILD_FART_RANKINGS.cmd`: rebuild and validate the canonical all-player and
  free-agent ranking datasets from current local inputs
- `RUN_SLEEPER_POC.cmd`: cache-first Sleeper projection import and transparent
  ten-player RK Our Score proof of concept
- `VALIDATE_PROJECT.cmd`: validate product configuration, canonical Sleeper
  projections, RK scores, canonical DynastyProcess/Boone rankings, crosswalk
  coverage, and FART ranking formulas

These launchers are development utilities. The final product update mechanism
will be an in-dashboard Update button.

## Configuration

- `00_admin/fart_config.json`: FART calculation, ranking, and display rules
- `00_admin/source_config.json`: required sources and safe-update behavior
- `00_admin/leagues/rk_dynasty.json`: RK league and scoring rules
- `00_admin/player_aliases.csv`: durable source-name mappings
- `00_admin/player_alias_overrides.csv`: reviewed source-name differences
- `00_admin/schemas/league_tycoon_player_export.json`: accepted roster-export
  contract

Never commit `.env`; it is ignored by source control.

## Removed: FantasyPros and ESPN (2026-08-01)

The manual FantasyPros CSV/API importer scripts and the ESPN depth-chart
capture/parse scripts (and their Playwright dependency) were deleted along
with their canonical data files. Neither was required by the projection,
scoring, crosswalk, or FART build. See the FantasyPros decision history in
`FART_PROJECT.md` for why FantasyPros was retired; do not restore either
source without an explicit user request.

## Sleeper projection pipeline

`UPDATE_SLEEPER_PROJECTIONS.cmd` requests one current response, validates
position completeness, expands durable player identities when necessary,
calculates RK Our Score, atomically replaces canonical outputs, records source
status/freshness, refreshes roster availability against the expanded master,
and rebuilds the crosswalk. A failed fetch or validation preserves the last
successful canonical projections and scores.

The verified 2026 response produced 635 canonical projection and scoring rows
with complete registry coverage. Offensive and supported DST scoring is
complete. All kicker scores remain explicitly incomplete because Sleeper does
not expose projected short field-goal makes. The endpoint is not part of
Sleeper's official API documentation, so cached last-successful data and a
fallback projection source remain mandatory.

## DynastyProcess ranking pipeline

`UPDATE_DYNASTYPROCESS_RANKINGS.cmd` downloads the weekly open-data player
values CSV, validates its schema and position coverage, caches the successful
response, expands durable player identities when necessary, refreshes roster
availability, and rebuilds the source crosswalk. RK Dynasty ECR is the
arithmetic mean of each player's 1QB and 2QB ECR. Both source ECR values remain
visible for validation, and Dynasty ECR never affects Our Score.

The verified data dated 2026-07-24 produced 646 canonical QB/RB/WR/TE ranking
rows with complete crosswalk coverage. A failed fetch or validation preserves
the last successful canonical rankings.

## Boone/Yahoo ranking pipeline

`UPDATE_BOONE_RANKINGS.cmd` starts from the configured current Yahoo article,
discovers its authoritative QB/RB/WR/TE links, follows Yahoo's redirects,
extracts one validated table per position, and caches the complete capture.
Canonical files are replaced only after all expected headers and minimum row
counts pass. Failed discovery, network, or layout validation preserves the
last successful capture and rankings.

The verified July 15, 2026 edition produced 410 rankings: 85 QB, 100 RB, 130
WR, and 95 TE. QB Boone Value is the mean of the 1QB and 2QB trade values;
RB/WR/TE use PPR value. Boone Overall Rank sorts that composite value
descending with shared ranks for ties.

## FART ranking pipeline

`BUILD_FART_RANKINGS.cmd` joins RK Our Score, league availability,
DynastyProcess ECR, and Boone rankings into two canonical outputs. Overall and
position ranks are calculated across all players with Our Score; the FART
output then filters those results to league free agents. This preserves
league-wide rank meaning while keeping the displayed table strictly free
agents.

The current build contains 818 all-player rows and 637 FART rows. It assigns
559 offensive Overall Ranks, 635 Position Ranks, and 511
`Dynasty ECR - Overall Rank` comparisons. Unprojected players remain visible
with blank Our Score and ranks.

Every distinct successful rank state is stored as a compact snapshot. Identical
rebuilds are deduplicated. QB/RB/WR/TE movement uses Overall Rank; K/DST
movement uses Position Rank. Positive movement means improvement. The first
complete snapshot is retained as the preseason baseline, while prior-refresh
and seven-day references populate automatically as qualifying snapshots
accumulate.
