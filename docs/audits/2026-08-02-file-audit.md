# Fantasy Helper file audit

Audit date: 2026-08-02  
Scope: `C:\Users\verti\OneDrive - Trinity REIS\!_Personal\AI Tools\fantasy-helper` only

> Cleanup follow-up (2026-08-03): the owner confirmed that draft-history work
> was abandoned. The retired-source, draft-history, unused-output, orphaned-test,
> log, and bytecode candidates below were removed. Dormant ESPN compatibility
> code and aliases were removed, the Sleeper production core/cache were moved to
> active locations, and the older project summary was consolidated into the
> maintained documentation. The inventory below remains the pre-cleanup record.

## Method and classification

This is a static repository audit. I inventoried every file under the project root, read the project-authored source/configuration/documentation, inspected data schemas and headers, and traced path and module references. I did not inspect anything outside the project folder, run network refreshes, remove files, or modify existing files. This audit file is the only new file.

- **necessary** — used by the current app, active data pipeline, deployment, validation, intentional documentation, or preservation of current state/history.
- **no longer needed** — generated/disposable material, a broken orphan, or a file tied to a source/workflow that the project explicitly says was retired.
- **unknown** — no current reference was found, but the repository does not provide enough evidence to call the file obsolete safely.

The approved grouped treatment is used only for Git internals and Python bytecode. Every other discovered file is listed individually below. “No longer needed” means “not required by the current project based on available evidence”; it is not an instruction to delete the file.

## High-confidence findings

1. `RUN_UPDATE_API.cmd` is an orphaned launcher: it calls `02_system/scripts/fantasypros_api_poc.py`, which does not exist. The project documentation says FantasyPros was deliberately retired.
2. The remaining FantasyPros inputs, API experiment artifacts, legacy archive CSVs, and FantasyPros logs are not part of the active pipeline and are flagged **no longer needed**.
3. The remaining ESPN raw captures and ESPN logs are flagged **no longer needed** because README, `FART_PROJECT.md`, and the script inventory explicitly say ESPN enrichment was removed on 2026-08-01.
4. `__pycache__` and current log instances are reproducible runtime/diagnostic output. They are not required to preserve app functionality.
5. `tests/fixtures/invalid_roster_missing_columns.csv` has no test code or repository reference, so it is an orphaned fixture.
6. Historical draft files and `03_output` placeholders have no active code path. Their possible future/manual value is unclear, so they are **unknown**, not declared obsolete.
7. Some focused docs contain pre-multi-league example paths, but they still document active concepts and are retained as **necessary** with that caveat.

## Grouped internal/generated files

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `.git/**` (357 files) | Git object database, refs, hooks, index, and repository metadata. | **necessary** | Not needed by the running app, but necessary to preserve this folder as a Git repository. Grouped per approved scope. |
| `**/__pycache__/**/*.pyc` (30 files: 2 under root `__pycache__`, 28 under `02_system/scripts/__pycache__`) | Generated Python 3.12 bytecode caches for current and formerly present modules. | **no longer needed** | Recreated automatically and ignored by `.gitignore`; several caches name already-deleted FantasyPros/ESPN scripts, further confirming that bytecode is stale/disposable. Grouped per approved scope. |

