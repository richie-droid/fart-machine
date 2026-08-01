from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = PROJECT_ROOT / "00_admin"

LEAGUE_PATH = ADMIN_DIR / "leagues" / "rk_dynasty.json"
FART_PATH = ADMIN_DIR / "fart_config.json"
SOURCE_PATH = ADMIN_DIR / "source_config.json"
ROSTER_SCHEMA_PATH = (
    ADMIN_DIR / "schemas" / "league_tycoon_player_export.json"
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


def main() -> int:
    errors: list[str] = []
    league = load_json(LEAGUE_PATH, errors)
    fart = load_json(FART_PATH, errors)
    sources = load_json(SOURCE_PATH, errors)
    roster_schema = load_json(ROSTER_SCHEMA_PATH, errors)

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    require(
        league.get("league_id") == "rk_dynasty",
        "RK league_id must be rk_dynasty",
        errors,
    )
    require(
        league.get("season") == sources.get("season"),
        "league and source seasons must match",
        errors,
    )
    require(
        league.get("teams") == 12,
        "RK must have 12 teams",
        errors,
    )
    require(
        league.get("scoring", {}).get("receiving", {}).get("reception") == 0.5,
        "RK reception scoring must be 0.5",
        errors,
    )
    require(
        league.get("scoring", {}).get("passing", {}).get("touchdown") == 4,
        "RK passing touchdowns must score 4",
        errors,
    )
    require(
        league.get("scoring", {}).get("rushing", {}).get("touchdown") == 8,
        "RK rushing touchdowns must score 8",
        errors,
    )
    require(
        league.get("scoring", {}).get("receiving", {}).get("touchdown") == 8,
        "RK receiving touchdowns must score 8",
        errors,
    )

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
        fart.get("estimated_auction_value", {}).get("enabled") is False,
        "EAV must remain disabled for the first deliverable",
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
    print(f"League: {league['league_name']}")
    print(f"Season: {league['season']}")
    print(f"Product: {fart['display_name']} ({fart['short_name']})")
    print("Required sources: Sleeper projections, DynastyProcess, Boone/Yahoo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
