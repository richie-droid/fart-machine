# FART rankings

The RK ranking build produces:

```text
02_system/database/rk_all_player_rankings.csv
02_system/database/rk_fart_rankings.csv
```

The all-player file contains every durable player-position identity. The FART
file contains only identities currently marked as free agents in RK Dynasty.
Players without a Sleeper projection remain visible with blank Our Score and
ranks so rookies and ranking-only prospects are not silently removed.

## Ranking scope

Ranks are calculated before the free-agent display filter:

- Overall Rank: descending Our Score across QB, RB, WR, and TE
- Position Rank: descending Our Score within QB, RB, WR, TE, K, or DST
- Ties: shared minimum rank
- Our Rank vs Dynasty ECR: `Dynasty ECR - Overall Rank`

K and DST do not receive Overall Rank or the ECR comparison. Kicker Position
Ranks remain provisional while Sleeper's missing short-field-goal makes leave
their Our Scores explicitly incomplete.

## Current coverage

- All-player rows: 818
- Free-agent FART rows: 637
- Rows with Our Score: 635
- Rows with Overall Rank: 559
- Rows with Position Rank: 635
- Rows with Our Rank vs Dynasty ECR: 511

Build and validate the files with:

```text
BUILD_FART_RANKINGS.cmd
```

Every Sleeper, DynastyProcess, Boone, roster, or crosswalk launcher also
rebuilds the FART outputs after its canonical inputs change.

## Movement

Each distinct successful rank state is stored under:

```text
02_system/database/ranking_snapshots/rk_dynasty
```

The snapshot index identifies:

- The current distinct rank state
- The immediately prior distinct state
- The closest saved state at least seven days earlier
- The first complete preseason state

QB/RB/WR/TE movement uses Overall Rank. K/DST movement uses Position Rank.
Movement is calculated as `reference rank - current rank`, so positive values
mean improvement. Identical rank fingerprints do not create new snapshots.
