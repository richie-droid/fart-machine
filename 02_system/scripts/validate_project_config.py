from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import league_paths

PROJECT_ROOT = league_paths.PROJECT_ROOT
FART_PATH = league_paths.FART_CONFIG_PATH
SOURCE_PATH = league_paths.SOURCE_CONFIG_PATH
ROSTER_SCHEMA_PATH = league_paths.LEAGUE_TYCOON_SCHEMA_PATH

REQUIRED_LEAGUE_FIELDS = (
    "league_id",
    "league_name",
    "teams",
    "roster",
    "salary_cap",
    "scoring",
    "auction",
)


def load_json(path: Path, errors: list[str]) -> dict[str, Any]:
    if not path.exists():
        errors.append(f"missing config: {path.relative_to(PROJECT_ROOT)}")
        return {}

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"invalid JSON in {path.name}: {exc}")
        return {}

    if not isinstance(payload, dict):
        errors.append(f"{path.name} must contain a JSON object")
        return {}

    return payload


def require(
    condition: bool,
    message: str,
    errors: list[str],
) -> None:
    if not condition:
        errors.append(message)


def validate_rk_regression(
    league: dict[str, Any],
    errors: list[str],
) -> None:
    """Pin the pilot league values that materially affect rankings and EAV."""
    expected_starters = {
        "QB": 1,
        "RB": 2,
        "WR": 2,
        "TE": 1,
        "FLEX": 1,
        "SUPERFLEX": 1,
        "DST": 1,
        "K": 1,
    }
    checks = (
        (league.get("platform") == "League Tycoon", "platform must be League Tycoon"),
        (league.get("teams") == 12, "teams must equal 12"),
        (league.get("salary_cap", {}).get("cap") == 250, "salary cap must equal $250"),
        (league.get("salary_cap", {}).get("minimum_salary") == 1, "minimum salary must equal $1"),
        (league.get("roster", {}).get("bench") == 15, "bench must equal 15"),
        (league.get("roster", {}).get("ir") == 15, "IR slots must equal 15"),
        (league.get("scoring", {}).get("receiving", {}).get("reception") == 0.5, "reception scoring must equal 0.5"),
        (league.get("scoring", {}).get("passing", {}).get("touchdown") == 4, "passing TD must equal 4"),
        (league.get("scoring", {}).get("rushing", {}).get("touchdown") == 8, "rushing TD must equal 8"),
        (league.get("scoring", {}).get("receiving", {}).get("touchdown") == 8, "receiving TD must equal 8"),
        (league.get("contracts", {}).get("maximum_years") == 5, "maximum contract length must equal 5"),
        (league.get("rookie_draft", {}).get("rounds") == 3, "rookie draft must have 3 rounds"),
        (league.get("rookie_draft", {}).get("rookie_pay_scale_start_percent_of_cap") == 4.5, "rookie pay scale must start at 4.5%"),
        (league.get("ir", {}).get("salary_cap_percent") == 30, "IR salary cap percentage must equal 30%"),
        (league.get("roster", {}).get("starters") == expected_starters, "starter configuration does not match RK Dynasty"),
    )
    for passed, message in checks:
        require(passed, f"rk_dynasty regression: {message}", errors)


