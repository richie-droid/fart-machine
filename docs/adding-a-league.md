# Adding a league

FART supports multiple independent leagues. Each league has its own roster,
scoring rules, salary cap, rankings, EAV, and Hot/Cold flags. A small set of
things — player identity, raw Sleeper/DynastyProcess/Boone source data — are
shared across every league (see "What's shared vs. independent" below).

A league becomes selectable in the dashboard's "Select league" dropdown the
moment its config file exists at `00_admin/leagues/<league_id>.json` — there
is no separate registration step.

## 1. What you need before starting

- **A League Tycoon season projected players CSV export** for the new
  league. Same format as the existing pilot league: `Team`, `Player`,
  `Position`, `NFL Team` are required columns; `Team` must use `FA` to mark
  unrostered players (see `docs/league-tycoon-roster-upload.md` for the full
  matching/availability rules — those rules are identical for every league).
- **The new league's rules**, to translate into the config file: team count,
  starting lineup (including FLEX/SUPERFLEX slots), salary cap, contract
  rules, rookie draft structure, and full scoring settings (passing/
  rushing/receiving/kicking/DST point values). If you don't have all of
  this yet, you can start with a copy of the pilot league's config and
  adjust only what's actually different — every field has a sensible
  default from `rk_dynasty.json`.

## 2. Create the league config

Copy `00_admin/leagues/rk_dynasty.json` to `00_admin/leagues/<new_league_id>.json`.
`<new_league_id>` becomes the league's permanent internal identifier — pick
something short and stable (lowercase, no spaces, e.g. `my_other_league`).
It cannot be changed later without manually renaming every generated file
under `02_system/database/<league_id>/`, `logs/<league_id>/`, and
`01_input/rosters/<league_id>/`.

