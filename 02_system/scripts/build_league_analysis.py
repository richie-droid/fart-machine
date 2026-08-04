"""Build per-team power rank, starter efficiency, and salary/cap summary."""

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

PROJECT_ROOT = league_paths.PROJECT_ROOT
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

OFFENSE_POSITIONS = ("QB", "RB", "WR", "TE")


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


def atomic_write_text(value: str, path: Path) -> None:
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
            handle.write(value)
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
    prior = league_outputs.get("league_analysis", {})
    prior.update(
        {
            "last_attempt_at": attempted_at,
            "last_attempt_status": "failed",
            "last_error": error,
            "last_success_at": prior.get("last_success_at", ""),
        }
    )
    league_outputs["league_analysis"] = prior
    atomic_write_json(status, STATUS_PATH)


def optimal_lineup(
    players: list[dict[str, Any]],
    starters_config: dict[str, int],
    flex_eligible: set[str],
    superflex_eligible: set[str],
) -> tuple[list[dict[str, Any]], float]:
    """Fill mandatory position slots first, then SUPERFLEX (widest eligibility)
    from the leftover pool, then FLEX from what remains. This greedy is exact
    for this slot structure because SUPERFLEX's eligible set is a superset of
    FLEX's: taking the single best leftover player for SUPERFLEX first never
    displaces a player that only FLEX could have used.
    """
    pool_by_position: dict[str, list[dict[str, Any]]] = {
        position: [] for position in OFFENSE_POSITIONS
    }
    for player in players:
        if player["position"] in pool_by_position:
            pool_by_position[player["position"]].append(player)
    for position in pool_by_position:
        pool_by_position[position].sort(
            key=lambda player: player["our_score"], reverse=True
        )

    starters: list[dict[str, Any]] = []
    leftover: list[dict[str, Any]] = []

    for position in OFFENSE_POSITIONS:
        need = int(starters_config.get(position, 0))
        pool = pool_by_position[position]
        starters.extend(pool[:need])
        leftover.extend(pool[need:])

    leftover.sort(key=lambda player: player["our_score"], reverse=True)

    for _ in range(int(starters_config.get("SUPERFLEX", 0))):
        superflex_candidates = [
            player for player in leftover if player["position"] in superflex_eligible
        ]
        if not superflex_candidates:
            break
        pick = superflex_candidates[0]
        starters.append(pick)
        leftover.remove(pick)

    for _ in range(int(starters_config.get("FLEX", 0))):
        flex_candidates = [
            player for player in leftover if player["position"] in flex_eligible
        ]
        if not flex_candidates:
            break
        pick = flex_candidates[0]
        starters.append(pick)
        leftover.remove(pick)

    total_score = sum(player["our_score"] for player in starters)
    return starters, total_score


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build one league's power rank, starters, and cap summary."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def main() -> int:
    started_at = datetime.now().isoformat(timespec="seconds")
    args = parse_args()
    league_id = args.league
    league_config_path = league_paths.league_config_path(league_id)
    ALL_RANKINGS_PATH = league_paths.league_db_path(
        league_id, "all_player_rankings.csv"
    )
    ROSTER_PATH = league_paths.league_db_path(league_id, "roster.csv")
    LEAGUE_ANALYSIS_PATH = league_paths.league_db_path(
        league_id, "league_analysis.csv"
    )
    REPORT_PATH = league_paths.league_log_path(league_id, "league_analysis_build.txt")

    required_paths = [league_config_path, ALL_RANKINGS_PATH, ROSTER_PATH]
    missing_paths = [path for path in required_paths if not path.exists()]
    if missing_paths:
        error = "League analysis build is missing required files: " + ", ".join(
            str(path) for path in missing_paths
        )
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    league_config = league_paths.load_league_config(league_id)
    rankings = pd.read_csv(ALL_RANKINGS_PATH, dtype=str).fillna("")
    roster = pd.read_csv(ROSTER_PATH, dtype=str).fillna("")

    rankings["our_score_numeric"] = pd.to_numeric(
        rankings["our_score"], errors="coerce"
    ).fillna(0.0)
    rostered = rankings[
        rankings["is_free_agent"].str.lower().ne("true")
        & rankings["fantasy_team"].ne("")
    ]

    roster_config = league_config["roster"]
    starters_config = roster_config["starters"]
    flex_eligible = set(roster_config["flex_eligibility"])
    superflex_eligible = set(roster_config["superflex_eligibility"])
    cap = float(league_config["salary_cap"]["cap"])

    roster["real_salary_numeric"] = pd.to_numeric(
        roster.get("real_salary", ""), errors="coerce"
    ).fillna(0.0)
    salary_by_player_id = (
        roster[roster["player_id"].ne("")]
        .drop_duplicates("player_id", keep="last")
        .set_index("player_id")["real_salary_numeric"]
        .to_dict()
    )
    salary_by_team = (
        roster.groupby("fantasy_team")["real_salary_numeric"].sum().to_dict()
    )

    fantasy_teams = sorted(rostered["fantasy_team"].unique())
    expected_teams = int(league_config["teams"])

    rows = []
    for team in fantasy_teams:
        team_players = [
            {
                "player_id": row.player_id,
                "name": row.name,
                "position": row.position,
                "our_score": row.our_score_numeric,
                "salary": float(salary_by_player_id.get(row.player_id, 0.0)),
            }
            for row in rostered[rostered["fantasy_team"].eq(team)].itertuples(
                index=False
            )
        ]
        starters, total_score = optimal_lineup(
            team_players, starters_config, flex_eligible, superflex_eligible
        )
        position_counts = {position: 0 for position in OFFENSE_POSITIONS}
        for player in starters:
            position_counts[player["position"]] += 1

        starter_salary = sum(player["salary"] for player in starters)
        points_per_dollar = (
            round(total_score / starter_salary, 2) if starter_salary > 0 else None
        )
        total_salary = salary_by_team.get(team, 0.0)
        rows.append(
            {
                "league_id": str(league_config["league_id"]),
                "fantasy_team": team,
                "power_score": round(total_score, 2),
                "qb_starters": position_counts["QB"],
                "rb_starters": position_counts["RB"],
                "wr_starters": position_counts["WR"],
                "te_starters": position_counts["TE"],
                "starters_filled": len(starters),
                "starter_salary": round(starter_salary, 2),
                "points_per_dollar": points_per_dollar,
                "roster_size": len(team_players),
                "total_salary": round(total_salary, 2),
                "remaining_cap": round(cap - total_salary, 2),
                "cap_used_pct": round((total_salary / cap * 100), 1) if cap else 0.0,
            }
        )

    table = pd.DataFrame(rows)
    table = table.sort_values(
        ["power_score", "fantasy_team"], ascending=[False, True]
    ).reset_index(drop=True)
    table["power_rank"] = table.index + 1
    table["built_at"] = started_at

    column_order = [
        "league_id",
        "fantasy_team",
        "power_rank",
        "power_score",
        "qb_starters",
        "rb_starters",
        "wr_starters",
        "te_starters",
        "starters_filled",
        "starter_salary",
        "points_per_dollar",
        "roster_size",
        "total_salary",
        "remaining_cap",
        "cap_used_pct",
        "built_at",
    ]
    table = table[column_order]

    failures = []
    if len(fantasy_teams) != expected_teams:
        failures.append(
            f"expected {expected_teams} fantasy teams, found {len(fantasy_teams)}"
        )

    slots_expected = sum(
        int(starters_config.get(position, 0)) for position in OFFENSE_POSITIONS
    ) + int(starters_config.get("FLEX", 0)) + int(
        starters_config.get("SUPERFLEX", 0)
    )
    underfilled = table[table["starters_filled"].lt(slots_expected)]
    warnings = []
    if not underfilled.empty:
        warnings.append(
            f"{len(underfilled)} team(s) could not fill all {slots_expected} "
            f"offensive starting slots from their current roster: "
            + ", ".join(underfilled["fantasy_team"])
        )

    report_lines = [
        "LEAGUE ANALYSIS BUILD VALIDATION",
        "",
        f"Built at: {started_at}",
        f"League: {league_config['league_name']}",
        f"Fantasy teams: {len(fantasy_teams)}",
        f"Offensive starting slots evaluated per team: {slots_expected}",
        f"Salary cap: {cap}",
        "",
        "POWER RANK",
        table[
            [
                "power_rank",
                "fantasy_team",
                "power_score",
                "starter_salary",
                "points_per_dollar",
                "remaining_cap",
            ]
        ].to_string(index=False),
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {failure}" for failure in failures) if failures else "PASS",
        "",
        "WARNINGS (non-blocking; a thin roster is real signal, not bad data)",
        "\n".join(f"- {warning}" for warning in warnings) if warnings else "None",
    ]
    atomic_write_text("\n".join(report_lines), REPORT_PATH)

    print(f"Fantasy teams: {len(fantasy_teams):,}")
    print(f"Offensive starting slots evaluated per team: {slots_expected}")
    print(f"Output: {LEAGUE_ANALYSIS_PATH}")
    print(f"Validation report: {REPORT_PATH}")

    if failures:
        print("League analysis validation requires attention:")
        for failure in failures:
            print(f"  - {failure}")
        update_failure_status(started_at, "; ".join(failures), league_id)
        return 1

    if warnings:
        print("League analysis build passed with warnings:")
        for warning in warnings:
            print(f"  - {warning}")

    atomic_write_csv(table, LEAGUE_ANALYSIS_PATH)

    status = load_status()
    status["derived_outputs"].setdefault(league_id, {})["league_analysis"] = {
        "last_attempt_at": started_at,
        "last_attempt_status": "success",
        "last_success_at": started_at,
        "last_error": "",
        "league_id": str(league_config["league_id"]),
        "team_count": len(fantasy_teams),
        "salary_cap": cap,
        "offensive_slots_evaluated": slots_expected,
        "teams_with_underfilled_starters": int(len(underfilled)),
        "league_starter_points": round(float(table["power_score"].sum()), 2),
        "league_starter_salary": round(float(table["starter_salary"].sum()), 2),
        "league_points_per_dollar": (
            round(
                float(table["power_score"].sum())
                / float(table["starter_salary"].sum()),
                2,
            )
            if float(table["starter_salary"].sum()) > 0
            else None
        ),
        "league_analysis_path": LEAGUE_ANALYSIS_PATH.relative_to(
            PROJECT_ROOT
        ).as_posix(),
    }
    atomic_write_json(status, STATUS_PATH)

    if not warnings:
        print("League analysis build passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
