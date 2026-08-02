# FART Project — Fresh-Chat Context and Handoff

## Purpose of this file

This is the primary context handoff for a fresh chat working in this repository.
Read this file before proposing work, asking product questions, or changing the
pipeline. It consolidates the useful decisions from the project conversation with
the implementation state that existed on 2026-07-30.

This document is deliberately written for an AI agent rather than as polished
end-user documentation. It includes settled product decisions, implementation
contracts, current validation totals, known limitations, historical dead ends,
and instructions for resuming work safely.

### Document authority hierarchy

Use sources of truth in this order; do not invent a conflicting hierarchy:

1. **Machine state (always wins for counts, paths, timestamps):**
   `00_admin/*.json`, canonical CSVs under `02_system/database/`, and
   `02_system/database/source_status.json`.
2. **This file (`FART_PROJECT.md`):** primary fresh-chat handoff for settled
   formulas, non-negotiable boundaries, failure-safety rules, dead ends, and
   current implementation status.
3. **`fantasy-helper-project-summary.md`:** earlier broad product direction and
   scope framing. Prefer this file when the two conflict on implementation
   status or pipeline detail; prefer the summary only for high-level product
   intent that is not restated here.
4. **`README.md`:** human onboarding and launcher index. It should point here
   for handoff detail, not redefine product contracts.

If a count or timestamp in this document differs from a current generated file,
inspect the current pipeline output and update this handoff rather than blindly
preserving the stale value.

## Status at a glance (updated 2026-08-02)

| Area | Status |
|------|--------|
| Data pipeline (Sleeper, DynastyProcess, Boone, roster, crosswalk, FART) | Implemented and validated |
| Local Streamlit dashboard (`app.py` / `RUN_DASHBOARD.cmd`) | Implemented and validated |
| In-dashboard source refresh, Update All, roster upload, scoring inspector | Implemented and validated |
| Hosted deployment (Railway, GitHub auto-redeploy, persistent volume) | Implemented (2026-08-01) |
| League Analysis (power rank, positional starters, budget, Claude strategy label) | First pass implemented (2026-08-01) |
| EAV | **Not working.** 5 algorithmic attempts rejected; PAUSED pending user's manual calibration (see "Estimated Auction Value") |
| League Analysis/Strategy refinement (free-agent availability at position of need) | Deferred, depends on EAV |
| Midseason trade-deadline workflows | Deferred |
| ESPN enrichment, FantasyPros as an active source | Retired 2026-08-01; do not restore without explicit user request |

## Executive summary

The product is the **Free Agent Rankings Table**, displayed as **FART**.

FART is a private fantasy-football preparation tool for one user. The eventual
target is a hosted, multi-computer preseason rankings app. Locally, the
application already begins with a league selector and, after selecting a league,
shows the free-agent rankings for that league.

Only one pilot league exists today:

- League ID: `rk_dynasty`
- League name: Raymond Key LoF
- Platform: League Tycoon
- Season: 2026
- Format: 12-team contract dynasty, half PPR, with superflex

The data pipeline is implemented and validated. The **local Streamlit dashboard
is also implemented and validated**. Hosted multi-computer deployment is the
remaining first-deliverable gap. Do not rebuild the local dashboard unless the
user asks for a redesign or a proven bug fix.

The active data sources are:

- Sleeper projections, used to calculate **Our Score**
- DynastyProcess 1QB and 2QB dynasty ECR, averaged into one **Dynasty ECR**
- Justin Boone/Yahoo dynasty trade-value charts, converted into one **Boone Rank**
- A one-time-per-league League Tycoon roster CSV upload, used to identify free
  agents

FantasyPros was evaluated and then deliberately retired from the active design.
Do not restore it as a required source unless the user explicitly reverses that
decision.

## User and product intent

### Audience and access

- The entire tool is for the user alone.
- There is no multi-user product requirement.
- Authentication and security are out of scope.
- The app should eventually be hosted and usable from any of the user's
  computers.
- Hosting provider has not been finalized. Streamlit Community Cloud is a
  natural candidate, but it is not yet a settled requirement.

### Current use case

- The initial use case is preseason preparation.
- The first deliverable is primarily informational.
- A later phase may support midseason trade-deadline decisions.
- A later League Analysis/Strategy component is expected to be more directly
  decision-oriented, but it depends on the FART data foundation.
- Do not add league-level analysis or strategy to the first deliverable.

### First-deliverable success criteria

Split local completion from hosted completion so agents do not rebuild finished
work.

**Local first deliverable (implemented and validated):**

1. The user can select the pilot league.
2. The FART dashboard appears from `RUN_DASHBOARD.cmd` / `app.py`.
3. Active external sources can be refreshed from the dashboard.
4. The table is populated from automatically gathered source data.
5. Our Score is demonstrably calculated from projections under the selected
   league's scoring rules.
6. Source failures and material limitations are visibly communicated.
7. The single current roster can be uploaded/replaced with validation-before-
   replacement.

**Hosted first deliverable (implemented 2026-08-01):**

1. The same local workflows work from any of the user's computers via a hosted
   deployment: Railway, deployed from the `richie-droid/fart-machine` GitHub
   repo with auto-redeploy on push to `main`.
2. Uploaded roster state and canonical source data survive across sessions and
   machines: a persistent Railway volume (`fart-machine-data`, mounted at
   `/data`) backs `02_system/database` and `01_input/rosters` via symlinks set
   up by `start.sh` on container boot, seeded from the committed repo state on
   first boot only.
