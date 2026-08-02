from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

import league_paths

RANKINGS_PATH = league_paths.BOONE_PATH
MASTER_PATH = league_paths.PLAYER_MASTER_PATH
REGISTRY_PATH = league_paths.PLAYER_REGISTRY_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

MINIMUM_COUNTS = {
    "QB": 50,
    "RB": 70,
    "WR": 90,
    "TE": 60,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate global Boone data against one league's crosswalk."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    league_id = args.league
    CROSSWALK_PATH = league_paths.league_db_path(
        league_id, "player_source_crosswalk.csv"
    )
    REPORT_PATH = league_paths.league_log_path(
        league_id, "boone_canonical_validation.txt"
    )

    required = [
        RANKINGS_PATH,
        MASTER_PATH,
        REGISTRY_PATH,
        CROSSWALK_PATH,
        STATUS_PATH,
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        print("Boone canonical validation is missing files:")
        for path in missing:
            print(f"  - {path}")
        return 1

    rankings = pd.read_csv(RANKINGS_PATH, dtype=str).fillna("")
    master = pd.read_csv(MASTER_PATH, dtype=str).fillna("")
    registry = pd.read_csv(REGISTRY_PATH, dtype=str).fillna("")
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str).fillna("")
    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    source_status = status.get("sources", {}).get("boone", {})

    errors: list[str] = []
    counts = {
        position: int(rankings["position"].eq(position).sum())
        for position in MINIMUM_COUNTS
    }
    for position, minimum in MINIMUM_COUNTS.items():
        if counts[position] < minimum:
            errors.append(
                f"{position} has {counts[position]} rows; expected at least {minimum}"
            )

    if len(rankings) < 300:
        errors.append("ranking row count is below 300")
    if rankings["player_id"].eq("").any():
        errors.append("ranking rows are missing canonical player IDs")
    if rankings["player_id"].duplicated().any():
        errors.append("duplicate canonical player IDs")
    if rankings["boone_value"].eq("").any():
        errors.append("one or more rows lack Boone Value")
    if len(master) != len(registry) or len(master) != len(crosswalk):
        errors.append("player master, registry, and crosswalk row counts differ")

    coverage = int(
        crosswalk["boone_match_status"].ne("not_present").sum()
    )
    if coverage != len(rankings):
        errors.append("crosswalk Boone coverage does not match ranking rows")
    if source_status.get("last_attempt_status") != "success":
        errors.append("Boone source status is not successful")
    if int(source_status.get("ranking_rows", -1)) != len(rankings):
        errors.append("source-status ranking count is stale")
    if set(source_status.get("page_urls", {})) != set(MINIMUM_COUNTS):
        errors.append("source status does not contain all four positional URLs")

    report_lines = [
        "BOONE CANONICAL DATA VALIDATION",
        "",
        f"Ranking rows: {len(rankings)}",
        f"Player master rows: {len(master)}",
        f"Registry rows: {len(registry)}",
        f"Crosswalk rows: {len(crosswalk)}",
        f"Crosswalk coverage: {coverage}",
        f"Data as of: {source_status.get('data_as_of', '')}",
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
        print("Boone canonical validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("Boone canonical validation passed.")
    print(f"Ranking rows: {len(rankings):,}")
    print(f"Crosswalk coverage: {coverage:,} / {len(crosswalk):,}")
    print(f"Data as of: {source_status.get('data_as_of', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
