"""Estimate free-agent auction value (EAV) from current-season data only.

Historical draft salaries are not usable for this: the league raised its
salary cap a few years ago and adjusted every contract upward, so dollar
figures from different seasons are not comparable. This model instead
predicts what a free agent would fetch in the *upcoming* auction using only
data already in the canonical pipeline: Our Score, Dynasty ECR, and
positional scarcity computed from the league's own roster rules and each
team's remaining cap space (build_league_analysis.py).

Methodology (v1, see FART_PROJECT.md "Estimated Auction Value" for the
user-approved design):

1. Value Over Replacement (VOR): for each of QB/RB/WR/TE, "replacement
   level" is the Our Score of the player ranked at the league's derived
   demand for that position (base starters + a share of FLEX/SUPERFLEX,
   apportioned across their eligible positions -- see position_demand()).
   Replacement level is computed across the full player pool (rostered +
   free agent), since it represents the best a team could get for free
   right now, not just what's already unrostered.
2. Market adjustment: within each position's positive-VOR free agents,
   compare each player's Our-Score rank to their Dynasty ECR rank. A
   player the market ranks better than Our Score alone would suggest gets
   a bounded premium (via tanh, so a couple of rank spots never swings
   value wildly); a player the market ranks worse gets a bounded discount.
3. Scarcity: positions with fewer positive-VOR free agents relative to
   league-wide demand get a price premium; deeper positions get a
   discount. Bounded to [0.75, 1.35] to avoid runaway distortion.
4. Calibration: all values are scaled so their sum equals 80% of the
   league's total remaining cap space (from league_analysis.csv) -- the
   20% held back reflects that teams never spend every last dollar in one
   auction. Anyone with positive value is floored at the league's minimum
   bid.

K and DST are excluded, matching the same reasoning used in League
Analysis: kicker scoring is explicitly provisional, and neither position
functions as a scarce dynasty asset in the way QB/RB/WR/TE do.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = PROJECT_ROOT / "00_admin"
DATABASE_DIR = PROJECT_ROOT / "02_system" / "database"
LOG_DIR = PROJECT_ROOT / "logs"

LEAGUE_CONFIG_PATH = ADMIN_DIR / "leagues" / "rk_dynasty.json"
ALL_RANKINGS_PATH = DATABASE_DIR / "rk_all_player_rankings.csv"
FART_RANKINGS_PATH = DATABASE_DIR / "rk_fart_rankings.csv"
LEAGUE_ANALYSIS_PATH = DATABASE_DIR / "league_analysis.csv"
STATUS_PATH = DATABASE_DIR / "source_status.json"
REPORT_PATH = LOG_DIR / "eav_build.txt"

EAV_POSITIONS = ("QB", "RB", "WR", "TE")
CAP_RESERVE_FRACTION = 0.8
SCARCITY_BOUNDS = (0.75, 1.35)
MARKET_ADJUSTMENT_WEIGHT = 0.3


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


def update_failure_status(attempted_at: str, error: str) -> None:
    status = load_status()
    prior = status["derived_outputs"].get("eav", {})
    prior.update(
        {
            "last_attempt_at": attempted_at,
            "last_attempt_status": "failed",
            "last_error": error,
            "last_success_at": prior.get("last_success_at", ""),
        }
    )
    status["derived_outputs"]["eav"] = prior
    atomic_write_json(status, STATUS_PATH)


def position_demand(league_config: dict[str, Any]) -> dict[str, float]:
    """League-wide demand per position: base starters plus an even share of
    FLEX/SUPERFLEX demand across each slot's eligible positions."""
    roster_config = league_config["roster"]
    starters = roster_config["starters"]
    flex_eligible = roster_config["flex_eligibility"]
    superflex_eligible = roster_config["superflex_eligibility"]
    teams = int(league_config["teams"])

    demand = {}
    for position in EAV_POSITIONS:
        base = float(starters.get(position, 0))
        flex_share = (
            starters.get("FLEX", 0) / len(flex_eligible)
            if position in flex_eligible
            else 0.0
        )
        superflex_share = (
            starters.get("SUPERFLEX", 0) / len(superflex_eligible)
            if position in superflex_eligible
            else 0.0
        )
        demand[position] = teams * (base + flex_share + superflex_share)
    return demand