3. Hosting provider and durable storage choices are settled: Railway + one
   persistent volume, as above. `00_admin/player_aliases.csv` is intentionally
   not on the volume and resets to its committed version on each redeploy —
   a known, low-impact, self-healing gap, not an oversight.

The visual design is not considered the difficult or defining part of this
deliverable. Functional correctness, source reliability, and transparent scoring
matter more.

## Settled terminology

- Full name: **Free Agent Rankings Table**
- Short/display name: **FART**
- The older generic phrase "Player Ranking Dashboard" describes the broad
  deliverable but is not the preferred display name.
- **Our Score** means projected fantasy points under the selected league's
  scoring settings.
- **Our Rank** means the player's **Overall Rank** derived from Our Score. There
  is no separate stored "Our Rank" column; Overall Rank is the Our Rank value
  used in comparisons and movement.
- **Dynasty ECR** means the configured blend of DynastyProcess ranks.
- **Boone Rank** means the overall rank derived from Justin Boone's positional
  trade values.
- **EAV** means Estimated Auction Value. It is intentionally unimplemented in
  the first deliverable.

## First user experience

### Entry flow

1. Show a league selector.
2. Initially, it contains only Raymond Key LoF.
3. Design the selector and data contracts so more leagues can be added later.
4. After selection, show the selected league's FART dashboard.

### Roster input

- League rosters are supplied through a League Tycoon CSV export.
- This is expected to be a one-time upload per league, with later re-uploads as
  needed.
- The single retained pilot roster input is:
  `01_input/rosters/rk_dynasty/current_roster.csv`
- The original file was supplied from the user's Downloads directory and was
  migrated to the current-only storage contract.
- The dashboard supports validated upload and replacement.
- No previous roster inputs or roster-state history are retained.
- Failed validation preserves the current roster unchanged.

### Update behavior

"Automatic" does not mean an unattended background schedule. It means the user
clicks a specific update button in the dashboard and the app performs the
necessary refresh process.

The user is comfortable with an authenticated browser being open or granting
minor approvals when a source genuinely requires it. The current active sources
do not require the user's FantasyPros login.

The implemented dashboard controls are:

- Update All (sequential; independent per-source outcomes)
- An independent update action for each source
- Clear source-specific success/failure notification
- Last-success timestamp and data freshness
- Preservation of the last successful canonical data if a refresh fails

Refreshes remain independent: one failed source must not destroy good data from
the other sources. Dashboard refreshes go through
`02_system/scripts/process_source_update.py`; do not reimplement that
orchestration in the UI.

## Player population

- Include rookies.
- Our Score applies to rookies whenever a projection exists.
- A rookie or prospect without a projection should remain visible if another
  active source recognizes the player, with blank Our Score and Our ranks.
- FART displays players not found on the uploaded league roster.
- Source-only player identities can expand the canonical player registry.
- K and DST are part of the player pool and receive position ranks.

## Metric definitions and non-negotiable boundaries

### Our Score

Our Score is:

> Sleeper season projections scored using the selected league's configured
> scoring rules.

Our Score must not include:

- Age
- Positional scarcity
- Dynasty ECR
- Boone ranks or trade values
- Market data
- Auction-value adjustments
- Any other subjective dynasty multiplier

Those concepts may later influence Estimated Auction Value or strategy outputs,
but they must not contaminate Our Score.

The user initially considered whether projected points alone overlooked something
and ultimately settled on projected points as the correct definition.

### Overall Rank

- Rank QB, RB, WR, and TE together.
- Sort descending by Our Score.
- Ties use shared minimum rank.
- K and DST have blank Overall Rank.
- Calculate the rank across all players with Our Score before filtering to free
  agents.

The rank-before-filter rule is important. A free agent may appear with Overall
Rank 8, for example, because seven rostered players have higher scores. Do not
renumber the free-agent view starting at 1.

### Position Rank

- Rank descending by Our Score within position.
- Applies to QB, RB, WR, TE, K, and DST.
- Ties use shared minimum rank.
- Calculate across the complete scored player pool before filtering to free
  agents.

### Dynasty ECR

The pilot league reduces QB scoring compared with many superflex leagues. To
avoid using an overly QB-heavy 2QB rank or an overly QB-light pure 1QB rank:

- Use DynastyProcess 1QB ECR.
- Use DynastyProcess 2QB ECR.
- Dynasty ECR is their arithmetic mean.
- Apply the same mean rule to all positions, not just quarterbacks.

This is an intentional league-level approximation and is not accidental.

### Boone Rank

Justin Boone publishes separate position pages and trade values.

- QB Boone Value is the arithmetic mean of the 1QB and 2QB trade values.
- RB, WR, and TE use the PPR trade value.
- Convert those values to a cross-position Boone Rank by sorting the composite
  trade value descending.
- Ties use shared minimum rank.

### Our Rank vs Dynasty ECR

"Our Rank" here is Overall Rank (rank by Our Score across QB/RB/WR/TE).

Formula:

`Dynasty ECR - Overall Rank`

- Positive: Our Rank (Overall Rank) is more favorable than Dynasty ECR.
- Negative: Our Rank (Overall Rank) is less favorable than Dynasty ECR.
- Blank when the comparison cannot be computed.

### Estimated Auction Value (started 2026-08-02, status: PAUSED — see below)

