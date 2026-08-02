from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

import league_paths

RANKINGS_PATH = league_paths.DYNASTYPROCESS_PATH
MASTER_PATH = league_paths.PLAYER_MASTER_PATH
REGISTRY_PATH = league_paths.PLAYER_REGISTRY_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

MINIMUM_COUNTS = {
    "QB": 50,
    "RB": 100,
    "WR": 150,
    "TE": 60,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate global DynastyProcess data against one league's crosswalk."
        )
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
        league_id, "dynastyprocess_canonical_validation.txt"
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
        print("DynastyProcess canonical validation is missing files:")
        for path in missing:
            print(f"  - {path}")
        return 1

    rankings = pd.read_csv(RANKINGS_PATH, dtype=str).fillna("")
    master = pd.read_csv(MASTER_PATH, dtype=str).fillna("")
    registry = pd.read_csv(REGISTRY_PATH, dtype=str).fillna("")
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str).fillna("")
    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    source_status = status.get("sources", {}).get("dynastyprocess", {})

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

    if len(rankings) < 500:
        errors.append("ranking row count is below 500")
    if rankings["player_id"].eq("").any():
        errors.append("ranking rows are missing canonical player IDs")
    if rankings["player_id"].duplicated().any():
        errors.append("duplicate canonical player IDs")
    if rankings["dynastyprocess_fp_id"].duplicated().any():
        errors.append("duplicate DynastyProcess source fp_id values")
    if rankings["dynasty_ecr"].eq("").any():
        errors.append("one or more rows lack Dynasty ECR")
    if not rankings["ecr_method"].eq("mean_1qb_and_2qb").all():
        errors.append("one or more rows use an unexpected ECR method")
    if len(master) != len(registry) or len(master) != len(crosswalk):
        errors.append("player master, registry, and crosswalk row counts differ")

    coverage = int(
        crosswalk["dynastyprocess_ranking_available"]
        .str.lower()
        .eq("true")
        .sum()
    )
    if coverage != len(rankings):
        errors.append(
            "crosswalk DynastyProcess coverage does not match ranking rows"
        )
    if source_status.get("last_attempt_status") != "success":
        errors.append("DynastyProcess source status is not successful")
    if int(source_status.get("ranking_rows", -1)) != len(rankings):
        errors.append("source-status ranking count is stale")
    if source_status.get("ecr_method") != "mean_1qb_and_2qb":
        errors.append("source-status ECR method is incorrect")

    report_lines = [
        "DYNASTYPROCESS CANONICAL DATA VALIDATION",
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
        print("DynastyProcess canonical validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("DynastyProcess canonical validation passed.")
    print(f"Ranking rows: {len(rankings):,}")
    print(f"Crosswalk coverage: {coverage:,} / {len(crosswalk):,}")
    print(f"Data as of: {source_status.get('data_as_of', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