## Root files

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `.env` | Local environment variables for API credentials and season settings. | **necessary** | `app.py` loads dotenv and uses Anthropic functionality. The file also contains retired FantasyPros keys; values were not reproduced in this audit. |
| `.gitignore` | Excludes secrets, caches, logs, local inputs, raw data, experimental output, and generated exports while retaining directory placeholders. | **necessary** | Active repository hygiene and secret protection. |
| `app.py` | Main Streamlit dashboard: league selection, rankings grid, updates, roster upload, scoring inspector, flags, EAV overrides, and league analysis. | **necessary** | Application entry point used by local and hosted launchers. |
| `BUILD_FART_RANKINGS.cmd` | Windows launcher to build/validate FART rankings, league analysis, and EAV for a selected league. | **necessary** | Listed as an active utility and calls existing active scripts. |
| `BUILD_PLAYER_CROSSWALK.cmd` | Windows launcher to promote cached Boone data and rebuild roster availability, crosswalk, rankings, analysis, and EAV. | **necessary** | Listed as an active utility and calls existing active scripts. |
| `fantasy-helper-project-summary.md` | Broad product direction, architecture, decisions, and implementation summary. | **necessary** | README defines it as earlier context subordinate to `FART_PROJECT.md`; useful historical/product context. |
| `FART_PROJECT.md` | Primary fresh-chat handoff and authoritative design/implementation history. | **necessary** | README explicitly identifies it as the primary handoff. |
| `file_audit.md` | This complete file inventory, purpose map, and necessity assessment. | **necessary** | Requested audit deliverable. |
| `IMPORT_RK_ROSTER.cmd` | Windows launcher for League Tycoon roster import and downstream rebuild/validation. | **necessary** | Active utility; calls existing current scripts. |
| `INSTALL.cmd` | Creates the external Python 3.12 virtual environment and installs `requirements.txt`. | **necessary** | Documented local setup path. |
| `PARSE_BOONE_RANKINGS.cmd` | Promotes the existing cached Boone capture without a live request. | **necessary** | Documented retained cache-only recovery utility. |
| `Procfile` | Hosted process declaration that invokes `start.sh`. | **necessary** | Deployment entry point. |
| `README.md` | Human onboarding, project status, documentation hierarchy, and launcher index. | **necessary** | Primary repository overview. |
| `requirements.txt` | Python dependency manifest for the dashboard and pipeline. | **necessary** | Consumed by `INSTALL.cmd` and hosted installation. |
| `RUN_DASHBOARD.cmd` | Starts the local Streamlit dashboard with the project virtual environment. | **necessary** | Documented local application launcher. |
| `RUN_SLEEPER_POC.cmd` | Runs the cache-first Sleeper normalization/scoring proof of concept. | **necessary** | Retained development utility; its module also supplies functions imported by the production Sleeper updater. |
| `RUN_UPDATE_API.cmd` | Attempts to run the former FantasyPros API proof of concept. | **no longer needed** | Broken: references missing `02_system/scripts/fantasypros_api_poc.py`; FantasyPros is explicitly retired. |
| `scoring_detail.py` | Pure helpers that explain scoring components in the dashboard. | **necessary** | Imported directly by `app.py`. |
| `start.sh` | Hosted startup script that initializes/persists database and roster volumes, then starts Streamlit. | **necessary** | Invoked by `Procfile`. |
| `UPDATE_BOONE_RANKINGS.cmd` | Refreshes Boone/Yahoo rankings and rebuilds/validates downstream league outputs. | **necessary** | Active source update launcher. |
| `UPDATE_DYNASTYPROCESS_RANKINGS.cmd` | Refreshes DynastyProcess data and rebuilds/validates downstream league outputs. | **necessary** | Active source update launcher. |
| `UPDATE_SLEEPER_PROJECTIONS.cmd` | Refreshes Sleeper projections and rebuilds/validates downstream league outputs. | **necessary** | Active source update launcher. |
| `VALIDATE_PROJECT.cmd` | Runs project, source, and FART validators for a selected league. | **necessary** | Active validation launcher. |

## `.streamlit`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `.streamlit/config.toml` | Streamlit server/theme configuration. | **necessary** | Framework configuration for the active dashboard. |

## `00_admin`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `00_admin/fart_config.json` | Product rules for FART scoring, ranking, display columns, movement, and EAV. | **necessary** | Loaded by active pipeline/app paths. |
| `00_admin/player_aliases.csv` | Durable source-name-to-player-ID alias mappings. | **necessary** | Active identity/crosswalk input. |
| `00_admin/player_alias_overrides.csv` | Reviewed manual overrides for source name/position mismatches. | **necessary** | Active crosswalk input documented in README. |
| `00_admin/source_config.json` | Active source definitions, season, update policies, and validation thresholds. | **necessary** | Read by source update and validation scripts. |
| `00_admin/leagues/league_of_fantasy.json` | League-specific roster, salary-cap, auction, and scoring configuration for League of Fantasy. | **necessary** | `app.py` discovers every config here; matching canonical outputs exist. |
| `00_admin/leagues/rk_dynasty.json` | League-specific roster, salary-cap, auction, and scoring configuration for RK Dynasty. | **necessary** | Default/pilot league config used throughout the pipeline. |
| `00_admin/schemas/league_tycoon_player_export.json` | Accepted League Tycoon roster-export schema and position rules. | **necessary** | Used by roster import validation. |

