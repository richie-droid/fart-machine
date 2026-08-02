from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

import league_paths
from sleeper_projections_poc import (
    FART_POSITIONS,
    OUTPUT_DIR as POC_OUTPUT_DIR,
    fetch_or_read_cache,
    match_registry,
    normalize_name,
    normalize_payload,
    read_json,
    score_row,
)


PROJECT_ROOT = league_paths.PROJECT_ROOT
FART_CONFIG_PATH = league_paths.FART_CONFIG_PATH

PLAYER_MASTER_PATH = league_paths.PLAYER_MASTER_PATH
REGISTRY_PATH = league_paths.PLAYER_REGISTRY_PATH
PROJECTIONS_PATH = league_paths.SLEEPER_PROJECTIONS_PATH
STATUS_PATH = league_paths.SOURCE_STATUS_PATH
EXCEPTIONS_PATH = league_paths.LOG_DIR / "sleeper_projection_match_exceptions.csv"
REPORT_PATH = league_paths.LOG_DIR / "sleeper_projection_validation.txt"
ALIAS_OVERRIDES_PATH = league_paths.ALIAS_OVERRIDES_PATH

MINIMUM_POSITION_COUNTS = {
    "QB": 50,
    "RB": 100,
    "WR": 150,
    "TE": 80,
    "K": 30,
    "DST": 32,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Update canonical Sleeper projections and RK Our Score while "
            "preserving the last successful data on any validation failure."
        )
    )
    parser.add_argument("--season", type=int, default=2026)
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Promote the existing cached response without a live request.",
    )
    parser.add_argument(
        "--league",
        required=True,
        help=(
            "league_id to score projections under, e.g. rk_dynasty. Raw "
            "Sleeper projections are global; only Our Score depends on "
            "this league's scoring rules."
        ),
    )
    return parser.parse_args()


def clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value).strip())


def make_player_id(name: str, position: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_name(name)).strip("_")
    return f"{slug}_{position.lower()}"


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
        return {"schema_version": "1.0", "sources": {}}
    value = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        return {"schema_version": "1.0", "sources": {}}
    value.setdefault("schema_version", "1.0")
    value.setdefault("sources", {})
    return value


def update_failure_status(attempted_at: str, error: str) -> None:
    status = load_status()
    prior = status["sources"].get("sleeper_projections", {})
    prior.update(
        {
            "enabled": True,
            "last_attempt_at": attempted_at,
            "last_attempt_status": "failed",
            "last_error": error,
            "last_success_at": prior.get("last_success_at", ""),
            "data_as_of": prior.get("data_as_of", ""),
        }
    )
    status["sources"]["sleeper_projections"] = prior
    atomic_write_json(status, STATUS_PATH)


def load_alias_overrides(valid_ids: set[str]) -> dict[tuple[str, str], str]:
    overrides = pd.read_csv(ALIAS_OVERRIDES_PATH, dtype=str).fillna("")
    sleeper = overrides[overrides["source"].eq("Sleeper")]
    result: dict[tuple[str, str], str] = {}
    for row in sleeper.itertuples(index=False):
        if row.player_id not in valid_ids:
            raise ValueError(
                f"Sleeper alias override references unknown player_id: {row.player_id}"
            )
        result[(row.normalized_source_name, row.position)] = row.player_id
    return result


