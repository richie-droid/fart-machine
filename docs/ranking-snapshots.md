# Ranking snapshots

Ranking snapshots are compact historical records used to calculate the three
FART movement columns without duplicating raw source data.

## Storage

```text
02_system/database/ranking_snapshots/rk_dynasty
```

Each snapshot stores only:

- Player ID and position
- Our Score
- Overall Rank
- Position Rank
- Movement Rank
- Dynasty ECR
- Boone Rank

`snapshot_index.json` stores snapshot timestamps, fingerprints, source
freshness, row counts, and the permanent preseason-baseline ID.

## Creation rules

- A snapshot is created only after a successful complete ranking build.
- An identical overall/position rank fingerprint reuses the current snapshot.
- The first complete snapshot becomes the preseason baseline permanently.
- The prior reference is the immediately preceding distinct snapshot.
- The seven-day reference is the closest snapshot at least seven days older
  than the current distinct snapshot.

## Movement rules

- QB/RB/WR/TE use Overall Rank.
- K/DST use Position Rank.
- Change equals `reference rank - current rank`.
- Positive values mean improvement.
- Negative values mean decline.
- Missing current or reference ranks produce a blank movement value.
- The baseline snapshot has a preseason change of zero for ranked players.