This is the user-approved design phase referenced above. Full draft-history
images (2022-2025) were initially transcribed for this purpose, then
deliberately abandoned as an EAV input: the league raised its salary cap and
adjusted every contract upward a few years back, so historical dollar figures
are not comparable across seasons, and reconstructing each team's point-in-time
budget and roster construction at draft time is not practical from what's
available. EAV is derived entirely from current-season data instead, via
`02_system/scripts/build_eav.py`.

**Current status: the algorithm does not work yet and the user's verdict on
the latest attempt was "this is terrible."** Do not treat anything below as
settled. `build_eav.py` currently contains the v5 attempt (still wired into
every pipeline, still populating `estimated_auction_value` in the live
dashboard) purely because nothing better has replaced it yet — its output is
explicitly known-bad and should not be trusted or cited as a working feature.
The next step, in progress, is manual calibration: `EAV_Manual_Calibration.xlsx`
(one tab per QB/RB/WR, top 24 rostered players by current salary alongside
the top 24 free agents by Our Score with a blank input column) was handed to
the user to fill in by hand. A future session should ask for those manually
assigned numbers and try to reverse-engineer what actual pattern the user's
judgment follows, rather than proposing another top-down formula.

Five approaches were tried and rejected, in order. Read this before proposing
a sixth top-down formula — the goal is to learn *why* each failed, not to
avoid repeating the exact same one:

1. **VOR + Dynasty ECR adjustment + positional scarcity, calibrated to 80% of
   remaining cap.** Replacement level = Our Score at the league's derived
   demand rank per position (starters + FLEX/SUPERFLEX share, from
   `rk_dynasty.json`). Rejected: with only ~24 total free agents clearing
   replacement level league-wide, forcing their values to collectively sum to
   the *entire* 80%-of-cap pool inflated the top of the market to
   unrealistic levels ($183 RBs against a $61 highest actual rostered RB
   salary).
2. **Direct percentile interpolation against real rostered salaries**
   (blend Our Score/ECR into one quality percentile per player, interpolate
   free agents against the empirical rostered percentile-to-salary curve).
   Rejected: individual contracts are noisy in a contract-dynasty league —
   one legitimately-explainable outlier (e.g. a QB still paid a real
   veteran-market salary despite a since-cratered season) bent the whole
   local interpolation around it. Binning into medians reduced this but
   still undervalued the top of the market because the median absorbed real
   investment alongside cheap "punt" contracts at the same nominal rank.
3. **Starter-level salary (mean of the top demand(P) rostered salaries *by
   salary rank*) + VOR-based linear scaling.** Better-grounded, but the
   scaling still concentrated value narrowly and, once combined with the
   80%-of-cap pool ceiling, ended up scaling everything down further —
   Lamar Jackson landed at $31 against a stated expectation of $60-65.
4. **Fixed rank-band tiers (QB 1-4/5-10/11-16, RB & WR 1-4/5-12/13-20/21+,
   TE 1-3/4-6/7-16), with BOTH rostered pricing tiers and free-agent
   eligibility tiers assigned by ranking the FULL combined (rostered + free
   agent) pool by Our Score.** This is the version that surfaced the key
   insight: ranking a free agent against already-rostered stars nobody can
   actually bid on is the wrong comparison. Derrick Henry and Saquon
   Barkley, clearly the best available free-agent RBs, priced as "Tier 2"
   ($19) rather than "Tier 1" ($50) purely because several *rostered* RBs
   outscored them — an accurate quality ranking, but not how auction
   psychology actually works.
5. **Same tiers, but free-agent eligibility ranked against OTHER FREE AGENTS
   ONLY** (pricing tiers still come from rostered salary rank). This fixed
   the Henry/Barkley problem directly — they became Tier 1 by definition as
   the best available RBs — but exposed a starker version of the tier
   system's core tradeoff: every player within a tier now visibly shares the
   *exact same flat price* (e.g. the top 4 available QBs all priced at
   $44 regardless of the real gap between them). The user's verdict: not
   good enough to keep as-is.

Open questions / hypotheses for whoever picks this back up, informed by user
feedback across these iterations:

- Rookie-scale contracts are cheap by fixed league rule, not by market
  judgment, and should not be treated as comparable signal to a real
  veteran/free-agent-market contract — ranking rostered players by salary
  (not quality) for pricing tiers handles this automatically and should be
  kept.
- A rostered player's salary reflects a bet made *at the start of a season*
  under "best of what was available" logic — the same logic that should
  apply to a free agent being priced *now*. A since-declined but
  legitimately-signed veteran contract (e.g. Justin Fields at $31 on a
  29-point pace) is real signal, not noise to exclude.
- Free agents should be compared to the current pool of what's actually
  available, not to a full league-wide ranking that includes players no one
  can bid on.
- Flat per-tier pricing is the specific thing the user rejected. Whatever
  replaces it needs within-tier (or continuous) differentiation without
  reintroducing the individual-contract noise problems from attempts 2-3.
- K and DST have been excluded from every attempt so far, same reasoning as
  League Analysis's power score: kicker scoring is explicitly provisional,
  and neither position is a scarce dynasty asset the way QB/RB/WR/TE are.
  No feedback has challenged this; carry it forward unless told otherwise.
- League Tycoon's own `VAL`/`ADP` columns (present in the roster export) are
  intentionally excluded as an input or calibration baseline, per explicit
  user decision in the original design conversation — this model is meant
  to be fully independent of them.

## Pilot league configuration

Always read `00_admin/leagues/rk_dynasty.json` rather than reconstructing these
rules from this summary.

### League structure