Fields to change (everything else can usually stay as-is unless this
league's actual rules differ):

| Field | What it controls |
|---|---|
| `league_id` | Must exactly match the filename (without `.json`). This is the value used everywhere else in this guide as `<league_id>`. |
| `league_name` | Display name shown in the dashboard's league selector. |
| `season` | Must match the season your data sources are currently serving (check `00_admin/source_config.json`'s `season` field — all leagues share one active season). |
| `teams` | Number of fantasy teams. Used to validate roster imports and size League Analysis. |
| `user_fantasy_team` | Your own team name in this league, exactly as it appears in the League Tycoon export's `Team` column. Drives the League Analysis "your team" strategy panel. |
| `scoring_format` | Free-text label only (e.g. `half_ppr`, `full_ppr`) — display purposes; the actual scoring math comes entirely from the `scoring` block below. |
| `roster.starters` | Starting lineup slot counts, including `FLEX` and `SUPERFLEX`. Drives League Analysis's optimal-lineup solver. |
| `roster.flex_eligibility` / `roster.superflex_eligibility` | Which positions can fill FLEX/SUPERFLEX. |
| `salary_cap.cap` | Total salary cap per team. Also anchors EAV's price ceiling (average of the top 3 rostered salaries at each position). |
| `auction.minimum_bid` | EAV's floor value for every free agent. |
| `scoring.*` | Full scoring rulebook (passing/rushing/receiving/misc/kicking/dst). This is what actually differentiates Our Score between leagues — e.g. a full-PPR league's `scoring.receiving.reception` should be `1.0`, not `0.5`. |

Fields you can typically leave alone unless you know they differ:
`contracts`, `rookie_draft`, `free_agency`, `ir`, `season_structure` — these
drive contract/auction-mechanics context that isn't yet wired into any
computed FART output, but keep them accurate for future use.

## 3. Upload the roster

Restart the dashboard (or just reload the page — `discover_leagues()` runs
fresh on every render, no restart is actually required) and select the new
league from the "Select league" dropdown. Use the existing **"Replace
current League Tycoon roster"** uploader to supply the CSV — this is the
same upload flow the pilot league uses, and it works identically for a
brand-new league: it creates `01_input/rosters/<league_id>/` on first
upload if it doesn't already exist.

The upload runs the full validated pipeline (roster import → player source
crosswalk → FART rankings → validation → League Analysis → EAV) scoped to
this league only. A failed upload leaves the (nonexistent, for a new
league) prior state untouched and reports what went wrong.

## 4. Populate rankings and market data

Click **Update All** from the new league's dashboard view. This scores
Sleeper's projections under this league's own scoring rules, refreshes
DynastyProcess/Boone if their cache is stale, and rebuilds this league's
FART rankings, League Analysis, and EAV — all independent of any other
league's data.

If you'd rather do this from the command line, every pipeline script takes
an explicit `--league` flag, and the root `*.cmd` launchers accept the
league_id as an optional first argument (defaulting to `rk_dynasty` when
omitted), e.g.:

```bash
BUILD_FART_RANKINGS.cmd my_other_league
```

## 4b. Leagues that don't track rosters

Set `"roster_tracking": false` in the league config for a league that exists
only to project points under its own scoring rules — an ESPN redraft league,
say, where FART is draft prep rather than a season-long roster tool. That
changes three things:

- **No roster upload.** `build_open_pool_availability.py` runs in place of
  `import_league_tycoon_roster.py` and marks the entire player master
  available, so every player appears in Free Agent Rankings. Steps 1 and 3
  above don't apply.
- **No My Team or League Analysis.** Both answer "who owns what, at what
  salary"; the tabs are omitted rather than rendered empty.
- **EAV needs another anchor.** The default model prices against current
  rostered salaries, which don't exist here. See below.

Two further config switches are independent of roster tracking:

| Field | Effect |
|---|---|
| `league_type: "redraft"` | Drops Dynasty ECR, Boone Rank, and Our Rank vs Dynasty ECR from the ranking board, and sets EAV's composite rank to 100% Our Score. Dynasty market data rewards youth you won't own past this season. |
| `auction.pricing_model: "historical_cost_tiers"` | Prices free agents from the league's own past drafts instead of current rostered salaries. Requires `auction.cost_tiers` (rank bands) and a history file at `00_admin/draft_history/<league_id>/draft_results.csv` with columns `season,fantasy_team,pick,player,position,amount`. Within each season every pick is ranked by cost and bucketed into the bands; the tier price is the mean cost in that band, averaged across seasons so a league whose scoring drifted between years still gets comparable numbers. Free agents ranked past the last band get the mean cost of every pick beyond it. |

Adding a season to the draft history is just appending rows to that CSV and
re-running `build_eav.py --league <league_id>`. A useful integrity check on
a newly transcribed season: each team's `amount` should sum to at most the
salary cap, and the pick count should equal teams × roster size.

## 5. What's shared vs. independent between leagues

**Shared globally** (one copy, used by every league):
- Player identity (`player_master.csv`, `player_registry.csv`) and manual
  identity overrides (`00_admin/player_aliases.csv`,
  `player_alias_overrides.csv`)
- Raw source data: Sleeper's unscored projections
  (`sleeper_current_projections.csv`), DynastyProcess Dynasty ECR
  (`dynastyprocess_current_rankings.csv`), Boone trade values
  (`boone_dynasty_rankings.csv`)
- Product-level config (`00_admin/fart_config.json`,
  `00_admin/source_config.json`) — display columns, EAV enablement, source
  refresh policy

**Independent per league** (own copy under `02_system/database/<league_id>/`):
- Roster and free-agent availability
- Our Score (Sleeper's raw stats, scored under *this* league's scoring
  rules — this is why two leagues with different point-per-reception
  settings show different rankings for the same player)
- FART rankings, rank-movement snapshots, League Analysis, EAV
- Hot/Cold flags — a flag set while viewing one league does not appear
  under another, since it's scoped to that league's free-agent pool
- My Team notes — editable notes are scoped to the configured
  `user_fantasy_team` and persist independently of roster/source rebuilds

## 6. Troubleshooting

Every validator takes `--league <league_id>` (except
`validate_project_config.py`, which checks every configured league's
config structure in one pass, and `validate_sleeper_import.py` /
`validate_dynastyprocess_import.py` / `validate_boone_import.py`, which
validate globally-shared source data but still need `--league` to know
which league's copy of `player_source_crosswalk.csv` to cross-check
coverage against):

```bash
python 02_system/scripts/validate_project_config.py
python 02_system/scripts/validate_fart_rankings.py --league <league_id>
python 02_system/scripts/validate_sleeper_import.py --league <league_id>
```

Common issues:

- **League doesn't appear in the dashboard selector** — confirm
  `00_admin/leagues/<league_id>.json` exists, is valid JSON, and its
  internal `league_id` field matches the filename exactly.
- **"A current league roster is required before refreshing sources"** —
  no roster has been uploaded yet for this league; use the upload flow in
  step 3 first.
- **Roster import reports the wrong team count** — `teams` in the league
  config doesn't match the number of distinct `Team` values (excluding
  `FA`) in the uploaded CSV.
- **Rankings look identical to another league** — check `scoring_format`/
  the `scoring` block actually differs where you expect; if two leagues
  share identical scoring rules, their Our Score values will legitimately
  be the same (only the roster/availability split would differ).
