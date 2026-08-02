from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

import league_paths
from ranking_snapshots import (
    commit_snapshot_plan,
    prepare_snapshot_plan,
)


PROJECT_ROOT = league_paths.PROJECT_ROOT
FART_CONFIG_PATH = league_paths.FART_CONFIG_PATH
MASTER_PATH = league_paths.PLAYER_MASTER_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH


def clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return " ".join(str(value).strip().split())


def atomic_write_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".tmp",
        prefix=f"{path.stem}_",
        dir=path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        handle.close()
        frame.to_csv(temp_path, index=False)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def atomic_write_json(value: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".tmp",
        prefix=f"{path.stem}_",
        dir=path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(value, handle, indent=2)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def load_status() -> dict[str, Any]:
    if not STATUS_PATH.exists():
        return {"schema_version": "1.0", "sources": {}, "derived_outputs": {}}
    value = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        return {"schema_version": "1.0", "sources": {}, "derived_outputs": {}}
    value.setdefault("schema_version", "1.0")
    value.setdefault("sources", {})
    value.setdefault("derived_outputs", {})
    return value


def update_failure_status(attempted_at: str, error: str, league_id: str) -> None:
    status = load_status()
    league_outputs = status["derived_outputs"].setdefault(league_id, {})
    prior = league_outputs.get("fart_rankings", {})
    prior.update(
        {
            "last_attempt_at": attempted_at,
            "last_attempt_status": "failed",
            "last_error": error,
            "last_success_at": prior.get("last_success_at", ""),
        }
    )
    league_outputs["fart_rankings"] = prior
    atomic_write_json(status, STATUS_PATH)


def bool_series(values: pd.Series) -> pd.Series:
    return values.fillna("").astype(str).str.lower().eq("true")


def nullable_bool_series(values: pd.Series) -> pd.Series:
    normalized = values.fillna("").astype(str).str.lower()
    result = pd.Series(pd.NA, index=values.index, dtype="boolean")
    result.loc[normalized.eq("true")] = True
    result.loc[normalized.eq("false")] = False
    return result


def build_rankings(
    master: pd.DataFrame,
    scored: pd.DataFrame,
    crosswalk: pd.DataFrame,
    fart_config: dict[str, Any],
    league_config: dict[str, Any],
    built_at: str,
) -> pd.DataFrame:
    score_columns = [
        "player_id",
        "our_score",
        "score_complete",
        "score_warning",
        "years_experience",
        "is_rookie",
        "source_updated_at",
        "promoted_at",
    ]
    score_values = scored[score_columns].drop_duplicates("player_id")

    source_columns = [
        "player_id",
        "sleeper_projection_available",
        "dynastyprocess_age",
        "dynastyprocess_draft_year",
        "dynastyprocess_ecr_1qb",
        "dynastyprocess_ecr_2qb",
        "dynasty_ecr",
        "dynastyprocess_ecr_position",
        "dynastyprocess_data_as_of",
        "dynastyprocess_ranking_available",
        "boone_position_rank",
        "boone_value",
        "boone_overall_rank",
        "boone_match_status",
        "roster_status",
        "is_free_agent",
        "fantasy_team",
    ]
    source_values = crosswalk[source_columns].drop_duplicates("player_id")

    rankings = master[
        [
            "player_id",
            "canonical_name",
            "position",
            "team",
            "identity_source",
        ]
    ].rename(
        columns={
            "canonical_name": "name",
            "team": "nfl_team",
        }
    )
    rankings = rankings.merge(score_values, on="player_id", how="left")
    rankings = rankings.merge(source_values, on="player_id", how="left")

    rankings.insert(0, "league_id", clean_text(league_config["league_id"]))
    rankings["estimated_auction_value"] = ""
    rankings["our_score"] = pd.to_numeric(
        rankings["our_score"],
        errors="coerce",
    )
    rankings["dynasty_ecr"] = pd.to_numeric(
        rankings["dynasty_ecr"],
        errors="coerce",
    )
    rankings["boone_overall_rank"] = pd.to_numeric(
        rankings["boone_overall_rank"],
        errors="coerce",
    ).astype("Int64")

    rules = fart_config["ranking_rules"]
    overall_positions = set(rules["overall_positions"])
    position_rank_positions = set(rules["position_rank_positions"])
    has_score = rankings["our_score"].notna()

    rankings["overall_rank"] = pd.Series(pd.NA, index=rankings.index, dtype="Int64")
    overall_mask = has_score & rankings["position"].isin(overall_positions)
    rankings.loc[overall_mask, "overall_rank"] = (
        rankings.loc[overall_mask, "our_score"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    rankings["position_rank"] = pd.Series(
        pd.NA,
        index=rankings.index,
        dtype="Int64",
    )
    position_mask = has_score & rankings["position"].isin(position_rank_positions)
    rankings.loc[position_mask, "position_rank"] = (
        rankings.loc[position_mask]
        .groupby("position")["our_score"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    comparison_mask = (
        rankings["overall_rank"].notna() & rankings["dynasty_ecr"].notna()
    )
    rankings["our_rank_vs_dynasty_ecr"] = pd.NA
    rankings.loc[comparison_mask, "our_rank_vs_dynasty_ecr"] = (
        rankings.loc[comparison_mask, "dynasty_ecr"]
        - rankings.loc[comparison_mask, "overall_rank"].astype(float)
    ).round(2)

    rankings["bye_week"] = ""
    rankings["age"] = rankings["dynastyprocess_age"]
    rankings["experience"] = pd.to_numeric(
        rankings["years_experience"],
        errors="coerce",
    ).astype("Int64")
    rankings["boone_rank"] = rankings["boone_overall_rank"]
    rankings["ranking_status"] = "not_projected"
    rankings.loc[has_score, "ranking_status"] = "ranked"
    rankings["rank_scope"] = rules["rank_scope"]
    rankings["display_pool"] = rules["display_pool"]
    rankings["ranking_built_at"] = built_at
    for column in (
        "movement_rank",
        "change_since_prior_refresh",
        "seven_day_change",
        "preseason_change",
        "current_snapshot_id",
        "prior_snapshot_id",
        "seven_day_snapshot_id",
        "preseason_baseline_snapshot_id",
    ):
        rankings[column] = ""

    rookie_text = rankings["is_rookie"].fillna("").astype(str)
    draft_year = pd.to_numeric(
        rankings["dynastyprocess_draft_year"],
        errors="coerce",
    )
    missing_rookie = rookie_text.str.strip().eq("")
    current_season = int(league_config["season"])
    rankings.loc[
        missing_rookie & draft_year.eq(current_season),
        "is_rookie",
    ] = "True"
    rankings.loc[
        missing_rookie & draft_year.lt(current_season),
        "is_rookie",
    ] = "False"

    for column in ("score_complete", "is_rookie"):
        rankings[column] = nullable_bool_series(rankings[column])
    for column in (
        "sleeper_projection_available",
        "dynastyprocess_ranking_available",
        "is_free_agent",
    ):
        rankings[column] = bool_series(rankings[column])

    ordered_columns = [
        "league_id",
        "player_id",
        "name",
        "position",
        "nfl_team",
        "estimated_auction_value",
        "our_score",
        "score_complete",
        "score_warning",
        "overall_rank",
        "position_rank",
        "dynasty_ecr",
        "dynastyprocess_ecr_1qb",
        "dynastyprocess_ecr_2qb",
        "dynastyprocess_ecr_position",
        "boone_rank",
        "boone_position_rank",
        "boone_value",
        "our_rank_vs_dynasty_ecr",
        "movement_rank",
        "change_since_prior_refresh",
        "seven_day_change",
        "preseason_change",
        "bye_week",
        "age",
        "experience",
        "is_rookie",
        "is_free_agent",
        "roster_status",
        "fantasy_team",
        "identity_source",
        "sleeper_projection_available",
        "dynastyprocess_ranking_available",
        "boone_match_status",
        "ranking_status",
        "rank_scope",
        "display_pool",
        "source_updated_at",
        "promoted_at",
        "dynastyprocess_data_as_of",
        "current_snapshot_id",
        "prior_snapshot_id",
        "seven_day_snapshot_id",
        "preseason_baseline_snapshot_id",
        "ranking_built_at",
    ]
    rankings = rankings[ordered_columns]
    return rankings.sort_values(
        ["overall_rank", "position", "position_rank", "name"],
        na_position="last",
    ).reset_index(drop=True)


def validate_outputs(
    rankings: pd.DataFrame,
    fart_rankings: pd.DataFrame,
    master: pd.DataFrame,
    scored: pd.DataFrame,
    crosswalk: pd.DataFrame,
) -> list[str]:
    errors: list[str] = []
    if len(rankings) != len(master):
        errors.append("all-player rankings do not cover the player master")
    expected_free_agents = int(bool_series(crosswalk["is_free_agent"]).sum())
    if len(fart_rankings) != expected_free_agents:
        errors.append("FART row count does not match free-agent availability")
    if not fart_rankings["is_free_agent"].all():
        errors.append("FART contains one or more rostered players")
    if rankings["player_id"].duplicated().any():
        errors.append("all-player rankings contain duplicate player IDs")
    if fart_rankings["player_id"].duplicated().any():
        errors.append("FART rankings contain duplicate player IDs")

    score_count = int(rankings["our_score"].notna().sum())
    if score_count != len(scored):
        errors.append("ranked score coverage does not match scored projections")

    invalid_overall = rankings[
        rankings["position"].isin({"K", "DST"})
        & rankings["overall_rank"].notna()
    ]
    if not invalid_overall.empty:
        errors.append("K or DST received an Overall Rank")

    invalid_comparison = rankings[
        rankings["overall_rank"].isna()
        & rankings["our_rank_vs_dynasty_ecr"].notna()
    ]
    if not invalid_comparison.empty:
        errors.append("a player without Overall Rank received an ECR comparison")

    comparison = rankings[
        rankings["overall_rank"].notna()
        & rankings["dynasty_ecr"].notna()
    ].copy()
    expected_comparison = (
        comparison["dynasty_ecr"]
        - comparison["overall_rank"].astype(float)
    ).round(2)
    actual_comparison = pd.to_numeric(
        comparison["our_rank_vs_dynasty_ecr"],
        errors="coerce",
    )
    if not actual_comparison.equals(expected_comparison):
        errors.append("one or more Our Rank vs Dynasty ECR values are incorrect")

    for position, group in rankings[
        rankings["position_rank"].notna()
    ].groupby("position"):
        expected = (
            group["our_score"]
            .rank(method="min", ascending=False)
            .astype("Int64")
        )
        if not group["position_rank"].astype("Int64").equals(expected):
            errors.append(f"{position} position ranks are incorrect")
    return errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build one league's all-player and FART free-agent rankings."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def main() -> int:
    attempted_at = datetime.now().isoformat(timespec="seconds")
    args = parse_args()
    league_id = args.league
    league_config_path = league_paths.league_config_path(league_id)
    SCORED_PATH = league_paths.league_db_path(league_id, "scored_projections.csv")
    CROSSWALK_PATH = league_paths.league_db_path(
        league_id, "player_source_crosswalk.csv"
    )
    ALL_RANKINGS_PATH = league_paths.league_db_path(
        league_id, "all_player_rankings.csv"
    )
    FART_RANKINGS_PATH = league_paths.league_db_path(league_id, "fart_rankings.csv")
    REPORT_PATH = league_paths.league_log_path(league_id, "fart_ranking_build.txt")

    try:
        required = [
            FART_CONFIG_PATH,
            league_config_path,
            MASTER_PATH,
            SCORED_PATH,
            CROSSWALK_PATH,
            STATUS_PATH,
        ]
        missing = [path for path in required if not path.exists()]
        if missing:
            raise FileNotFoundError(
                "missing required ranking inputs: "
                + ", ".join(str(path) for path in missing)
            )

        fart_config = json.loads(FART_CONFIG_PATH.read_text(encoding="utf-8"))
        league_config = league_paths.load_league_config(league_id)
        master = pd.read_csv(MASTER_PATH, dtype=str).fillna("")
        scored = pd.read_csv(SCORED_PATH, dtype=str).fillna("")
        crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str).fillna("")

        if len(master) != len(crosswalk):
            raise ValueError("player master and crosswalk row counts differ")

        rankings = build_rankings(
            master,
            scored,
            crosswalk,
            fart_config,
            league_config,
            attempted_at,
        )
        status = load_status()
        rankings, snapshot_plan = prepare_snapshot_plan(
            rankings,
            status,
            clean_text(league_config["league_id"]),
        )
        fart_rankings = rankings[rankings["is_free_agent"]].copy()
        errors = validate_outputs(
            rankings,
            fart_rankings,
            master,
            scored,
            crosswalk,
        )
        if errors:
            raise RuntimeError("; ".join(errors))

        atomic_write_csv(rankings, ALL_RANKINGS_PATH)
        atomic_write_csv(fart_rankings, FART_RANKINGS_PATH)
        commit_snapshot_plan(snapshot_plan)

        snapshot_entry = snapshot_plan["current_entry"]
        snapshot_index = snapshot_plan["index"]
        status["derived_outputs"].setdefault(league_id, {})["fart_rankings"] = {
            "last_attempt_at": attempted_at,
            "last_attempt_status": "success",
            "last_success_at": attempted_at,
            "last_error": "",
            "league_id": clean_text(league_config["league_id"]),
            "rank_scope": fart_config["ranking_rules"]["rank_scope"],
            "display_pool": fart_config["ranking_rules"]["display_pool"],
            "tie_method": fart_config["ranking_rules"]["tie_method"],
            "all_player_rows": len(rankings),
            "free_agent_rows": len(fart_rankings),
            "scored_rows": int(rankings["our_score"].notna().sum()),
            "overall_ranked_rows": int(rankings["overall_rank"].notna().sum()),
            "position_ranked_rows": int(rankings["position_rank"].notna().sum()),
            "ecr_comparison_rows": int(
                rankings["our_rank_vs_dynasty_ecr"].notna().sum()
            ),
            "current_snapshot_id": snapshot_entry["snapshot_id"],
            "current_snapshot_at": snapshot_entry["snapshot_at"],
            "snapshot_created": snapshot_plan["create_snapshot"],
            "snapshot_count": len(snapshot_index["snapshots"]),
            "prior_snapshot_id": (
                snapshot_plan["prior_entry"]["snapshot_id"]
                if snapshot_plan["prior_entry"]
                else ""
            ),
            "seven_day_snapshot_id": (
                snapshot_plan["seven_day_entry"]["snapshot_id"]
                if snapshot_plan["seven_day_entry"]
                else ""
            ),
            "preseason_baseline_snapshot_id": snapshot_index[
                "preseason_baseline_snapshot_id"
            ],
            "all_player_path": ALL_RANKINGS_PATH.relative_to(
                PROJECT_ROOT
            ).as_posix(),
            "fart_path": FART_RANKINGS_PATH.relative_to(PROJECT_ROOT).as_posix(),
        }
        atomic_write_json(status, STATUS_PATH)

        position_counts = (
            fart_rankings.groupby("position").size().sort_index().to_dict()
        )
        report_lines = [
            "FART RANKING BUILD",
            "",
            f"League: {league_id}",
            f"Built at: {attempted_at}",
            f"All player rows: {len(rankings)}",
            f"Free-agent FART rows: {len(fart_rankings)}",
            f"Rows with Our Score: {rankings['our_score'].notna().sum()}",
            f"Rows with Overall Rank: {rankings['overall_rank'].notna().sum()}",
            f"Rows with Position Rank: {rankings['position_rank'].notna().sum()}",
            "Rows with Our Rank vs Dynasty ECR: "
            f"{rankings['our_rank_vs_dynasty_ecr'].notna().sum()}",
            f"Current snapshot: {snapshot_entry['snapshot_id']}",
            f"New snapshot created: {snapshot_plan['create_snapshot']}",
            f"Snapshot count: {len(snapshot_index['snapshots'])}",
            "Preseason baseline: "
            f"{snapshot_index['preseason_baseline_snapshot_id']}",
            "",
            "FREE AGENTS BY POSITION",
            "\n".join(
                f"{position}: {count}"
                for position, count in position_counts.items()
            ),
            "",
            "RANK POLICY",
            "Overall and position ranks use all players with Our Score",
            "FART output contains only league free agents",
            "Ties share the minimum rank",
            "",
            "VALIDATION RESULT",
            "PASS",
        ]
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

        print(f"FART ranking build passed for {league_id}.")
        print(f"All player rows: {len(rankings):,}")
        print(f"Free-agent FART rows: {len(fart_rankings):,}")
        print(f"Rows with Our Score: {rankings['our_score'].notna().sum():,}")
        print(
            "Rows with Overall Rank: "
            f"{rankings['overall_rank'].notna().sum():,}"
        )
        print(
            "Rows with Position Rank: "
            f"{rankings['position_rank'].notna().sum():,}"
        )
        print(
            "Rows with ECR comparison: "
            f"{rankings['our_rank_vs_dynasty_ecr'].notna().sum():,}"
        )
        print(f"Canonical FART: {FART_RANKINGS_PATH}")
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            update_failure_status(attempted_at, message, league_id)
        except Exception as status_exc:
            print(f"Could not update ranking failure status: {status_exc}")
        print(f"FART ranking build failed safely for {league_id}.")
        print(message)
        print("Last successful ranking outputs were preserved.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