- 12 teams
- Contract dynasty
- Half PPR
- Salary cap: 250
- Minimum salary: 1
- Starters:
  - QB: 1
  - RB: 2
  - WR: 2
  - TE: 1
  - FLEX: 1
  - SUPERFLEX: 1
  - DST: 1
  - K: 1
- Bench: 15
- IR: 15

### Relevant scoring

- Passing yards: 1 point per 50 yards
- Passing touchdown: 4
- Interception: -2
- Passing completions: 1 point per 20 completions
- Rushing yards: 1 point per 10 yards
- Rushing touchdown: 8
- Reception: 0.5
- Receiving yards: 1 point per 10 yards
- Receiving touchdown: 8
- Fumble lost: -2
- Extra point made: 1.5

Official field-goal scoring is distance based:

- 0–39 yards: 3
- 40–49 yards: 4
- 50–59 yards: 5
- 60+ yards: 6

Current projection data does not expose the necessary field-goal distance
breakdown. The approved first-pass approximation is therefore 3 points for every
projected field goal made. All affected kicker scores must be marked incomplete
or provisional and the UI must notify the user.

Supported DST scoring is applied where Sleeper supplies a corresponding
projection, including:

- Sack: 1
- Interception: 2
- Fumble recovery: 2
- Blocked kick: 2
- Defensive touchdown: 8

### Intentional current scoring exclusions

The first implementation excludes the following when the source does not provide
enough information:

- Passing yardage bonuses
- Rushing yardage bonuses
- Receiving yardage bonuses
- Two-point conversions
- Individual return production
- DST points-allowed bands
- Unsupported DST events

These exclusions are part of the validation detail and should remain visible.
Do not silently claim exact league scoring while they remain excluded.

## Active source contracts

### Sleeper projections

Role:

- Production projection source
- Basis of Our Score

Current canonical files:

- `02_system/database/sleeper_current_projections.csv`
- `02_system/database/rk_current_scored_projections.csv`

Updater:

- `02_system/scripts/update_sleeper_projections.py`
- `UPDATE_SLEEPER_PROJECTIONS.cmd`

Operational rules:

- Cache raw responses.
- Validate position coverage and generated scores.
- Preserve the prior successful canonical files on failure.
- The projection endpoint is not treated as a guaranteed public contract, so
  caching and defensive validation are mandatory.
- Cache-only operation is useful for low-cost, repeatable tests.

Validated status on 2026-07-30:

- Data as of: `2026-07-30T07:50:33Z`
- 635 projection rows
- QB 77
- RB 137
- WR 218
- TE 127
- K 44
- DST 32
- 635 scored rows
- 44 incomplete/provisional kicker scores

### DynastyProcess rankings

Role:

- Production dynasty ECR source

Source:

- `https://raw.githubusercontent.com/DynastyProcess/data/master/files/values-players.csv`
- Dataset licensing is GPL-3.0. For this private single-user tool, treating the
  data as an upstream dependency with attribution via source links is the
  accepted current approach. Revisit distribution obligations if the app becomes
  public, multi-user, or redistributes derivative ranking datasets.

Current files:

- Canonical:
  `02_system/database/dynastyprocess_current_rankings.csv`
- Raw cache:
  `02_system/raw/dynastyprocess/values-players.csv`

Updater:

- `02_system/scripts/update_dynastyprocess_rankings.py`
- `UPDATE_DYNASTYPROCESS_RANKINGS.cmd`

Validated status on 2026-07-30:

- Data as of: 2026-07-24
- 646 rows
- QB 95
- RB 182
- WR 240
- TE 129
- ECR method: mean of 1QB and 2QB

### Justin Boone/Yahoo rankings

Role:

- Production dynasty trade-value/ranking source

Current files:

- Canonical:
  `02_system/database/boone_dynasty_rankings.csv`
- Raw cache:
  `02_system/raw/yahoo/boone_dynasty_tables.json`

Updater:

- `02_system/scripts/update_boone_rankings.py`
- `UPDATE_BOONE_RANKINGS.cmd`

Low-level/historical parser:

- `02_system/scripts/parse_boone_rankings.py`
- This parser handles an already captured payload. Normal production refreshes
  should use the updater.

Validated status on 2026-07-30:

- Data label: Wed, Jul 15, 2026
- 410 rows
- QB 85
- RB 100
- WR 130
- TE 95

The production updater:

- Starts from the current QB article as a discovery seed.
- Discovers the current position-page links.
- Uses four page requests for a full live refresh: seed/QB plus RB, WR, and TE.
- Requires exactly one valid rankings table per position.
- Checks expected headers and minimum row counts.
- Writes cache before canonical promotion.
- Preserves the last successful canonical result when validation fails.

Current discovery seed:

`https://sports.yahoo.com/fantasy/article/fantasy-football-dynasty-rankings-2026-trade-value-charts-justin-boone-qb-quarterback-182445797.html`

Current position pages are also recorded in
`02_system/database/source_status.json`. Discover them dynamically rather than
hard-coding the July 2026 set forever.

### League Tycoon roster

Role:

- Establish the rostered-player set for the selected league.
- FART is the complement of that set within the canonical player population.

Files:

- Current input:
  `01_input/rosters/rk_dynasty/current_roster.csv`
- Canonical roster:
  `02_system/database/rk_dynasty_roster.csv`
- Availability:
  `02_system/database/rk_dynasty_player_availability.csv`

Importer:

- `02_system/scripts/import_league_tycoon_roster.py`
- `IMPORT_RK_ROSTER.cmd`

Pilot import totals:

- 2,201 rows in the export
- 182 rostered players
- 12 teams
- 181 matched rostered players
- 1 roster exception
- 637 free agents

Known roster exception:

- Makai Polk
- League team: LGBTQBranson+
- Position: WR
- No NFL team in the export
- Not found in the current player master

This exception is documented and is not evidence that the whole import failed.

### ESPN enrichment (removed 2026-08-01)

- ESPN depth-chart data was optional enrichment only and was never a required
  source for FART generation.
- The capture/parse scripts, canonical ESPN data, and the Playwright
  dependency they required were deleted since they were unused and hosting
  doesn't need a browser-automation dependency.
- The crosswalk build previously (incorrectly) hard-required the ESPN file
  to exist, which would have broken every update on a fresh host with no
  ESPN data. That was fixed: ESPN is now treated as genuinely optional
  (empty match data when absent), matching this section's original intent.
- Do not restore ESPN capture without an explicit user request.

## FantasyPros decision history

FantasyPros was initially considered for projections and rankings.

The API proof of concept showed:

- A limited public response despite a much larger declared player population
- Only 10 sample records returned in the tested access tier
- A `public_api_limited` condition
- Premium MVP website membership did not establish entitlement to the full API

The user chose to avoid committing to FantasyPros API cost and then explicitly
promoted Sleeper as the projection source. There is no present need to retain
FantasyPros as a parallel production dataset.

Consequences:

- FantasyPros is retired from the active pipeline.
- Old canonical FantasyPros outputs were moved under
  `02_system/archive/fantasypros_legacy`.
- The experimental scripts and manual-import tooling were deleted 2026-08-01
  (they were unused historical reference only, not active code). This
  decision history is kept as the record of why FantasyPros was evaluated
  and rejected.
- Do not use FantasyPros freshness as a product requirement.
- Do not make dashboard success depend on FantasyPros credentials.
- Do not restore FantasyPros merely as a "sanity check" unless the user
  explicitly asks for a comparison study.

## Player identity and crosswalk rules

Canonical identity files:

- `02_system/database/player_master.csv`
- `02_system/database/player_registry.csv`
- `02_system/database/player_source_crosswalk.csv`
- `00_admin/player_aliases.csv`
- `00_admin/player_alias_overrides.csv`

Builder:

- `02_system/scripts/build_player_source_crosswalk.py`
- `BUILD_PLAYER_CROSSWALK.cmd`

Current canonical population:

- 818 player-position rows

Current source coverage:

- Sleeper: 635 of 635
- DynastyProcess: 646 of 646
- Boone: 410 of 410
- League Tycoon: 181 of 182

Known source exceptions:

- League Tycoon:
  - Makai Polk

Required sources have complete expected coverage, and there were zero team
mismatches at the last validation.

Important identity behavior:

- Exact normalized name plus position may match automatically.
- Fuzzy matches are candidates only and must never be accepted automatically.
- Explicit alias overrides are the correct way to resolve ambiguous identities.
- Preserve source IDs in the crosswalk.
- New identities from valid active sources may be promoted into the registry.
- The first source promotions added 79 DynastyProcess-only identities, 61 Sleeper
  identities, and two Boone-only identities: Jalon Daniels and Athan
  Kaliakmanis.
- A known Sleeper alias is Marquise Brown / Hollywood Brown.

## FART output contract

Generator:

- `02_system/scripts/build_fart_rankings.py`
- `BUILD_FART_RANKINGS.cmd`

Canonical outputs:

- All-player ranking universe:
  `02_system/database/rk_all_player_rankings.csv`
- Free-agent display dataset:
  `02_system/database/rk_fart_rankings.csv`

Validated output totals on 2026-07-30:

- 818 all-player rows
- 637 free-agent rows
- 635 scored rows
- 559 Overall Rank rows
- 635 Position Rank rows
- 511 Our Rank vs Dynasty ECR comparison rows

The current first free-agent result can include Lamar Jackson with Overall Rank
8. That is expected and is a useful regression example for the rank-before-filter
rule.

Unprojected prospects should remain in the free-agent file with blank Our Score
and Our ranks while retaining Dynasty ECR or Boone data when available.

## Rank-movement snapshots

Implementation:

- `02_system/scripts/ranking_snapshots.py`
- Documentation:
  `docs/ranking-snapshots.md`

Storage:

- `02_system/database/ranking_snapshots/rk_dynasty/`
- Index:
  `02_system/database/ranking_snapshots/rk_dynasty/snapshot_index.json`

Movement basis:

- QB/RB/WR/TE: Overall Rank
- K/DST: Position Rank

Formula:

`reference rank - current rank`

- Positive means improvement.
- Negative means decline.
- Zero means no change.
- Blank means no valid comparison snapshot.

Tracked periods:

- Change Since Prior Refresh
- 7-Day Change
- Preseason Change

Snapshot behavior:

- Snapshots are compact, not full duplicates of all source data.
- They retain the identifiers and rank-related fields needed for comparisons.
- Identical rank states are deduplicated.
- A source refresh or roster change that does not alter the rank state must not
  create fake movement history.
- The state fingerprint is based on Overall Rank and Position Rank state.

Current snapshot state:

- One snapshot
- Snapshot ID: `20260730T174156907086Z`
- Timestamp: `2026-07-30T17:41:56Z`
- 818 rows
- 635 ranked rows
- Complete: true
- It is the preseason baseline.
- Preseason Change is currently 0 for all 635 ranked players.
- Prior-refresh and 7-day changes are blank because there is not yet a second
  distinct or qualifying older state.

