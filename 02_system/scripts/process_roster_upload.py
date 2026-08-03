"""Safely replace one league's current roster and rebuild derived outputs."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

import league_paths

PROJECT_ROOT = league_paths.PROJECT_ROOT
SCRIPT_DIR = PROJECT_ROOT / "02_system" / "scripts"
SLEEPER_CACHE_DIR = PROJECT_ROOT / "02_system" / "raw" / "sleeper"

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
PIPELINE_SCRIPTS = [
    "build_player_source_crosswalk.py",
    "build_fart_rankings.py",
    "validate_fart_rankings.py",
    "build_league_analysis.py",
    "build_eav.py",
]


def atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        suffix=target.suffix,
        dir=target.parent,
        delete=False,
    ) as handle:
        temp_path = Path(handle.name)
    try:
        shutil.copyfile(source, temp_path)
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)


def write_result(result: dict[str, Any], result_path: Path | None) -> None:
    payload = json.dumps(result, indent=2)
    if result_path is not None:
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(payload, encoding="utf-8")
    print(payload)


def run_python_script(script_name: str, *arguments: str) -> dict[str, Any]:
    command = [sys.executable, str(SCRIPT_DIR / script_name), *arguments]
    completed = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return {
        "script": script_name,
        "return_code": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def previous_roster_path(league_roster_dir: Path, current_path: Path) -> Path | None:
    if current_path.exists():
        return current_path
    candidates = [
        path
        for path in league_roster_dir.glob("*.csv")
        if path.resolve() != current_path.resolve()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def summarize_current_roster(input_path: Path, league_id: str) -> dict[str, Any]:
    export = pd.read_csv(input_path, dtype=str, encoding_errors="replace").fillna("")
    roster = pd.read_csv(
        league_paths.league_db_path(league_id, "roster.csv"), dtype=str
    ).fillna("")
    availability = pd.read_csv(
        league_paths.league_db_path(league_id, "player_availability.csv"), dtype=str
    ).fillna("")
    exceptions_path = league_paths.league_log_path(
        league_id, "roster_match_exceptions.csv"
    )
    exceptions = (
        pd.read_csv(exceptions_path, dtype=str).fillna("")
        if exceptions_path.exists()
        else pd.DataFrame()
    )

    return {
        "export_rows": int(len(export)),
        "rostered_rows": int(len(roster)),
        "fantasy_teams": int(roster["fantasy_team"].nunique()),
        "matched_rows": int(roster["player_id"].ne("").sum()),
        "match_exceptions": int(len(exceptions)),
        "free_agents": int(
            availability["is_free_agent"]
            .astype(str)
            .str.strip()
            .str.lower()
            .eq("true")
            .sum()
        ),
    }


def restore_previous_roster(
    previous_path: Path | None, league_id: str
) -> list[dict[str, Any]]:
    if previous_path is None or not previous_path.exists():
        return []

    steps = [
        run_python_script(
            "import_league_tycoon_roster.py",
            str(previous_path),
            "--league",
            league_id,
        )
    ]
    if steps[-1]["return_code"] != 0:
        return steps
    for script_name in PIPELINE_SCRIPTS:
        step = run_python_script(script_name, "--league", league_id)
        steps.append(step)
        if step["return_code"] != 0:
            break
    return steps


def process_upload(input_path: Path, league_id: str) -> tuple[int, dict[str, Any]]:
    started_at = datetime.now().isoformat(timespec="seconds")
    try:
        league_paths.load_league_config(league_id)
    except FileNotFoundError:
        return 1, {
            "status": "error",
            "message": f"No league config found for: {league_id}",
            "processed_at": started_at,
        }
    if not input_path.exists() or not input_path.is_file():
        return 1, {
            "status": "error",
            "message": "The uploaded roster file could not be found.",
            "processed_at": started_at,
        }
    if input_path.suffix.lower() != ".csv":
        return 1, {
            "status": "error",
            "message": "The roster upload must be a CSV file.",
            "processed_at": started_at,
        }
    if input_path.stat().st_size > MAX_UPLOAD_BYTES:
        return 1, {
            "status": "error",
            "message": "The roster upload exceeds the 10 MB safety limit.",
            "processed_at": started_at,
        }

    league_roster_dir = league_paths.league_roster_dir(league_id)
    current_path = league_roster_dir / "current_roster.csv"
    previous_path = previous_roster_path(league_roster_dir, current_path)

    with tempfile.TemporaryDirectory(prefix="fart-roster-") as temp_directory:
        staged_path = Path(temp_directory) / "current_roster.csv"
        shutil.copyfile(input_path, staged_path)

        steps = [
            run_python_script(
                "import_league_tycoon_roster.py",
                str(staged_path),
                "--league",
                league_id,
            )
        ]
        if steps[-1]["return_code"] != 0:
            return 1, {
                "status": "error",
                "message": "The upload failed roster validation. The current roster was not changed.",
                "processed_at": started_at,
                "failed_step": steps[-1]["script"],
                "details": steps[-1]["stdout"] or steps[-1]["stderr"],
            }

        # build_fart_rankings.py needs this league's scored projections, but
        # a brand-new league has never had "Update Sleeper" run for it --
        # and Update Sleeper itself requires a roster to already exist, so
        # there's no UI path to bootstrap this before the first upload.
        # Prefer the last-successful cache when it exists. A fresh hosted
        # container can still make one live request when no cache is present.
        scored_path = league_paths.league_db_path(league_id, "scored_projections.csv")
        if not scored_path.exists():
            league_config = league_paths.load_league_config(league_id)
            cache_path = SLEEPER_CACHE_DIR / (
                f"sleeper_{league_config['season']}_projections.json"
            )
            bootstrap_args = ["--league", league_id]
            if cache_path.exists():
                bootstrap_args.append("--cache-only")
            bootstrap_step = run_python_script(
                "update_sleeper_projections.py", *bootstrap_args
            )
            steps.append(bootstrap_step)
            if bootstrap_step["return_code"] != 0:
                return 1, {
                    "status": "error",
                    "message": (
                        "This league has no scored projections yet, and "
                        "bootstrapping them from Sleeper projections failed."
                    ),
                    "processed_at": started_at,
                    "failed_step": bootstrap_step["script"],
                    "details": bootstrap_step["stdout"] or bootstrap_step["stderr"],
                }

        for script_name in PIPELINE_SCRIPTS:
            step = run_python_script(script_name, "--league", league_id)
            steps.append(step)
            if step["return_code"] != 0:
                rollback_steps = restore_previous_roster(previous_path, league_id)
                rollback_ok = bool(rollback_steps) and all(
                    rollback_step["return_code"] == 0
                    for rollback_step in rollback_steps
                )
                return 1, {
                    "status": "error",
                    "message": (
                        "The roster passed validation, but a downstream rebuild "
                        "failed. The previous roster was restored."
                        if rollback_ok
                        else (
                            "The roster passed validation, but a downstream rebuild "
                            "failed and automatic restoration requires attention."
                        )
                    ),
                    "processed_at": started_at,
                    "failed_step": step["script"],
                    "details": step["stdout"] or step["stderr"],
                    "rollback_ok": rollback_ok,
                }

        summary = summarize_current_roster(staged_path, league_id)
        atomic_copy(staged_path, current_path)

    removed_files = []
    for roster_file in league_roster_dir.glob("*.csv"):
        if roster_file.resolve() == current_path.resolve():
            continue
        roster_file.unlink()
        removed_files.append(roster_file.name)

    return 0, {
        "status": "success",
        "message": "The current roster was replaced and FART was rebuilt.",
        "processed_at": started_at,
        "league_id": league_id,
        "current_roster_path": str(current_path.relative_to(PROJECT_ROOT)),
        "removed_previous_files": removed_files,
        **summary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and replace a league's single current roster."
    )
    parser.add_argument("input_csv", type=Path)
    parser.add_argument("--league-id", default="rk_dynasty")
    parser.add_argument("--result-json", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return_code, result = process_upload(args.input_csv.resolve(), args.league_id)
    write_result(result, args.result_json)
    return return_code


if __name__ == "__main__":
    sys.exit(main())