def replacement_scores(
    all_players: pd.DataFrame, demand: dict[str, float]
) -> dict[str, float]:
    scores = {}
    for position in EAV_POSITIONS:
        pool = all_players[all_players["position"].eq(position)].sort_values(
            "our_score_numeric", ascending=False
        )
        rank = max(1, round(demand[position]))
        if pool.empty:
            scores[position] = 0.0
        else:
            index = min(rank, len(pool)) - 1
            scores[position] = float(pool.iloc[index]["our_score_numeric"])
    return scores


def main() -> int:
    started_at = datetime.now().isoformat(timespec="seconds")

    required_paths = [
        LEAGUE_CONFIG_PATH,
        ALL_RANKINGS_PATH,
        FART_RANKINGS_PATH,
        LEAGUE_ANALYSIS_PATH,
    ]
    missing_paths = [path for path in required_paths if not path.exists()]
    if missing_paths:
        error = "EAV build is missing required files: " + ", ".join(
            str(path) for path in missing_paths
        )
        print(error)
        update_failure_status(started_at, error)
        return 1

    league_config = json.loads(LEAGUE_CONFIG_PATH.read_text(encoding="utf-8"))
    minimum_bid = float(league_config["auction"]["minimum_bid"])
    all_players = pd.read_csv(ALL_RANKINGS_PATH, dtype=str).fillna("")
    league_analysis = pd.read_csv(LEAGUE_ANALYSIS_PATH, dtype=str).fillna("")

    all_players["our_score_numeric"] = pd.to_numeric(
        all_players["our_score"], errors="coerce"
    ).fillna(0.0)
    all_players["ecr_position_numeric"] = pd.to_numeric(
        all_players["dynastyprocess_ecr_position"], errors="coerce"
    )
    is_free_agent = all_players["is_free_agent"].str.lower().eq("true")

    demand = position_demand(league_config)
    replacement = replacement_scores(all_players, demand)

    remaining_cap_numeric = pd.to_numeric(
        league_analysis["remaining_cap"], errors="coerce"
    ).fillna(0.0)
    total_pool = CAP_RESERVE_FRACTION * float(remaining_cap_numeric.clip(lower=0).sum())

    eav_by_player_id: dict[str, float] = {}
    supply_by_position: dict[str, int] = {}
    positional_frames = {}

    for position in EAV_POSITIONS:
        pool = all_players[
            all_players["position"].eq(position) & is_free_agent
        ].copy()
        pool["raw_vor"] = (pool["our_score_numeric"] - replacement[position]).clip(
            lower=0.0
        )
        positive = pool[pool["raw_vor"].gt(0)].copy()
        supply_by_position[position] = len(positive)
        if positive.empty:
            positional_frames[position] = positive
            continue

        positive["our_score_rank"] = positive["raw_vor"].rank(
            ascending=False, method="first"
        )
        has_ecr = positive["ecr_position_numeric"].notna()
        positive.loc[has_ecr, "ecr_rank"] = positive.loc[
            has_ecr, "ecr_position_numeric"
        ].rank(ascending=True, method="first")
        pool_size = max(len(positive), 1)
        rank_diff = (
            positive["our_score_rank"] - positive["ecr_rank"]
        ).fillna(0.0)
        adjustment = 1 + MARKET_ADJUSTMENT_WEIGHT * (rank_diff / pool_size).apply(
            math.tanh
        )
        positive["positional_value"] = positive["raw_vor"] * adjustment
        positional_frames[position] = positive

    mean_supply_ratio = sum(
        supply_by_position[p] / demand[p] for p in EAV_POSITIONS if demand[p] > 0
    ) / len(EAV_POSITIONS)

    scarcity_multiplier: dict[str, float] = {}
    for position in EAV_POSITIONS:
        supply_ratio = (
            supply_by_position[position] / demand[position]
            if demand[position] > 0
            else 0.0
        )
        if supply_ratio <= 0:
            scarcity_multiplier[position] = SCARCITY_BOUNDS[1]
        else:
            raw_multiplier = mean_supply_ratio / supply_ratio
            scarcity_multiplier[position] = min(
                max(raw_multiplier, SCARCITY_BOUNDS[0]), SCARCITY_BOUNDS[1]
            )

    all_scarce_values = []
    for position, frame in positional_frames.items():
        if frame.empty:
            continue
        frame["scarce_adjusted_value"] = (
            frame["positional_value"] * scarcity_multiplier[position]
        )
        all_scarce_values.append(frame[["player_id", "scarce_adjusted_value"]])

    if not all_scarce_values:
        error = "No free agents at QB/RB/WR/TE had positive value over replacement."
        print(error)
        update_failure_status(started_at, error)
        return 1

    combined = pd.concat(all_scarce_values, ignore_index=True)
    value_sum = float(combined["scarce_adjusted_value"].sum())
    scale_factor = total_pool / value_sum if value_sum > 0 else 0.0

    for _, row in combined.iterrows():
        raw_eav = row["scarce_adjusted_value"] * scale_factor
        eav_by_player_id[row["player_id"]] = max(round(raw_eav), minimum_bid)

    def apply_eav(frame: pd.DataFrame) -> pd.DataFrame:
        updated = frame.copy()
        updated["estimated_auction_value"] = updated["player_id"].map(
            lambda pid: (
                str(int(eav_by_player_id[pid])) if pid in eav_by_player_id else ""
            )
        )
        return updated

    updated_all_players = apply_eav(all_players.drop(
        columns=["our_score_numeric", "ecr_position_numeric"]
    ))
    fart_rankings = pd.read_csv(FART_RANKINGS_PATH, dtype=str).fillna("")
    updated_fart_rankings = apply_eav(fart_rankings)

    report_lines = [
        "EAV BUILD REPORT",
        "",
        f"Built at: {started_at}",
        f"Total pool (80% of league remaining cap): ${total_pool:,.0f}",
        f"Free agents assigned a value: {len(eav_by_player_id):,}",
        "",
        "PER-POSITION DEMAND / REPLACEMENT / SCARCITY",
    ]
    for position in EAV_POSITIONS:
        report_lines.append(
            f"{position}: demand={demand[position]:.1f} "
            f"replacement_score={replacement[position]:.1f} "
            f"positive_vor_fas={supply_by_position[position]} "
            f"scarcity_multiplier={scarcity_multiplier[position]:.2f}"
        )
    atomic_write_text("\n".join(report_lines), REPORT_PATH)

    atomic_write_csv(updated_all_players, ALL_RANKINGS_PATH)
    atomic_write_csv(updated_fart_rankings, FART_RANKINGS_PATH)

    status = load_status()
    status["derived_outputs"]["eav"] = {
        "last_attempt_at": started_at,
        "last_attempt_status": "success",
        "last_success_at": started_at,
        "last_error": "",
        "methodology": "vor_ecr_scarcity_v1",
        "cap_reserve_fraction": CAP_RESERVE_FRACTION,
        "total_pool": round(total_pool, 2),
        "players_valued": len(eav_by_player_id),
        "position_demand": {k: round(v, 2) for k, v in demand.items()},
        "position_replacement_score": {
            k: round(v, 2) for k, v in replacement.items()
        },
        "position_scarcity_multiplier": {
            k: round(v, 3) for k, v in scarcity_multiplier.items()
        },
    }
    atomic_write_json(status, STATUS_PATH)

    print(f"Total pool: ${total_pool:,.0f}")
    print(f"Free agents valued: {len(eav_by_player_id):,}")
    print(f"Report: {REPORT_PATH}")
    print("EAV build passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
