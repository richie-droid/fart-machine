"""Estimate free-agent auction value (EAV) from current-season data only.

Historical draft salaries are not usable for this: the league raised its
salary cap a few years ago and adjusted every contract upward, so dollar
figures from different seasons are not comparable. This model instead
predicts what a free agent would fetch in the *upcoming* auction using only
data already in the canonical pipeline: Our Score, Dynasty ECR, and current
rostered salaries.

Methodology (v6, composite-rank decay reverse-engineered from manual
calibration, see FART_PROJECT.md "Estimated Auction Value" for the full
revision history including five rejected top-down formulas):

Five earlier attempts (VOR scaling, percentile interpolation, starter-salary
scaling, and two rank-tier variants) were all rejected by the user for
various reasons -- see FART_PROJECT.md for the postmortems. The last of
those, fixed rank-band tiers, got the comparison pool right (free agents
ranked against other free agents, not diluted by already-rostered stars)
but was rejected because every player within a tier shared one flat price.

Rather than propose a sixth top-down formula, the user hand-filled
`01_input/EAV_Manual_Calibration.xlsx` (top-24 rostered-by-salary and
top-24 free-agents-by-Our-Score per position) with their own judgment
calls, and this model reverse-engineers the pattern in those numbers:

1. **Two rankings, not one.** Ranking free agents by Our Score alone gets
   pairs backwards -- e.g. the user priced Christian Watson (Our Score
   171.9) above Mike Evans (187) because Watson's Dynasty ECR (75.65) beats
   Evans's (104.4, an aging/declining asset). Justin Herbert ($45) far
   outpriced Malik Willis ($20) despite nearly identical Our Scores, because
   Willis's terrible ECR (110.8) reads as an unsustainable backup spike
   rather than a real season. So each free agent gets a COMPOSITE RANK:
   `0.78 * (Our Score rank) + 0.22 * (Dynasty ECR rank)`, both computed
   within the free-agent pool only (matching the same "compare to what's
   actually on the board" insight the tier approach got right). Missing
   ECR sorts to the worst rank in the pool -- absence of a long-term
   projection is itself bearish signal, not neutral.
2. **A ceiling anchored to the real market**, not an abstract cap: the
   average of the top 3 CURRENT ROSTERED salaries at that position. The
   user's own numbers price the best available free agent close to, but
   below, what the actual top of the rostered market pays (e.g. Lamar
   Jackson at $60 against Josh Allen $67 / Patrick Mahomes $59).
3. **Continuous exponential decay** from that ceiling based on composite
   rank, `EAV = ceiling * exp(-b * (composite_rank - best_composite_rank))`,
   replacing the flat per-tier price with real within-tier differentiation
   -- the specific thing rejected in the fifth attempt. The decay rate `b`
   was fit against the manual numbers separately per position (QB 0.253,
   RB 0.195, WR 0.178; TE has no calibration data yet and uses the mean of
   the other three, 0.209, as a placeholder pending a TE calibration tab).
   Fit quality against the manual numbers: R^2 = 0.91 (QB), 0.97 (RB),
   0.89 (WR).
4. **Round to realistic auction increments** rather than raw cents: nearest
   whole dollar under $10, nearest $5 at or above $10. Every manually
   assigned value at or above $10 in the calibration file was an exact
   multiple of 5; this reproduces that without hard-coding tier buckets.

K and DST are excluded, matching the same reasoning used in League
Analysis: kicker scoring is explicitly provisional, and neither position
functions as a scarce dynasty asset in the way QB/RB/WR/TE do.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

import league_paths

PROJECT_ROOT = league_paths.PROJECT_ROOT
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

EAV_POSITIONS = ("QB", "RB", "WR", "TE")

# Weight on Our-Score rank vs. Dynasty ECR rank in the composite rank,
# fit against 01_input/EAV_Manual_Calibration.xlsx (shared across
# positions -- individually fit weights per position clustered at
# 0.75-0.80, so one shared constant avoids overfitting the ~16-18 usable
# calibration rows per position).
COMPOSITE_RANK_OS_WEIGHT = 0.78

# Redraft leagues get no Dynasty ECR weight at all. The 0.22 above buys a
# long-term-value correction -- it is what prices an aging Mike Evans below
# a younger Christian Watson at similar Our Scores. In a league you re-draft
# every year that correction is backwards: you are buying this season only,
# and the aging veteran is worth exactly his projection.
REDRAFT_COMPOSITE_RANK_OS_WEIGHT = 1.0

# Exponential decay rate per position, fit against the same calibration
# file with the weight above held fixed. TE has no calibration tab yet;
# it uses the mean of QB/RB/WR as a placeholder.
DECAY_RATE: dict[str, float] = {
    "QB": 0.253,
    "RB": 0.195,
    "WR": 0.178,
    "TE": 0.209,
}

# How many top rostered salaries to average for the position's price
# ceiling. The best available free agent should land close to, but below,
# the real top of the rostered market -- not be capped by a single
# possibly-outlier top salary.
CEILING_ROSTERED_COUNT = 3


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


def update_failure_status(attempted_at: str, error: str, league_id: str) -> None:
    status = load_status()
    league_outputs = status["derived_outputs"].setdefault(league_id, {})
    prior = league_outputs.get("eav", {})
    prior.update(
        {
            "last_attempt_at": attempted_at,
            "last_attempt_status": "failed",
            "last_error": error,
            "last_success_at": prior.get("last_success_at", ""),
        }
    )
    league_outputs["eav"] = prior
    atomic_write_json(status, STATUS_PATH)


def draft_history_path(league_id: str) -> Path:
    """Past draft results for one league.

    Lives under 00_admin/ rather than 01_input/ on purpose: 01_input is
    gitignored as local user data, so a file there never reaches the hosted
    deploy and tier pricing would fail on Railway while working locally.
    This is committed reference data the pricing model can't run without.
    """
    return (
        league_paths.ADMIN_DIR
        / "draft_history"
        / league_id
        / "draft_results.csv"
    )


def historical_tier_prices(
    history: pd.DataFrame,
    tiers: list[dict[str, Any]],
) -> tuple[dict[int, float], float, dict[str, Any]]:
    """What each cost tier actually went for, averaged across seasons.

    Within a season every pick is ranked by what it cost, then bucketed into
    the configured rank bands (tier 1 = the five most expensive players,
    and so on). The tier's price is the mean cost inside that band.

    Seasons are averaged equally rather than pooled: scoring rules have
    drifted across these years, so a dollar figure is only meaningful
    relative to the other 191 picks in its own draft. Pooling would let a
    season with more expensive picks dominate; averaging the per-season tier
    means keeps each draft one vote.

    Also returns a tail price -- the mean cost of everything ranked past the
    last band -- so free agents outside the top tiers get a real replacement
    price instead of falling off a cliff.
    """
    per_season_tier_means: dict[int, list[float]] = {
        int(tier["tier"]): [] for tier in tiers
    }
    per_season_tail_means: list[float] = []
    last_rank = max(int(tier["to_rank"]) for tier in tiers)
    season_detail: dict[str, Any] = {}

    for season, group in history.groupby("season"):
        ranked = group.sort_values("amount", ascending=False).reset_index(drop=True)
        ranked["cost_rank"] = ranked.index + 1
        detail: dict[str, Any] = {}
        for tier in tiers:
            tier_id = int(tier["tier"])
            band = ranked[
                ranked["cost_rank"].between(
                    int(tier["from_rank"]), int(tier["to_rank"])
                )
            ]
            if band.empty:
                continue
            mean_cost = float(band["amount"].mean())
            per_season_tier_means[tier_id].append(mean_cost)
            detail[f"tier_{tier_id}"] = round(mean_cost, 2)
        tail = ranked[ranked["cost_rank"].gt(last_rank)]
        if not tail.empty:
            tail_mean = float(tail["amount"].mean())
            per_season_tail_means.append(tail_mean)
            detail["tail"] = round(tail_mean, 2)
        detail["picks"] = int(len(ranked))
        season_detail[str(season)] = detail

    tier_prices = {
        tier_id: float(pd.Series(values).mean())
        for tier_id, values in per_season_tier_means.items()
        if values
    }
    tail_price = (
        float(pd.Series(per_season_tail_means).mean())
        if per_season_tail_means
        else 1.0
    )
    return tier_prices, tail_price, season_detail


def tier_for_rank(rank: int, tiers: list[dict[str, Any]]) -> int | None:
    for tier in tiers:
        if int(tier["from_rank"]) <= rank <= int(tier["to_rank"]):
            return int(tier["tier"])
    return None


def round_to_auction_increment(value: float) -> float:
    """Round to a whole dollar under $10, or the nearest $5 at/above $10.

    Matches the manual calibration data: every value the user assigned at
    or above $10 was an exact multiple of 5.
    """
    if value < 10:
        return round(value)
    return round(value / 5) * 5


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build one league's estimated auction values."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def run_tier_pricing(
    league_id: str,
    league_config: dict[str, Any],
    all_players: pd.DataFrame,
    started_at: str,
    all_rankings_path: Path,
    fart_rankings_path: Path,
    report_path: Path,
) -> int:
    """Price free agents from what each cost tier went for historically.

    The composite-decay model above prices against *current rostered
    salaries*, which a redraft league doesn't have -- before the auction
    nobody is rostered, so there is no market to anchor to. What this
    league does have is three years of its own draft results, so the anchor
    becomes historical: rank this year's free agents by Our Score, bucket
    them into the same rank tiers, and charge what that tier has actually
    cost.

    Scoring rules drifted across those seasons, so the dollar amounts are
    only compared within their own draft -- see historical_tier_prices().
    """
    tiers = list(league_config["auction"]["cost_tiers"])
    minimum_bid = float(league_config["auction"]["minimum_bid"])
    history_path = draft_history_path(league_id)
    if not history_path.exists():
        error = f"Tier pricing needs draft history at {history_path}"
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    history = pd.read_csv(history_path)
    history["amount"] = pd.to_numeric(history["amount"], errors="coerce")
    history = history.dropna(subset=["amount"])
    if history.empty:
        error = f"Draft history has no usable amounts: {history_path}"
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    tier_prices, tail_price, season_detail = historical_tier_prices(history, tiers)
    last_rank = max(int(tier["to_rank"]) for tier in tiers)

    free_agents = all_players[
        all_players["is_free_agent"].str.lower().eq("true")
        & all_players["position"].isin(EAV_POSITIONS)
        & all_players["our_score"].ne("")
    ].copy()
    if free_agents.empty:
        error = "No free agents with Our Score found at QB/RB/WR/TE."
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    free_agents["our_score_numeric"] = pd.to_numeric(
        free_agents["our_score"], errors="coerce"
    ).fillna(0.0)
    free_agents = free_agents.sort_values(
        ["our_score_numeric", "name"], ascending=[False, True]
    ).reset_index(drop=True)
    free_agents["value_rank"] = free_agents.index + 1
    free_agents["tier"] = free_agents["value_rank"].map(
        lambda rank: tier_for_rank(int(rank), tiers)
    )
    free_agents["raw_value"] = free_agents["tier"].map(
        lambda tier: tier_prices.get(tier, tail_price) if tier else tail_price
    )
    free_agents["curve_value"] = (
        free_agents["raw_value"]
        .apply(round_to_auction_increment)
        .clip(lower=minimum_bid)
    )

    eav_by_player_id = {
        row["player_id"]: max(round(row["curve_value"]), minimum_bid)
        for _, row in free_agents.iterrows()
    }

    def apply_eav(frame: pd.DataFrame) -> pd.DataFrame:
        updated = frame.copy()
        updated["estimated_auction_value"] = updated["player_id"].map(
            lambda pid: (
                str(int(eav_by_player_id[pid])) if pid in eav_by_player_id else ""
            )
        )
        return updated

    updated_all_players = apply_eav(all_players)
    fart_rankings = pd.read_csv(fart_rankings_path, dtype=str).fillna("")
    updated_fart_rankings = apply_eav(fart_rankings)

    assigned_total = sum(eav_by_player_id.values())
    seasons = sorted(str(season) for season in history["season"].unique())
    report_lines = [
        "EAV BUILD REPORT (historical cost tiers)",
        "",
        f"Built at: {started_at}",
        f"Draft history: {history_path.name} "
        f"({len(history):,} picks across seasons {', '.join(seasons)})",
        f"Total assigned across all free agents: ${assigned_total:,.0f}",
        f"Free agents valued: {len(eav_by_player_id):,}",
        "",
        "TIER PRICES (mean cost within the rank band, averaged across seasons)",
    ]
    for tier in tiers:
        tier_id = int(tier["tier"])
        price = tier_prices.get(tier_id)
        report_lines.append(
            f"Tier {tier_id} (value ranks {tier['from_rank']}-{tier['to_rank']}): "
            + (f"${price:.2f}" if price is not None else "no history")
        )
    report_lines.append(f"Beyond rank {last_rank}: ${tail_price:.2f}")
    report_lines += ["", "PER-SEASON TIER MEANS"]
    for season in seasons:
        report_lines.append(f"{season}: {season_detail.get(season, {})}")
    report_lines += ["", "TOP 25 BY VALUE RANK"]
    for _, row in free_agents.head(25).iterrows():
        report_lines.append(
            f"  {int(row['value_rank']):>3}  {row['name']:<26} {row['position']:<3} "
            f"Our Score {row['our_score_numeric']:>7.1f}  "
            f"tier {row['tier']}  ${row['curve_value']:.0f}"
        )
    atomic_write_text("\n".join(report_lines), report_path)

    atomic_write_csv(updated_all_players, all_rankings_path)
    atomic_write_csv(updated_fart_rankings, fart_rankings_path)

    status = load_status()
    status["derived_outputs"].setdefault(league_id, {})["eav"] = {
        "last_attempt_at": started_at,
        "last_attempt_status": "success",
        "last_success_at": started_at,
        "last_error": "",
        "methodology": "historical_cost_tiers",
        "draft_history_seasons": seasons,
        "draft_history_picks": int(len(history)),
        "tier_prices": {
            str(tier_id): round(price, 2)
            for tier_id, price in sorted(tier_prices.items())
        },
        "tail_price": round(tail_price, 2),
        "per_season_tier_means": season_detail,
        "assigned_total": round(assigned_total, 2),
        "players_valued": len(eav_by_player_id),
    }
    atomic_write_json(status, STATUS_PATH)

    print(f"Assigned total: ${assigned_total:,.0f}")
    print(f"Free agents valued: {len(eav_by_player_id):,}")
    print(f"Report: {report_path}")
    print("EAV build passed (historical cost tiers).")
    return 0


def main() -> int:
    started_at = datetime.now().isoformat(timespec="seconds")
    args = parse_args()
    league_id = args.league
    league_config_path = league_paths.league_config_path(league_id)
    ALL_RANKINGS_PATH = league_paths.league_db_path(
        league_id, "all_player_rankings.csv"
    )
    FART_RANKINGS_PATH = league_paths.league_db_path(league_id, "fart_rankings.csv")
    ROSTER_PATH = league_paths.league_db_path(league_id, "roster.csv")
    REPORT_PATH = league_paths.league_log_path(league_id, "eav_build.txt")

    # The composite-decay model needs a roster to read salaries off; tier
    # pricing doesn't, so its required-file set is checked separately below.
    required_paths = [league_config_path, ALL_RANKINGS_PATH, FART_RANKINGS_PATH]
    league_config = (
        league_paths.load_league_config(league_id)
        if league_config_path.exists()
        else {}
    )
    uses_tier_pricing = (
        str(league_config.get("auction", {}).get("pricing_model", ""))
        == "historical_cost_tiers"
    )
    if not uses_tier_pricing:
        required_paths.append(ROSTER_PATH)

    missing_paths = [path for path in required_paths if not path.exists()]
    if missing_paths:
        error = "EAV build is missing required files: " + ", ".join(
            str(path) for path in missing_paths
        )
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    if uses_tier_pricing:
        return run_tier_pricing(
            league_id,
            league_config,
            pd.read_csv(ALL_RANKINGS_PATH, dtype=str).fillna(""),
            started_at,
            ALL_RANKINGS_PATH,
            FART_RANKINGS_PATH,
            REPORT_PATH,
        )

    minimum_bid = float(league_config["auction"]["minimum_bid"])
    is_redraft = str(league_config.get("league_type", "")) == "redraft"
    composite_rank_os_weight = (
        REDRAFT_COMPOSITE_RANK_OS_WEIGHT
        if is_redraft
        else COMPOSITE_RANK_OS_WEIGHT
    )
    all_players = pd.read_csv(ALL_RANKINGS_PATH, dtype=str).fillna("")
    roster = pd.read_csv(ROSTER_PATH, dtype=str).fillna("")

    roster["salary_numeric"] = pd.to_numeric(roster["real_salary"], errors="coerce")
    all_players["our_score_numeric"] = pd.to_numeric(
        all_players["our_score"], errors="coerce"
    ).fillna(0.0)
    all_players["dynasty_ecr_numeric"] = pd.to_numeric(
        all_players["dynasty_ecr"], errors="coerce"
    )
    is_free_agent = all_players["is_free_agent"].str.lower().eq("true")

    salary_by_player_id = (
        roster.dropna(subset=["salary_numeric"])
        .drop_duplicates(subset=["player_id"])
        .set_index("player_id")["salary_numeric"]
    )

    eav_by_player_id: dict[str, float] = {}
    position_stats: dict[str, dict[str, Any]] = {}
    all_values: list[pd.DataFrame] = []

    for position in EAV_POSITIONS:
        position_pool = all_players[all_players["position"].eq(position)].copy()
        if position_pool.empty:
            position_stats[position] = {}
            continue

        # Ceiling: average of the top CEILING_ROSTERED_COUNT current
        # rostered salaries at this position. This anchors the best
        # available free agent close to, but below, the real top of the
        # rostered market -- matching the manual calibration data (e.g.
        # Lamar Jackson priced at $60 against Josh Allen $67 / Patrick
        # Mahomes $59).
        rostered_mask = ~is_free_agent.loc[position_pool.index]
        rostered = position_pool[rostered_mask].copy()
        rostered["salary_numeric"] = rostered["player_id"].map(salary_by_player_id)
        rostered = rostered.dropna(subset=["salary_numeric"])
        top_rostered_salaries = rostered["salary_numeric"].sort_values(
            ascending=False
        ).head(CEILING_ROSTERED_COUNT)
        ceiling = (
            float(top_rostered_salaries.mean())
            if not top_rostered_salaries.empty
            else minimum_bid
        )
        highest_rostered_salary = (
            float(rostered["salary_numeric"].max()) if not rostered.empty else 0.0
        )

        # Free agents are ranked against OTHER FREE AGENTS ONLY, not the
        # full rostered+FA pool -- the best player still on the board is
        # priced like a top acquisition, not diluted by comparison to
        # already-rostered stars nobody can actually bid on.
        free_agents = position_pool[is_free_agent.loc[position_pool.index]].copy()
        if free_agents.empty:
            position_stats[position] = {
                "rostered_count": len(rostered),
                "highest_rostered_salary": highest_rostered_salary,
                "ceiling": ceiling,
                "decay_rate": DECAY_RATE[position],
                "free_agent_count": 0,
            }
            continue

        free_agents["os_rank"] = free_agents["our_score_numeric"].rank(
            ascending=False, method="first"
        )
        # Missing Dynasty ECR sorts to the worst rank in the pool -- no
        # long-term projection is bearish signal, not neutral.
        ecr_known = free_agents["dynasty_ecr_numeric"].notna()
        free_agents.loc[ecr_known, "ecr_rank"] = free_agents.loc[
            ecr_known, "dynasty_ecr_numeric"
        ].rank(ascending=True, method="first")
        worst_ecr_rank = float(ecr_known.sum()) + 1.0
        free_agents["ecr_rank"] = free_agents["ecr_rank"].fillna(worst_ecr_rank)

        free_agents["composite_rank"] = (
            composite_rank_os_weight * free_agents["os_rank"]
            + (1 - composite_rank_os_weight) * free_agents["ecr_rank"]
        )
        best_composite_rank = float(free_agents["composite_rank"].min())

        decay_rate = DECAY_RATE[position]
        free_agents["raw_value"] = ceiling * np.exp(
            -decay_rate * (free_agents["composite_rank"] - best_composite_rank)
        )
        free_agents["curve_value"] = free_agents["raw_value"].apply(
            round_to_auction_increment
        )
        free_agents["curve_value"] = free_agents["curve_value"].clip(
            lower=minimum_bid
        )

        position_stats[position] = {
            "rostered_count": len(rostered),
            "highest_rostered_salary": highest_rostered_salary,
            "ceiling": round(ceiling, 2),
            "decay_rate": decay_rate,
            "free_agent_count": len(free_agents),
            "top_values": [
                {
                    "player_id": row["player_id"],
                    "composite_rank": round(row["composite_rank"], 2),
                    "value": row["curve_value"],
                }
                for _, row in free_agents.sort_values(
                    "composite_rank"
                ).head(5).iterrows()
            ],
        }
        all_values.append(free_agents[["player_id", "position", "curve_value"]])

    if not all_values:
        error = "No free agents found at QB/RB/WR/TE."
        print(error)
        update_failure_status(started_at, error, league_id)
        return 1

    combined = pd.concat(all_values, ignore_index=True)

    for _, row in combined.iterrows():
        eav_by_player_id[row["player_id"]] = max(
            round(row["curve_value"]), minimum_bid
        )

    def apply_eav(frame: pd.DataFrame) -> pd.DataFrame:
        updated = frame.copy()
        updated["estimated_auction_value"] = updated["player_id"].map(
            lambda pid: (
                str(int(eav_by_player_id[pid])) if pid in eav_by_player_id else ""
            )
        )
        return updated

    updated_all_players = apply_eav(
        all_players.drop(columns=["our_score_numeric", "dynasty_ecr_numeric"])
    )
    fart_rankings = pd.read_csv(FART_RANKINGS_PATH, dtype=str).fillna("")
    updated_fart_rankings = apply_eav(fart_rankings)

    assigned_total = sum(eav_by_player_id.values())
    report_lines = [
        "EAV BUILD REPORT (v6: composite-rank exponential decay, "
        "calibrated to manual judgment)",
        "",
        f"Built at: {started_at}",
        f"Total assigned across all free agents: ${assigned_total:,.0f}",
        f"Free agents valued: {len(eav_by_player_id):,}",
        f"Composite rank weight (Our Score / Dynasty ECR): "
        f"{composite_rank_os_weight:.2f} / {1 - composite_rank_os_weight:.2f}"
        + (" (redraft: no dynasty weight)" if is_redraft else ""),
        "",
        "PER-POSITION SUMMARY",
    ]
    for position in EAV_POSITIONS:
        stats = position_stats.get(position, {})
        if not stats:
            report_lines.append(f"{position}: no players")
            continue
        report_lines.append(
            f"{position}: highest_rostered_salary=${stats['highest_rostered_salary']:.0f} "
            f"ceiling=${stats.get('ceiling', 0):.0f} "
            f"decay_rate={stats.get('decay_rate', 0):.3f} "
            f"free_agents={stats['free_agent_count']}"
        )
        for entry in stats.get("top_values", []):
            report_lines.append(
                f"  {entry['player_id']}: composite_rank={entry['composite_rank']} "
                f"value=${entry['value']:.0f}"
            )
    atomic_write_text("\n".join(report_lines), REPORT_PATH)

    atomic_write_csv(updated_all_players, ALL_RANKINGS_PATH)
    atomic_write_csv(updated_fart_rankings, FART_RANKINGS_PATH)

    status = load_status()
    status["derived_outputs"].setdefault(league_id, {})["eav"] = {
        "last_attempt_at": started_at,
        "last_attempt_status": "success",
        "last_success_at": started_at,
        "last_error": "",
        "methodology": "composite_rank_decay_v6",
        "composite_rank_os_weight": composite_rank_os_weight,
        "decay_rate": DECAY_RATE,
        "assigned_total": round(assigned_total, 2),
        "players_valued": len(eav_by_player_id),
        "position_stats": position_stats,
    }
    atomic_write_json(status, STATUS_PATH)

    print(f"Assigned total: ${assigned_total:,.0f}")
    print(f"Free agents valued: {len(eav_by_player_id):,}")
    print(f"Report: {REPORT_PATH}")
    print("EAV build passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
