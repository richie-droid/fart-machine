"""Estimate free-agent auction value (EAV) from current-season data only.

Historical draft salaries are not usable for this: the league raised its
salary cap a few years ago and adjusted every contract upward, so dollar
figures from different seasons are not comparable. This model instead
predicts what a free agent would fetch in the *upcoming* auction using only
data already in the canonical pipeline: Our Score and current rostered
salaries.

Methodology (v5, tiered against the available pool, see FART_PROJECT.md
"Estimated Auction Value" for the user-approved design and its revision
history):

Earlier versions ranked free agents against the FULL combined pool
(rostered + free agent) to decide their price tier. That produced a subtle
but important error: at auction time, the market doesn't compare an
available player to already-rostered stars nobody can actually bid on --
it compares him to the OTHER PLAYERS STILL ON THE BOARD. The best running
back still available gets bid up like a premium acquisition specifically
*because* he's the best thing left, even if he'd project as a clear
second-tier back in a fully-rostered league-wide ranking. Every rostered
player's salary was also set at the start of a season under this same
"best of what's available" logic, so comparing free agents only to the
current top of the *rostered* market -- not to a projection-based
ranking against players who were never actually available to them -- is
the more faithful comparison.

Tiers are built from two *different* rankings as a result:

1. Pricing tiers come from ROSTERED players ranked by actual SALARY, not
   Our Score. Rank bands are fixed per position (see TIER_BOUNDARIES):
   QB 1-4 / 5-10 / 11-16; RB and WR 1-4 / 5-12 / 13-20 / 21+; TE 1-3 / 4-6 /
   7-16. Each tier's price is the average real salary of rostered players
   whose salary rank falls in that band. Ranking by salary rather than
   quality is what makes this work: a rookie-scale contract is cheap by
   fixed league rule regardless of how good the player is, so it
   automatically sorts into a low salary tier on its own -- no need to
   detect or filter rookie contracts explicitly. A real veteran-market
   contract (even a since-declined one) sorts into whatever tier its
   dollar amount actually earns, which is exactly the market signal we
   want.
2. Eligibility tiers come from ranking FREE AGENTS AGAINST EACH OTHER ONLY
   by Our Score, using the same rank bands. The best available player at a
   position is Tier 1 by definition, regardless of how he'd compare to
   already-rostered players -- exactly matching how "best of what's left"
   pricing actually works.
3. Every free agent is priced at the SALARY tier matching their OWN
   free-agent-pool rank. Players within a tier share a price by design --
   that's the point of a tier -- while the tiers themselves still preserve
   real differentiation across quality bands, and anyone below the lowest
   defined tier sits at the league minimum bid.

One safety bound still applies on top: no free agent's value may exceed
115% of the highest current *rostered* salary at that position.

An earlier version of this model additionally scaled every value down so
the league-wide total never exceeded 80% of teams' total remaining cap
space. That was dropped: tier prices are already anchored to real,
per-position salary data, and a global pool ceiling ended up compressing
well-grounded top-tier prices (e.g. the best available free agent QB)
purely because the *sum* across all 569 valued free agents at every
position happened to run high -- an artifact of valuing the whole pool
down to $1, not a sign any individual price was wrong.

K and DST are excluded, matching the same reasoning used in League
Analysis: kicker scoring is explicitly provisional, and neither position
functions as a scarce dynasty asset in the way QB/RB/WR/TE do.
"""

from __future__ import annotations

import json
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
ROSTER_PATH = DATABASE_DIR / "rk_dynasty_roster.csv"
STATUS_PATH = DATABASE_DIR / "source_status.json"
REPORT_PATH = LOG_DIR / "eav_build.txt"

EAV_POSITIONS = ("QB", "RB", "WR", "TE")
ROSTERED_SALARY_CAP_MULTIPLIER = 1.15

# (start_rank, end_rank) inclusive; end_rank=None means open-ended.
TIER_BOUNDARIES: dict[str, list[tuple[int, int | None]]] = {
    "QB": [(1, 4), (5, 10), (11, 16)],
    "RB": [(1, 4), (5, 12), (13, 20), (21, None)],
    "WR": [(1, 4), (5, 12), (13, 20), (21, None)],
    "TE": [(1, 3), (4, 6), (7, 16)],
}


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


def assign_tier(rank: float, position: str) -> int | None:
    """Return the 0-based tier index for a given Our-Score rank at this
    position, or None if the rank falls below every defined tier."""
    for index, (start, end) in enumerate(TIER_BOUNDARIES[position]):
        if rank >= start and (end is None or rank <= end):
            return index
    return None


