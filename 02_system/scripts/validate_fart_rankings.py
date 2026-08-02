from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

import league_paths
from ranking_snapshots import (
    compact_snapshot,
    load_snapshot,
    movement_from_reference,
    rank_fingerprint,
)


MASTER_PATH = league_paths.PLAYER_MASTER_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH
SNAPSHOT_ROOT = league_paths.SNAPSHOT_ROOT


def numeric_values_equal(
    actual: pd.Series,
    expected: pd.Series,
) -> bool:
    actual_numeric = pd.to_numeric(actual, errors="coerce")
    expected_numeric = pd.to_numeric(expected, errors="coerce")
    return bool(
        (
            (actual_numeric.isna() & expected_numeric.isna())
            | actual_numeric.eq(expected_numeric)
        ).all()
    )


def expected_movement(
    rankings: pd.DataFrame,
    current: pd.DataFrame,
    reference: pd.DataFrame | None,
) -> pd.Series:
    change = movement_from_reference(current, reference)
    by_id = pd.Series(change.array, index=current["player_id"], dtype="Int64")
    return rankings["player_id"].map(by_id)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate one league's FART rankings."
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
    ALL_RANKINGS_PATH = league_paths.league_db_path(
        league_id, "all_player_rankings.csv"
    )
    FART_RANKINGS_PATH = league_paths.league_db_path(league_id, "fart_rankings.csv")
    REPORT_PATH = league_paths.league_log_path(
        league_id, "fart_ranking_validation.txt"
    )

    required = [
        MASTER_PATH,
        SCORED_PATH,
        CROSSWALK_PATH,
        ALL_RANKINGS_PATH,
        FART_RANKINGS_PATH,
        STATUS_PATH,
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        print("FART ranking validation is missing files:")
        for path in missing:
            print(f"  - {path}")
        return 1

    master = pd.read_csv(MASTER_PATH, dtype=str).fillna("")
    scored = pd.read_csv(SCORED_PATH, dtype=str).fillna("")
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str).fillna("")
    rankings = pd.read_csv(ALL_RANKINGS_PATH, dtype=str).fillna("")
    fart = pd.read_csv(FART_RANKINGS_PATH, dtype=str).fillna("")
    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    rank_status = (
        status.get("derived_outputs", {}).get(league_id, {}).get("fart_rankings", {})
    )

    errors: list[str] = []
    if len(rankings) != len(master) or len(rankings) != len(crosswalk):
        errors.append("all-player ranking coverage is incomplete")
    if len(fart) != int(crosswalk["is_free_agent"].str.lower().eq("true").sum()):
        errors.append("FART row count does not match free-agent availability")
    if not fart["is_free_agent"].str.lower().eq("true").all():
        errors.append("FART contains a rostered player")
    if rankings["player_id"].duplicated().any():
        errors.append("all-player rankings contain duplicate player IDs")
    if fart["player_id"].duplicated().any():
        errors.append("FART contains duplicate player IDs")
    if int(rankings["our_score"].ne("").sum()) != len(scored):
        errors.append("Our Score coverage does not match scored projections")
    if rankings[
        rankings["position"].isin(["K", "DST"])
    ]["overall_rank"].ne("").any():
        errors.append("K or DST received an Overall Rank")
    if rankings[
        rankings["overall_rank"].eq("")
    ]["our_rank_vs_dynasty_ecr"].ne("").any():
        errors.append("an unranked player received an ECR comparison")

    comparison = rankings[
        rankings["overall_rank"].ne("")
        & rankings["dynasty_ecr"].ne("")
    ].copy()
    expected = (
        pd.to_numeric(comparison["dynasty_ecr"])
        - pd.to_numeric(comparison["overall_rank"])
    ).round(2)
    actual = pd.to_numeric(comparison["our_rank_vs_dynasty_ecr"]).round(2)
    if not actual.equals(expected):
        errors.append("Our Rank vs Dynasty ECR formula is incorrect")

    if rank_status.get("last_attempt_status") != "success":
        errors.append("FART ranking status is not successful")
    if int(rank_status.get("all_player_rows", -1)) != len(rankings):
        errors.append("ranking status all-player count is stale")
    if int(rank_status.get("free_agent_rows", -1)) != len(fart):
        errors.append("ranking status free-agent count is stale")
    if rank_status.get("rank_scope") != "all_players_with_our_score":
        errors.append("ranking status scope is incorrect")
    if rank_status.get("display_pool") != "league_free_agents":
        errors.append("ranking status display pool is incorrect")

    league_ids = sorted(set(rankings["league_id"]))
    if len(league_ids) != 1:
        errors.append("all-player rankings contain multiple league IDs")
        snapshot_index = {}
        current_entry = None
        prior_entry = None
        seven_day_entry = None
        baseline_entry = None
    else:
        index_path = SNAPSHOT_ROOT / league_ids[0] / "snapshot_index.json"
        if not index_path.exists():
            errors.append("ranking snapshot index is missing")
            snapshot_index = {}
        else:
            snapshot_index = json.loads(index_path.read_text(encoding="utf-8"))

        entries = snapshot_index.get("snapshots", [])
        current_id = rank_status.get("current_snapshot_id", "")
        prior_id = rank_status.get("prior_snapshot_id", "")
        seven_day_id = rank_status.get("seven_day_snapshot_id", "")
        baseline_id = rank_status.get("preseason_baseline_snapshot_id", "")
        current_entry = next(
            (entry for entry in entries if entry["snapshot_id"] == current_id),
            None,
        )
        prior_entry = next(
            (entry for entry in entries if entry["snapshot_id"] == prior_id),
            None,
        )
        seven_day_entry = next(
            (
                entry
                for entry in entries
                if entry["snapshot_id"] == seven_day_id
            ),
            None,
        )
        baseline_entry = next(
            (entry for entry in entries if entry["snapshot_id"] == baseline_id),
            None,
        )
        if current_entry is None:
            errors.append("current ranking snapshot is absent from the index")
        if baseline_entry is None:
            errors.append("preseason baseline snapshot is absent from the index")
        if int(rank_status.get("snapshot_count", -1)) != len(entries):
            errors.append("ranking status snapshot count is stale")
        if snapshot_index.get("preseason_baseline_snapshot_id") != baseline_id:
            errors.append("ranking status baseline ID is stale")

    current_compact = compact_snapshot(rankings)
    expected_rank = pd.to_numeric(
        current_compact.set_index("player_id")["movement_rank"]
    )
    actual_rank = pd.to_numeric(
        rankings.set_index("player_id")["movement_rank"],
        errors="coerce",
    )
    if not numeric_values_equal(actual_rank, expected_rank):
        errors.append("movement rank basis is incorrect")

    if current_entry is not None:
        if rank_fingerprint(current_compact) != current_entry["rank_fingerprint"]:
            errors.append("current ranking fingerprint does not match its snapshot")
        current_snapshot = load_snapshot(current_entry)
        prior_snapshot = load_snapshot(prior_entry)
        seven_day_snapshot = load_snapshot(seven_day_entry)
        baseline_snapshot = load_snapshot(baseline_entry)

        expected_prior = expected_movement(
            rankings,
            current_compact,
            prior_snapshot,
        )
        expected_seven = expected_movement(
            rankings,
            current_compact,
            seven_day_snapshot,
        )
        expected_baseline = expected_movement(
            rankings,
            current_compact,
            baseline_snapshot,
        )
        if not numeric_values_equal(
            rankings["change_since_prior_refresh"],
            expected_prior,
        ):
            errors.append("prior-refresh movement is incorrect")
        if not numeric_values_equal(
            rankings["seven_day_change"],
            expected_seven,
        ):
            errors.append("seven-day movement is incorrect")
        if not numeric_values_equal(
            rankings["preseason_change"],
            expected_baseline,
        ):
            errors.append("preseason movement is incorrect")
        if current_snapshot is None or len(current_snapshot) != len(rankings):
            errors.append("current compact snapshot coverage is incomplete")

    report_lines = [
        "FART RANKING VALIDATION",
        "",
        f"League: {league_id}",
        f"All player rows: {len(rankings)}",
        f"FART free-agent rows: {len(fart)}",
        f"Rows with Our Score: {rankings['our_score'].ne('').sum()}",
        f"Rows with Overall Rank: {rankings['overall_rank'].ne('').sum()}",
        f"Rows with Position Rank: {rankings['position_rank'].ne('').sum()}",
        "Rows with Our Rank vs Dynasty ECR: "
        f"{rankings['our_rank_vs_dynasty_ecr'].ne('').sum()}",
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {error}" for error in errors) if errors else "PASS",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    if errors:
        print("FART ranking validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("FART ranking validation passed.")
    print(f"All player rows: {len(rankings):,}")
    print(f"FART free-agent rows: {len(fart):,}")
    print(f"Rows with Our Score: {rankings['our_score'].ne('').sum():,}")
    print(f"Rows with Overall Rank: {rankings['overall_rank'].ne('').sum():,}")
    print(f"Rows with Position Rank: {rankings['position_rank'].ne('').sum():,}")
    print(
        "Rows with ECR comparison: "
        f"{rankings['our_rank_vs_dynasty_ecr'].ne('').sum():,}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