def main() -> int:
    errors: list[str] = []
    fart = load_json(FART_PATH, errors)
    sources = load_json(SOURCE_PATH, errors)
    roster_schema = load_json(ROSTER_SCHEMA_PATH, errors)

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    league_ids = league_paths.list_league_ids()
    require(
        bool(league_ids),
        "at least one league config must exist under 00_admin/leagues/",
        errors,
    )
    leagues: dict[str, dict[str, Any]] = {}
    for league_id in league_ids:
        league = load_json(league_paths.league_config_path(league_id), errors)
        leagues[league_id] = league
        require(
            league.get("league_id") == league_id,
            f"{league_id}.json league_id must match its filename",
            errors,
        )
        missing_fields = [
            field for field in REQUIRED_LEAGUE_FIELDS if field not in league
        ]
        require(
            not missing_fields,
            f"{league_id} is missing required fields: {', '.join(missing_fields)}",
            errors,
        )
        require(
            league.get("season") == sources.get("season"),
            f"{league_id} and source seasons must match",
            errors,
        )
        if league_id == "rk_dynasty":
            validate_rk_regression(league, errors)

    require(
        fart.get("display_name") == "Free Agent Rankings Table",
        "FART display name is incorrect",
        errors,
    )
    require(
        fart.get("short_name") == "FART",
        "FART short name is incorrect",
        errors,
    )
    require(
        fart.get("include_rookies") is True,
        "FART must include rookies",
        errors,
    )
    require(
        fart.get("estimated_auction_value", {}).get("enabled") is True,
        "EAV must be enabled (v6 shipped 2026-08-02)",
        errors,
    )
    require(
        fart.get("estimated_auction_value", {}).get("show_empty_column") is True,
        "the empty EAV column must remain visible",
        errors,
    )

    our_score = fart.get("our_score", {})
    require(
        our_score.get("definition")
        == "projected_points_under_selected_league_scoring",
        "Our Score definition is incorrect",
        errors,
    )
    for excluded_input in (
        "include_age_adjustment",
        "include_positional_scarcity",
        "include_external_rankings",
        "include_market_data",
    ):
        require(
            our_score.get(excluded_input) is False,
            f"Our Score must set {excluded_input} to false",
            errors,
        )

    approximations = our_score.get("rk_initial_approximations", {})
    require(
        approximations.get("field_goal_points_per_make") == 3,
        "RK FART must award 3 points per projected field goal",
        errors,
    )
    require(
        approximations.get("dst_points_allowed_bands") == "excluded",
        "RK FART must exclude DST points-allowed bands initially",
        errors,
    )

    ranking_rules = fart.get("ranking_rules", {})
    require(
        ranking_rules.get("rank_scope") == "all_players_with_our_score",
        "FART ranks must use all players with Our Score",
        errors,
    )
    require(
        ranking_rules.get("display_pool") == "league_free_agents",
        "FART display pool must contain league free agents",
        errors,
    )
    require(
        ranking_rules.get("tie_method") == "shared_min_rank",
        "FART ties must share the minimum rank",
        errors,
    )
    rank_movement = fart.get("rank_movement", {})
    require(
        rank_movement.get("prior_refresh") is True
        and rank_movement.get("seven_day") is True
        and rank_movement.get("preseason_baseline") is True,
        "all three FART movement windows must be enabled",
        errors,
    )
    require(
        rank_movement.get("offense_basis") == "overall_rank",
        "offensive movement must use Overall Rank",
        errors,
    )
    require(
        rank_movement.get("k_dst_basis") == "position_rank",
        "K/DST movement must use Position Rank",
        errors,
    )
    require(
        rank_movement.get("change_direction")
        == "reference_rank_minus_current_rank",
        "positive FART movement must mean rank improvement",
        errors,
    )
    require(
        rank_movement.get("deduplicate_identical_rank_states") is True,
        "identical FART rank states must be deduplicated",
        errors,
    )

    required_sources = sources.get("required_sources", {})
    sleeper = required_sources.get("sleeper_projections", {})
    dynastyprocess = required_sources.get("dynastyprocess", {})
    boone = required_sources.get("boone", {})
    require(
        sleeper.get("enabled") is True,
        "Sleeper projections must be enabled",
        errors,
    )
    require(
        sleeper.get("cache_required") is True,
        "Sleeper projection updates must require caching",
        errors,
    )
    require(
        sleeper.get("preserve_last_successful_data") is True,
        "Sleeper must preserve the last successful projection data",
        errors,
    )
    require(
        set(sleeper.get("positions", []))
        == {"QB", "RB", "WR", "TE", "K", "DST"},
        "Sleeper must cover every FART position",
        errors,
    )
    require(
        dynastyprocess.get("enabled") is True,
        "DynastyProcess rankings must be enabled",
        errors,
    )
    require(
        dynastyprocess.get("ranking_type") == "dynasty",
        "DynastyProcess rankings must be dynasty",
        errors,
    )
    require(
        dynastyprocess.get("status") == "active",
        "DynastyProcess rankings must be active",
        errors,
    )
    require(
        dynastyprocess.get("cache_required") is True,
        "DynastyProcess updates must require caching",
        errors,
    )
    require(
        dynastyprocess.get("preserve_last_successful_data") is True,
        "DynastyProcess must preserve the last successful rankings",
        errors,
    )
    require(
        set(dynastyprocess.get("positions", []))
        == {"QB", "RB", "WR", "TE"},
        "DynastyProcess must cover QB, RB, WR, and TE",
        errors,
    )
    require(
        dynastyprocess.get("ecr_method") == "mean_1qb_and_2qb",
        "RK Dynasty ECR must average 1QB and 2QB ECR",
        errors,
    )
    require(
        boone.get("enabled") is True,
        "Boone must be enabled",
        errors,
    )
    require(
        boone.get("ranking_type") == "dynasty",
        "Boone rankings must be dynasty",
        errors,
    )
    require(
        boone.get("status") == "active",
        "Boone rankings must be active",
        errors,
    )
    require(
        boone.get("cache_required") is True,
        "Boone updates must require caching",
        errors,
    )
    require(
        boone.get("preserve_last_successful_data") is True,
        "Boone must preserve the last successful rankings",
        errors,
    )
    require(
        set(boone.get("positions", [])) == {"QB", "RB", "WR", "TE"},
        "Boone must cover QB, RB, WR, and TE",
        errors,
    )
    require(
        boone.get("discovery_method")
        == "positional_links_from_current_article",
        "Boone must discover positional links from the current article",
        errors,
    )
    require(
        str(boone.get("discovery_seed_url", "")).startswith(
            "https://sports.yahoo.com/fantasy/article/"
        ),
        "Boone discovery seed must be a Yahoo Fantasy article",
        errors,
    )
    require(
        boone.get("qb_trade_value_method") == "mean_1qb_and_2qb",
        "Boone QB value must average 1QB and 2QB values",
        errors,
    )

    update_policy = sources.get("update_policy", {})
    require(
        update_policy.get("preserve_last_successful_data_on_failure") is True,
        "failed updates must preserve last-successful data",
        errors,
    )
    require(
        update_policy.get("show_in_app_notification") is True,
        "source updates must show in-app notifications",
        errors,
    )

    require(
        roster_schema.get("free_agent_team_value") == "FA",
        "League Tycoon free-agent marker must be FA",
        errors,
    )
    require(
        set(roster_schema.get("required_columns", []))
        == {"Team", "Player", "Position", "NFL Team"},
        "League Tycoon roster schema has incorrect required columns",
        errors,
    )
    require(
        roster_schema.get("projection_columns_are_used_for_our_score") is False,
        "League Tycoon projections must not drive Our Score",
        errors,
    )

    if errors:
        print("Project configuration validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("Project configuration validation passed.")
    for league_id, league in leagues.items():
        print(f"League: {league['league_name']} ({league_id}), season {league['season']}")
    print(f"Product: {fart['display_name']} ({fart['short_name']})")
    print("Required sources: Sleeper projections, DynastyProcess, Boone/Yahoo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
