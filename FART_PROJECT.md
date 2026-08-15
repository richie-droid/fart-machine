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
3. **`README.md`:** human onboarding, repository map, and launcher index. It should point here
   for handoff detail, not redefine product contracts.

If a count or timestamp in this document differs from a current generated file,
inspect the current pipeline output and update this handoff rather than blindly
preserving the stale value.

## Status at a glance (updated 2026-08-15)

| Area | Status |
|------|--------|
| Data pipeline (Sleeper, DynastyProcess, Boone, roster, crosswalk, FART) | Implemented and validated |
| Local Streamlit dashboard (`app.py` / `RUN_DASHBOARD.cmd`) | Implemented and validated |
| In-dashboard source refresh, Update All, roster upload, scoring inspector | Implemented and validated |
| Hosted deployment (Railway, GitHub auto-redeploy, persistent volume) | Implemented (2026-08-01) |
| League Analysis (power rank, positional starters, starter Pts/$, supply/demand, budget, Claude strategy label) | Expanded and implemented (2026-08-04) |
| EAV | v6 implemented and **enabled in the dashboard** (2026-08-02): composite-rank exponential decay reverse-engineered from user's manual calibration, reviewed and approved by the user (see "Estimated Auction Value"). **Manually overridable for QB/RB/WR/TE (2026-08-02)**, same pattern as Hot/Cold — see "Estimated Auction Value manual overrides" |
| Player flags (green/yellow/red) | Implemented (2026-08-02 as Hot/Cold, **widened to three buckets 2026-08-15**): user-editable column in the FART grid, now shown as 🟢/🟡/🔴 icons under the header "Flag", persisted per-league to `02_system/database/<league_id>/player_flags.csv` (see "Player flags") |
| Rankings-only leagues (`roster_tracking: false`) | Implemented (2026-08-15): a league with no roster to import — the whole player master is treated as available, My Team/League Analysis are omitted, and the roster upload step is replaced by `build_open_pool_availability.py` (see "Rankings-only leagues") |
| Historical cost-tier auction pricing | Implemented (2026-08-15): an EAV model for leagues with no rostered salaries to anchor to, priced from the league's own past drafts (see "Historical cost-tier pricing") |
| Multi-league support | Implemented (2026-08-02): the pipeline and dashboard are genuinely multi-tenant — every script takes `--league`, every per-league output lives under `02_system/database/<league_id>/`, and the dashboard's league selector discovers leagues dynamically from `00_admin/leagues/*.json` (see "Multi-league architecture" and `docs/adding-a-league.md`). Four leagues live today: `rk_dynasty`, `league_of_fantasy`, `trinity_ffl`, and `the_brethren` (the first with `roster_tracking: false` — see "Rankings-only leagues"). Three bootstrap-ordering bugs surfaced by the first hosted deploy and by adding the second league are fixed — see "Three real bugs found and fixed after the first hosted deploy" before touching this again. |
| League Analysis/Strategy refinement (free-agent availability at position of need) | Deferred, depends on EAV |
| Midseason trade-deadline workflows | Deferred |
| ESPN enrichment, FantasyPros as an active source | Retired 2026-08-01; do not restore without explicit user request |

## Executive summary

The product is the **Free Agent Rankings Table**, displayed as **FART**.

FART is a private fantasy-football preparation tool for one user. The eventual
target is a hosted, multi-computer preseason rankings app. Locally, the
application already begins with a league selector and, after selecting a league,
shows the free-agent rankings for that league.

Two leagues are configured today (see "Multi-league architecture" for how a
league is added):

- League ID: `rk_dynasty`, league name Raymond Key LoF, 12-team contract
  dynasty, half PPR, with superflex — the original pilot league.