The movement formula has been tested in memory: a one-rank improvement yields
`+1`, and a one-rank decline yields `-1`.

## Dashboard table (implemented)

The local dashboard table is interactive and supports:

- Sorting
- Filtering
- Column resizing
- Column hiding
- Pinning
- Reordering

The settled default columns, in order, match `app.py` `DISPLAY_COLUMN_MAP`:

1. Name
2. Position
3. NFL Team
4. Estimated Auction Value
5. Overall Rank
6. Position Rank
7. Dynasty ECR
8. Boone Rank
9. Our Rank vs Dynasty ECR
10. Change Since Prior Refresh
11. 7-Day Change
12. Preseason Change
13. Bye Week
14. Age
15. Experience

Default position display limits:

- QB: 36
- RB: 70
- WR: 70
- TE: 36
- K: 32
- DST: 32

The dashboard includes accessible validation detail:

- Projection inputs used
- League scoring rates
- Calculated scoring components
- Excluded or approximated components
- Source freshness
- Source refresh state
- The provisional kicker-scoring warning

The implemented scoring inspector validates every canonical scored player. At
the 2026-07-30 checkpoint, all 635 component totals reproduced canonical Our
Score: 591 complete offensive/DST scores and 44 explicitly provisional kicker
scores.

## Current implementation boundary

### Implemented and validated

- Local Streamlit dashboard with a read-only ranking grid
- League selector UI with Raymond Key LoF
- League Tycoon roster upload UI
- Single-current-roster storage with validation-before-replacement
- Independent dashboard refresh controls for Sleeper, DynastyProcess, and Boone
- Per-source live-request expectations, progress, success, and failure feedback
- Sequential Update All control with independent source outcomes
- One shared downstream rebuild after Update All source attempts complete
- Partial-success handling that preserves failed sources and promotes successful
  ones
- Per-player Our Score inspector with searchable projected-player selection
- Component-level Sleeper inputs, league rules, calculations, and point results
- Independent component-total math check against canonical Our Score
- Position-specific exclusions, approximations, completeness, and source context
- Interactive FART grid with the settled default columns
- Position filters and configured default position limits
- Source freshness cards, current dataset metrics, and kicker warning
- User-facing ranking-methodology detail
- League and FART configuration
- League Tycoon roster import
- Canonical player registry and source crosswalk
- Sleeper projection refresh, caching, validation, and league scoring
- DynastyProcess refresh, caching, validation, and ECR calculation
- Boone discovery, refresh, caching, validation, and composite rank
- FART all-player and free-agent output generation
- Rank-before-free-agent-filter behavior
- Rank movement snapshot storage and deduplication
- Preseason baseline
- Source and derived-output status record
- Windows command launchers
- Project validation scripts

The last known complete validation passed for:

- Project configuration
- Sleeper import/scoring
- DynastyProcess import
- Boone import
- FART rankings

### Implemented since (2026-08-01)

- Hosted deployment on Railway, auto-redeploying from GitHub
- Durable storage for hosted roster and canonical data via a persistent volume
- League Analysis first pass: per-team power rank, positional starter counts,
  and salary-cap budget, plus an on-demand Claude-driven strategy label for
  the user's own team

### Not yet implemented

- EAV. Five algorithmic approaches were tried and rejected (see "Estimated
  Auction Value" above for the full history); status is PAUSED pending
  manual calibration data from the user. Historical draft-history salaries
  were evaluated and explicitly rejected as an input regardless of
  algorithm — that part is settled even though the algorithm itself isn't.
- League Analysis/Strategy refinement that weighs free-agent availability at
  a team's specific position of need (this depends on EAV being settled
  first, not just league-wide scarcity)

Do not describe any of these as completed merely because their requirements are
documented. The local dashboard and pipeline above are completed; do not rebuild
them.

## League Analysis (first pass, 2026-08-01)

Settled scope for the first version. Treat anything not listed here as still
open, per the user's own framing: "we will dial it in once we are able to
determine the EAV."

### Data

- `02_system/scripts/build_league_analysis.py` produces
  `02_system/database/league_analysis.csv`, one row per fantasy team.
- Wired into the same pipelines as FART: `process_source_update.py` (single
  source and "all"), `process_roster_upload.py`, and all local `.cmd`
  build/update launchers. It recomputes automatically whenever FART data or
  the roster refreshes — no separate trigger.
- Per-player salary comes from an optional `Real Salary` column in the League
  Tycoon roster export (`00_admin/schemas/league_tycoon_player_export.json`).
  Absent or unparseable values are treated as blank/zero, not an error.

### Power rank

- For each team, fills QB(1)/RB(2)/WR(2)/TE(1) base slots by Our Score, then
  fills SUPERFLEX from the single best leftover QB/RB/WR/TE, then FLEX from
  the best remaining RB/WR/TE leftover. This greedy is exact for this slot
  structure because SUPERFLEX's eligible set is a superset of FLEX's.
- 8 offensive slots evaluated per team (6 base + FLEX + SUPERFLEX). K and DST
  are excluded from the power score entirely — kicker Our Score is explicitly
  provisional and would distort comparisons; DST was excluded for symmetry
  and simplicity in this first pass.
- Positional starter counts shown per team are read directly off that solved
  lineup, so a team's SUPERFLEX or FLEX pick can push a position's count
  above its base roster requirement (e.g., 2 "starting" QBs if SUPERFLEX went
  to a QB). This is intentional, not a bug.
