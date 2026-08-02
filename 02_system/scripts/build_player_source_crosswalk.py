from __future__ import annotations

import argparse
import re
import sys
from difflib import SequenceMatcher
from datetime import datetime

import pandas as pd

import league_paths

PLAYER_MASTER_PATH = league_paths.PLAYER_MASTER_PATH
SLEEPER_PROJECTIONS_PATH = league_paths.SLEEPER_PROJECTIONS_PATH
DYNASTYPROCESS_PATH = league_paths.DYNASTYPROCESS_PATH
ESPN_PATH = league_paths.ESPN_PATH
BOONE_PATH = league_paths.BOONE_PATH
ALIASES_PATH = league_paths.ALIASES_PATH
ALIAS_OVERRIDES_PATH = league_paths.ALIAS_OVERRIDES_PATH
REGISTRY_PATH = league_paths.PLAYER_REGISTRY_PATH

SUPPORTED_POSITIONS = {"QB", "RB", "WR", "TE", "K", "DST"}
TEAM_ALIASES = {
    "JAX": "JAC",
    "WSH": "WAS",
}


def clean_text(value: object) -> str:
    if pd.isna(value):
        return ""
    return re.sub(
        r"\s+",
        " ",
        str(value)
        .replace("\u00a0", " ")
        .replace("\u00c2", " ")
        .strip(),
    )


def canonical_team(value: object) -> str:
    team = clean_text(value).upper()
    return TEAM_ALIASES.get(team, team)


def load_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    return pd.read_csv(path, dtype=str).fillna("")


def build_registry(
    master: pd.DataFrame,
    built_at: str,
) -> tuple[pd.DataFrame, dict[str, str]]:
    key_columns = ["normalized_name", "position"]

    if REGISTRY_PATH.exists():
        registry = load_csv(REGISTRY_PATH)
    else:
        registry = pd.DataFrame(
            columns=[
                "player_id",
                "canonical_name",
                "normalized_name",
                "position",
                "first_seen_at",
                "last_seen_at",
                "active",
            ]
        )

    existing_by_key = {
        (row.normalized_name, row.position): row.player_id
        for row in registry.itertuples(index=False)
    }
    existing_ids = set(registry.get("player_id", pd.Series(dtype=str)))

    assigned_ids: dict[str, str] = {}
    current_rows = []

    for row in master.itertuples(index=False):
        key = (row.normalized_name, row.position)
        canonical_id = existing_by_key.get(key, row.player_id)

        if canonical_id in assigned_ids.values() and assigned_ids.get(
            row.player_id
        ) != canonical_id:
            raise ValueError(f"Canonical player ID collision: {canonical_id}")

        assigned_ids[row.player_id] = canonical_id
        prior = registry[registry["player_id"].eq(canonical_id)]
        first_seen_at = (
            prior.iloc[0]["first_seen_at"]
            if not prior.empty
            else built_at
        )
        current_rows.append(
            {
                "player_id": canonical_id,
                "canonical_name": row.canonical_name,
                "normalized_name": row.normalized_name,
                "position": row.position,
                "first_seen_at": first_seen_at,
                "last_seen_at": built_at,
                "active": True,
            }
        )

    current_registry = pd.DataFrame(current_rows)
    inactive = registry[
        ~registry["player_id"].isin(current_registry["player_id"])
    ].copy()
    if not inactive.empty:
        inactive["active"] = False

    registry = pd.concat([current_registry, inactive], ignore_index=True)
    registry = (
        registry.drop_duplicates(subset=["player_id"], keep="first")
        .sort_values(["active", "position", "canonical_name"], ascending=[False, True, True])
        .reset_index(drop=True)
    )

    duplicate_keys = registry.groupby(key_columns).size()
    if (duplicate_keys > 1).any():
        raise ValueError("Player registry contains duplicate name/position keys.")
    if registry["player_id"].duplicated().any():
        raise ValueError("Player registry contains duplicate player IDs.")

    return registry, assigned_ids


def canonical_master(
    master: pd.DataFrame,
    id_map: dict[str, str],
) -> pd.DataFrame:
    result = master.copy()
    if "identity_source" not in result.columns:
        result["identity_source"] = "legacy_fantasypros"
    result["source_player_id"] = result["player_id"]
    result["fantasypros_player_id"] = result.apply(
        lambda row: (
            row["source_player_id"]
            if clean_text(row["identity_source"]) == "legacy_fantasypros"
            else ""
        ),
        axis=1,
    )
    result["player_id"] = result["source_player_id"].map(id_map)
    return result


