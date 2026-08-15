"""Run one active FART source refresh and its downstream rebuilds."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import league_paths

PROJECT_ROOT = league_paths.PROJECT_ROOT
SCRIPT_DIR = PROJECT_ROOT / "02_system" / "scripts"
STATUS_PATH = league_paths.SOURCE_STATUS_PATH

SOURCE_PIPELINES = {
    # Sleeper's raw projections are global, but Our Score depends on the
    # selected league's scoring rules, so its updater needs --league too.
    # DynastyProcess/Boone updaters write pure global market data and don't.
    # All three validators need --league regardless: each cross-checks
    # coverage against that league's copy of player_source_crosswalk.csv
    # (crosswalk is duplicated per league -- see league_paths.py).
    "sleeper_projections": {
        "label": "Sleeper",
        "updater": "update_sleeper_projections.py",
        "validator": "validate_sleeper_import.py",
        "row_key": "projection_rows",
        "updater_league_scoped": True,
    },
    "dynastyprocess": {
        "label": "DynastyProcess",
        "updater": "update_dynastyprocess_rankings.py",
        "validator": "validate_dynastyprocess_import.py",
        "row_key": "ranking_rows",
        "updater_league_scoped": False,
    },
    "boone": {
        "label": "Justin Boone",
        "updater": "update_boone_rankings.py",
        "validator": "validate_boone_import.py",
        "row_key": "ranking_rows",
        "updater_league_scoped": False,
    },
}


def roster_step(league_id: str) -> tuple[str, tuple[str, ...]] | None:
    """The pipeline step that produces roster.csv + player_availability.csv.

    Roster-tracking leagues import a League Tycoon export; leagues without
    roster tracking derive an all-available pool from the player master
    instead. Returns None (and a caller-side error) only when a
    roster-tracking league has no export on disk yet.
    """
    league_config = league_paths.load_league_config(league_id)
    if not league_paths.roster_tracking_enabled(league_config):
        return ("build_open_pool_availability.py", ("--league", league_id))
    roster_path = league_paths.league_roster_dir(league_id) / "current_roster.csv"
    if not roster_path.exists():
        return None
    return (
        "import_league_tycoon_roster.py",
        (str(roster_path), "--league", league_id),
    )


def downstream_steps(league_id: str) -> list[tuple[str, tuple[str, ...]]]:
    """Rebuilds that run after FART rankings.

    League Analysis reads real rostered salaries, so it means nothing for a
    league without roster tracking. EAV usually does too -- but a league
    priced from its own draft history needs no roster, so it still runs.
    """
    league_args = ("--league", league_id)
    steps = [
        ("build_fart_rankings.py", league_args),
        ("validate_fart_rankings.py", league_args),
    ]
    league_config = league_paths.load_league_config(league_id)
    tracks_rosters = league_paths.roster_tracking_enabled(league_config)
    if tracks_rosters:
        steps.append(("build_league_analysis.py", league_args))
    uses_tier_pricing = (
        str(league_config.get("auction", {}).get("pricing_model", ""))
        == "historical_cost_tiers"
    )
    if tracks_rosters or uses_tier_pricing:
        steps.append(("build_eav.py", league_args))
    return steps


def write_result(result: dict[str, Any], result_path: Path | None) -> None:
    payload = json.dumps(result, indent=2)
    if result_path is not None:
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(payload, encoding="utf-8")
    print(payload)


def run_python_script(script_name: str, *arguments: str) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT_DIR / script_name), *arguments],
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


def status_snapshot(
    source_key: str,
    source_config: dict[str, Any],
    league_id: str,
) -> dict[str, Any]:
    if not STATUS_PATH.exists():
        return {}
    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    source_status = status.get("sources", {}).get(source_key, {})
    fart_status = (
        status.get("derived_outputs", {}).get(league_id, {}).get("fart_rankings", {})
    )
    return {
        "data_as_of": source_status.get("data_as_of", ""),
        "response_source": source_status.get("response_source", ""),
        "last_success_at": source_status.get("last_success_at", ""),
        "rows": source_status.get(source_config["row_key"], 0),
        "fart_rows": fart_status.get("free_agent_rows", 0),
        "snapshot_id": fart_status.get("current_snapshot_id", ""),
        "snapshot_created": fart_status.get("snapshot_created", False),
    }


def process_source_update(
    source_key: str,
    cache_only: bool,
    league_id: str,
) -> tuple[int, dict[str, Any]]:
    started_at = datetime.now().isoformat(timespec="seconds")
    source_config = SOURCE_PIPELINES.get(source_key)
    if source_config is None:
        return 1, {
            "status": "error",
            "message": f"Unknown FART source: {source_key}",
            "processed_at": started_at,
        }
    availability_step = roster_step(league_id)
    if availability_step is None:
        return 1, {
            "status": "error",
            "source": source_key,
            "source_label": source_config["label"],
            "message": "A current league roster is required before refreshing sources.",
            "processed_at": started_at,
        }

    league_args = ("--league", league_id)
    updater_league_args = (
        league_args if source_config["updater_league_scoped"] else ()
    )
    updater_arguments = (
        (("--cache-only",) if cache_only else ()) + updater_league_args
    )
    pipeline = [
        (source_config["updater"], updater_arguments),
        availability_step,
        ("build_player_source_crosswalk.py", ("--league", league_id)),
        # The validator cross-checks coverage against this league's
        # crosswalk, so it must run after the crosswalk rebuild above --
        # not before, or it fails outright on a league whose crosswalk
        # hasn't been built yet (a brand-new league, or a hosted volume
        # seeded before this league existed).
        (source_config["validator"], league_args),
        *downstream_steps(league_id),
    ]

    steps = []
    for script_name, arguments in pipeline:
        step = run_python_script(script_name, *arguments)
        steps.append(step)
        if step["return_code"] != 0:
            return 1, {
                "status": "error",
                "source": source_key,
                "source_label": source_config["label"],
                "message": (
                    f"{source_config['label']} refresh stopped during "
                    f"{script_name}. Last successful source data was preserved "
                    "when the source update itself failed."
                ),
                "processed_at": started_at,
                "failed_step": script_name,
                "details": step["stdout"] or step["stderr"],
            }

    snapshot = status_snapshot(source_key, source_config, league_id)
    mode = "cached validation" if cache_only else "live refresh"
    return 0, {
        "status": "success",
        "source": source_key,
        "source_label": source_config["label"],
        "message": (
            f"{source_config['label']} {mode} completed and FART was rebuilt."
        ),
        "processed_at": started_at,
        "cache_only": cache_only,
        **snapshot,
    }


def process_all_sources(
    cache_only: bool, league_id: str
) -> tuple[int, dict[str, Any]]:
    """Refresh every active source, rebuild the crosswalk once, then validate
    each source and rebuild FART once.

    Crosswalk rebuild has to happen between "run every updater" and "run
    every validator": each source's validator cross-checks its coverage
    against this league's crosswalk, so validating before the crosswalk
    reflects the just-updated source data (or before it exists at all, for
    a brand-new league or freshly seeded hosted volume) fails outright.
    """
    started_at = datetime.now().isoformat(timespec="seconds")
    availability_step = roster_step(league_id)
    if availability_step is None:
        return 1, {
            "status": "error",
            "message": "A current league roster is required before refreshing sources.",
            "processed_at": started_at,
            "sources": [],
        }
    source_results: list[dict[str, Any]] = []

    # Phase 1: run every updater. A source that fails here is done -- no
    # fresh data for its validator to check later.
    for source_key, source_config in SOURCE_PIPELINES.items():
        league_args = ("--league", league_id)
        updater_league_args = (
            league_args if source_config["updater_league_scoped"] else ()
        )
        updater_arguments = (
            (("--cache-only",) if cache_only else ()) + updater_league_args
        )
        updater_step = run_python_script(
            source_config["updater"],
            *updater_arguments,
        )
        if updater_step["return_code"] != 0:
            source_results.append(
                {
                    "source": source_key,
                    "source_label": source_config["label"],
                    "status": "error",
                    "failed_step": source_config["updater"],
                    "details": updater_step["stdout"] or updater_step["stderr"],
                }
            )
        else:
            source_results.append(
                {
                    "source": source_key,
                    "source_label": source_config["label"],
                    "status": "updated",
                }
            )

    if not any(result["status"] == "updated" for result in source_results):
        for result in source_results:
            result.update(
                status_snapshot(
                    result["source"],
                    SOURCE_PIPELINES[result["source"]],
                    league_id,
                )
            )
        return 1, {
            "status": "error",
            "message": (
                "No source refresh succeeded. FART was not rebuilt and the last "
                "successful canonical data remains available."
            ),
            "processed_at": started_at,
            "cache_only": cache_only,
            "sources": source_results,
        }

    # Phase 2: rebuild the roster/crosswalk once, now that whichever
    # sources succeeded have fresh data on disk.
    crosswalk_pipeline = [
        availability_step,
        ("build_player_source_crosswalk.py", ("--league", league_id)),
    ]
    for script_name, arguments in crosswalk_pipeline:
        step = run_python_script(script_name, *arguments)
        if step["return_code"] != 0:
            for result in source_results:
                result.update(
                    status_snapshot(
                        result["source"],
                        SOURCE_PIPELINES[result["source"]],
                        league_id,
                    )
                )
            return 1, {
                "status": "error",
                "message": (
                    "Source updates completed, but the shared crosswalk "
                    f"rebuild stopped during {script_name}."
                ),
                "processed_at": started_at,
                "cache_only": cache_only,
                "failed_step": script_name,
                "details": step["stdout"] or step["stderr"],
                "sources": source_results,
            }

    # Phase 3: validate each source that updated successfully, now that the
    # crosswalk reflects current data.
    successful_sources = 0
    for result in source_results:
        if result["status"] != "updated":
            continue
        source_config = SOURCE_PIPELINES[result["source"]]
        validator_step = run_python_script(
            source_config["validator"], "--league", league_id
        )
        if validator_step["return_code"] != 0:
            result["status"] = "error"
            result["failed_step"] = source_config["validator"]
            result["details"] = validator_step["stdout"] or validator_step["stderr"]
        else:
            result["status"] = "success"
            successful_sources += 1

    if successful_sources == 0:
        for result in source_results:
            result.update(
                status_snapshot(
                    result["source"],
                    SOURCE_PIPELINES[result["source"]],
                    league_id,
                )
            )
        return 1, {
            "status": "error",
            "message": (
                "No source refresh passed validation. FART was not rebuilt "
                "and the last successful canonical data remains available."
            ),
            "processed_at": started_at,
            "cache_only": cache_only,
            "sources": source_results,
        }

    # Phase 4: rebuild FART once from whichever sources are now valid.
    for script_name, arguments in downstream_steps(league_id):
        step = run_python_script(script_name, *arguments)
        if step["return_code"] != 0:
            for result in source_results:
                result.update(
                    status_snapshot(
                        result["source"],
                        SOURCE_PIPELINES[result["source"]],
                        league_id,
                    )
                )
            return 1, {
                "status": "error",
                "message": (
                    "Source refreshes completed, but the shared FART rebuild "
                    f"stopped during {script_name}."
                ),
                "processed_at": started_at,
                "cache_only": cache_only,
                "failed_step": script_name,
                "details": step["stdout"] or step["stderr"],
                "sources": source_results,
            }

    for result in source_results:
        result.update(
            status_snapshot(
                result["source"],
                SOURCE_PIPELINES[result["source"]],
                league_id,
            )
        )

    status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    fart_status = status.get("derived_outputs", {}).get(league_id, {}).get(
        "fart_rankings", {}
    )
    failed_sources = len(SOURCE_PIPELINES) - successful_sources
    overall_status = "success" if failed_sources == 0 else "partial"
    mode = "cached validation" if cache_only else "live refresh"
    message = (
        f"All sources completed {mode} and FART was rebuilt once."
        if overall_status == "success"
        else (
            f"{successful_sources} of {len(SOURCE_PIPELINES)} sources refreshed. "
            "Failed sources kept their last successful data, and FART was rebuilt "
            "from the best available source set."
        )
    )
    return (0 if overall_status == "success" else 2), {
        "status": overall_status,
        "message": message,
        "processed_at": started_at,
        "cache_only": cache_only,
        "successful_sources": successful_sources,
        "failed_sources": failed_sources,
        "sources": source_results,
        "fart_rows": fart_status.get("free_agent_rows", 0),
        "snapshot_id": fart_status.get("current_snapshot_id", ""),
        "snapshot_created": fart_status.get("snapshot_created", False),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh one or all active sources and rebuild canonical FART outputs."
    )
    parser.add_argument("source", choices=[*sorted(SOURCE_PIPELINES), "all"])
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Use the existing source cache without making a live request.",
    )
    parser.add_argument("--league", required=True, help="league_id, e.g. rk_dynasty")
    parser.add_argument("--result-json", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.source == "all":
        return_code, result = process_all_sources(args.cache_only, args.league)
    else:
        return_code, result = process_source_update(
            args.source, args.cache_only, args.league
        )
    write_result(result, args.result_json)
    return return_code


if __name__ == "__main__":
    sys.exit(main())
