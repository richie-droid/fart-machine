"""Derive availability for a league that doesn't track rosters.

`import_league_tycoon_roster.py` turns a League Tycoon export into two
files: `roster.csv` (who owns whom, at what salary) and
`player_availability.csv` (every player in the master, flagged rostered or
free agent). Everything downstream -- the crosswalk, FART rankings, and
their validators -- reads those two files and nothing else about rosters.

A `roster_tracking: false` league has no export to import: it exists only
to project points under its own scoring rules, so the entire player master
is available. This script writes the same two files for that case -- an
empty roster with the real column headers, and an availability table
marking every player a free agent -- so the rest of the pipeline runs
unchanged instead of needing a roster-shaped branch in each script.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd

import league_paths

PLAYER_MASTER_PATH = league_paths.PLAYER_MASTER_PATH

# Must match import_league_tycoon_roster.py's roster.csv exactly: the
# crosswalk builder selects columns off this frame even when it has no
# rows, so the headers have to be present.
ROSTER_COLUMNS = [
    "league_id",
    "fantasy_team",
    "player_name",
    "normalized_name",
    "position_raw",
    "position",
    "nfl_team",
    "real_salary",
    "contract_years_remaining",
    "source",
    "source_file",
    "imported_at",
    "player_id",
    "match_status",
]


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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Mark every player available for a league that doesn't track rosters."
        )
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. the_brethren")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    league_id = args.league
    league_config_path = league_paths.league_config_path(league_id)
    ROSTER_OUTPUT_PATH = league_paths.league_db_path(league_id, "roster.csv")
    AVAILABILITY_OUTPUT_PATH = league_paths.league_db_path(
        league_id, "player_availability.csv"
    )
    REPORT_OUTPUT_PATH = league_paths.league_log_path(
        league_id, "open_pool_availability.txt"
    )

    missing_files = [
        path
        for path in (league_config_path, PLAYER_MASTER_PATH)
        if not path.exists()
    ]
    if missing_files:
        print("Required project files are missing:")
        for path in missing_files:
            print(f"  - {path}")
        return 1

    league_config = league_paths.load_league_config(league_id)
    if league_paths.roster_tracking_enabled(league_config):
        print(
            f"{league_id} tracks rosters; run import_league_tycoon_roster.py "
            "instead of this script."
        )
        return 1

    built_at = datetime.now().isoformat(timespec="seconds")
    master = pd.read_csv(PLAYER_MASTER_PATH, dtype=str).fillna("")

    availability = master[
        ["player_id", "canonical_name", "normalized_name", "position", "team"]
    ].rename(columns={"team": "nfl_team"})
    availability["roster_status"] = "free_agent"
    availability["is_free_agent"] = True
    availability["fantasy_team"] = ""
    availability["league_id"] = str(league_config["league_id"])
    availability["roster_imported_at"] = built_at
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
    ].sort_values(["position", "canonical_name"])

    failures = []
    if availability["player_id"].duplicated().any():
        failures.append("player master contains duplicate player IDs")
    if availability.empty:
        failures.append("player master is empty")

    report_lines = [
        "OPEN PLAYER POOL AVAILABILITY",
        "",
        f"Built at: {built_at}",
        f"League: {league_config['league_name']} ({league_id})",
        "Roster tracking: disabled -- every player in the master is available",
        f"Player-master rows marked free agent: {len(availability)}",
        "",
        "VALIDATION RESULT",
        "\n".join(f"- {failure}" for failure in failures) if failures else "PASS",
    ]
    atomic_write_text("\n".join(report_lines), REPORT_OUTPUT_PATH)

    print(f"Players marked available: {len(availability):,}")
    print(f"Availability output: {AVAILABILITY_OUTPUT_PATH}")
    print(f"Validation report: {REPORT_OUTPUT_PATH}")

    if failures:
        print("Open pool availability requires attention:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    atomic_write_csv(pd.DataFrame(columns=ROSTER_COLUMNS), ROSTER_OUTPUT_PATH)
    atomic_write_csv(availability, AVAILABILITY_OUTPUT_PATH)
    print("Open pool availability build passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
