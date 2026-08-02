from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

import league_paths

PROJECTIONS_PATH = league_paths.SLEEPER_PROJECTIONS_PATH
MASTER_PATH = league_paths.PLAYER_MASTER_PATH
REGISTRY_PATH = league_paths.PLAYER_REGISTRY_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

MINIMUM_COUNTS = {
    "QB": 50,
    "RB": 100,
    "WR": 150,
    "TE": 80,
    "K": 30,
    "DST": 32,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate global Sleeper data and one league's scored projections."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    league_id = args.league
    SCORED_PATH = league_paths.league_db_path(league_id, "scored_projections.csv")
    CROSSWALK_PATH = league_paths.league_db_path(
        league_id, "player_source_crosswalk.csv"
    )
    REPORT_PATH = league_paths.league_log_path(
        league_id, "sleeper_canonical_validation.txt"
    )

    required = [
        PROJECTIONS_PATH,
        SCORED_PATH,
        MASTER_PATH,
        REGISTRY_PATH,
        CROSSWALK_PATH,
        STATUS_PATH,
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        print("Sleeper canonical validation is missing files:")
        for path in missing:
            print(f"  - {path}")
        return 1

    projections = pd.read_csv(PROJECTIONS_PATH, dtype=str).fillna("")
    scored = pd.read_csv(SCORED_PATH, dtype=str).fillna("")
    master = pd.read_csv(MASTER_PATH, dtype=str).fillna("")
    registry = pd.read_csv(REGISTRY_PATH, dtype=str).fillna("")
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str).fillna("")
    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    sleeper_status = status.get("sources", {}).get("sleeper_projections", {})

    errors: list[str] = []
    counts = {
        position: int((projections["position"] == position).sum())
        for position in MINIMUM_COUNTS
    }
    for position, minimum in MINIMUM_COUNTS.items():
        if counts[position] < minimum:
            errors.append(
                f"{position} has {counts[position]} rows; expected at least {minimum}"
            )

    if len(projections) != len(scored):
        errors.append("projection and scored row counts differ")
    if projections["sleeper_player_id"].duplicated().any():
        errors.append("duplicate Sleeper player IDs")
    if projections["player_id"].eq("").any():
        errors.append("projection rows are missing canonical player IDs")
    if scored["player_id"].eq("").any():
        errors.append("scored rows are missing canonical player IDs")
    if len(master) != len(registry) or len(master) != len(crosswalk):
        errors.append("player master, registry, and crosswalk row counts differ")

    sleeper_coverage = int(
        crosswalk["sleeper_projection_available"].str.lower().eq("true").sum()
    )
    if sleeper_coverage != len(projections):
        errors.append("crosswalk Sleeper coverage does not match projection rows")
    if sleeper_status.get("last_attempt_status") != "success":
        errors.append("Sleeper source status is not successful")
    if int(sleeper_status.get("projection_rows", -1)) != len(projections):
        errors.append("source-status projection count is stale")

    incomplete_non_k = scored[
        scored["position"].ne("K")
        & scored["score_complete"].str.lower().ne("true")
    ]
    if not incomplete_non_k.empty:
        errors.append("one or more non-kicker scores are incomplete")

    report_lines = [
        "SLEEPER CANONICAL DATA VALIDATION",
        "",
        f"Projection rows: {len(projections)}",
        f"Scored rows: {len(scored)}",
        f"Player master rows: {len(master)}",
        f"Registry rows: {len(registry)}",
        f"Crosswalk rows: {len(crosswalk)}",
        f"Data as of: {sleeper_status.get('data_as_of', '')}",
        "",
        "POSITION COUNTS",
        "\n".join(f"{key}: {value}" for key, value in counts.items()),
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {error}" for error in errors) if errors else "PASS",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    if errors:
        print("Sleeper canonical validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("Sleeper canonical validation passed.")
    print(f"Projection rows: {len(projections):,}")
    print(f"Scored rows: {len(scored):,}")
    print(f"Crosswalk coverage: {sleeper_coverage:,} / {len(crosswalk):,}")
    print(f"Data as of: {sleeper_status.get('data_as_of', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