def assign_canonical_ids(
    projections: pd.DataFrame,
    attempted_at: str,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    master = pd.read_csv(PLAYER_MASTER_PATH, dtype=str).fillna("")
    if "identity_source" not in master.columns:
        master["identity_source"] = "legacy_fantasypros"

    existing_ids = set(master["player_id"])
    existing_keys = {
        (row.normalized_name, row.position): row.player_id
        for row in master.itertuples(index=False)
    }
    overrides = load_alias_overrides(existing_ids)
    matched = match_registry(projections)
    new_rows: list[dict[str, str]] = []

    for index, row in matched.iterrows():
        if clean_text(row.get("registry_player_id")):
            continue

        key = (clean_text(row["normalized_name"]), clean_text(row["position"]))
        override_id = overrides.get(key)
        if override_id:
            matched.at[index, "registry_player_id"] = override_id
            matched.at[index, "registry_name"] = master.loc[
                master["player_id"].eq(override_id),
                "canonical_name",
            ].iloc[0]
            matched.at[index, "match_status"] = "manual_alias"
            continue

        existing_id = existing_keys.get(key)
        if existing_id:
            matched.at[index, "registry_player_id"] = existing_id
            matched.at[index, "match_status"] = "exact_name_position"
            continue

        player_id = make_player_id(row["player_name"], row["position"])
        if player_id in existing_ids:
            player_id = f"{player_id}_sleeper_{row['sleeper_player_id']}"

        existing_ids.add(player_id)
        existing_keys[key] = player_id
        matched.at[index, "registry_player_id"] = player_id
        matched.at[index, "registry_name"] = row["player_name"]
        matched.at[index, "match_status"] = "new_sleeper_identity"
        new_rows.append(
            {
                "player_id": player_id,
                "canonical_name": row["player_name"],
                "normalized_name": row["normalized_name"],
                "position": row["position"],
                "team": row["team"],
                "identity_source": "Sleeper",
            }
        )

    if new_rows:
        master = pd.concat([master, pd.DataFrame(new_rows)], ignore_index=True)

    sleeper_team_by_id = (
        matched[matched["registry_player_id"].fillna("").ne("")]
        .drop_duplicates("registry_player_id")
        .set_index("registry_player_id")["team"]
        .to_dict()
    )
    master["team"] = [
        clean_text(sleeper_team_by_id.get(player_id)) or clean_text(team)
        for player_id, team in zip(master["player_id"], master["team"])
    ]
    master = (
        master.drop_duplicates("player_id", keep="first")
        .sort_values(["position", "canonical_name", "player_id"])
        .reset_index(drop=True)
    )

    matched["player_id"] = matched["registry_player_id"]
    matched["promoted_at"] = attempted_at
    return matched, master, len(new_rows)


def validate_outputs(
    projections: pd.DataFrame,
    scored: pd.DataFrame,
) -> list[str]:
    errors: list[str] = []
    for position, minimum in MINIMUM_POSITION_COUNTS.items():
        count = int((projections["position"] == position).sum())
        if count < minimum:
            errors.append(f"{position} has {count} rows; expected at least {minimum}")

    if projections["sleeper_player_id"].duplicated().any():
        errors.append("Sleeper projections contain duplicate player IDs")
    if projections["player_id"].fillna("").eq("").any():
        errors.append("One or more Sleeper projections lack a canonical player ID")
    if scored["player_id"].fillna("").eq("").any():
        errors.append("One or more scored rows lack a canonical player ID")

    incomplete_non_k = scored[
        scored["position"].ne("K") & scored["score_complete"].eq(False)
    ]
    if not incomplete_non_k.empty:
        errors.append(
            f"{len(incomplete_non_k)} non-kicker scores are marked incomplete"
        )
    return errors


def main() -> int:
    args = parse_args()
    attempted_at = datetime.now().isoformat(timespec="seconds")
    league_id = args.league
    scored_path = league_paths.league_db_path(league_id, "scored_projections.csv")

    try:
        league = league_paths.load_league_config(league_id)
        fart = read_json(FART_CONFIG_PATH)
        cache_path = POC_OUTPUT_DIR / f"sleeper_{args.season}_projections.json"
        if args.cache_only and not cache_path.exists():
            raise FileNotFoundError(
                f"--cache-only requested but no cache exists: {cache_path}"
            )
        payload, response_source = fetch_or_read_cache(
            args.season,
            refresh=not args.cache_only,
        )
        normalized = normalize_payload(payload, args.season)
        projections, master, new_identity_count = assign_canonical_ids(
            normalized,
            attempted_at,
        )

        scored = pd.DataFrame(
            [
                score_row(row, league, fart)
                for _, row in projections.iterrows()
            ]
        )
        scored["player_id"] = scored["registry_player_id"]
        scored["projection_source"] = "Sleeper"
        scored["promoted_at"] = attempted_at

        errors = validate_outputs(projections, scored)
        if errors:
            raise RuntimeError("; ".join(errors))

        exceptions = projections[
            projections["match_status"].eq("not_matched")
        ].copy()
        data_as_of = clean_text(projections["source_updated_at"].max())
        position_counts = {
            position: int((projections["position"] == position).sum())
            for position in FART_POSITIONS
        }

        atomic_write_csv(projections, PROJECTIONS_PATH)
        atomic_write_csv(scored, scored_path)
        atomic_write_csv(master, PLAYER_MASTER_PATH)
        atomic_write_csv(exceptions, EXCEPTIONS_PATH)

        status = load_status()
        status["sources"]["sleeper_projections"] = {
            "enabled": True,
            "last_attempt_at": attempted_at,
            "last_attempt_status": "success",
            "last_success_at": attempted_at,
            "last_error": "",
            "data_as_of": data_as_of,
            "response_source": response_source,
            "projection_rows": len(projections),
            "position_counts": position_counts,
            "new_player_identities": new_identity_count,
            "incomplete_kicker_scores": int(
                (
                    scored["position"].eq("K")
                    & scored["score_complete"].eq(False)
                ).sum()
            ),
            "canonical_projection_path": PROJECTIONS_PATH.relative_to(PROJECT_ROOT).as_posix(),
            "canonical_score_path": scored_path.relative_to(PROJECT_ROOT).as_posix(),
        }
        atomic_write_json(status, STATUS_PATH)

        report_lines = [
            "SLEEPER PROJECTION VALIDATION",
            "",
            f"Promoted at: {attempted_at}",
            f"Response source: {response_source}",
            f"Data as of: {data_as_of}",
            f"Projection rows: {len(projections)}",
            f"Scored rows: {len(scored)}",
            f"New player identities: {new_identity_count}",
            f"Unmatched rows: {len(exceptions)}",
            f"Incomplete kicker scores: {status['sources']['sleeper_projections']['incomplete_kicker_scores']}",
            "",
            "POSITION COUNTS",
            "\n".join(
                f"{position}: {count}"
                for position, count in position_counts.items()
            ),
            "",
            "VALIDATION RESULT",
            "PASS",
        ]
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

        print("Sleeper production projection update passed.")
        print(f"Response source: {response_source}")
        print(f"Projection rows: {len(projections):,}")
        print(f"Scored rows: {len(scored):,}")
        print(f"New player identities: {new_identity_count:,}")
        print(f"Unmatched rows: {len(exceptions):,}")
        print(f"Canonical projections: {PROJECTIONS_PATH}")
        print(f"Canonical scores: {scored_path}")
        print(f"Source status: {STATUS_PATH}")
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            update_failure_status(attempted_at, message)
        except Exception as status_exc:
            print(f"Could not update source failure status: {status_exc}")
        print("Sleeper production projection update failed safely.")
        print(message)
        print("Last successful canonical projections and scores were preserved.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
