from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd

import league_paths

SCHEMA_PATH = league_paths.LEAGUE_TYCOON_SCHEMA_PATH
PLAYER_MASTER_PATH = league_paths.PLAYER_MASTER_PATH

SUPPORTED_POSITIONS = ("QB", "RB", "WR", "TE", "K", "DST")


def atomic_write_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".csv",
        dir=path.parent,
        delete=False,
    ) as handle:
        temp_path = Path(handle.name)
        frame.to_csv(handle, index=False)
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def atomic_write_text(value: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".txt",
        dir=path.parent,
        delete=False,
    ) as handle:
        temp_path = Path(handle.name)
        handle.write(value)
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def clean_text(value: object) -> str:
    if pd.isna(value):
        return ""
    text = (
        str(value)
        .replace("\u00a0", " ")
        .replace("\u00c2", " ")
        .strip()
    )
    return re.sub(r"\s+", " ", text)


def normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", clean_text(value))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[.'\u2019\-]", " ", text)
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    text = re.sub(r"[^a-z0-9 ]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_salary(value: object) -> str:
    text = clean_text(value)
    if not text:
        return ""
    try:
        return f"{float(text):.2f}"
    except ValueError:
        return ""


def parse_contract_years(value: object) -> str:
    text = clean_text(value)
    if not text:
        return ""
    try:
        years = float(text)
    except ValueError:
        return ""
    if years < 0:
        return ""
    return str(int(years)) if years.is_integer() else str(years)


def canonical_position(value: object) -> str:
    tokens = [
        token
        for token in re.split(r"[\s,;/]+", clean_text(value).upper())
        if token
    ]
    for token in tokens:
        if token in SUPPORTED_POSITIONS:
            return token
    return ""


def latest_roster_file(league_roster_dir: Path) -> Path | None:
    files = list(league_roster_dir.glob("*.csv"))
    if not files:
        return None
    return max(files, key=lambda path: path.stat().st_mtime)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import a League Tycoon player export and derive that league's availability."
    )
    parser.add_argument(
        "input_csv",
        nargs="?",
        type=Path,
        help="League Tycoon CSV path. Defaults to the newest CSV for --league.",
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    return parser.parse_args()


def load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def match_roster_to_master(
    roster: pd.DataFrame,
    master: pd.DataFrame,
) -> pd.DataFrame:
    exact_lookup: dict[tuple[str, str], list[str]] = {}
    name_lookup: dict[str, list[str]] = {}

    for row in master.itertuples(index=False):
        exact_lookup.setdefault(
            (row.normalized_name, row.position),
            [],
        ).append(row.player_id)
        name_lookup.setdefault(row.normalized_name, []).append(row.player_id)

    player_ids = []
    match_statuses = []

    for row in roster.itertuples(index=False):
        exact_candidates = sorted(
            set(exact_lookup.get((row.normalized_name, row.position), []))
        )
        name_candidates = sorted(set(name_lookup.get(row.normalized_name, [])))

        if len(exact_candidates) == 1:
            player_ids.append(exact_candidates[0])
            match_statuses.append("exact_name_position")
        elif len(exact_candidates) > 1:
            player_ids.append("")
            match_statuses.append("ambiguous_name_position")
        elif len(name_candidates) == 1:
            player_ids.append(name_candidates[0])
            match_statuses.append("unique_name")
        elif len(name_candidates) > 1:
            player_ids.append("")
            match_statuses.append("ambiguous_name")
        else:
            player_ids.append("")
            match_statuses.append("not_in_player_master")

    result = roster.copy()
    result["player_id"] = player_ids
    result["match_status"] = match_statuses
    return result


def main() -> int:
    args = parse_args()
    league_id = args.league
    league_roster_dir = league_paths.league_roster_dir(league_id)
    league_config_path = league_paths.league_config_path(league_id)
    ROSTER_OUTPUT_PATH = league_paths.league_db_path(league_id, "roster.csv")
    AVAILABILITY_OUTPUT_PATH = league_paths.league_db_path(
        league_id, "player_availability.csv"
    )
    EXCEPTIONS_OUTPUT_PATH = league_paths.league_log_path(
        league_id, "roster_match_exceptions.csv"
    )
    REPORT_OUTPUT_PATH = league_paths.league_log_path(
        league_id, "roster_validation.txt"
    )

    input_path = args.input_csv or latest_roster_file(league_roster_dir)

    if input_path is None:
        print(f"No roster CSV found under: {league_roster_dir}")
        return 1

    input_path = input_path.resolve()
    if not input_path.exists():
        print(f"Roster CSV not found: {input_path}")
        return 1

    required_files = [league_config_path, SCHEMA_PATH, PLAYER_MASTER_PATH]
    missing_files = [path for path in required_files if not path.exists()]
    if missing_files:
        print("Required project files are missing:")
        for path in missing_files:
            print(f"  - {path}")
        return 1

    league_config = league_paths.load_league_config(league_id)
    schema = load_json(SCHEMA_PATH)
    export = pd.read_csv(input_path, dtype=str, encoding_errors="replace").fillna("")
    export.columns = [clean_text(column) for column in export.columns]

    required_columns = set(schema["required_columns"])
    missing_columns = sorted(required_columns - set(export.columns))
    if missing_columns:
        print(f"Roster CSV is missing required columns: {', '.join(missing_columns)}")
        return 1

    imported_at = datetime.now().isoformat(timespec="seconds")
    free_agent_value = str(schema["free_agent_team_value"])

    normalized = pd.DataFrame(
        {
            "league_id": str(league_config["league_id"]),
            "fantasy_team": export["Team"].map(clean_text),
            "player_name": export["Player"].map(clean_text),
            "normalized_name": export["Player"].map(normalize_name),
            "position_raw": export["Position"].map(clean_text),
            "position": export["Position"].map(canonical_position),
            "nfl_team": export["NFL Team"].map(clean_text),
            "real_salary": (
                export["Real Salary"].map(parse_salary)
                if "Real Salary" in export.columns
                else ""
            ),
            "contract_years_remaining": (
                export["Years"].map(parse_contract_years)
                if "Years" in export.columns
                else ""
            ),
            "source": "League Tycoon",
            "source_file": input_path.name,
            "imported_at": imported_at,
        }
    )

    roster = normalized[normalized["fantasy_team"].ne(free_agent_value)].copy()
    unsupported = roster[roster["position"].eq("")].copy()
    roster = roster[roster["position"].ne("")].reset_index(drop=True)

    master = pd.read_csv(PLAYER_MASTER_PATH, dtype=str).fillna("")
    matched_roster = match_roster_to_master(roster, master)

    exceptions = matched_roster[
        ~matched_roster["match_status"].isin(
            ["exact_name_position", "unique_name"]
        )
    ].copy()
    if not unsupported.empty:
        unsupported = unsupported.assign(
            player_id="",
            match_status="unsupported_position",
        )
        exceptions = pd.concat([exceptions, unsupported], ignore_index=True)

    rostered_matches = matched_roster[
        matched_roster["player_id"].ne("")
    ].copy()
    duplicate_player_ids = (
        rostered_matches.groupby("player_id")
        .size()
        .loc[lambda values: values > 1]
    )

    roster_lookup = (
        rostered_matches.drop_duplicates(subset=["player_id"])
        .set_index("player_id")["fantasy_team"]
        .to_dict()
    )
    availability = master[
        ["player_id", "canonical_name", "normalized_name", "position", "team"]
    ].copy()
    availability = availability.rename(columns={"team": "nfl_team"})
    availability["fantasy_team"] = availability["player_id"].map(
        roster_lookup
    ).fillna("")
    availability["is_free_agent"] = availability["fantasy_team"].eq("")
    availability["roster_status"] = availability["is_free_agent"].map(
        {True: "free_agent", False: "rostered"}
    )
    availability["league_id"] = str(league_config["league_id"])
    availability["roster_imported_at"] = imported_at
    availability = availability[
        [
            "league_id",
            "player_id",
            "canonical_name",
            "normalized_name",
            "position",
            "nfl_team",
            "roster_status",
            "is_free_agent",
            "fantasy_team",
            "roster_imported_at",
        ]
    ].sort_values(
        ["roster_status", "fantasy_team", "position", "canonical_name"]
    )

    fantasy_teams = sorted(roster["fantasy_team"].unique())
    expected_teams = int(league_config["teams"])
    matched_count = int(matched_roster["player_id"].ne("").sum())
    free_agent_count = int(availability["is_free_agent"].sum())
    blocking_exceptions = exceptions[
        exceptions["match_status"].ne("not_in_player_master")
    ]
    out_of_universe_count = int(
        exceptions["match_status"].eq("not_in_player_master").sum()
    )

    failures = []
    if len(fantasy_teams) != expected_teams:
        failures.append(
            f"expected {expected_teams} fantasy teams, found {len(fantasy_teams)}"
        )
    if not blocking_exceptions.empty:
        failures.append(
            f"{len(blocking_exceptions)} roster rows require match review"
        )
    if not duplicate_player_ids.empty:
        failures.append(
            f"{len(duplicate_player_ids)} player IDs appear on multiple rosters"
        )

    report_lines = [
        "LEAGUE TYCOON ROSTER IMPORT VALIDATION",
        "",
        f"Imported at: {imported_at}",
        f"Input: {input_path}",
        f"League: {league_config['league_name']}",
        f"Export rows: {len(export)}",
        f"Rows marked FA by League Tycoon: {(normalized['fantasy_team'] == free_agent_value).sum()}",
        f"Rostered rows: {len(roster)}",
        f"Fantasy teams found: {len(fantasy_teams)}",
        f"Roster rows matched to player master: {matched_count}",
        f"Roster match exceptions: {len(exceptions)}",
        f"Rostered players outside current player master: {out_of_universe_count}",
        f"Player-master rows marked rostered: {(~availability['is_free_agent']).sum()}",
        f"Player-master rows marked free agent: {free_agent_count}",
        "",
        "FANTASY TEAMS",
        "\n".join(f"- {team}" for team in fantasy_teams),
        "",
        "ROSTER ROWS BY POSITION",
        roster.groupby("position").size().sort_index().to_string(),
        "",
        "MATCH STATUS",
        matched_roster.groupby("match_status").size().to_string(),
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {failure}" for failure in failures)
        if failures
        else (
            "PASS WITH WARNINGS"
            if out_of_universe_count
            else "PASS"
        ),
    ]
    atomic_write_csv(exceptions, EXCEPTIONS_OUTPUT_PATH)
    atomic_write_text("\n".join(report_lines), REPORT_OUTPUT_PATH)

    print(f"League Tycoon export rows: {len(export):,}")
    print(f"Rostered rows: {len(roster):,}")
    print(f"Fantasy teams: {len(fantasy_teams):,}")
    print(f"Matched roster rows: {matched_count:,}")
    print(f"Match exceptions: {len(exceptions):,}")
    print(f"Rostered players outside player master: {out_of_universe_count:,}")
    print(f"Derived free agents: {free_agent_count:,}")
    print(f"Roster output: {ROSTER_OUTPUT_PATH}")
    print(f"Availability output: {AVAILABILITY_OUTPUT_PATH}")
    print(f"Validation report: {REPORT_OUTPUT_PATH}")

    if failures:
        print("Roster validation requires attention:")
        for failure in failures:
            print(f"  - {failure}")
        return 2

    atomic_write_csv(matched_roster, ROSTER_OUTPUT_PATH)
    atomic_write_csv(availability, AVAILABILITY_OUTPUT_PATH)

    if out_of_universe_count:
        print(
            "Roster validation passed with warnings for players outside "
            "the current player master."
        )
    else:
        print("Roster validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
