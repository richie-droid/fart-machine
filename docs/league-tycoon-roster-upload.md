# League Tycoon roster upload

The RK pilot uses League Tycoon's season projected players CSV as its manual
roster upload.

## Required columns

- `Team`
- `Player`
- `Position`
- `NFL Team`

Projection and value columns may be present, but they are not used for Our
Score. Sleeper remains the projection source.

Two optional contract columns are retained when present:

- `Real Salary`: current player salary
- `Years`: contract years remaining

Both appear on the dashboard's **My Team** tab.

## Availability rule

- `Team = FA`: unrostered in League Tycoon
- Any other `Team` value: rostered by that fantasy team

The importer derives FART availability from the matched rostered players. A
player in the project player master is a free agent when the player's
`player_id` is not found on an imported roster.

## Position handling

Supported positions are QB, RB, WR, TE, K, and DST. Multi-position League
Tycoon values are searched for a supported fantasy position. For example,
Travis Hunter's `CB,WR` export value is normalized to WR for player matching.

## Matching policy

1. Exact normalized name and position
2. Unique normalized name when no exact-position match exists
3. No automatic fuzzy match

Unmatched or ambiguous roster entries are written to:

```text
logs/rk_dynasty_roster_match_exceptions.csv
```

Ambiguous matches and unsupported positions block validation. A rostered player
who does not exist anywhere in the current player master is retained as a
warning: that player cannot appear in FART, and the row will be reconsidered
automatically after future source updates expand the player master.

## Outputs

```text
02_system/database/rk_dynasty_roster.csv
02_system/database/rk_dynasty_player_availability.csv
logs/rk_dynasty_roster_match_exceptions.csv
logs/rk_dynasty_roster_validation.txt
```

## Current-only storage

FART retains one roster input per league:

```text
01_input/rosters/rk_dynasty/current_roster.csv
```

An uploaded file is staged temporarily and validated before promotion. A
successful upload atomically replaces `current_roster.csv`, rebuilds all
availability and FART outputs, and removes any older roster CSV from that
league's input directory. Roster history is not retained.

If roster validation fails, the current roster and canonical availability files
remain unchanged. If a downstream rebuild fails, the processor attempts to
restore and rebuild the previous current roster.

Run the local baseline importer with:

```text
IMPORT_RK_ROSTER.cmd
```

The local dashboard invokes the same validation and rebuild workflow from its
**Replace current League Tycoon roster** panel.

## My Team notes

Editable notes are stored separately at
`02_system/database/<league_id>/player_notes.csv`, keyed by stable player ID.
Roster imports and source updates never overwrite this file. The hosted
persistent database volume also preserves it across application redeploys.
