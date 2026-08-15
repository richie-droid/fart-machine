from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LEAGUE_CONFIG_PATH = PROJECT_ROOT / "00_admin" / "leagues" / "rk_dynasty.json"
FART_CONFIG_PATH = PROJECT_ROOT / "00_admin" / "fart_config.json"
REGISTRY_PATH = PROJECT_ROOT / "02_system" / "database" / "player_registry.csv"
CACHE_DIR = PROJECT_ROOT / "02_system" / "raw" / "sleeper"
DIAGNOSTIC_OUTPUT_DIR = PROJECT_ROOT / "02_system" / "experimental" / "sleeper"

SLEEPER_URL = "https://api.sleeper.app/projections/nfl/{season}"
FART_POSITIONS = ("QB", "RB", "WR", "TE", "K", "DST")
SAMPLE_QUOTAS = {"QB": 2, "RB": 2, "WR": 2, "TE": 2, "K": 1, "DST": 1}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Fetch/cache Sleeper projections, match the existing player registry, "
            "and calculate an experimental RK Our Score."
        )
    )
    parser.add_argument("--season", type=int, default=2026)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Spend one live request even when a cached response exists.",
    )
    parser.add_argument("--sample-size", type=int, default=10)
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def normalize_name(value: object) -> str:
    text = "" if value is None else str(value).strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower().replace("’", "'")
    text = re.sub(r"[.'-]", " ", text)
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    text = re.sub(r"[^a-z0-9 ]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def numeric(value: Any) -> float:
    if value in (None, "") or pd.isna(value):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def optional_numeric(value: Any) -> float | None:
    if value in (None, "") or pd.isna(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def iso_from_epoch_ms(value: Any) -> str:
    number = optional_numeric(value)
    if number is None:
        return ""
    return datetime.fromtimestamp(number / 1000, tz=timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


def display_name(player: dict[str, Any], position: str) -> str:
    for key in ("full_name", "player_name", "search_full_name"):
        value = player.get(key)
        if value:
            return str(value).strip()

    first_name = str(player.get("first_name") or "").strip()
    last_name = str(player.get("last_name") or "").strip()
    combined = f"{first_name} {last_name}".strip()
    if combined:
        return combined

    if position == "DST":
        return str(player.get("team") or player.get("player_id") or "").strip()
    return str(player.get("player_id") or "").strip()


def base_position(player: dict[str, Any]) -> str:
    position = str(player.get("position") or "").upper().strip()
    return "DST" if position == "DEF" else position


def has_projection(position: str, stats: dict[str, Any]) -> bool:
    required_any = {
        "QB": ("pass_att", "pass_yd"),
        "RB": ("rush_att", "rec"),
        "WR": ("rec", "rush_att"),
        "TE": ("rec",),
        "K": ("xpm", "fgm", "fgm_40_49", "fgm_50p"),
        "DST": ("sack", "int", "fum_rec"),
    }
    return any(stats.get(key) is not None for key in required_any[position])


def fetch_or_read_cache(season: int, refresh: bool) -> tuple[list[dict[str, Any]], str]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"sleeper_{season}_projections.json"

    if cache_path.exists() and not refresh:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Expected a JSON list in {cache_path}")
        print(f"Cache hit: {cache_path}")
        return payload, "cache"

    response = requests.get(
        SLEEPER_URL.format(season=season),
        params={"season_type": "regular"},
        headers={"Accept": "application/json", "User-Agent": "fantasy-helper-poc/1.0"},
        timeout=90,
    )
    print(f"Sleeper HTTP status: {response.status_code}")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError(
            f"Expected a JSON list from Sleeper, received {type(payload).__name__}"
        )

    cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Cached one live response: {cache_path}")
    return payload, "live"


def normalize_payload(payload: list[dict[str, Any]], season: int) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []

    for item in payload:
        if not isinstance(item, dict):
            continue
        player = item.get("player")
        stats = item.get("stats")
        if not isinstance(player, dict) or not isinstance(stats, dict):
            continue

        position = base_position(player)
        if position not in FART_POSITIONS or not has_projection(position, stats):
            continue

        name = display_name(player, position)
        if not name:
            continue

        years_experience = player.get("years_exp")
        if years_experience is None:
            years_experience = player.get("years_experience")

        row: dict[str, Any] = {
            "sleeper_player_id": str(
                item.get("player_id") or player.get("player_id") or ""
            ),
            "player_name": name,
            "normalized_name": normalize_name(name),
            "position": position,
            "team": str(item.get("team") or player.get("team") or ""),
            "season": season,
            "season_type": str(item.get("season_type") or ""),
            "source_updated_at": iso_from_epoch_ms(
                item.get("updated_at") or item.get("last_modified")
            ),
            "years_experience": optional_numeric(years_experience),
        }

        for key, value in stats.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                row[key] = value

        rows.append(row)

    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame

    frame = (
        frame.sort_values(
            ["position", "sleeper_player_id", "source_updated_at"],
            ascending=[True, True, False],
        )
        .drop_duplicates(subset=["sleeper_player_id", "position"], keep="first")
        .reset_index(drop=True)
    )
    return frame


def match_registry(projections: pd.DataFrame) -> pd.DataFrame:
    registry = pd.read_csv(REGISTRY_PATH, dtype=str).fillna("")
    registry["normalized_name"] = registry["canonical_name"].map(normalize_name)
    registry["position"] = registry["position"].replace({"DEF": "DST"})

    counts = (
        registry.groupby(["normalized_name", "position"])
        .size()
        .rename("registry_candidate_count")
        .reset_index()
    )
    unique = registry.merge(
        counts[counts["registry_candidate_count"] == 1][
            ["normalized_name", "position"]
        ],
        on=["normalized_name", "position"],
        how="inner",
    )
    unique = unique[
        [
            "normalized_name",
            "position",
            "player_id",
            "canonical_name",
        ]
    ].rename(
        columns={
            "player_id": "registry_player_id",
            "canonical_name": "registry_name",
        }
    )

    matched = projections.merge(
        counts,
        on=["normalized_name", "position"],
        how="left",
    ).merge(
        unique,
        on=["normalized_name", "position"],
        how="left",
    )
    matched["registry_candidate_count"] = (
        matched["registry_candidate_count"].fillna(0).astype(int)
    )
    matched["match_status"] = "not_matched"
    matched.loc[
        matched["registry_candidate_count"] > 1,
        "match_status",
    ] = "ambiguous"
    matched.loc[
        matched["registry_player_id"].fillna("").ne(""),
        "match_status",
    ] = "exact_name_position"
    return matched


def defensive_touchdown_points(scoring: dict[str, Any]) -> float:
    """Points per projected DST touchdown, blended across TD types.

    Sleeper projects interception, fumble, kick-return, and punt-return
    touchdowns as separate stats but FART sums them into one bucket, so a
    single point value has to cover all four. Leagues that pay the same for
    every defensive TD can state it here as
    `scoring.dst.projected_defensive_touchdown_points`.

    The 8-point default is deliberate rather than derived: it's the value
    this scorer hardcoded before the key existed, and dropping it would
    silently restate every already-published DST Our Score in the
    contract leagues. Set the key on a league to opt that league in.
    """
    configured = scoring.get("dst", {}).get(
        "projected_defensive_touchdown_points"
    )
    return 8.0 if configured is None else numeric(configured)


def add_component(
    output: dict[str, Any],
    stats: dict[str, Any],
    input_key: str,
    component_name: str,
    multiplier: float,
) -> None:
    input_value = numeric(stats.get(input_key))
    output[input_key] = input_value
    output[component_name] = input_value * multiplier


def score_row(
    row: pd.Series,
    league: dict[str, Any],
    fart: dict[str, Any],
) -> dict[str, Any]:
    stats = row.to_dict()
    position = str(row["position"])
    scoring = league["scoring"]
    approximations = fart["our_score"]["rk_initial_approximations"]
    years_experience = optional_numeric(row.get("years_experience"))
    result: dict[str, Any] = {
        "sleeper_player_id": row["sleeper_player_id"],
        "registry_player_id": row.get("registry_player_id", ""),
        "player_name": row["player_name"],
        "position": position,
        "team": row["team"],
        "years_experience": years_experience,
        "is_rookie": years_experience == 0 if years_experience is not None else False,
        "match_status": row["match_status"],
        "source_updated_at": row["source_updated_at"],
        "source_points_half_ppr": numeric(row.get("pts_half_ppr")),
        "score_complete": True,
        "score_warning": "",
    }

    if position in ("QB", "RB", "WR", "TE"):
        add_component(
            result,
            stats,
            "pass_yd",
            "points_pass_yards",
            1 / numeric(scoring["passing"]["yards_per_point"]),
        )
        add_component(
            result,
            stats,
            "pass_td",
            "points_pass_touchdowns",
            numeric(scoring["passing"]["touchdown"]),
        )
        add_component(
            result,
            stats,
            "pass_int",
            "points_interceptions",
            numeric(scoring["passing"]["interception"]),
        )
        completions_per_point = numeric(
            scoring["passing"].get("completions_per_point")
        )
        add_component(
            result,
            stats,
            "pass_cmp",
            "points_completions",
            1 / completions_per_point if completions_per_point > 0 else 0,
        )
        add_component(
            result,
            stats,
            "rush_yd",
            "points_rush_yards",
            1 / numeric(scoring["rushing"]["yards_per_point"]),
        )
        add_component(
            result,
            stats,
            "rush_att",
            "points_rush_attempts",
            numeric(scoring["rushing"].get("attempt")),
        )
        add_component(
            result,
            stats,
            "rush_td",
            "points_rush_touchdowns",
            numeric(scoring["rushing"]["touchdown"]),
        )
        add_component(
            result,
            stats,
            "rec",
            "points_receptions",
            numeric(scoring["receiving"]["reception"]),
        )
        add_component(
            result,
            stats,
            "rec_yd",
            "points_receiving_yards",
            1 / numeric(scoring["receiving"]["yards_per_point"]),
        )
        add_component(
            result,
            stats,
            "rec_td",
            "points_receiving_touchdowns",
            numeric(scoring["receiving"]["touchdown"]),
        )
        add_component(
            result,
            stats,
            "fum_lost",
            "points_fumbles_lost",
            numeric(scoring["misc"]["fumble_lost"]),
        )

    elif position == "K":
        field_goals = optional_numeric(stats.get("fgm"))
        if field_goals is None:
            split_keys = ("fgm_0_19", "fgm_20_29", "fgm_30_39", "fgm_40_49", "fgm_50p")
            split_values = [optional_numeric(stats.get(key)) for key in split_keys]
            if all(value is not None for value in split_values):
                field_goals = sum(value or 0 for value in split_values)
            else:
                field_goals = sum(value or 0 for value in split_values)
                result["score_complete"] = False
                result["score_warning"] = (
                    "Sleeper does not expose complete projected field-goal makes; "
                    "Our Score includes only available makes plus extra points."
                )
        result["field_goals_made_available"] = field_goals
        result["points_field_goals"] = field_goals * numeric(
            approximations["field_goal_points_per_make"]
        )
        add_component(
            result,
            stats,
            "xpm",
            "points_extra_points",
            numeric(scoring["kicking"]["extra_point_made"]),
        )

    elif position == "DST":
        add_component(result, stats, "sack", "points_sacks", scoring["dst"]["sack"])
        add_component(
            result,
            stats,
            "int",
            "points_defensive_interceptions",
            scoring["dst"]["interception"],
        )
        add_component(
            result,
            stats,
            "fum_rec",
            "points_fumble_recoveries",
            scoring["dst"]["fumble_recovery"],
        )
        add_component(
            result,
            stats,
            "blk_kick",
            "points_blocked_kicks",
            scoring["dst"]["blocked_kick"],
        )
        defensive_touchdowns = sum(
            numeric(stats.get(key))
            for key in ("pass_int_td", "def_fum_td", "def_kr_td", "pr_td")
        )
        result["defensive_touchdowns_available"] = defensive_touchdowns
        result["points_defensive_touchdowns"] = (
            defensive_touchdowns
            * defensive_touchdown_points(scoring)
        )

    component_columns = [
        key for key in result if key.startswith("points_")
    ]
    result["our_score"] = round(
        sum(numeric(result[column]) for column in component_columns),
        2,
    )
    result["excluded_components"] = (
        "yardage bonuses; two-point conversions; individual return production; "
        "DST points-allowed bands; unsupported DST events"
    )
    return result


def choose_sample(scored: pd.DataFrame, requested_size: int) -> pd.DataFrame:
    if requested_size != sum(SAMPLE_QUOTAS.values()):
        raise ValueError(
            f"This proof uses a fixed {sum(SAMPLE_QUOTAS.values())}-player "
            "position-balanced sample."
        )

    eligible = scored[scored["match_status"] == "exact_name_position"].copy()
    eligible = eligible.sort_values(
        ["position", "our_score", "player_name"],
        ascending=[True, False, True],
    )

    sample_parts = [
        eligible[eligible["position"] == position].head(quota)
        for position, quota in SAMPLE_QUOTAS.items()
    ]
    sample = pd.concat(sample_parts, ignore_index=True)

    offensive_rookies = eligible[
        eligible["position"].isin(("QB", "RB", "WR", "TE"))
        & eligible["is_rookie"].eq(True)
    ].sort_values(["our_score", "player_name"], ascending=[False, True])

    if not offensive_rookies.empty and not sample["is_rookie"].any():
        rookie = offensive_rookies.head(1)
        rookie_position = str(rookie.iloc[0]["position"])
        same_position = sample[sample["position"] == rookie_position].sort_values(
            ["our_score", "player_name"],
            ascending=[True, False],
        )
        if not same_position.empty:
            sample = sample.drop(index=same_position.index[0])
            sample = pd.concat([sample, rookie], ignore_index=True)

    return sample.sort_values(
        ["position", "our_score", "player_name"],
        ascending=[True, False, True],
    ).reset_index(drop=True)


def validation_report(
    projections: pd.DataFrame,
    scored: pd.DataFrame,
    sample: pd.DataFrame,
    source: str,
    season: int,
) -> dict[str, Any]:
    position_counts = {
        position: int((projections["position"] == position).sum())
        for position in FART_POSITIONS
    }
    match_counts = scored["match_status"].value_counts().to_dict()
    errors: list[str] = []

    minimums = {"QB": 50, "RB": 100, "WR": 150, "TE": 80, "K": 30, "DST": 32}
    for position, minimum in minimums.items():
        if position_counts[position] < minimum:
            errors.append(
                f"{position} has {position_counts[position]} projections; "
                f"minimum expected is {minimum}"
            )
    if len(sample) != 10:
        errors.append(f"Sample has {len(sample)} rows instead of 10")
    if not bool(sample["is_rookie"].any()):
        errors.append("Sample does not include a rookie")
    if set(sample["position"]) != set(FART_POSITIONS):
        errors.append("Sample does not span all FART positions")

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "season": season,
        "response_source": source,
        "projected_rows": len(projections),
        "position_counts": position_counts,
        "match_counts": {str(key): int(value) for key, value in match_counts.items()},
        "sample_rows": len(sample),
        "sample_contains_rookie": bool(sample["is_rookie"].any()),
        "sample_positions": sorted(sample["position"].unique().tolist()),
        "incomplete_sample_scores": int((~sample["score_complete"]).sum()),
        "canonical_files_changed": False,
        "errors": errors,
        "passed": not errors,
    }


def main() -> int:
    args = parse_args()
    if not LEAGUE_CONFIG_PATH.exists() or not FART_CONFIG_PATH.exists():
        print("RK league or FART configuration is missing.")
        return 1
    if not REGISTRY_PATH.exists():
        print(f"Player registry is missing: {REGISTRY_PATH}")
        return 1

    league = read_json(LEAGUE_CONFIG_PATH)
    fart = read_json(FART_CONFIG_PATH)

    try:
        payload, source = fetch_or_read_cache(args.season, args.refresh)
        projections = normalize_payload(payload, args.season)
        if projections.empty:
            raise RuntimeError("Sleeper returned no usable FART projections")

        matched = match_registry(projections)
        scored_rows = [
            score_row(row, league, fart)
            for _, row in matched.iterrows()
        ]
        scored = pd.DataFrame(scored_rows)
        sample = choose_sample(scored, args.sample_size)
        report = validation_report(
            matched,
            scored,
            sample,
            source,
            args.season,
        )

        DIAGNOSTIC_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        matched.to_csv(
            DIAGNOSTIC_OUTPUT_DIR / "sleeper_normalized_projections.csv",
            index=False,
        )
        scored.to_csv(
            DIAGNOSTIC_OUTPUT_DIR / "rk_scored_projections.csv",
            index=False,
        )
        sample.to_csv(
            DIAGNOSTIC_OUTPUT_DIR / "rk_our_score_sample.csv",
            index=False,
        )
        unmatched = matched[matched["match_status"] != "exact_name_position"]
        unmatched.to_csv(
            DIAGNOSTIC_OUTPUT_DIR / "sleeper_projection_match_exceptions.csv",
            index=False,
        )
        (DIAGNOSTIC_OUTPUT_DIR / "sleeper_poc_validation.json").write_text(
            json.dumps(report, indent=2),
            encoding="utf-8",
        )

        print("Sleeper projection proof of concept completed.")
        print(f"Response source: {source}")
        print(f"Usable projection rows: {len(matched):,}")
        print(
            "Exact registry matches: "
            f"{int((matched['match_status'] == 'exact_name_position').sum()):,}"
        )
        print(f"Match exceptions: {len(unmatched):,}")
        print(
            "Ten-player sample: "
            f"{DIAGNOSTIC_OUTPUT_DIR / 'rk_our_score_sample.csv'}"
        )
        print(f"Validation passed: {report['passed']}")
        print(f"Canonical files changed: {report['canonical_files_changed']}")
        if report["errors"]:
            for error in report["errors"]:
                print(f"  - {error}")
            return 2
        return 0
    except Exception as exc:
        print("Sleeper projection proof of concept failed.")
        print(f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