def main() -> int:
    started_at = datetime.now().isoformat(timespec="seconds")

    required_paths = [
        LEAGUE_CONFIG_PATH,
        ALL_RANKINGS_PATH,
        FART_RANKINGS_PATH,
        ROSTER_PATH,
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
    roster = pd.read_csv(ROSTER_PATH, dtype=str).fillna("")

    roster["salary_numeric"] = pd.to_numeric(roster["real_salary"], errors="coerce")
    all_players["our_score_numeric"] = pd.to_numeric(
        all_players["our_score"], errors="coerce"
    ).fillna(0.0)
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

        # Salary tier (for pricing): ranked by actual salary among rostered
        # players only -- this decides what each tier is actually worth.
        # Ranking rostered players by salary rather than quality means
        # rookie-scale contracts (cheap by league rule, not by market
        # judgment) naturally sort into low salary tiers on their own,
        # instead of contaminating the price of a high quality tier the way
        # they did when tiers were assigned by Our Score for everyone.
        rostered_mask = ~is_free_agent.loc[position_pool.index]
        rostered = position_pool[rostered_mask].copy()
        rostered["salary_numeric"] = rostered["player_id"].map(salary_by_player_id)
        rostered = rostered.dropna(subset=["salary_numeric"])
        highest_rostered_salary = (
            float(rostered["salary_numeric"].max()) if not rostered.empty else 0.0
        )
        position_value_cap = highest_rostered_salary * ROSTERED_SALARY_CAP_MULTIPLIER

        rostered["salary_rank"] = rostered["salary_numeric"].rank(
            ascending=False, method="first"
        )
        rostered["salary_tier"] = rostered["salary_rank"].apply(
            lambda rank: assign_tier(rank, position)
        )

        tier_prices: list[float] = []
        tier_details = []
        previous_price = minimum_bid
        for tier_index, (start, end) in enumerate(TIER_BOUNDARIES[position]):
            tier_rostered = rostered[rostered["salary_tier"].eq(tier_index)]
            if not tier_rostered.empty:
                tier_price = float(tier_rostered["salary_numeric"].mean())
            else:
                tier_price = previous_price
            tier_prices.append(tier_price)
            previous_price = tier_price
            tier_details.append(
                {
                    "tier": tier_index + 1,
                    "ranks": f"{start}-{end if end is not None else '+'}",
                    "rostered_in_tier": len(tier_rostered),
                    "price": round(tier_price, 2),
                }
            )

        # Eligibility tier (for free agents): ranked against OTHER FREE
        # AGENTS only, not the full rostered+FA pool. This is the point --
        # the best available player at a position gets compared to what a
        # top pick actually costs, not diluted by comparing him to already
        # -rostered stars nobody can bid on. "Best still on the board" is
        # priced like a top acquisition, matching how a real auction
        # actually behaves.
        free_agents = position_pool[is_free_agent.loc[position_pool.index]].copy()
        free_agents["fa_rank"] = free_agents["our_score_numeric"].rank(
            ascending=False, method="first"
        )
        free_agents["quality_tier"] = free_agents["fa_rank"].apply(
            lambda rank: assign_tier(rank, position)
        )
        free_agents["curve_value"] = free_agents["quality_tier"].apply(
            lambda tier: tier_prices[int(tier)] if pd.notna(tier) else minimum_bid
        )
        if position_value_cap > 0:
            free_agents["curve_value"] = free_agents["curve_value"].clip(
                upper=position_value_cap
            )
        free_agents["curve_value"] = free_agents["curve_value"].clip(
            lower=minimum_bid
        )

        position_stats[position] = {
            "rostered_count": len(rostered),
            "highest_rostered_salary": highest_rostered_salary,
            "value_cap": position_value_cap,
            "free_agent_count": len(free_agents),
            "tiers": tier_details,
        }
        all_values.append(free_agents[["player_id", "position", "curve_value"]])

    if not all_values:
        error = "No free agents found at QB/RB/WR/TE."
        print(error)
        update_failure_status(started_at, error)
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

    updated_all_players = apply_eav(all_players.drop(columns=["our_score_numeric"]))
    fart_rankings = pd.read_csv(FART_RANKINGS_PATH, dtype=str).fillna("")
    updated_fart_rankings = apply_eav(fart_rankings)

    assigned_total = sum(eav_by_player_id.values())
    report_lines = [
        "EAV BUILD REPORT (v4: tiered rank bands, no pool ceiling)",
        "",
        f"Built at: {started_at}",
        f"Total assigned across all free agents: ${assigned_total:,.0f}",
        f"Free agents valued: {len(eav_by_player_id):,}",
        "",
        "PER-POSITION TIERS",
    ]
    for position in EAV_POSITIONS:
        stats = position_stats.get(position, {})
        if not stats:
            report_lines.append(f"{position}: no players")
            continue
        report_lines.append(
            f"{position}: highest_rostered_salary=${stats['highest_rostered_salary']:.0f} "
            f"value_cap=${stats['value_cap']:.0f} free_agents={stats['free_agent_count']}"
        )
        for tier in stats["tiers"]:
            report_lines.append(
                f"  Tier {tier['tier']} (ranks {tier['ranks']}): "
                f"{tier['rostered_in_tier']} rostered in band, "
                f"price=${tier['price']:.0f}"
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
        "methodology": "tiered_rank_bands_v4_no_pool_ceiling",
        "rostered_salary_cap_multiplier": ROSTERED_SALARY_CAP_MULTIPLIER,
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
