"""Pure scoring-detail helpers used by the FART dashboard and validation tests."""

from __future__ import annotations

from typing import Any

import pandas as pd


def numeric(value: Any) -> float:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return 0.0
    return float(value)


def compact_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def multiply_rule(multiplier: float, unit: str) -> str:
    return f"{compact_number(multiplier)} pts / {unit}"


def divide_rule(divisor: float, unit: str) -> str:
    return f"1 pt / {compact_number(divisor)} {unit}"


def component_specs(
    position: str,
    league_config: dict[str, Any],
    fart_config: dict[str, Any],
) -> list[dict[str, Any]]:
    scoring = league_config["scoring"]
    if position in {"QB", "RB", "WR", "TE"}:
        completions_per_point = numeric(
            scoring["passing"].get("completions_per_point")
        )
        points_per_rush_attempt = numeric(scoring["rushing"].get("attempt"))
        specs: list[dict[str, Any]] = [
            {
                "label": "Passing yards",
                "input": "pass_yd",
                "points": "points_pass_yards",
                "multiplier": 1 / numeric(scoring["passing"]["yards_per_point"]),
                "rule": divide_rule(scoring["passing"]["yards_per_point"], "yards"),
            },
            {
                "label": "Passing touchdowns",
                "input": "pass_td",
                "points": "points_pass_touchdowns",
                "multiplier": numeric(scoring["passing"]["touchdown"]),
                "rule": multiply_rule(scoring["passing"]["touchdown"], "TD"),
            },
            {
                "label": "Interceptions thrown",
                "input": "pass_int",
                "points": "points_interceptions",
                "multiplier": numeric(scoring["passing"]["interception"]),
                "rule": multiply_rule(scoring["passing"]["interception"], "INT"),
            },
            {
                "label": "Completions",
                "input": "pass_cmp",
                "points": "points_completions",
                "multiplier": (
                    1 / completions_per_point
                    if completions_per_point > 0
                    else 0
                ),
                "rule": (
                    divide_rule(completions_per_point, "completions")
                    if completions_per_point > 0
                    else "No completion points"
                ),
            },
            {
                "label": "Rushing yards",
                "input": "rush_yd",
                "points": "points_rush_yards",
                "multiplier": 1 / numeric(scoring["rushing"]["yards_per_point"]),
                "rule": divide_rule(scoring["rushing"]["yards_per_point"], "yards"),
            },
            {
                "label": "Rushing touchdowns",
                "input": "rush_td",
                "points": "points_rush_touchdowns",
                "multiplier": numeric(scoring["rushing"]["touchdown"]),
                "rule": multiply_rule(scoring["rushing"]["touchdown"], "TD"),
            },
            {
                "label": "Receptions",
                "input": "rec",
                "points": "points_receptions",
                "multiplier": numeric(scoring["receiving"]["reception"]),
                "rule": multiply_rule(scoring["receiving"]["reception"], "reception"),
            },
            {
                "label": "Receiving yards",
                "input": "rec_yd",
                "points": "points_receiving_yards",
                "multiplier": 1 / numeric(scoring["receiving"]["yards_per_point"]),
                "rule": divide_rule(scoring["receiving"]["yards_per_point"], "yards"),
            },
            {
                "label": "Receiving touchdowns",
                "input": "rec_td",
                "points": "points_receiving_touchdowns",
                "multiplier": numeric(scoring["receiving"]["touchdown"]),
                "rule": multiply_rule(scoring["receiving"]["touchdown"], "TD"),
            },
            {
                "label": "Fumbles lost",
                "input": "fum_lost",
                "points": "points_fumbles_lost",
                "multiplier": numeric(scoring["misc"]["fumble_lost"]),
                "rule": multiply_rule(scoring["misc"]["fumble_lost"], "fumble"),
            },
        ]
        # Only a handful of leagues award points per carry (The Brethren pays
        # 0.5). Showing a 0-point row everywhere else is noise, but omitting a
        # scored component would break build_scoring_detail's math check.
        if points_per_rush_attempt != 0:
            rush_yards_index = next(
                index
                for index, spec in enumerate(specs)
                if spec["input"] == "rush_yd"
            )
            specs.insert(
                rush_yards_index + 1,
                {
                    "label": "Rushing attempts",
                    "input": "rush_att",
                    "points": "points_rush_attempts",
                    "multiplier": points_per_rush_attempt,
                    "rule": multiply_rule(points_per_rush_attempt, "attempt"),
                },
            )
        return specs

    if position == "K":
        approximation = fart_config["our_score"]["rk_initial_approximations"]
        return [
            {
                "label": "Available field goals made",
                "input": "field_goals_made_available",
                "points": "points_field_goals",
                "multiplier": numeric(
                    approximation["field_goal_points_per_make"]
                ),
                "rule": (
                    f"{compact_number(numeric(approximation['field_goal_points_per_make']))} "
                    "pts / available make (approx.)"
                ),
            },
            {
                "label": "Extra points made",
                "input": "xpm",
                "points": "points_extra_points",
                "multiplier": numeric(scoring["kicking"]["extra_point_made"]),
                "rule": multiply_rule(
                    scoring["kicking"]["extra_point_made"],
                    "XP",
                ),
            },
        ]

    if position == "DST":
        # Mirrors defensive_touchdown_points() in
        # 02_system/scripts/sleeper_projection_core.py -- the two must agree
        # or build_scoring_detail's math check fails. See that function for
        # why the default is 8 rather than the league's own DST TD value.
        configured_defensive_touchdown = scoring["dst"].get(
            "projected_defensive_touchdown_points"
        )
        defensive_touchdown = (
            8.0
            if configured_defensive_touchdown is None
            else numeric(configured_defensive_touchdown)
        )
        return [
            {
                "label": "Sacks",
                "input": "sack",
                "points": "points_sacks",
                "multiplier": numeric(scoring["dst"]["sack"]),
                "rule": multiply_rule(scoring["dst"]["sack"], "sack"),
            },
            {
                "label": "Defensive interceptions",
                "input": "int",
                "points": "points_defensive_interceptions",
                "multiplier": numeric(scoring["dst"]["interception"]),
                "rule": multiply_rule(scoring["dst"]["interception"], "INT"),
            },
            {
                "label": "Fumble recoveries",
                "input": "fum_rec",
                "points": "points_fumble_recoveries",
                "multiplier": numeric(scoring["dst"]["fumble_recovery"]),
                "rule": multiply_rule(
                    scoring["dst"]["fumble_recovery"],
                    "recovery",
                ),
            },
            {
                "label": "Blocked kicks",
                "input": "blk_kick",
                "points": "points_blocked_kicks",
                "multiplier": numeric(scoring["dst"]["blocked_kick"]),
                "rule": multiply_rule(
                    scoring["dst"]["blocked_kick"],
                    "block",
                ),
            },
            {
                "label": "Available defensive/return TDs",
                "input": "defensive_touchdowns_available",
                "points": "points_defensive_touchdowns",
                "multiplier": defensive_touchdown,
                "rule": multiply_rule(defensive_touchdown, "TD"),
            },
        ]

    return []


