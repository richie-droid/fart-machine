from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = PROJECT_ROOT / "00_admin"
DATABASE_DIR = PROJECT_ROOT / "02_system" / "database"
RAW_DIR = PROJECT_ROOT / "02_system" / "raw" / "dynastyprocess"
LOG_DIR = PROJECT_ROOT / "logs"

SOURCE_CONFIG_PATH = ADMIN_DIR / "source_config.json"
PLAYER_MASTER_PATH = DATABASE_DIR / "player_master.csv"
RANKINGS_PATH = DATABASE_DIR / "dynastyprocess_current_rankings.csv"
STATUS_PATH = DATABASE_DIR / "source_status.json"
RAW_CACHE_PATH = RAW_DIR / "values-players.csv"
EXCEPTIONS_PATH = LOG_DIR / "dynastyprocess_ranking_match_exceptions.csv"
REPORT_PATH = LOG_DIR / "dynastyprocess_ranking_validation.txt"
ALIAS_OVERRIDES_PATH = ADMIN_DIR / "player_alias_overrides.csv"

SUPPORTED_POSITIONS = ("QB", "RB", "WR", "TE")
REQUIRED_COLUMNS = {
    "player",
    "pos",
    "team",
    "age",
    "draft_year",
    "ecr_1qb",
    "ecr_2qb",
    "ecr_pos",
    "value_1qb",
    "value_2qb",
    "scrape_date",
    "fp_id",
}
MINIMUM_POSITION_COUNTS = {
    "QB": 50,
    "RB": 100,
    "WR": 150,
    "TE": 60,
}
TEAM_ALIASES = {
    "JAX": "JAC",
    "WSH": "WAS",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Update canonical DynastyProcess rankings while preserving the "
            "last successful data on any fetch or validation failure."
        )
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Promote the existing raw cache without making a live request.",
    )
    return parser.parse_args()


def clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value).strip())


def normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", clean_text(value))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[.'\u2019\-]", " ", text)
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    text = re.sub(r"[^a-z0-9 ]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def make_player_id(name: str, position: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_name(name)).strip("_")
    return f"{slug}_{position.lower()}"


def atomic_write_bytes(value: bytes, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="wb",
        suffix=".tmp",
        prefix=f"{path.stem}_",
        dir=path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            handle.write(value)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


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
    prior = status["sources"].get("dynastyprocess", {})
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
    status["sources"]["dynastyprocess"] = prior
    atomic_write_json(status, STATUS_PATH)


def source_settings() -> dict[str, Any]:
    config = json.loads(SOURCE_CONFIG_PATH.read_text(encoding="utf-8"))
    source = config["required_sources"]["dynastyprocess"]
    if not source.get("enabled"):
        raise ValueError("DynastyProcess is disabled in source_config.json")
    return source


def fetch_or_read_cache(
    source_url: str,
    cache_only: bool,
) -> tuple[bytes, str]:
    if cache_only:
        if not RAW_CACHE_PATH.exists():
            raise FileNotFoundError(
                f"--cache-only requested but no cache exists: {RAW_CACHE_PATH}"
            )
        return RAW_CACHE_PATH.read_bytes(), "cache"

    request = Request(
        source_url,
        headers={
            "User-Agent": "fantasy-helper/1.0 (personal fantasy rankings tool)",
            "Accept": "text/csv,text/plain;q=0.9,*/*;q=0.8",
        },
    )
    with urlopen(request, timeout=30) as response:
        payload = response.read()
    return payload, "live"


def numeric_column(frame: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(frame[column], errors="coerce")


def normalize_payload(payload: bytes, attempted_at: str) -> pd.DataFrame:
    raw = pd.read_csv(io.BytesIO(payload), dtype=str).fillna("")
    missing = sorted(REQUIRED_COLUMNS - set(raw.columns))
    if missing:
        raise ValueError(
            f"DynastyProcess data is missing columns: {', '.join(missing)}"
        )

    raw["position"] = raw["pos"].map(clean_text).str.upper()
    raw = raw[raw["position"].isin(SUPPORTED_POSITIONS)].copy()
    raw["player_name"] = raw["player"].map(clean_text)
    raw["normalized_name"] = raw["player_name"].map(normalize_name)
    raw["team"] = (
        raw["team"]
        .map(clean_text)
        .str.upper()
        .map(lambda value: TEAM_ALIASES.get(value, value))
    )

    ecr_1qb = numeric_column(raw, "ecr_1qb")
    ecr_2qb = numeric_column(raw, "ecr_2qb")
    normalized = pd.DataFrame(
        {
            "dynastyprocess_fp_id": raw["fp_id"].map(clean_text),
            "player_name": raw["player_name"],
            "normalized_name": raw["normalized_name"],
            "position": raw["position"],
            "team": raw["team"],
            "age": numeric_column(raw, "age"),
            "draft_year": numeric_column(raw, "draft_year").astype("Int64"),
            "ecr_1qb": ecr_1qb,
            "ecr_2qb": ecr_2qb,
            "dynasty_ecr": ((ecr_1qb + ecr_2qb) / 2).round(2),
            "ecr_position": numeric_column(raw, "ecr_pos"),
            "value_1qb": numeric_column(raw, "value_1qb"),
            "value_2qb": numeric_column(raw, "value_2qb"),
            "scrape_date": raw["scrape_date"].map(clean_text),
            "source": "DynastyProcess",
            "ranking_type": "dynasty",
            "ecr_method": "mean_1qb_and_2qb",
            "promoted_at": attempted_at,
        }
    )
    return normalized


def load_alias_overrides(
    valid_ids: set[str],
) -> dict[tuple[str, str], str]:
    overrides = pd.read_csv(ALIAS_OVERRIDES_PATH, dtype=str).fillna("")
    source_rows = overrides[overrides["source"].eq("DynastyProcess")]
    result: dict[tuple[str, str], str] = {}
    for row in source_rows.itertuples(index=False):
        if row.player_id not in valid_ids:
            raise ValueError(
                "DynastyProcess alias override references unknown player_id: "
                f"{row.player_id}"
            )
        result[(row.normalized_source_name, row.position)] = row.player_id
    return result


def assign_canonical_ids(
    rankings: pd.DataFrame,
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
    new_rows: list[dict[str, str]] = []
    player_ids: list[str] = []
    match_statuses: list[str] = []

    for row in rankings.itertuples(index=False):
        key = (row.normalized_name, row.position)
        override_id = overrides.get(key)
        existing_id = existing_keys.get(key)

        if override_id:
            player_ids.append(override_id)
            match_statuses.append("manual_alias")
            continue
        if existing_id:
            player_ids.append(existing_id)
            match_statuses.append("exact_name_position")
            continue

        player_id = make_player_id(row.player_name, row.position)
        if player_id in existing_ids:
            suffix = clean_text(row.dynastyprocess_fp_id) or str(len(new_rows) + 1)
            player_id = f"{player_id}_dynastyprocess_{suffix}"

        existing_ids.add(player_id)
        existing_keys[key] = player_id
        player_ids.append(player_id)
        match_statuses.append("new_dynastyprocess_identity")
        new_rows.append(
            {
                "player_id": player_id,
                "canonical_name": row.player_name,
                "normalized_name": row.normalized_name,
                "position": row.position,
                "team": row.team,
                "identity_source": "DynastyProcess",
            }
        )

    result = rankings.copy()
    result["player_id"] = player_ids
    result["match_status"] = match_statuses

    if new_rows:
        master = pd.concat([master, pd.DataFrame(new_rows)], ignore_index=True)

    source_team_by_id = (
        result.drop_duplicates("player_id").set_index("player_id")["team"].to_dict()
    )
    master["team"] = [
        clean_text(source_team_by_id.get(player_id)) or clean_text(team)
        for player_id, team in zip(master["player_id"], master["team"])
    ]
    master = (
        master.drop_duplicates("player_id", keep="first")
        .sort_values(["position", "canonical_name", "player_id"])
        .reset_index(drop=True)
    )
    return result, master, len(new_rows)


def validate_outputs(rankings: pd.DataFrame) -> list[str]:
    errors: list[str] = []
    if len(rankings) < 500:
        errors.append(f"only {len(rankings)} supported player rows; expected at least 500")
    for position, minimum in MINIMUM_POSITION_COUNTS.items():
        count = int(rankings["position"].eq(position).sum())
        if count < minimum:
            errors.append(f"{position} has {count} rows; expected at least {minimum}")
    if rankings["player_id"].eq("").any():
        errors.append("one or more ranking rows lack a canonical player ID")
    if rankings["player_id"].duplicated().any():
        errors.append("ranking rows contain duplicate canonical player IDs")
    if rankings["dynastyprocess_fp_id"].eq("").any():
        errors.append("one or more ranking rows lack the source fp_id")
    if rankings["dynastyprocess_fp_id"].duplicated().any():
        errors.append("ranking rows contain duplicate source fp_id values")
    if rankings["dynasty_ecr"].isna().any():
        errors.append("one or more ranking rows lack a calculated Dynasty ECR")
    if rankings["scrape_date"].eq("").any():
        errors.append("one or more ranking rows lack a scrape date")
    return errors


def main() -> int:
    args = parse_args()
    attempted_at = datetime.now().isoformat(timespec="seconds")

    try:
        settings = source_settings()
        source_url = clean_text(settings["source_url"])
        payload, response_source = fetch_or_read_cache(
            source_url,
            args.cache_only,
        )
        rankings = normalize_payload(payload, attempted_at)
        rankings, master, new_identity_count = assign_canonical_ids(rankings)
        errors = validate_outputs(rankings)
        if errors:
            raise RuntimeError("; ".join(errors))

        position_counts = {
            position: int(rankings["position"].eq(position).sum())
            for position in SUPPORTED_POSITIONS
        }
        data_as_of = clean_text(rankings["scrape_date"].max())
        exceptions = rankings[rankings["player_id"].eq("")].copy()

        atomic_write_bytes(payload, RAW_CACHE_PATH)
        atomic_write_csv(rankings, RANKINGS_PATH)
        atomic_write_csv(master, PLAYER_MASTER_PATH)
        atomic_write_csv(exceptions, EXCEPTIONS_PATH)

        status = load_status()
        status["sources"]["dynastyprocess"] = {
            "enabled": True,
            "last_attempt_at": attempted_at,
            "last_attempt_status": "success",
            "last_success_at": attempted_at,
            "last_error": "",
            "data_as_of": data_as_of,
            "response_source": response_source,
            "ranking_rows": len(rankings),
            "position_counts": position_counts,
            "new_player_identities": new_identity_count,
            "ecr_method": "mean_1qb_and_2qb",
            "source_url": source_url,
            "canonical_ranking_path": RANKINGS_PATH.relative_to(
                PROJECT_ROOT
            ).as_posix(),
            "raw_cache_path": RAW_CACHE_PATH.relative_to(PROJECT_ROOT).as_posix(),
        }
        atomic_write_json(status, STATUS_PATH)

        report_lines = [
            "DYNASTYPROCESS RANKING VALIDATION",
            "",
            f"Promoted at: {attempted_at}",
            f"Response source: {response_source}",
            f"Data as of: {data_as_of}",
            f"Ranking rows: {len(rankings)}",
            f"New player identities: {new_identity_count}",
            f"Unmatched rows: {len(exceptions)}",
            "Dynasty ECR method: mean of 1QB ECR and 2QB ECR",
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

        print("DynastyProcess production ranking update passed.")
        print(f"Response source: {response_source}")
        print(f"Ranking rows: {len(rankings):,}")
        print(f"Data as of: {data_as_of}")
        print(f"New player identities: {new_identity_count:,}")
        print(f"Unmatched rows: {len(exceptions):,}")
        print(f"Canonical rankings: {RANKINGS_PATH}")
        print(f"Source status: {STATUS_PATH}")
        return 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        try:
            update_failure_status(attempted_at, message)
        except Exception as status_exc:
            print(f"Could not update source failure status: {status_exc}")
        print("DynastyProcess production ranking update failed safely.")
        print(message)
        print("Last successful canonical rankings were preserved.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