- A team unable to fill all 8 slots from its current roster is a real,
  informative condition (roster thinness), not a data error — it produces a
  non-blocking warning in the build report, not a failed build.

### Budget

- Total salary per team (sum of `Real Salary` across their roster) subtracted
  from the league's cap (`salary_cap.cap` in `00_admin/leagues/rk_dynasty.json`,
  currently 250) gives remaining cap.
- Full 12-team power-rank + budget table is visible to anyone viewing the
  dashboard; there is no per-user access restriction (matches the "personal
  tool, no authentication" stance elsewhere in this document).

### Strategy label

- Displayed only for the league config's `user_fantasy_team`
  (`SquishyCommishy`), not computed or shown for other teams, to keep API
  cost and scope minimal in this first pass.
- Triggered on-demand via a "Generate Strategy Analysis" button — never
  automatic — so viewing the tab or running Update All never fires an API
  call on its own.
- Calls the Anthropic API directly from `app.py` (not a subprocess), sending
  the user's team's power rank/score/remaining cap plus the full 12-team
  context, and asking for exactly one of "All-in" / "Balanced" / "Complete
  Rebuild" plus a short rationale. Requires `ANTHROPIC_API_KEY` as an
  environment variable (in `.env` locally, as a Railway variable when
  hosted); the key value is user-managed and was never sent to or stored by
  the assistant that built this.
- The label is intentionally Claude's judgment call over the two objective
  numbers (power rank tier and budget), not a hardcoded rank-position rule
  (e.g., strictly top-4/middle-4/bottom-4). The user explicitly wants this to
  be an analysis step, not a lookup table.

### Explicitly deferred

- Weighing free-agent availability at a team's position of need in the
  strategy call — needs EAV/draft-history work first, per the user.
- Bench depth beyond the 8 starting slots.
- Contract `Years` remaining (present in the export, not yet surfaced).
- Any rule that lets budget shift a team's tier/label on its own; for now
  Claude sees both numbers together and reasons freely, but there is no
  separate hardcoded interaction rule between them.

## Repository map

### Root configuration and documentation

- `README.md` — human onboarding and launcher index
- `FART_PROJECT.md` — this fresh-chat handoff (primary agent context)
- `fantasy-helper-project-summary.md` — earlier broad product direction
- `app.py` — Streamlit dashboard
- `scoring_detail.py` — pure component-level Our Score detail model
- `RUN_DASHBOARD.cmd`
- `00_admin/fart_config.json`
- `00_admin/source_config.json`
- `00_admin/leagues/rk_dynasty.json`
- `00_admin/schemas/league_tycoon_player_export.json`
- `00_admin/player_aliases.csv`
- `00_admin/player_alias_overrides.csv`

### Focused documentation

- `docs/fart-rankings.md`
- `docs/ranking-snapshots.md`
- `docs/player-source-crosswalk.md`
- `docs/league-tycoon-roster-upload.md`
- `02_system/scripts/README.md`

### Canonical database outputs

- `02_system/database/player_master.csv`
- `02_system/database/player_registry.csv`
- `02_system/database/player_source_crosswalk.csv`
- `02_system/database/sleeper_current_projections.csv`
- `02_system/database/rk_current_scored_projections.csv`
- `02_system/database/dynastyprocess_current_rankings.csv`
- `02_system/database/boone_dynasty_rankings.csv`
- `02_system/database/rk_dynasty_roster.csv`
- `02_system/database/rk_dynasty_player_availability.csv`
- `02_system/database/rk_all_player_rankings.csv`
- `02_system/database/rk_fart_rankings.csv`
- `02_system/database/source_status.json`
- `02_system/database/ranking_snapshots/rk_dynasty/`

### Core scripts

Dashboard orchestration (used by `app.py`; do not reimplement in the UI):

- `02_system/scripts/process_source_update.py` — single-source and Update All
  refresh orchestration with independent outcomes and downstream rebuild
- `02_system/scripts/process_roster_upload.py` — validated single-current-roster
  replacement

Source and ranking pipeline:

- `02_system/scripts/update_sleeper_projections.py`
- `02_system/scripts/update_dynastyprocess_rankings.py`
- `02_system/scripts/update_boone_rankings.py`
- `02_system/scripts/import_league_tycoon_roster.py`
- `02_system/scripts/build_player_source_crosswalk.py`
- `02_system/scripts/build_fart_rankings.py`
- `02_system/scripts/ranking_snapshots.py`
- `02_system/scripts/validate_project_config.py`
- `02_system/scripts/validate_league_config.py`
- `02_system/scripts/validate_sleeper_import.py`
- `02_system/scripts/validate_dynastyprocess_import.py`
- `02_system/scripts/validate_boone_import.py`
- `02_system/scripts/validate_fart_rankings.py`

### Root command launchers

- `INSTALL.cmd`
- `UPDATE_SLEEPER_PROJECTIONS.cmd`
- `UPDATE_DYNASTYPROCESS_RANKINGS.cmd`
- `UPDATE_BOONE_RANKINGS.cmd`
- `IMPORT_RK_ROSTER.cmd`
- `BUILD_PLAYER_CROSSWALK.cmd`
- `BUILD_FART_RANKINGS.cmd`
- `VALIDATE_PROJECT.cmd`

The production source and roster launchers rebuild downstream crosswalk/FART
outputs and snapshots where appropriate. Inspect the launcher and called scripts
before duplicating orchestration logic in the future UI.

### Environment

- The project uses a Python virtual environment under:
  `%LOCALAPPDATA%\venvs\fantasy-helper`
- `INSTALL.cmd` is the intended setup entry point.
- The project requirements include data tooling plus Streamlit and
  `streamlit-aggrid` for the planned UI.

## Failure safety and engineering rules

These are important product behaviors, not optional cleanup preferences:

1. Never replace a valid canonical source file with an empty, malformed, or
   suspicious refresh.
2. Fetch or load into a temporary/staging representation, validate it, then
   promote it atomically.
3. Preserve last-success timestamps separately from last-attempt timestamps.
4. Record the latest error without discarding the last successful data.
5. Keep sources independent so one failure does not erase unrelated rankings.
6. Support cache-based validation to avoid unnecessary live requests.
7. Keep proof-of-concept and regression requests small and slow when an API or
   site may impose limits.
8. Do not auto-accept fuzzy player matches.
9. Do not hide known incompleteness, especially kicker scoring.
10. Do not create a new movement snapshot when the relevant ranks did not change.
11. Compute ranks across the full eligible population before applying the
    free-agent display filter.
12. Preserve user changes and unrelated dirty-worktree content.
13. Run the relevant validators after pipeline changes.

## Guidance for the next fresh chat

Before doing new work:

1. Read this file completely, starting with **Status at a glance**.
2. Skim `README.md` for launchers. Read `fantasy-helper-project-summary.md` only
   for broad product intent; prefer this handoff for implementation status and
   formulas. Read the relevant focused document under `docs/` when touching that
   subsystem.
3. Inspect `00_admin/fart_config.json`,
   `00_admin/leagues/rk_dynasty.json`, and
   `02_system/database/source_status.json`.
4. Inspect current repository state and do not assume the totals in this handoff
   are still current.
5. Run or review the validators before making a structural change.
6. Do not ask the user to repeat settled decisions already captured here.
7. Do not rebuild the local dashboard; the remaining first-deliverable work is
   hosting unless the user asks otherwise.

### Five-minute resume / verify recipe

From the repo root, after the venv exists (`INSTALL.cmd` if needed):

1. Run `VALIDATE_PROJECT.cmd` and confirm project/source/FART validators pass.
2. Open `02_system/database/source_status.json` and confirm last-success times and
   row counts for Sleeper, DynastyProcess, Boone, and derived FART outputs.
3. Run `RUN_DASHBOARD.cmd`, select Raymond Key LoF, and confirm the free-agent
   grid, source freshness cards, and kicker provisional warning appear.
4. Optional smoke: open the scoring inspector for one scored player and confirm
   component totals match Our Score.

If any of those fail, fix or report the validation failure before starting new
feature work.

### Most likely next phase

The local dashboard is implemented in `app.py` and launched with
`RUN_DASHBOARD.cmd`. It loads the canonical Raymond Key LoF FART data, applies
the configured default view, shows source freshness and the kicker limitation,
safely replaces the league's single current roster through a CSV upload, and
orchestrates source refreshes through `process_source_update.py` rather than
inline UI logic.

The intended local first-deliverable workflows are now implemented and
validated. The next focused phase should prepare and deploy the hosted
application so it works from multiple computers while preserving the single
current roster and canonical source data.

This "most likely next phase" is context, not authorization to build it in a turn
where the user asked only for documentation.

## Questions that remain open

These questions are intentionally deferred and should be asked only when they
become necessary for the next concrete build:

- Exact visual style and branding
- Final hosting provider
- Whether the hosted environment will persist uploaded roster files directly or
  require durable external storage
- EAV methodology
- League Analysis/Strategy scope
- Midseason trade-deadline workflows

When clarification is needed, group questions in batches of no more than 10.
Ask about the immediate deliverable first, not speculative later phases.

## Compact decision checklist

Use this as a regression checklist:

- Product name is FART.
- Personal tool; no authentication.
- Hosted/multi-computer is eventual target.
- League selector comes first.
- Raymond Key LoF is the only initial league.
- First deliverable is informational preseason rankings.
- Include rookies.
- Roster comes from League Tycoon CSV.
- Sleeper supplies projections.
- Our Score is league-scored Sleeper projected points only.
- Dynasty ECR is mean of DynastyProcess 1QB and 2QB ECR.
- Boone QB value is mean of 1QB and 2QB; other positions use PPR.
- EAV is NOT working yet (5 rejected attempts as of 2026-08-02, status
  PAUSED pending user's manual calibration in EAV_Manual_Calibration.xlsx —
  see "Estimated Auction Value" for full history). Historical draft salaries
  are not comparable across years (cap was raised) and are not used, but
  that's the only settled part; the current-season algorithm is not.
- Rank the complete player population before filtering free agents.
- K/DST receive position ranks but not Overall Rank.
- FantasyPros is not an active dependency; its scripts were removed 2026-08-01.
- ESPN enrichment was removed 2026-08-01; do not restore without explicit request.
- Kicker scores remain explicitly provisional.
- Refresh failures preserve last successful data.
- Local dashboard, roster upload, source refreshes, Update All, and full
  scoring-validation detail exist. Hosted deployment (Railway, GitHub
  auto-redeploy, persistent volume) is also implemented as of 2026-08-01.
- League Analysis first pass exists: power rank via optimal-lineup solver
  (K/DST excluded), salary-cap budget from an optional roster export column,
  and an on-demand Claude-driven strategy label for `user_fantasy_team` only.
  EAV-aware refinement remains deferred.