- League ID: `league_of_fantasy`, league name League of Fantasy, 14-team
  contract league, half PPR, no superflex/DST/K starters, much more
  generous passing scoring (7pt passing TD, 25 yards/point vs.
  `rk_dynasty`'s 4pt/50yd) — added 2026-08-02, config translated from
  League Tycoon screenshots.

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

### Estimated Auction Value (started 2026-08-02, status: v6 IMPLEMENTED — see below)

This is the user-approved design phase referenced above. Full draft-history
images (2022-2025) were initially transcribed for this purpose, then
deliberately abandoned as an EAV input: the league raised its salary cap and
adjusted every contract upward a few years back, so historical dollar figures
are not comparable across seasons, and reconstructing each team's point-in-time
budget and roster construction at draft time is not practical from what's
available. EAV is derived entirely from current-season data instead, via
`02_system/scripts/build_eav.py`.

**Current status: v6 (composite-rank exponential decay) is implemented,
reviewed by the user against a sample, and enabled in the live dashboard
(`fart_config.json`'s `estimated_auction_value.enabled` is `true` as of
2026-08-02).** It was reverse-engineered from the user's own manual
calibration rather than proposed top-down, and reproduces the manual
numbers with R^2 = 0.91 (QB), 0.97 (RB), 0.89 (WR) — see the methodology
block at the top of `build_eav.py` for the full derivation. The user's
verdict on the sample was "these are close enough to work with."

Six approaches were tried in total; the first five were rejected. Read this
before touching the algorithm again — the goal is to understand *why* each
prior approach failed, not to accidentally reintroduce the same failure mode:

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
6. **Composite-rank exponential decay, reverse-engineered from manual
   calibration (v6, current implementation).** Instead of proposing a sixth
   top-down formula, the user hand-filled
   `01_input/EAV_Manual_Calibration.xlsx` (top-24 rostered-by-salary and
   top-24 free-agents-by-Our-Score per position, QB/RB/WR only) with their
   own judgment calls. Reverse-engineering that data showed EAV is not a
   function of Our Score alone — e.g. the user priced Christian Watson
   above Mike Evans despite Evans's higher Our Score, because Watson's
   Dynasty ECR is far better (younger/more durable asset vs. an aging
   veteran). Each free agent gets a composite rank
   (`0.78 * Our-Score-rank + 0.22 * Dynasty-ECR-rank`, both computed within
   the free-agent pool only, per insight #5 above), then a price via
   exponential decay from a ceiling anchored to the average of the top 3
   *current rostered* salaries at that position, rounded to realistic
   auction increments (whole dollars under $10, nearest $5 at/above $10 —
   every manually assigned value ≥$10 in the calibration file was an exact
   multiple of 5). This is what gives continuous within-tier
   differentiation without the flat-price problem from attempt 5. Fit
   quality: R^2 = 0.91 (QB), 0.97 (RB), 0.89 (WR). TE has no calibration
   tab, so its decay rate uses the mean of the other three positions
   (0.209) as a placeholder — a real TE calibration pass would sharpen
   this. **Reviewed by the user against a top-5-per-position sample
   (2026-08-02, verdict: "these are close enough to work with") and
   enabled in the live dashboard.**

Resolved by v6 (kept for context on why the design looks the way it does):

- Rookie-scale contracts being cheap by league rule rather than market
  judgment is now handled implicitly: the ceiling is the average of the top
  3 rostered salaries, not a rank-band tier average, so a cheap rookie
  contract simply doesn't reach the ceiling calculation unless the position
  pool is unusually shallow.
- Free agents are compared only to the current free-agent pool, never to
  the full rostered+FA pool, for both the composite rank and (indirectly)
  the ceiling — carried forward unchanged from insight #5.
- Flat per-tier pricing is resolved: the exponential decay curve gives every
  free agent a distinct (rounded) value based on their own composite rank,
  not a shared tier price.

Still open for whoever picks this back up next:

- **TE has no calibration tab** in `EAV_Manual_Calibration.xlsx`. Its decay
  rate (0.209) is a placeholder mean of QB/RB/WR, not fit to real TE
  judgment. If the user is willing to fill in a TE tab the same way, refit
  `DECAY_RATE["TE"]` against it.
- The composite-rank weight (0.78 Our Score / 0.22 Dynasty ECR) and the
  per-position decay rates were fit against only ~16-18 usable calibration
  rows per position (rows the user left blank or marked "NA" were excluded
  from fitting, per explicit user decision — blank means "didn't get to it,"
  "NA" means a deliberate zero). More calibration data, or a second
  calibration round after the user sees v6's live output, would sharpen
  these constants.
- A rostered player's salary reflects a bet made *at the start of a season*
  under "best of what was available" logic — the same logic that should
  apply to a free agent being priced *now*. A since-declined but
  legitimately-signed veteran contract (e.g. Justin Fields at $31 on a
  29-point pace) is real signal, not noise to exclude. v6 doesn't use
  individual rostered contracts directly (only the top-3 average for the
  ceiling), so this mostly matters if a future revision goes back to
  per-player rostered comparisons.
- K and DST remain excluded from every attempt so far, same reasoning as
  League Analysis's power score: kicker scoring is explicitly provisional,
  and neither position is a scarce dynasty asset the way QB/RB/WR/TE are.
  No feedback has challenged this; carry it forward unless told otherwise.
- League Tycoon's own `VAL`/`ADP` columns (present in the roster export) are
  intentionally excluded as an input or calibration baseline, per explicit
  user decision in the original design conversation — this model is meant
  to be fully independent of them.

### Player flags (implemented 2026-08-02 as Hot/Cold, widened 2026-08-15)

A user-editable manual annotation, independent of EAV or any other computed
field. In the FART grid, the **"Flag"** column (positioned right after NFL
Team) is an editable cell: click a row's cell and pick blank / 🟢 / 🟡 / 🔴
from the dropdown. Leaving it blank means the player isn't flagged, which is
the default and expected state for most players.

**Two-bucket Hot/Cold became three-bucket green/yellow/red on 2026-08-15**
so draft prep has a middle "maybe" state, not just buy/avoid.

- **The file stores names, the grid shows icons.** `player_flags.csv` holds
  `Green`/`Yellow`/`Red`, so it stays greppable and diffable and never
  depends on emoji surviving a round-trip through a Windows-default
  encoding. `PLAYER_FLAG_ICONS` maps name to icon on read and
  `PLAYER_FLAG_BY_ICON` maps back on write.
- **The icon has to be the cell value.** `allow_unsafe_jscode=False` on the
  AgGrid call, so a custom `cellRenderer` isn't available — hence the
  mapping rather than a renderer. Don't "simplify" this by storing emoji.
- **Legacy values are translated forward, not dropped.** `Hot` -> `Green`
  and `Cold` -> `Red` via `LEGACY_PLAYER_FLAGS` in `load_player_flags`.
  This is not cosmetic: the Railway volume outlives any deploy, so flags
  saved under the old scheme are still on disk. Verified live against a
  seeded legacy row.
- The rename also touched `fart_config.json`'s shared `default_columns`
  ("Hot/Cold" -> "Flag"), which applies to every league.

Implementation (`app.py`):

- Persisted per-league to `02_system/database/<league_id>/player_flags.csv`
  (`player_id,flag`), containing only rows the user has actually flagged
  for that league. Scoped per league since the FART grid it's edited in is
  itself scoped to whichever league is selected.
- Deliberately lives under `02_system/database/`, not `00_admin/`: that
  directory is the one backed by the Railway persistent volume (see
  `start.sh`), while `00_admin/` resets to the committed repo state on every
  hosted redeploy (the same reason `player_aliases.csv` isn't durable there
  — see the hosted first-deliverable notes above). No pipeline script
  (`build_eav.py`, `build_fart_rankings.py`, `process_source_update.py`,
  etc.) reads or writes this file, so a user's flags survive every local
  projection refresh and every hosted redeploy automatically.
- On each dashboard render, `load_player_flags` reads the current file and
  merges it onto the rankings by `player_id` before the position filter is
  applied, so flags on players outside the current filtered/limited view
  are preserved rather than lost.
- The AgGrid cell uses `agSelectCellEditor` (ag-Grid Community, no
  enterprise module needed) plus `cellClassRules`/`custom_css` for the
  font-color rule. `build_grid` diffs the grid's returned data against the
  flags loaded at the top of this render and only rewrites the CSV
  (atomically, same tempfile+`os.replace` pattern as the pipeline scripts)
  when something actually changed.
- Verified end-to-end in a live `streamlit run` session: edit persists to
  disk, survives a full page reload, survives an unrelated `build_eav.py`
  rerun (simulating a projection update), and reverts cleanly to blank when
  the flag is cleared or the file is absent.

### Estimated Auction Value manual overrides (implemented 2026-08-02)

The same user-editable-override pattern as Hot/Cold, applied to a computed
numeric field instead of a three-state flag — the design question flagged
in the prior handoff ("survive `build_eav.py` recompute" + "make clear
which values are computed vs. hand-set") is resolved as follows.

- Persisted per-league to
  `02_system/database/<league_id>/eav_overrides.csv` (`player_id,value`).
  Same directory tier as `player_flags.csv` for the same reason: backed by
  the Railway persistent volume, and no pipeline script (`build_eav.py`
  included) ever reads or writes it, so a hand-set value survives every
  local projection refresh, every `build_eav.py` recompute, and every
  hosted redeploy.
- Editable only for QB/RB/WR/TE in the grid — the positions `build_eav.py`
  actually models. K/DST have no computed baseline to revert to, so an edit
  on those rows is discarded on the next rerun rather than persisted.
- **Merge, not decoration**: on each render, `app.py`'s `main()` loads
  `eav_overrides.csv`, keeps the pipeline's computed value in a parallel
  `eav_computed` column, and overwrites `estimated_auction_value` itself
  with the override for any flagged player before the position-limit filter
  is applied (same point Hot/Cold's flag merge happens). This is what makes
  the override survive a `build_eav.py` recompute: the override always wins
  for that player regardless of what the new computed number is.
- **Computed vs. hand-set is visually distinct**: the grid's `Estimated
  Auction Value` column is `editable=True` with an `agNumberCellEditor`
  (ag-Grid Community, no enterprise module needed — same constraint as
  Hot/Cold's `agSelectCellEditor`). Overridden cells render in amber
  (`#f0b429`) via `cellClassRules`, the same mechanism Hot/Cold uses for
  green/red.
- **Clearing an override**: blanking the cell, or retyping the exact
  current computed value, both clear the override and revert to computed.
  (Retyping-clears was an explicit user decision, to avoid an override that
  happens to numerically match today's computed value getting permanently
  "stuck" and failing to track a future recompute.)
- `build_grid`'s post-grid diff/save logic mirrors Hot/Cold's shape exactly
  (compare `grid_return.data` against the previously-loaded state, save
  only on an actual change, atomic tempfile+`os.replace` write), extended
  with the numeric-parse/epsilon-equality/position-restriction rules above.
- Verified in a live `streamlit run` session: seeding `eav_overrides.csv`
  directly with an override for a real player (A.J. Brown, computed $20 →
  override $77) rendered $77 in the grid with the amber
  `eav-override-cell` class attached, confirming the merge and styling
  paths. The diff/save logic itself (new override, blank-clears,
  retype-computed-clears, K/DST edits discarded) was exercised directly
  against the real functions imported from `app.py` with synthetic
  AgGrid-return frames, since this sandboxed browser session could not
  drive a genuine double-click-into-edit-mode gesture against the
  virtualized ag-Grid cell (no screenshot compositing available, and
  ag-Grid's dblclick-to-edit doesn't respond to synthetic DOM events). The
  underlying `grid_return.data` round-trip mechanism itself is the same one
  already proven live for Hot/Cold, so the untested slice is narrow.

## Multi-league architecture (implemented 2026-08-02)

Until 2026-08-02 the system LOOKED multi-league-ready (a "Select league"
dropdown in `app.py`, a per-league JSON schema at
`00_admin/leagues/rk_dynasty.json`) but wasn't: every pipeline script
hardcoded the literal path `00_admin/leagues/rk_dynasty.json` and wrote to
one shared set of output files (`rk_fart_rankings.csv`,
`rk_all_player_rankings.csv`, etc.). Adding a second league's config would
have produced an unused file — nothing read it, and both leagues would have
collided on the same output files. This was fixed in a full pass across the
pipeline. **`docs/adding-a-league.md` is the practical step-by-step guide**
for actually adding a league; this section documents the underlying design
for whoever touches the pipeline next.

### Global vs. per-league data

**Stays global** (one copy, `02_system/database/`, unchanged names):
`player_master.csv`, `player_registry.csv`,
`sleeper_current_projections.csv` (raw, unscored Sleeper projections),
`dynastyprocess_current_rankings.csv`, `boone_dynasty_rankings.csv`. Also
`00_admin/fart_config.json`, `00_admin/source_config.json`,
`00_admin/player_aliases.csv`, `00_admin/player_alias_overrides.csv`,
`00_admin/schemas/league_tycoon_player_export.json`.
`02_system/database/source_status.json` stays one global file, but its
`derived_outputs` key is nested by league_id
(`derived_outputs.<league_id>.fart_rankings`, `.eav`, `.league_analysis`) —
`sources` (Sleeper/DynastyProcess/Boone fetch freshness) is unchanged and
global.

**Per-league** (`02_system/database/<league_id>/`, the `rk_`/league prefix
dropped since the subdirectory now provides the namespacing):
`scored_projections.csv` (Sleeper's raw stats scored under *this* league's
scoring rules — the one place raw global data becomes league-specific),
`player_source_crosswalk.csv`, `all_player_rankings.csv`,
`fart_rankings.csv`, `roster.csv`, `player_availability.csv`,
`league_analysis.csv`, `player_flags.csv`. Also `01_input/rosters/<league_id>/`
and `02_system/database/ranking_snapshots/<league_id>/` (both already used
this convention before the rest of the system caught up) and
`logs/<league_id>/`.

### Rankings-only leagues (`roster_tracking: false`, 2026-08-15)

Every league before The Brethren was a contract/salary-cap league on League
Tycoon, where FART's job includes tracking who owns whom. `the_brethren` is
an ESPN **redraft** league added purely to project points under its own
scoring rules ahead of a Sep 5 auction — there is no roster to import,
because before the draft nobody owns anyone.

Setting `"roster_tracking": false` in the league config makes three changes:

1. **`build_open_pool_availability.py` replaces `import_league_tycoon_roster.py`**
   in the pipeline. It writes the same two files that step normally
   produces — an empty `roster.csv` carrying the real column headers, and a
   `player_availability.csv` marking every player in the master a free
   agent. Everything downstream (crosswalk, rankings, validators) then runs
   completely unchanged. The empty roster's headers matter: the crosswalk
   builder selects columns off that frame even when it has zero rows.
2. **My Team and League Analysis are omitted from the dashboard**, not
   rendered empty — both answer "who owns what, at what salary".
3. **The roster uploader is hidden**, and the "no data yet" message drops
   its instruction to upload one.

`league_paths.roster_tracking_enabled()` is the single predicate; it
defaults to `True`, so every existing league is unaffected.

Two further switches are independent of roster tracking:

- `league_type: "redraft"` drops Dynasty ECR, Boone Rank, and Our Rank vs
  Dynasty ECR from the ranking board (`app.py: board_columns()`) and sets
  EAV's composite rank to 100% Our Score. Dynasty market data rewards youth
  you will not own past this season, so next to a good Our Score a poor
  Dynasty ECR reads as a warning it is not.
- `auction.pricing_model: "historical_cost_tiers"` — see below.

### Historical cost-tier pricing (2026-08-15)

The v6 composite-decay EAV anchors its ceiling to **current rostered
salaries**. A redraft league has none before its auction, so that model
degenerates: with nobody rostered the ceiling falls back to the minimum bid
and every player prices at $1.

For leagues that set `auction.pricing_model: "historical_cost_tiers"`,
`build_eav.py` branches to `run_tier_pricing()` instead. It reads
`00_admin/draft_history/<league_id>/draft_results.csv`
(`season,fantasy_team,pick,player,position,amount`) and:

1. Ranks every pick **within its own season** by cost, and buckets those
   ranks into the bands in `auction.cost_tiers`.
2. Takes the mean cost inside each band, then averages those means **across
   seasons, weighting each season equally**. Pooling all seasons together
   would let a draft with more expensive picks dominate; this league's
   scoring rules drifted year to year, so a dollar figure is only
   meaningful relative to the other picks in its own draft.
3. Prices the tail — everything ranked past the last band — at the mean
   cost of those picks, so the curve doesn't cliff.
4. Applies it prospectively: this season's free agents are ranked by Our
   Score, bucketed into the same bands, and charged that tier's price.

`the_brethren` currently carries 528 picks across 2023–2025 in ten bands
(1-5, 6-12, 13-18, 19-24, 25-40, then 15 at a time to 115), producing
$75 / $65 / $55 / $45 / $30 / $15 / $7 / $4 / $2 / $1 with a $1 tail. The
per-season means agree closely at every tier, which is the signal that the
tier structure is capturing real behavior rather than noise.

Adding a season is appending rows and re-running `build_eav.py --league
<id>`. **Integrity check on any newly transcribed season**: each team's
`amount` must sum to at most the salary cap, and the pick count must equal
teams x roster size. That check caught two misread columns when the 2024
and 2023 boards were first transcribed from screenshots.

Note this model needs no roster, so `process_source_update.py` runs EAV for
a `roster_tracking: false` league when tier pricing is configured, while
still skipping League Analysis.

**Deliberate simplification**: `player_source_crosswalk.csv` mixes globally
-invariant columns (Sleeper/DynastyProcess/Boone source-match, ~30 of ~40
columns) with genuinely per-league columns (`roster_status`,
`is_free_agent`, `fantasy_team`, `league_tycoon_*`). Rather than splitting
it into a global+per-league-overlay pair (more "correct" but touches more
call sites), it's rebuilt in full per league — cheap duplication for a
2-3 league personal tool, and it keeps every script following one uniform
pattern instead of a bespoke split for one file.

### `02_system/scripts/league_paths.py`

Shared module every pipeline script imports instead of redefining
`PROJECT_ROOT`/`ADMIN_DIR`/`DATABASE_DIR` locally (that exact duplicated
preamble existed in 9+ files before this). Provides global path constants,
`league_config_path(league_id)` / `league_db_path(league_id, filename)` /
`league_log_path(league_id, filename)` / `league_roster_dir(league_id)`,
`list_league_ids()` (scans `00_admin/leagues/*.json` — this is what makes a
new league appear in the dashboard selector the moment its config file
exists, no other registration step), and `load_league_config(league_id)`.

### CLI convention

Every script whose output depends on the league (scoring rules, roster,
salary cap) takes a **required** `--league <league_id>` argument, no
default — a wrong or missing league should fail loudly, not silently write
into the wrong league's data: `import_league_tycoon_roster.py`,
`build_player_source_crosswalk.py`, `build_fart_rankings.py`,
`validate_fart_rankings.py`, `build_league_analysis.py`, `build_eav.py`,
`update_sleeper_projections.py` (raw fetch is global, but Our Score depends
on league scoring), and `validate_sleeper_import.py` /
`validate_dynastyprocess_import.py` / `validate_boone_import.py` (the
underlying source data they validate is global, but they all cross-check
coverage against that league's copy of the crosswalk, so they need to know
which one). `update_dynastyprocess_rankings.py` and
`update_boone_rankings.py` stay global-only, no `--league`.

`validate_project_config.py` loops over `list_league_ids()`, checks each config
has the required structural fields, and retains the exact RK Dynasty values as
a pilot-league regression pin. This keeps the drift protection in the normal
validation path instead of a disconnected one-off script.

`process_source_update.py` and `process_roster_upload.py` both take
`league_id` and append `--league` to every downstream subprocess call in
their pipelines. The root `*.cmd` launchers accept an optional `%1` league
argument, defaulting to `rk_dynasty` when omitted, so existing manual
single-league usage is unchanged.

`app.py`'s `LEAGUES` dict was replaced with `discover_leagues()`, called
fresh on every render (no caching) — scans `00_admin/leagues/*.json` and
builds the same shape of entry the old hardcoded dict produced. Every
formerly-global-but-should-be-per-league module constant (roster path,
scored-projections path, league-analysis path, player-flags path) became a
call to `league_paths.league_db_path(...)` keyed on the currently selected
league's `league_id`.

### Verified (2026-08-02)

Full pipeline re-run for `rk_dynasty` in the new layout reproduced every
prior count exactly (818 all-player rows, 637 free agents, 635 scored,
$1,354 EAV total, etc.) — see git history for the before/after validator
output. A throwaway synthetic second league (`test_league_2`, full-PPR
scoring, since deleted) proved genuine isolation: same underlying roster
data, but Our Score for a sample WR came out meaningfully higher under
full-PPR (CeeDee Lamb: 236.5 half-PPR vs. 284.5 full-PPR), outputs landed
under an independent `02_system/database/test_league_2/`, and a Hot/Cold
flag set while it was selected did not leak into `rk_dynasty`'s flags file.

### Three real bugs found and fixed after the first hosted deploy (2026-08-02)

All surfaced the same underlying way: local testing always had a
crosswalk/scored-projections file already sitting around from a prior run,
so a bootstrap-from-nothing code path was never actually exercised until
it ran on the live Railway volume (which starts with none of a new
league's per-league data — see "Global vs. per-league data") or against a
genuinely brand-new league (`league_of_fantasy`, added the same day).
**If you add a fourth league or wipe a volume, re-read this before assuming
the pipeline "just works" — these are exactly the conditions that broke it
the first time.**

1. **`app.py` hard-stopped the whole dashboard** if a league's
   `fart_rankings.csv`/`scored_projections.csv` didn't exist yet —
   including blocking the Update All button and roster uploader that are
   the actual way to generate that data. Fixed: only the true global
   prerequisites (`fart_config.json`, `source_status.json`, this league's
   own config) are hard-required now; missing per-league rankings shows an
   inline prompt instead, with the source-refresh/upload controls still
   rendered above it.
2. **Source validators ran before the crosswalk rebuild** in both
   `process_source_update()` and `process_all_sources()` in
   `process_source_update.py`. Each validator (`validate_sleeper_import.py`
   etc.) cross-checks coverage against this league's copy of
   `player_source_crosswalk.csv`, so validating before the pipeline's own
   crosswalk-rebuild step fails outright on a league whose crosswalk
   doesn't exist yet. Fixed by reordering: crosswalk rebuilds before any
   validator runs in both functions (`process_all_sources` is now explicit
   phases: update every source → rebuild crosswalk once → validate each
   updated source → rebuild FART).
3. **A brand-new league's first roster upload couldn't complete on its
   own.** `build_fart_rankings.py` needs this league's
   `scored_projections.csv`, which only "Update Sleeper" produces — but
   Update Sleeper (via `process_source_update.py`) requires a roster to
   already exist, and roster upload is what was just failing. No UI path
   could break the cycle. Fixed in `process_roster_upload.py`: before the
   crosswalk/rankings pipeline, it now checks whether this league's
   `scored_projections.csv` exists, and if not, runs
   `update_sleeper_projections.py` directly (bypassing
   `process_source_update.py`'s roster guard entirely, since this call
   doesn't go through it) as a one-time bootstrap. This does a **live**
   Sleeper fetch, not `--cache-only` — the Sleeper cache lives under
   `02_system/experimental/`, which is *not* on the Railway persistent
   volume (only `02_system/database` and `01_input/rosters` are — see
   `start.sh`), so a fresh container has no cache to fall back on either.

`league_of_fantasy` is now a second real, live league (not a deleted test
fixture) — added the same day these bugs were found, and is in fact what
surfaced bug 3.

## Pilot league configuration

The **pilot league's specific rule values** — read
`00_admin/leagues/rk_dynasty.json` rather than reconstructing these rules
from this summary, and see "Multi-league architecture" above for how a
second league's config would differ.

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

### Points per rush attempt (added 2026-08-15)

`scoring.rushing.attempt` scores each projected carry. It defaults to 0, so
every league that predates it is unaffected — but where a league does award
it, leaving it out is not a rounding error. The Brethren pays 0.5/carry,
which is roughly **+140 points** for a workhorse back and completely
reorders the board (RBs take 9 of the top 12 there). Scored in
`sleeper_projection_core.score_row` off Sleeper's `rush_att`, and surfaced
in the scoring inspector by `scoring_detail.component_specs`, which inserts
the row **only when the multiplier is non-zero** — a 0-point row is noise
everywhere else, but omitting a scored component would break
`build_scoring_detail`'s math check.

### Defensive touchdown points are opt-in per league

`score_row` sums Sleeper's four DST touchdown projections (`pass_int_td`,
`def_fum_td`, `def_kr_td`, `pr_td`) into one bucket, so a single point value
has to cover all four. That value was hardcoded at 8 until 2026-08-15 and is
now read from `scoring.dst.projected_defensive_touchdown_points`, **falling
back to 8 when the key is absent**.

The fallback is deliberate, not laziness. `league_of_fantasy` and
`trinity_ffl` both declare 6 in their `scoring.dst` blocks yet have always
been scored at 8; reading their existing config would silently restate every
DST Our Score already published for those leagues. The user chose
(2026-08-15) to fix only the new league and leave that discrepancy standing.
**Set the key on a league to opt it in.** `scoring_detail.py` mirrors this
default — the two must agree or the inspector's math check fails.

## Active source contracts

### Sleeper projections

Role:

- Production projection source
- Basis of Our Score

Current canonical files:

- `02_system/database/sleeper_current_projections.csv` (global, raw)
- `02_system/database/<league_id>/scored_projections.csv` (per-league,
  scored under that league's rules)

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

Files (per league, `<league_id>` e.g. `rk_dynasty`):

- Current input:
  `01_input/rosters/<league_id>/current_roster.csv`
- Canonical roster:
  `02_system/database/<league_id>/roster.csv`
- Availability:
  `02_system/database/<league_id>/player_availability.csv`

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
- Dormant ESPN path, matching, alias, compatibility-column, raw-data, and log
  remnants were fully removed on 2026-08-03.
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
- Old canonical, raw, manual-input, experimental, alias, and log artifacts were
  fully removed on 2026-08-03.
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

- `02_system/database/player_master.csv` (global)
- `02_system/database/player_registry.csv` (global)
- `02_system/database/<league_id>/player_source_crosswalk.csv` (per-league —
  see "Multi-league architecture" for why this one duplicates per league
  despite most of its columns being identity data)
- `00_admin/player_aliases.csv` (global)
- `00_admin/player_alias_overrides.csv` (global)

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

Canonical outputs (per league):

- All-player ranking universe:
  `02_system/database/<league_id>/all_player_rankings.csv`
- Free-agent display dataset:
  `02_system/database/<league_id>/fart_rankings.csv`

Validated output totals for `rk_dynasty` on 2026-07-30:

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
- When a movement window has no valid comparison, the dashboard shows a
  visible availability note explaining whether it needs another distinct
  rank state or a snapshot at least seven days old.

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
- Two user-editable columns: Flag (see "Player flags" above)
  and Estimated Auction Value for QB/RB/WR/TE (see "Estimated Auction Value
  manual overrides" above). Every other column is read-only, computed by
  the pipeline.

The settled default columns, in order, match `app.py` `DISPLAY_COLUMN_MAP`:

1. Name
2. Position
3. NFL Team
4. Flag
5. Estimated Auction Value
6. Overall Rank
7. Position Rank
8. Our Score
9. Dynasty ECR
10. Boone Rank
11. Our Rank vs Dynasty ECR
12. Change Since Prior Refresh
13. 7-Day Change
14. Preseason Change
15. Bye Week
16. Age
17. Experience

Two league-driven exceptions to that list:

- **Our Score was promoted from optional to default on 2026-08-15.** It had
  been in `OPTIONAL_COLUMN_MAP` (present in the grid but hidden, reachable
  through the Columns panel). Every rank on the board derives from it, so
  hiding it made the ranks read as an opaque verdict rather than a number
  the user can check against the scoring inspector.
- **A `league_type: "redraft"` league drops 9-11** (Dynasty ECR, Boone Rank,
  Our Rank vs Dynasty ECR) via `app.py: board_columns()` — see
  "Rankings-only leagues".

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
- My Team roster table with Our Points, Boone Position Rank, Boone Trade
  Value, contract details, and persistent editable notes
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
- EAV v6 (2026-08-02), reviewed by the user and enabled in the live
  dashboard — see "Estimated Auction Value" for the full history, including
  five rejected earlier attempts. Historical draft-history salaries were
  evaluated and explicitly rejected as an input regardless of algorithm —
  that part was settled before v6 and remains so.
- EAV manual overrides for QB/RB/WR/TE (2026-08-02): user-editable in the
  FART grid, overrides `build_eav.py`'s computed value and survives its
  recomputes, persisted independently of the pipeline — see "Estimated
  Auction Value manual overrides".
- Player flags (2026-08-02, widened to green/yellow/red 2026-08-15):
  user-editable manual annotation in the FART grid, persisted independently
  of the pipeline — see "Player flags".
- Multi-league support (2026-08-02): the pipeline and dashboard genuinely
  support more than one league now, not just one hardcoded to `rk_dynasty`
  — see "Multi-league architecture" and `docs/adding-a-league.md`.

### Not yet implemented

- League Analysis/Strategy refinement that weighs free-agent availability at
  a team's specific position of need. EAV is now reviewed and enabled, so
  this is no longer blocked on that — it's just not built yet.

Do not describe any of these as completed merely because their requirements are
documented. The local dashboard and pipeline above are completed; do not rebuild
them.

## League Analysis (first pass, 2026-08-01)

Settled scope for the first version. Treat anything not listed here as still
open, per the user's own framing: "we will dial it in once we are able to
determine the EAV."

### Data

- `02_system/scripts/build_league_analysis.py` produces
  `02_system/database/<league_id>/league_analysis.csv`, one row per fantasy team.
- Wired into the same pipelines as FART: `process_source_update.py` (single
  source and "all"), `process_roster_upload.py`, and all local `.cmd`
  build/update launchers. It recomputes automatically whenever FART data or
  the roster refreshes — no separate trigger.
- Per-player salary comes from an optional `Real Salary` column in the League
  Tycoon roster export (`00_admin/schemas/league_tycoon_player_export.json`).
  Absent or unparseable values are treated as blank/zero, not an error.

### Power rank

- For each team, fills the configured QB/RB/WR/TE base slots by Our Score, then
  fills every configured SUPERFLEX slot from the best leftover eligible player,
  then every FLEX slot from the best remaining eligible player. This greedy is
  exact for this slot structure because SUPERFLEX's eligible set is a superset
  of FLEX's.
- The offensive slot count is read from each league config. K and DST are
  excluded from the power score entirely — kicker Our Score is explicitly
  provisional and would distort comparisons; DST remains excluded for symmetry.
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
- The full league power-rank + budget table is visible to anyone viewing the
  dashboard; there is no per-user access restriction (matches the "personal
  tool, no authentication" stance elsewhere in this document).
- Starter salary is the sum of salary for the exact players selected by the
  optimal-lineup solver. Team Pts/$ is Power Score divided by starter salary.
  The league-wide card uses aggregate starter points divided by aggregate
  starter salary; it is not an average of team ratios.
- The position supply/demand table counts only current free agents whose
  Position Rank falls within the league-wide base starter cutoff at that
  position (teams multiplied by configured base slots). Demand is configured
  base starter slots across the league minus filled base slots, with FLEX and
  SUPERFLEX intentionally ignored.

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
  strategy call — EAV is now reviewed and enabled, but this refinement
  itself is still unbuilt.
- Bench depth beyond the 8 starting slots.
- Contract `Years` remaining (present in the export, not yet surfaced).
- Any rule that lets budget shift a team's tier/label on its own; for now
  Claude sees both numbers together and reasons freely, but there is no
  separate hardcoded interaction rule between them.

## Repository map

### Root configuration and documentation

- `README.md` — human onboarding and launcher index
- `FART_PROJECT.md` — this fresh-chat handoff (primary agent context)
- `app.py` — Streamlit dashboard
- `scoring_detail.py` — pure component-level Our Score detail model
- `RUN_DASHBOARD.cmd`
- `00_admin/fart_config.json`
- `00_admin/source_config.json`
- `00_admin/leagues/rk_dynasty.json`
- `00_admin/leagues/league_of_fantasy.json`
- `00_admin/leagues/trinity_ffl.json`
- `00_admin/schemas/league_tycoon_player_export.json`
- `00_admin/player_aliases.csv`
- `00_admin/player_alias_overrides.csv`

### Focused documentation

- `docs/fart-rankings.md`
- `docs/ranking-snapshots.md`
- `docs/player-source-crosswalk.md`
- `docs/league-tycoon-roster-upload.md`
- `docs/adding-a-league.md` — step-by-step guide for onboarding a second
  league (see "Multi-league architecture" above for the underlying design)
- `02_system/scripts/README.md`

### Canonical database outputs

Global (one copy, shared by every league):

- `02_system/database/player_master.csv`
- `02_system/database/player_registry.csv`
- `02_system/database/sleeper_current_projections.csv`
- `02_system/database/dynastyprocess_current_rankings.csv`
- `02_system/database/boone_dynasty_rankings.csv`
- `02_system/database/source_status.json` — `sources` is global;
  `derived_outputs` is nested by league_id

Per-league (`02_system/database/<league_id>/`, e.g. `rk_dynasty/`):

- `scored_projections.csv`
- `player_source_crosswalk.csv`
- `roster.csv`
- `player_availability.csv`
- `all_player_rankings.csv`
- `fart_rankings.csv`
- `league_analysis.csv`
- `player_flags.csv` — user's manual Hot/Cold flags; not a pipeline output,
  no script writes it except `app.py` itself (see "Player flags").
  May not exist if nothing is flagged yet.
- `eav_overrides.csv` — user's manual EAV overrides for QB/RB/WR/TE; not a
  pipeline output, no script writes it except `app.py` itself (see
  "Estimated Auction Value manual overrides"). May not exist if nothing is
  overridden yet.
- `02_system/database/ranking_snapshots/<league_id>/`

### Core scripts

Dashboard orchestration (used by `app.py`; do not reimplement in the UI):

- `02_system/scripts/process_source_update.py` — single-source and Update All
  refresh orchestration with independent outcomes and downstream rebuild,
  takes `--league`
- `02_system/scripts/process_roster_upload.py` — validated single-current-roster
  replacement, takes `--league-id`

Shared path resolution:

- `02_system/scripts/league_paths.py` — global path constants plus
  `league_config_path`/`league_db_path`/`league_log_path`/
  `league_roster_dir`/`list_league_ids`/`load_league_config`; every script
  below imports this instead of redefining `PROJECT_ROOT` locally

Source and ranking pipeline (all take `--league` except the two noted):

- `02_system/scripts/update_sleeper_projections.py`
- `02_system/scripts/update_dynastyprocess_rankings.py` — global only, no `--league`
- `02_system/scripts/update_boone_rankings.py` — global only, no `--league`
- `02_system/scripts/import_league_tycoon_roster.py`
- `02_system/scripts/build_player_source_crosswalk.py`
- `02_system/scripts/build_fart_rankings.py`
- `02_system/scripts/ranking_snapshots.py` — already took `league_id` as a
  parameter before the rest of the pipeline caught up
- `02_system/scripts/validate_project_config.py` — no `--league`; loops over
  every configured league
- `02_system/scripts/validate_sleeper_import.py`
- `02_system/scripts/validate_dynastyprocess_import.py`
- `02_system/scripts/validate_boone_import.py`
- `02_system/scripts/validate_fart_rankings.py`

### Root command launchers

All accept an optional league_id as `%1`, defaulting to `rk_dynasty` when
omitted (e.g. `BUILD_FART_RANKINGS.cmd my_other_league`):

- `INSTALL.cmd` — no league argument, sets up the shared venv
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
2. Skim `README.md` for launchers and repository structure. Read the relevant
   focused document under `docs/` when touching that subsystem.
3. Inspect `00_admin/fart_config.json`,
   every config under `00_admin/leagues/*.json`, and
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
3. Run `RUN_DASHBOARD.cmd`, select either league from the selector, and confirm
   the free-agent grid, source freshness cards, and kicker provisional warning
   appear.
4. Optional smoke: open the scoring inspector for one scored player and confirm
   component totals match Our Score.

If any of those fail, fix or report the validation failure before starting new
feature work.

### Most likely next phase

Local first deliverable, hosted deployment, EAV v6, Hot/Cold flags,
multi-league support, and EAV manual overrides are all implemented and
validated as of 2026-08-02 — see "Status at a glance". There is no single
obvious next work item queued; candidates carried forward from earlier
sections include the League Analysis/Strategy refinement that weighs
free-agent availability at a team's position of need (now unblocked since
EAV is enabled, but still unbuilt — see "League Analysis"), and the open
questions listed below (TE calibration tab, final hosting/branding
decisions, midseason trade-deadline workflows). Confirm with the user
before assuming any of these is the intended next task.

This section is context, not authorization to build anything in a turn
where the user asked only for documentation.

## Questions that remain open

These questions are intentionally deferred and should be asked only when they
become necessary for the next concrete build:

- Exact visual style and branding
- Final hosting provider
- Whether the hosted environment will persist uploaded roster files directly or
  require durable external storage
- Whether a TE calibration tab should be added to sharpen EAV's TE decay
  rate (currently a placeholder mean of QB/RB/WR)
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
- Raymond Key LoF was the only initial league; `league_of_fantasy` was added
  2026-08-02 as the first real second league (see "Multi-league architecture").
- First deliverable is informational preseason rankings.
- Include rookies.
- Roster comes from League Tycoon CSV.
- Sleeper supplies projections.
- Our Score is league-scored Sleeper projected points only.
- Dynasty ECR is mean of DynastyProcess 1QB and 2QB ECR.
- Boone QB value is mean of 1QB and 2QB; other positions use PPR.
- EAV v6 (composite-rank exponential decay) is implemented, reviewed, and
  enabled in the live dashboard as of 2026-08-02, reverse-engineered from
  the user's manual calibration in `EAV_Manual_Calibration.xlsx` after 5
  rejected top-down attempts — see "Estimated Auction Value" for full
  history. Historical draft salaries are not comparable across years (cap
  was raised) and are not used — that part was settled before v6 and still
  is.
- Player flags (2026-08-02, widened 2026-08-15): user-editable
  green/yellow/red buckets shown as icons, persisted per-league to
  `02_system/database/<league_id>/player_flags.csv`, independent of every
  pipeline script — see "Player flags" for full detail.
- EAV manual overrides (2026-08-02): editable for QB/RB/WR/TE, amber when
  overridden, persisted per-league to
  `02_system/database/<league_id>/eav_overrides.csv`, overrides
  `build_eav.py`'s computed value and survives its recomputes — see
  "Estimated Auction Value manual overrides" for full detail.
- Multi-league support (2026-08-02): every pipeline script takes
  `--league`, per-league outputs live under `02_system/database/<league_id>/`,
  and the dashboard discovers leagues dynamically from
  `00_admin/leagues/*.json` — see "Multi-league architecture" and
  `docs/adding-a-league.md`. Three bootstrap-ordering bugs (dashboard
  hard-stop, validator-before-crosswalk, first-roster-upload deadlock) were
  found and fixed the same day via the live deploy and adding the second
  league — see "Three real bugs found and fixed after the first hosted
  deploy" before assuming a from-scratch league setup "just works".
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