def position_limitations(position: str) -> list[str]:
    if position in {"QB", "RB", "WR", "TE"}:
        return [
            "Passing, rushing, and receiving yardage bonuses are excluded.",
            "Two-point conversions are excluded.",
            "Individual kick and punt return production is excluded.",
        ]
    if position == "K":
        return [
            "Field-goal distance is unavailable, so every available projected make receives 3 points.",
            "Sleeper does not expose complete short-field-goal makes; kicker Our Score is provisional.",
        ]
    if position == "DST":
        return [
            "DST points-allowed bands are excluded.",
            "Return yardage and source events without supported projections are excluded.",
            "Defensive touchdown scoring uses the touchdown categories available in the Sleeper projection.",
        ]
    return []


def build_scoring_detail(
    row: pd.Series,
    league_config: dict[str, Any],
    fart_config: dict[str, Any],
) -> dict[str, Any]:
    position = str(row["position"])
    components = []
    for spec in component_specs(position, league_config, fart_config):
        projection = numeric(row.get(spec["input"]))
        canonical_points = numeric(row.get(spec["points"]))
        expected_points = projection * numeric(spec["multiplier"])
        components.append(
            {
                "Component": spec["label"],
                "Sleeper Projection": projection,
                "League Rule": spec["rule"],
                "Calculation": (
                    f"{compact_number(projection)} × "
                    f"{compact_number(numeric(spec['multiplier']))}"
                ),
                "Points": canonical_points,
                "component_matches": abs(canonical_points - expected_points) < 1e-7,
            }
        )

    our_score = numeric(row.get("our_score"))
    component_total = round(sum(item["Points"] for item in components), 2)
    return {
        "player_id": str(row.get("player_id", row.get("registry_player_id", ""))),
        "player_name": str(row.get("player_name", "")),
        "position": position,
        "team": str(row.get("team", "")),
        "our_score": our_score,
        "source_points_half_ppr": numeric(row.get("source_points_half_ppr")),
        "score_complete": str(row.get("score_complete", "")).strip().lower()
        == "true",
        "score_warning": str(row.get("score_warning", "")).strip(),
        "source_updated_at": str(row.get("source_updated_at", "")).strip(),
        "components": components,
        "component_total": component_total,
        "math_matches": (
            abs(component_total - our_score) < 0.011
            and all(item["component_matches"] for item in components)
        ),
        "limitations": position_limitations(position),
    }