## `01_input`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `01_input/EAV_Manual_Calibration.xlsx` | User-entered EAV calibration examples used to derive and document the approved v6 auction-value model. | **necessary** | Referenced by `build_eav.py`, config notes, and `FART_PROJECT.md`; methodology evidence even though runtime constants are encoded. |
| `01_input/draft_history/.gitkeep` | Keeps the historical draft-input directory in Git. | **unknown** | No active pipeline reference; historical salary data is explicitly not used for EAV, but it may have future/manual value. |
| `01_input/draft_history/draft_history.csv` | Historical player auction/draft salaries by season and owner slot. | **unknown** | No active code reference; explicitly unsuitable for current EAV, but potential future analysis value is not resolved. |
| `01_input/draft_history/team_owner_reference.csv` | Maps historical team names/slots to real owners across seasons. | **unknown** | Companion to unused historical draft data; possible future/manual value. |
| `01_input/fantasypros/depth_charts/.gitkeep` | Keeps a manual FantasyPros depth-chart folder. | **no longer needed** | FantasyPros was explicitly retired and its importers deleted. |
| `01_input/fantasypros/depth_charts/FantasyPros_Fantasy_Football_2026_Depth_Charts.csv` | Former manual FantasyPros depth-chart input. | **no longer needed** | Retired source; no active code reference. |
| `01_input/fantasypros/projections/.gitkeep` | Keeps a manual FantasyPros projections folder. | **no longer needed** | FantasyPros was explicitly retired. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_DST.csv` | Former FantasyPros DST projections input. | **no longer needed** | Retired source; Sleeper is the active projection source. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_K.csv` | Former FantasyPros kicker projections input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_QB.csv` | Former FantasyPros QB projections input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_RB.csv` | Former FantasyPros RB projections input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_TE.csv` | Former FantasyPros TE projections input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/projections/FantasyPros_Fantasy_Football_Projections_WR.csv` | Former FantasyPros WR projections input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/rankings/.gitkeep` | Keeps a manual FantasyPros rankings folder. | **no longer needed** | FantasyPros was explicitly retired. |
| `01_input/fantasypros/rankings/FantasyPros_2026_Draft_ALL_Rankings.csv` | Former FantasyPros redraft rankings input. | **no longer needed** | Retired source; no active importer remains. |
| `01_input/fantasypros/rankings/FantasyPros_2026_Dynasty_ALL_Rankings.csv` | Former FantasyPros dynasty rankings input. | **no longer needed** | Retired source; DynastyProcess/Boone are active ranking sources. |
| `01_input/league_settings/.gitkeep` | Keeps a legacy/possible manual league-settings input directory. | **no longer needed** | Current league settings live under `00_admin/leagues`; no code references this directory. |
| `01_input/rosters/.gitkeep` | Keeps the active roster-input root directory in Git. | **necessary** | Roster upload/import and hosted persistence use this path. |
| `01_input/rosters/rk_dynasty/current_roster.csv` | Current source roster export for RK Dynasty. | **necessary** | Active roster import source and persisted hosted input. |
| `01_input/yahoo/.gitkeep` | Keeps a former manual Yahoo input directory. | **no longer needed** | Active Boone/Yahoo capture is stored under `02_system/raw/yahoo`; no code references this folder. |

## `02_system/archive`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `02_system/archive/.gitkeep` | Keeps the archive directory in Git. | **no longer needed** | The only archived content is explicitly retired FantasyPros data; current workflows do not use this directory. |
| `02_system/archive/fantasypros_legacy/fantasypros_current_projections.csv` | Preserved former canonical FantasyPros projections. | **no longer needed** | Explicit legacy archive; not referenced by current code. |
| `02_system/archive/fantasypros_legacy/fantasypros_current_rankings.csv` | Preserved former canonical FantasyPros rankings. | **no longer needed** | Explicit legacy archive; not referenced by current code. |

## `02_system/database`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `02_system/database/.gitkeep` | Keeps the canonical database directory in Git before generated data exists. | **necessary** | Active deployment and pipeline path. |
| `02_system/database/boone_dynasty_rankings.csv` | Current canonical global Boone/Yahoo dynasty rankings. | **necessary** | Active ranking source consumed by crosswalk/FART builds. |
| `02_system/database/dynastyprocess_current_rankings.csv` | Current canonical global DynastyProcess rankings and values. | **necessary** | Active ranking source consumed by crosswalk/FART builds. |
| `02_system/database/player_master.csv` | Current canonical player population and identities. | **necessary** | Shared active input to roster, crosswalk, and ranking processes. |
| `02_system/database/player_registry.csv` | Durable player registry with stable IDs and lifecycle dates. | **necessary** | Active identity source maintained by update scripts. |
| `02_system/database/sleeper_current_projections.csv` | Current canonical global raw Sleeper projections. | **necessary** | Active projection input; scored per league downstream. |
| `02_system/database/source_status.json` | Source freshness, success/failure, and derived-output status. | **necessary** | Read by dashboard and validators; authoritative machine state. |
| `02_system/database/league_of_fantasy/all_player_rankings.csv` | Full canonical ranked/unranked player universe for League of Fantasy. | **necessary** | Active per-league pipeline output and dashboard data. |
| `02_system/database/league_of_fantasy/fart_rankings.csv` | Free-agent-only FART dataset for League of Fantasy. | **necessary** | Primary per-league dashboard dataset. |
| `02_system/database/league_of_fantasy/league_analysis.csv` | Team power, roster construction, salary, and cap summary for League of Fantasy. | **necessary** | Active dashboard analysis output. |
| `02_system/database/league_of_fantasy/player_availability.csv` | Per-player roster/free-agent status for League of Fantasy. | **necessary** | Required to filter rankings to free agents. |
| `02_system/database/league_of_fantasy/player_source_crosswalk.csv` | Per-league joined player identities and source fields. | **necessary** | Active intermediate/canonical crosswalk. |
| `02_system/database/league_of_fantasy/roster.csv` | Normalized and matched League of Fantasy roster. | **necessary** | Active canonical roster input to availability and analysis. |
| `02_system/database/league_of_fantasy/scored_projections.csv` | Sleeper projections scored under League of Fantasy rules. | **necessary** | Supplies league-specific Our Score. |
| `02_system/database/rk_dynasty/all_player_rankings.csv` | Full canonical ranked/unranked player universe for RK Dynasty. | **necessary** | Active per-league pipeline output and dashboard data. |
| `02_system/database/rk_dynasty/fart_rankings.csv` | Free-agent-only FART dataset for RK Dynasty. | **necessary** | Primary default-league dashboard dataset. |
| `02_system/database/rk_dynasty/league_analysis.csv` | Team power, roster construction, salary, and cap summary for RK Dynasty. | **necessary** | Active dashboard analysis output. |
| `02_system/database/rk_dynasty/player_availability.csv` | Per-player roster/free-agent status for RK Dynasty. | **necessary** | Required to filter rankings to free agents. |
| `02_system/database/rk_dynasty/player_source_crosswalk.csv` | RK Dynasty joined player identities and source fields. | **necessary** | Active intermediate/canonical crosswalk. |
| `02_system/database/rk_dynasty/roster.csv` | Normalized and matched RK Dynasty roster. | **necessary** | Active canonical roster input to availability and analysis. |
| `02_system/database/rk_dynasty/scored_projections.csv` | Sleeper projections scored under RK Dynasty rules. | **necessary** | Supplies RK Our Score. |
| `02_system/database/ranking_snapshots/league_of_fantasy/20260803T015155674385Z.csv` | First compact League of Fantasy rank-state snapshot. | **necessary** | Historical input for preseason/prior/seven-day movement. |
| `02_system/database/ranking_snapshots/league_of_fantasy/20260803T021448964554Z.csv` | Later compact League of Fantasy rank-state snapshot. | **necessary** | Historical input for rank movement. |
| `02_system/database/ranking_snapshots/league_of_fantasy/snapshot_index.json` | Snapshot metadata, ordering, fingerprints, and baseline for League of Fantasy. | **necessary** | Validator and ranking code rely on the index. |
| `02_system/database/ranking_snapshots/rk_dynasty/20260730T174156907086Z.csv` | First compact RK Dynasty rank-state snapshot. | **necessary** | Preserved preseason baseline/movement history. |
| `02_system/database/ranking_snapshots/rk_dynasty/20260803T021350425768Z.csv` | Later compact RK Dynasty rank-state snapshot. | **necessary** | Historical input for rank movement. |
| `02_system/database/ranking_snapshots/rk_dynasty/snapshot_index.json` | Snapshot metadata, ordering, fingerprints, and baseline for RK Dynasty. | **necessary** | Validator and ranking code rely on the index. |

## `02_system/experimental`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `02_system/experimental/.gitkeep` | Keeps the experimental root directory in Git. | **necessary** | The retained Sleeper module uses this tree for its cache/POC outputs. |
| `02_system/experimental/fantasypros_api/legacy_test_players.json` | Old FantasyPros API player-response fixture. | **no longer needed** | Retired experiment; no remaining script references it. |
| `02_system/experimental/fantasypros_api/request_state.json` | Rate/request state from the former FantasyPros API probe. | **no longer needed** | Probe script was deleted and launcher is broken. |
| `02_system/experimental/fantasypros_api/cache/players_5bcac6b0f7985ca5.json` | Cached FantasyPros API response. | **no longer needed** | Retired source and experiment. |
| `02_system/experimental/fantasypros_api/cache/players_5bcac6b0f7985ca5.metadata.json` | Metadata for the cached FantasyPros API response. | **no longer needed** | Retired source and experiment. |
| `02_system/experimental/sleeper/rk_our_score_sample.csv` | Position-balanced ten-player Our Score validation sample. | **necessary** | Output of retained Sleeper POC used for transparent scoring review. |
| `02_system/experimental/sleeper/rk_scored_projections.csv` | Full experimental scored Sleeper projection set. | **necessary** | Retained POC/reference output; production updater imports the same module. |
| `02_system/experimental/sleeper/sleeper_2026_projections.json` | Cached raw Sleeper projection payload. | **necessary** | Cache-first/failure-safety input used by shared Sleeper fetch logic. |
| `02_system/experimental/sleeper/sleeper_normalized_projections.csv` | Normalized Sleeper POC projection table. | **necessary** | Retained validation/debug output for active shared normalization logic. |
| `02_system/experimental/sleeper/sleeper_poc_validation.json` | Structured validation report for the Sleeper POC. | **necessary** | Records counts, match results, sample coverage, and pass/fail state. |
| `02_system/experimental/sleeper/sleeper_projection_match_exceptions.csv` | Sleeper-to-registry POC match exceptions. | **necessary** | Diagnostic output for active shared identity logic. |

## `02_system/raw`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `02_system/raw/.gitkeep` | Keeps the raw-source cache root in Git. | **necessary** | Active update scripts use raw cache subfolders for last-successful recovery. |
| `02_system/raw/dynastyprocess/values-players.csv` | Last-successful raw DynastyProcess values download. | **necessary** | Active cache used by update/promotion and failure-safety behavior. |
| `02_system/raw/espn/.gitkeep` | Keeps the former ESPN raw-capture directory. | **no longer needed** | ESPN enrichment was explicitly removed. |
| `02_system/raw/espn/offensive_depth_charts.html` | Former captured ESPN depth-chart HTML. | **no longer needed** | Retired ESPN workflow; no active parser remains. |
| `02_system/raw/espn/offensive_depth_charts.txt` | Former text extraction of ESPN depth charts. | **no longer needed** | Retired ESPN workflow. |
| `02_system/raw/espn/offensive_depth_chart_links.json` | Former ESPN team/depth-chart link capture. | **no longer needed** | Retired ESPN workflow. |
| `02_system/raw/espn/offensive_depth_chart_tables.json` | Former parsed ESPN depth-chart tables. | **no longer needed** | Retired ESPN workflow. |
| `02_system/raw/fantasypros/.gitkeep` | Keeps the former FantasyPros raw-data directory. | **no longer needed** | FantasyPros was explicitly retired. |
| `02_system/raw/fantasypros/players.json` | Former FantasyPros player-directory cache. | **no longer needed** | Retired source; no current code reference. |
| `02_system/raw/fantasypros/redraft_rankings.json` | Former FantasyPros raw redraft-ranking response. | **no longer needed** | Retired source; no current code reference. |
| `02_system/raw/yahoo/.gitkeep` | Keeps the active Yahoo raw-cache directory in Git. | **necessary** | Active Boone updater writes/reads this location. |
| `02_system/raw/yahoo/boone_dynasty_tables.json` | Last-successful captured Boone/Yahoo positional ranking tables. | **necessary** | Cache-only promotion and failure recovery depend on it. |

## `02_system/scripts`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `02_system/scripts/.gitkeep` | Keeps the script directory in Git. | **necessary** | Harmless structural placeholder in an active source directory. |
| `02_system/scripts/README.md` | Active/experimental/removed script inventory and workflow notes. | **necessary** | Matches current script set and explains retained POC/parser boundaries. |
| `02_system/scripts/build_eav.py` | Builds estimated auction values using the approved calibration-derived model. | **necessary** | Called by dashboard/source workflows and root build launchers. |
| `02_system/scripts/build_fart_rankings.py` | Joins projections, availability, and market rankings into all-player/FART outputs. | **necessary** | Core canonical ranking builder. |
| `02_system/scripts/build_league_analysis.py` | Builds team power, starter, roster-size, salary, and cap analysis. | **necessary** | Called by active rebuild workflows and displayed in app. |
| `02_system/scripts/build_player_source_crosswalk.py` | Maintains/join source-neutral identities across active sources and rosters. | **necessary** | Core active pipeline stage. |
| `02_system/scripts/import_league_tycoon_roster.py` | Validates/matches a League Tycoon roster and derives availability. | **necessary** | Core roster ingestion stage. |
| `02_system/scripts/league_paths.py` | Central path resolver for global versus per-league data. | **necessary** | Imported by app and most active scripts. |
| `02_system/scripts/parse_boone_rankings.py` | Low-level parser and validation helpers for cached Boone tables. | **necessary** | Imported by `update_boone_rankings.py`; not merely standalone historical code. |
| `02_system/scripts/process_roster_upload.py` | Safely replaces one current roster and rolls back if downstream rebuild fails. | **necessary** | Called by the dashboard. |
| `02_system/scripts/process_source_update.py` | Orchestrates one/all source refreshes and shared downstream rebuilds. | **necessary** | Called by the dashboard. |
| `02_system/scripts/ranking_snapshots.py` | Creates, indexes, loads, and compares compact rank snapshots. | **necessary** | Imported by ranking builder and validator. |
| `02_system/scripts/sleeper_projections_poc.py` | Cache/fetch, normalization, registry matching, scoring helpers, and POC CLI. | **necessary** | Production `update_sleeper_projections.py` imports functions/constants from it. |
| `02_system/scripts/update_boone_rankings.py` | Discovers, captures, validates, and promotes Boone/Yahoo rankings. | **necessary** | Active source updater. |
| `02_system/scripts/update_dynastyprocess_rankings.py` | Downloads/caches, validates, and promotes DynastyProcess rankings. | **necessary** | Active source updater. |
| `02_system/scripts/update_sleeper_projections.py` | Fetches/promotes Sleeper projections and calculates league-specific Our Score. | **necessary** | Active source updater. |
| `02_system/scripts/validate_boone_import.py` | Validates canonical Boone coverage, values, status, and crosswalk matching. | **necessary** | Called by active update/validation workflows. |
| `02_system/scripts/validate_dynastyprocess_import.py` | Validates canonical DynastyProcess coverage, methodology, status, and crosswalk matching. | **necessary** | Called by active update/validation workflows. |
| `02_system/scripts/validate_fart_rankings.py` | Validates FART formulas, eligibility, coverage, snapshots, and movement. | **necessary** | Called after ranking builds and by project validation. |
| `02_system/scripts/validate_league_config.py` | Legacy RK-specific league-config validator. | **unknown** | Not called by current launchers; broader `validate_project_config.py` supersedes much of it, but it remains documented as an active baseline validator. |
| `02_system/scripts/validate_project_config.py` | Validates shared product/source/schema settings and every league config. | **necessary** | Called by `VALIDATE_PROJECT.cmd`. |
| `02_system/scripts/validate_sleeper_import.py` | Validates Sleeper canonical data, league scoring, status, and crosswalk coverage. | **necessary** | Called by current validation workflows. |

## `03_output`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `03_output/.gitkeep` | Keeps a generic export/output directory in Git. | **unknown** | No current code writes here; may be reserved for future/manual exports. |
| `03_output/RK_Dynasty/.gitkeep` | Keeps an RK Dynasty export subdirectory in Git. | **unknown** | No current code reference; possible future/manual export destination. |

## `docs`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `docs/adding-a-league.md` | Procedure and architecture notes for adding another league. | **necessary** | Current multi-league functionality; paths align with active design. |
| `docs/fart-rankings.md` | Ranking scope, coverage, outputs, and movement behavior. | **necessary** | Documents active concepts, though some example database filenames/paths predate per-league directories and should be refreshed. |
| `docs/league-tycoon-roster-upload.md` | Roster schema, matching policy, outputs, and replacement safety. | **necessary** | Documents active roster workflow; some output path examples predate per-league layout. |
| `docs/player-source-crosswalk.md` | Registry/crosswalk structure, match policy, coverage, and review files. | **necessary** | Documents active identity pipeline; some output examples predate per-league layout. |
| `docs/ranking-snapshots.md` | Snapshot storage, creation, reference selection, and movement rules. | **necessary** | Documents active snapshot functionality; one storage example is RK-specific. |

## `logs`

All log instances below are diagnostic outputs, not inputs to the app or pipeline. Active scripts recreate/overwrite them as needed; therefore the existing instances are flagged **no longer needed**, while `logs/.gitkeep` is necessary to retain the intended directory.

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `logs/.gitkeep` | Keeps the ignored diagnostics directory in Git. | **necessary** | Active scripts write validation/build reports under `logs`. |
| `logs/boone_canonical_validation.txt` | Latest global Boone canonical validation report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/boone_dynasty_parse.txt` | Latest cached Boone parse/promotion report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/boone_ranking_match_exceptions.csv` | Latest unmatched Boone ranking rows. | **no longer needed** | Reproducible diagnostic output; current per-league reports supersede global review. |
| `logs/boone_ranking_update_validation.txt` | Latest Boone update validation summary. | **no longer needed** | Reproducible diagnostic output. |
| `logs/dynastyprocess_canonical_validation.txt` | Latest global DynastyProcess canonical validation report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/dynastyprocess_ranking_match_exceptions.csv` | Latest unmatched DynastyProcess rows. | **no longer needed** | Reproducible diagnostic output. |
| `logs/dynastyprocess_ranking_validation.txt` | Latest DynastyProcess update validation report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/espn_depth_chart_capture.txt` | Historical ESPN capture report. | **no longer needed** | ESPN workflow was removed. |
| `logs/espn_depth_chart_parse.txt` | Historical ESPN parse report. | **no longer needed** | ESPN workflow was removed. |
| `logs/espn_depth_chart_unmatched_players.csv` | Historical unmatched ESPN players. | **no longer needed** | ESPN workflow was removed. |
| `logs/fantasypros_import.log` | Historical FantasyPros import log. | **no longer needed** | FantasyPros workflow was retired. |
| `logs/fantasypros_schema_report.txt` | Historical FantasyPros schema report. | **no longer needed** | FantasyPros workflow was retired. |
| `logs/fantasypros_validation_report.txt` | Historical FantasyPros validation report. | **no longer needed** | FantasyPros workflow was retired. |
| `logs/sleeper_canonical_validation.txt` | Latest global Sleeper canonical validation report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/sleeper_projection_match_exceptions.csv` | Latest global Sleeper match exceptions. | **no longer needed** | Reproducible diagnostic output. |
| `logs/sleeper_projection_validation.txt` | Latest Sleeper projection validation report. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/boone_canonical_validation.txt` | Boone validation report for League of Fantasy. | **no longer needed** | Reproducible per-league diagnostic output. |
| `logs/league_of_fantasy/dynastyprocess_canonical_validation.txt` | DynastyProcess validation report for League of Fantasy. | **no longer needed** | Reproducible per-league diagnostic output. |
| `logs/league_of_fantasy/eav_build.txt` | EAV build summary for League of Fantasy. | **no longer needed** | Reproducible build report. |
| `logs/league_of_fantasy/fart_ranking_build.txt` | FART build summary for League of Fantasy. | **no longer needed** | Reproducible build report. |
| `logs/league_of_fantasy/fart_ranking_validation.txt` | FART validation report for League of Fantasy. | **no longer needed** | Reproducible validation report. |
| `logs/league_of_fantasy/league_analysis_build.txt` | League-analysis build report for League of Fantasy. | **no longer needed** | Reproducible build report. |
| `logs/league_of_fantasy/player_source_crosswalk_exceptions.csv` | Crosswalk exceptions for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/player_source_crosswalk_validation.txt` | Crosswalk validation report for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/player_source_team_mismatches.csv` | Source-team mismatches for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/roster_match_exceptions.csv` | Roster match exceptions for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/roster_validation.txt` | Roster validation report for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/league_of_fantasy/sleeper_canonical_validation.txt` | Sleeper validation report for League of Fantasy. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/boone_canonical_validation.txt` | Boone validation report for RK Dynasty. | **no longer needed** | Reproducible per-league diagnostic output. |
| `logs/rk_dynasty/dynastyprocess_canonical_validation.txt` | DynastyProcess validation report for RK Dynasty. | **no longer needed** | Reproducible per-league diagnostic output. |
| `logs/rk_dynasty/eav_build.txt` | EAV build summary for RK Dynasty. | **no longer needed** | Reproducible build report. |
| `logs/rk_dynasty/fart_ranking_build.txt` | FART build summary for RK Dynasty. | **no longer needed** | Reproducible build report. |
| `logs/rk_dynasty/fart_ranking_validation.txt` | FART validation report for RK Dynasty. | **no longer needed** | Reproducible validation report. |
| `logs/rk_dynasty/league_analysis_build.txt` | League-analysis build report for RK Dynasty. | **no longer needed** | Reproducible build report. |
| `logs/rk_dynasty/player_source_crosswalk_exceptions.csv` | Crosswalk exceptions for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/player_source_crosswalk_validation.txt` | Crosswalk validation report for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/player_source_team_mismatches.csv` | Source-team mismatches for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/roster_match_exceptions.csv` | Roster match exceptions for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/roster_validation.txt` | Roster validation report for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |
| `logs/rk_dynasty/sleeper_canonical_validation.txt` | Sleeper validation report for RK Dynasty. | **no longer needed** | Reproducible diagnostic output. |

## `tests`

| Location | Purpose | Flag | Evidence / note |
|---|---|---|---|
| `tests/fixtures/invalid_roster_missing_columns.csv` | Minimal invalid roster fixture missing required columns. | **no longer needed** | No test modules or repository references consume it; it is currently orphaned. |

## Final assessment

The functional core is coherent: the Streamlit app, configuration, active source updaters, per-league canonical datasets, raw last-successful caches, crosswalk, ranking snapshots, validation scripts, and deployment files all have traceable roles. The strongest cleanup candidates—without deleting anything here—are the broken FantasyPros launcher, all retired FantasyPros/ESPN artifacts, generated bytecode, current log instances, and the orphaned test fixture. The historical draft inputs and unused `03_output` placeholders should remain undecided until their intended future use is confirmed.
