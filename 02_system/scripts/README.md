# Script inventory

## Active baseline

- `update_sleeper_projections.py`: production-safe cached Sleeper projection
  update, canonical RK scoring, identity expansion, and source-status handling
- `validate_sleeper_import.py`: validates canonical Sleeper projections,
  scores, source status, and crosswalk coverage
- `update_dynastyprocess_rankings.py`: production-safe weekly DynastyProcess
  update, raw caching, RK Dynasty ECR calculation, identity expansion, and
  source-status handling
- `validate_dynastyprocess_import.py`: validates canonical DynastyProcess
  rankings, ECR methodology, source status, and crosswalk coverage
- `validate_league_config.py`: validates the RK league configuration
- `validate_project_config.py`: validates the aligned league, FART, and source
  configurations
- `import_league_tycoon_roster.py`: validates a League Tycoon player export,
  matches rostered players, and derives league availability
- `update_boone_rankings.py`: discovers the current Yahoo positional pages,
  validates and caches all Boone tables, calculates the configured
  cross-position value/rank, expands identities, and persists source status
- `validate_boone_import.py`: validates canonical Boone rankings, source
  status, and crosswalk coverage
- `build_fart_rankings.py`: joins scoring, availability, DynastyProcess, and
  Boone inputs; calculates canonical overall, position, and ECR-comparison
  ranks; and writes all-player plus free-agent outputs
- `validate_fart_rankings.py`: validates ranking coverage, display-pool
  eligibility, position rules, ECR-comparison formula, snapshot integrity, and
  all movement calculations
- `ranking_snapshots.py`: creates compact deduplicated rank snapshots, retains
  the first complete preseason baseline, selects prior and seven-day
  references, and calculates signed movement
- `process_roster_upload.py`: validates and replaces a league's single current
  roster, rebuilds downstream outputs, and restores the prior current roster
  when a downstream step fails
- `process_source_update.py`: runs one or all Sleeper, DynastyProcess, and Boone
  refreshes, validates each source independently, and rebuilds roster matching,
  the crosswalk, and FART; Update All rebuilds shared outputs once and supports
  partial success, while cache-only mode validates without live requests
- `parse_boone_rankings.py`: retained low-level parser for historical captures;
  normal updates use `update_boone_rankings.py`
- `build_player_source_crosswalk.py`: maintains stable player IDs and joins
  Sleeper, DynastyProcess, Boone, League Tycoon, and retained legacy IDs. ESPN
  columns remain in the crosswalk schema but are always empty; the ESPN
  capture/parse scripts and ESPN player-directory data were removed
  2026-08-01 (unused, and required Playwright browser binaries that a hosted
  deployment doesn't need).

## Experimental

- `sleeper_projections_poc.py`: cache-first 2026 projection normalization,
  exact registry matching, RK scoring, and a position-balanced ten-player
  validation sample; never writes canonical files

Sleeper proof-of-concept output remains under
`02_system/experimental/sleeper`. Add `--refresh` only when intentionally
requesting a fresh response; otherwise the script uses its saved cache.

## Removed: FantasyPros scripts (2026-08-01)

`inspect_fantasypros.py`, `import_fantasypros.py`,
`validate_fantasypros_import.py`, `test_fantasypros_api.py`,
`fantasypros_api_poc.py`, and `fetch_fantasypros_api.py` were deleted. They
were already retired from the active workflow (see the FantasyPros decision
history in `FART_PROJECT.md`) and were never wired into FART generation;
removing them just drops dead code, not functionality. Do not restore them
without an explicit user request.