def source_match_map(
    source: pd.DataFrame,
    canonical: pd.DataFrame,
    source_name: str,
    name_column: str,
    position_column: str,
    team_column: str | None,
    alias_overrides: dict[tuple[str, str, str], str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    canonical_lookup = {
        (row.normalized_name, row.position): row.player_id
        for row in canonical.itertuples(index=False)
    }

    matched_rows = []
    exception_rows = []
    candidate_names = {
        position: canonical[canonical["position"].eq(position)][
            ["player_id", "canonical_name", "normalized_name"]
        ].to_dict("records")
        for position in SUPPORTED_POSITIONS
    }

    for row in source.to_dict("records"):
        normalized_name = clean_text(row.get("normalized_name"))
        position = clean_text(row.get(position_column)).upper()
        source_player_name = clean_text(row.get(name_column))
        source_team = (
            clean_text(row.get(team_column))
            if team_column
            else ""
        )
        override_id = alias_overrides.get(
            (source_name, normalized_name, position),
            "",
        )
        player_id = override_id or canonical_lookup.get(
            (normalized_name, position),
            "",
        )

        enriched = dict(row)
        enriched["player_id"] = player_id
        enriched["crosswalk_match_status"] = (
            "manual_alias"
            if override_id
            else (
                "exact_name_position"
                if player_id
                else "not_in_player_registry"
            )
        )

        if player_id:
            matched_rows.append(enriched)
            continue

        candidates = candidate_names.get(position, [])
        candidate_lookup = {
            candidate["normalized_name"]: candidate
            for candidate in candidates
        }
        scored_candidates = sorted(
            (
                (
                    SequenceMatcher(
                        None,
                        normalized_name,
                        candidate_normalized,
                    ).ratio(),
                    candidate_normalized,
                )
                for candidate_normalized in candidate_lookup
            ),
            reverse=True,
        )
        if scored_candidates:
            best_score, best_normalized = scored_candidates[0]
            candidate = candidate_lookup[best_normalized]
            candidate_name = candidate["canonical_name"]
            candidate_player_id = candidate["player_id"]
            candidate_score = round(best_score * 100, 1)
        else:
            candidate_name = ""
            candidate_player_id = ""
            candidate_score = ""

        exception_rows.append(
            {
                "source": source_name,
                "source_name": source_player_name,
                "normalized_source_name": normalized_name,
                "source_position": position,
                "source_team": source_team,
                "exception_type": "not_in_player_registry",
                "candidate_player_id": candidate_player_id,
                "candidate_name": candidate_name,
                "candidate_score": candidate_score,
            }
        )

    matched_frame = (
        pd.DataFrame(matched_rows)
        if matched_rows
        else pd.DataFrame(
            columns=list(source.columns) + ["player_id", "crosswalk_match_status"]
        )
    )
    exception_frame = (
        pd.DataFrame(exception_rows)
        if exception_rows
        else pd.DataFrame(
            columns=[
                "source",
                "source_name",
                "normalized_source_name",
                "source_position",
                "source_team",
                "exception_type",
                "candidate_player_id",
                "candidate_name",
                "candidate_score",
            ]
        )
    )
    return matched_frame, exception_frame


def first_by_player(
    frame: pd.DataFrame,
) -> pd.DataFrame:
    if frame.empty:
        return frame
    return frame.drop_duplicates(subset=["player_id"], keep="first")


def update_aliases(
    matches: list[tuple[str, pd.DataFrame, str]],
    master_id_map: dict[str, str],
) -> None:
    columns = [
        "source",
        "source_name",
        "normalized_source_name",
        "player_id",
    ]
    existing = load_csv(ALIASES_PATH)
    existing = existing[columns].copy()
    existing["player_id"] = existing["player_id"].map(
        lambda value: master_id_map.get(value, value)
    )

    new_rows = []
    for source_name, frame, source_name_column in matches:
        for row in frame.to_dict("records"):
            new_rows.append(
                {
                    "source": source_name,
                    "source_name": clean_text(row[source_name_column]),
                    "normalized_source_name": clean_text(
                        row["normalized_name"]
                    ),
                    "player_id": clean_text(row["player_id"]),
                }
            )

    combined = pd.concat(
        [existing, pd.DataFrame(new_rows, columns=columns)],
        ignore_index=True,
    )
    combined = (
        combined[combined["player_id"].ne("")]
        .drop_duplicates(
            subset=["source", "source_name", "player_id"],
            keep="last",
        )
        .sort_values(["source", "source_name", "player_id"])
        .reset_index(drop=True)
    )
    combined.to_csv(ALIASES_PATH, index=False)


def team_mismatch_rows(
    canonical: pd.DataFrame,
    source_name: str,
    matches: pd.DataFrame,
    source_player_column: str,
    source_team_column: str,
) -> list[dict[str, str]]:
    if matches.empty:
        return []

    canonical_teams = canonical.set_index("player_id")["team"].to_dict()
    canonical_names = canonical.set_index("player_id")[
        "canonical_name"
    ].to_dict()
    rows = []

    for row in matches.to_dict("records"):
        player_id = row["player_id"]
        canonical_value = canonical_team(canonical_teams.get(player_id, ""))
        source_value = canonical_team(row.get(source_team_column, ""))
        if not canonical_value or not source_value or canonical_value == source_value:
            continue
        rows.append(
            {
                "player_id": player_id,
                "canonical_name": canonical_names.get(player_id, ""),
                "position": clean_text(row.get("position")),
                "canonical_team": canonical_value,
                "source": source_name,
                "source_name": clean_text(row.get(source_player_column)),
                "source_team": source_value,
            }
        )
    return rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the global player registry and one league's source crosswalk."
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    league_id = args.league
    ROSTER_PATH = league_paths.league_db_path(league_id, "roster.csv")
    AVAILABILITY_PATH = league_paths.league_db_path(
        league_id, "player_availability.csv"
    )
    CROSSWALK_PATH = league_paths.league_db_path(
        league_id, "player_source_crosswalk.csv"
    )
    EXCEPTIONS_PATH = league_paths.league_log_path(
        league_id, "player_source_crosswalk_exceptions.csv"
    )
    TEAM_MISMATCHES_PATH = league_paths.league_log_path(
        league_id, "player_source_team_mismatches.csv"
    )
    REPORT_PATH = league_paths.league_log_path(
        league_id, "player_source_crosswalk_validation.txt"
    )

    built_at = datetime.now().isoformat(timespec="seconds")
    required_paths = [
        PLAYER_MASTER_PATH,
        SLEEPER_PROJECTIONS_PATH,
        DYNASTYPROCESS_PATH,
        BOONE_PATH,
        ROSTER_PATH,
        AVAILABILITY_PATH,
        ALIASES_PATH,
        ALIAS_OVERRIDES_PATH,
    ]
    missing_paths = [path for path in required_paths if not path.exists()]
    if missing_paths:
        print("Crosswalk build is missing required files:")
        for path in missing_paths:
            print(f"  - {path}")
        return 1

    master = load_csv(PLAYER_MASTER_PATH)
    sleeper = load_csv(SLEEPER_PROJECTIONS_PATH)
    dynastyprocess = load_csv(DYNASTYPROCESS_PATH)
    if ESPN_PATH.exists():
        espn = load_csv(ESPN_PATH)
    else:
        espn = pd.DataFrame(
            columns=[
                "espn_id",
                "player_name",
                "normalized_name",
                "nfl_team",
                "position",
                "espn_url",
                "source",
            ]
        )
    boone = load_csv(BOONE_PATH)
    roster = load_csv(ROSTER_PATH)
    availability = load_csv(AVAILABILITY_PATH)
    alias_overrides_frame = load_csv(ALIAS_OVERRIDES_PATH)

    registry, master_id_map = build_registry(master, built_at)
    canonical = canonical_master(master, master_id_map)
    canonical_ids = set(canonical["player_id"])
    alias_overrides = {}
    for row in alias_overrides_frame.itertuples(index=False):
        canonical_id = master_id_map.get(row.player_id, row.player_id)
        if canonical_id not in canonical_ids:
            raise ValueError(
                f"Alias override references unknown player_id: {row.player_id}"
            )
        alias_overrides[
            (
                clean_text(row.source),
                clean_text(row.normalized_source_name),
                clean_text(row.position).upper(),
            )
        ] = canonical_id

    espn_supported = espn[espn["position"].isin(SUPPORTED_POSITIONS)].copy()
    espn_matches, espn_exceptions = source_match_map(
        espn_supported,
        canonical,
        "ESPN",
        "player_name",
        "position",
        "nfl_team",
        alias_overrides,
    )
    boone_matches, boone_exceptions = source_match_map(
        boone,
        canonical,
        "Boone",
        "player_name",
        "position",
        None,
        alias_overrides,
    )
    sleeper["player_id"] = sleeper["player_id"].map(
        lambda value: master_id_map.get(value, value)
    )
    sleeper_matches = sleeper[sleeper["player_id"].isin(canonical_ids)].copy()
    sleeper_exceptions = sleeper[~sleeper["player_id"].isin(canonical_ids)].copy()
    sleeper_exception_rows = pd.DataFrame(
        [
            {
                "source": "Sleeper",
                "source_name": row.player_name,
                "normalized_source_name": row.normalized_name,
                "source_position": row.position,
                "source_team": row.team,
                "exception_type": row.match_status,
                "candidate_player_id": "",
                "candidate_name": "",
                "candidate_score": "",
            }
            for row in sleeper_exceptions.itertuples(index=False)
        ]
    )
    dynastyprocess["player_id"] = dynastyprocess["player_id"].map(
        lambda value: master_id_map.get(value, value)
    )
    dynastyprocess_matches = dynastyprocess[
        dynastyprocess["player_id"].isin(canonical_ids)
    ].copy()
    dynastyprocess_exceptions = dynastyprocess[
        ~dynastyprocess["player_id"].isin(canonical_ids)
    ].copy()
    dynastyprocess_exception_rows = pd.DataFrame(
        [
            {
                "source": "DynastyProcess",
                "source_name": row.player_name,
                "normalized_source_name": row.normalized_name,
                "source_position": row.position,
                "source_team": row.team,
                "exception_type": row.match_status,
                "candidate_player_id": "",
                "candidate_name": "",
                "candidate_score": "",
            }
            for row in dynastyprocess_exceptions.itertuples(index=False)
        ]
    )

    roster["player_id"] = roster["player_id"].map(
        lambda value: master_id_map.get(value, value)
    )
    roster_matches = roster[roster["player_id"].ne("")].copy()
    roster_exceptions = roster[roster["player_id"].eq("")].copy()
    roster_exception_rows = pd.DataFrame(
        [
            {
                "source": "League Tycoon",
                "source_name": row.player_name,
                "normalized_source_name": row.normalized_name,
                "source_position": row.position,
                "source_team": row.nfl_team,
                "exception_type": row.match_status,
                "candidate_player_id": "",
                "candidate_name": "",
                "candidate_score": "",
            }
            for row in roster_exceptions.itertuples(index=False)
        ]
    )

    exceptions = pd.concat(
        [
            sleeper_exception_rows,
            dynastyprocess_exception_rows,
            espn_exceptions,
            boone_exceptions,
            roster_exception_rows,
        ],
        ignore_index=True,
        sort=False,
    ).sort_values(["source", "source_position", "source_name"])

    crosswalk = canonical[
        [
            "player_id",
            "fantasypros_player_id",
            "canonical_name",
            "normalized_name",
            "position",
            "team",
            "identity_source",
        ]
    ].rename(columns={"team": "nfl_team"})

    sleeper_wide = first_by_player(sleeper_matches)[
        [
            "player_id",
            "sleeper_player_id",
            "player_name",
            "team",
            "source_updated_at",
            "match_status",
        ]
    ].rename(
        columns={
            "player_name": "sleeper_name",
            "team": "sleeper_team",
            "source_updated_at": "sleeper_projection_updated_at",
            "match_status": "sleeper_match_status",
        }
    )
    sleeper_wide["sleeper_projection_available"] = True
    crosswalk = crosswalk.merge(sleeper_wide, on="player_id", how="left")

    dynastyprocess_wide = first_by_player(dynastyprocess_matches)[
        [
            "player_id",
            "dynastyprocess_fp_id",
            "player_name",
            "team",
            "age",
            "draft_year",
            "ecr_1qb",
            "ecr_2qb",
            "dynasty_ecr",
            "ecr_position",
            "value_1qb",
            "value_2qb",
            "scrape_date",
            "ecr_method",
            "match_status",
        ]
    ].rename(
        columns={
            "player_name": "dynastyprocess_name",
            "team": "dynastyprocess_team",
            "age": "dynastyprocess_age",
            "draft_year": "dynastyprocess_draft_year",
            "ecr_1qb": "dynastyprocess_ecr_1qb",
            "ecr_2qb": "dynastyprocess_ecr_2qb",
            "ecr_position": "dynastyprocess_ecr_position",
            "value_1qb": "dynastyprocess_value_1qb",
            "value_2qb": "dynastyprocess_value_2qb",
            "scrape_date": "dynastyprocess_data_as_of",
            "ecr_method": "dynastyprocess_ecr_method",
            "match_status": "dynastyprocess_match_status",
        }
    )
    dynastyprocess_wide["dynastyprocess_ranking_available"] = True
    crosswalk = crosswalk.merge(
        dynastyprocess_wide,
        on="player_id",
        how="left",
    )

    espn_wide = first_by_player(espn_matches)[
        [
            "player_id",
            "espn_id",
            "player_name",
            "nfl_team",
            "crosswalk_match_status",
        ]
    ].rename(
        columns={
            "player_name": "espn_name",
            "nfl_team": "espn_team",
            "crosswalk_match_status": "espn_match_status",
        }
    )
    crosswalk = crosswalk.merge(espn_wide, on="player_id", how="left")

    boone_wide = first_by_player(boone_matches)[
        [
            "player_id",
            "player_name",
            "position_rank",
            "trade_value_1qb",
            "trade_value_2qb",
            "trade_value_ppr",
            "trade_value_te_premium",
            "boone_value",
            "boone_overall_rank",
            "crosswalk_match_status",
        ]
    ].rename(
        columns={
            "player_name": "boone_name",
            "position_rank": "boone_position_rank",
            "crosswalk_match_status": "boone_match_status",
        }
    )
    crosswalk = crosswalk.merge(boone_wide, on="player_id", how="left")

    availability["player_id"] = availability["player_id"].map(
        lambda value: master_id_map.get(value, value)
    )
    availability_wide = availability[
        ["player_id", "roster_status", "is_free_agent", "fantasy_team"]
    ].drop_duplicates("player_id")
    crosswalk = crosswalk.merge(
        availability_wide,
        on="player_id",
        how="left",
    )

    roster_wide = first_by_player(roster_matches)[
        ["player_id", "player_name", "position_raw", "nfl_team"]
    ].rename(
        columns={
            "player_name": "league_tycoon_name",
            "position_raw": "league_tycoon_position",
            "nfl_team": "league_tycoon_nfl_team",
        }
    )
    crosswalk = crosswalk.merge(roster_wide, on="player_id", how="left")

    for column in crosswalk.columns:
        if crosswalk[column].dtype == object:
            crosswalk[column] = crosswalk[column].fillna("")

    crosswalk["espn_match_status"] = crosswalk["espn_match_status"].map(
        lambda value: clean_text(value) or "not_present"
    )
    crosswalk["boone_match_status"] = crosswalk["boone_match_status"].map(
        lambda value: clean_text(value) or "not_present"
    )
    crosswalk["sleeper_match_status"] = crosswalk[
        "sleeper_match_status"
    ].map(
        lambda value: clean_text(value) or "not_projected"
    )
    crosswalk["sleeper_projection_available"] = crosswalk[
        "sleeper_projection_available"
    ].fillna(False)
    crosswalk["dynastyprocess_match_status"] = crosswalk[
        "dynastyprocess_match_status"
    ].map(
        lambda value: clean_text(value) or "not_ranked"
    )
    crosswalk["dynastyprocess_ranking_available"] = crosswalk[
        "dynastyprocess_ranking_available"
    ].fillna(False)
    crosswalk["league_tycoon_match_status"] = crosswalk[
        "league_tycoon_name"
    ].map(
        lambda value: "exact_name_position" if clean_text(value) else "not_rostered"
    )
    crosswalk["crosswalk_built_at"] = built_at
    crosswalk = crosswalk.sort_values(
        ["position", "canonical_name", "player_id"]
    ).reset_index(drop=True)

    team_mismatches = []
    team_mismatches.extend(
        team_mismatch_rows(
            canonical,
            "Sleeper",
            sleeper_matches,
            "player_name",
            "team",
        )
    )
    team_mismatches.extend(
        team_mismatch_rows(
            canonical,
            "ESPN",
            espn_matches,
            "player_name",
            "nfl_team",
        )
    )
    team_mismatches.extend(
        team_mismatch_rows(
            canonical,
            "DynastyProcess",
            dynastyprocess_matches,
            "player_name",
            "team",
        )
    )
    team_mismatches.extend(
        team_mismatch_rows(
            canonical,
            "League Tycoon",
            roster_matches,
            "player_name",
            "nfl_team",
        )
    )
    team_mismatches_frame = pd.DataFrame(
        team_mismatches,
        columns=[
            "player_id",
            "canonical_name",
            "position",
            "canonical_team",
            "source",
            "source_name",
            "source_team",
        ],
    ).sort_values(["source", "position", "canonical_name"])

    update_aliases(
        [
            ("Sleeper", sleeper_matches, "player_name"),
            ("DynastyProcess", dynastyprocess_matches, "player_name"),
            ("ESPN", espn_matches, "player_name"),
            ("League Tycoon", roster_matches, "player_name"),
            ("Boone", boone_matches, "player_name"),
        ],
        master_id_map,
    )

    CROSSWALK_PATH.parent.mkdir(parents=True, exist_ok=True)
    EXCEPTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    registry.to_csv(REGISTRY_PATH, index=False)
    crosswalk.to_csv(CROSSWALK_PATH, index=False)
    exceptions.to_csv(EXCEPTIONS_PATH, index=False)
    team_mismatches_frame.to_csv(TEAM_MISMATCHES_PATH, index=False)

    validation_failures = []
    active_registry = registry[registry["active"].astype(str).str.lower().eq("true")]
    if len(crosswalk) != len(master):
        validation_failures.append("crosswalk row count does not match player master")
    if crosswalk["player_id"].duplicated().any():
        validation_failures.append("crosswalk contains duplicate player IDs")
    if len(active_registry) != len(master):
        validation_failures.append("active registry count does not match player master")
    if availability["player_id"].nunique() != len(master):
        validation_failures.append(
            "player availability coverage does not match player master"
        )
    if len(sleeper_matches) < 600:
        validation_failures.append("Sleeper projection identity coverage is below 600")
    if len(dynastyprocess_matches) < 500:
        validation_failures.append(
            "DynastyProcess ranking identity coverage is below 500"
        )

    report_lines = [
        "PLAYER SOURCE CROSSWALK VALIDATION",
        "",
        f"Built at: {built_at}",
        f"Registry rows: {len(registry)}",
        f"Active registry rows: {len(active_registry)}",
        f"Crosswalk rows: {len(crosswalk)}",
        "",
        "SOURCE MATCH COVERAGE",
        f"Sleeper projected rows matched: {len(sleeper_matches)} / {len(sleeper)}",
        f"DynastyProcess rows matched: {len(dynastyprocess_matches)} / {len(dynastyprocess)}",
        f"ESPN supported rows matched: {len(espn_matches)} / {len(espn_supported)}",
        f"Boone rows matched: {len(boone_matches)} / {len(boone)}",
        f"League Tycoon roster rows matched: {len(roster_matches)} / {len(roster)}",
        "",
        "SOURCE ROWS OUTSIDE CURRENT REGISTRY",
        exceptions.groupby("source").size().sort_index().to_string()
        if not exceptions.empty
        else "None",
        "",
        f"Team mismatches requiring freshness review: {len(team_mismatches_frame)}",
        "",
        "AUTOMATIC MATCH POLICY",
        "Exact normalized name plus position only",
        "No fuzzy candidate was automatically accepted",
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {failure}" for failure in validation_failures)
        if validation_failures
        else "PASS",
    ]
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    print(f"Player registry rows: {len(registry):,}")
    print(f"Crosswalk rows: {len(crosswalk):,}")
    print(f"Sleeper matched: {len(sleeper_matches):,} / {len(sleeper):,}")
    print(
        "DynastyProcess matched: "
        f"{len(dynastyprocess_matches):,} / {len(dynastyprocess):,}"
    )
    print(f"ESPN matched: {len(espn_matches):,} / {len(espn_supported):,}")
    print(f"Boone matched: {len(boone_matches):,} / {len(boone):,}")
    print(f"League Tycoon matched: {len(roster_matches):,} / {len(roster):,}")
    print(f"Out-of-registry source rows: {len(exceptions):,}")
    print(f"Team mismatches: {len(team_mismatches_frame):,}")
    print(f"Crosswalk: {CROSSWALK_PATH}")
    print(f"Validation report: {REPORT_PATH}")

    if validation_failures:
        print("Crosswalk validation failed:")
        for failure in validation_failures:
            print(f"  - {failure}")
        return 1

    print("Crosswalk validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
