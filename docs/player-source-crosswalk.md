# Player source crosswalk

The player source crosswalk connects the source-neutral FART player universe
to Sleeper projections, DynastyProcess dynasty rankings, Justin Boone dynasty
values, and League Tycoon roster status.

ESPN identifier columns remain in the crosswalk schema for backward
compatibility but are always empty as of 2026-08-01 — the ESPN depth-chart
capture/parse scripts and canonical ESPN data were removed (unused, and
required a Playwright browser dependency that hosting doesn't need).

## Canonical identity

`02_system/database/player_registry.csv` is the durable internal identity
registry. It freezes each `player_id` after first assignment and preserves
inactive registry rows on later builds.

The current player master expands when an active required source contains a
new QB, RB, WR, TE, K, or DST identity. Multi-position players retain separate
player-position records.

## Crosswalk output

`02_system/database/player_source_crosswalk.csv` contains one row per canonical
player-position record. It includes:

- Stable internal player ID and identity source
- Sleeper ID, projection availability, team, and freshness
- DynastyProcess source ID, 1QB/2QB ECR, RK Dynasty ECR, age, values, and date
- Boone position rank, component trade values, composite value, and overall rank
- ESPN ID, name, and NFL team (always empty; see note above)
- League Tycoon roster status and fantasy team
- Per-source match status

## Match policy

Automatic source matches require exact normalized name plus position.

Normalization removes punctuation, accents, generational suffixes, and
non-semantic whitespace. Fuzzy candidates are included in the exceptions
report for review but are never accepted automatically.

Confirmed source-name differences belong in:

```text
00_admin/player_alias_overrides.csv
```

## Current coverage

- Canonical player-position rows: 818
- Sleeper: 635 of 635 projected rows
- DynastyProcess: 646 of 646 ranking rows
- Boone: 410 of 410 ranking rows
- League Tycoon: 181 of 182 rostered rows

The one remaining exception belongs to the League Tycoon roster. Required
Sleeper, DynastyProcess, and Boone sources have complete identity coverage.

## Outputs and review files

```text
02_system/database/player_registry.csv
02_system/database/player_source_crosswalk.csv
logs/player_source_crosswalk_exceptions.csv
logs/player_source_team_mismatches.csv
logs/player_source_crosswalk_validation.txt
```

Refresh Boone and rebuild the full crosswalk with:

```text
UPDATE_BOONE_RANKINGS.cmd
```

Rebuild from the existing cached Boone capture without network requests with:

```text
BUILD_PLAYER_CROSSWALK.cmd
```
