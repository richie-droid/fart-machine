from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_ROOT = (
    PROJECT_ROOT
    / "02_system"
    / "database"
    / "ranking_snapshots"
)

SNAPSHOT_COLUMNS = [
    "player_id",
    "position",
    "our_score",
    "overall_rank",
    "position_rank",
    "movement_rank",
    "dynasty_ecr",
    "boone_rank",
]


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


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


def parse_timestamp(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def movement_rank(frame: pd.DataFrame) -> pd.Series:
    overall = pd.to_numeric(frame["overall_rank"], errors="coerce")
    position = pd.to_numeric(frame["position_rank"], errors="coerce")
    return overall.where(
        frame["position"].isin(["QB", "RB", "WR", "TE"]),
        position,
    ).astype("Int64")


def compact_snapshot(rankings: pd.DataFrame) -> pd.DataFrame:
    compact = rankings[
        [
            "player_id",
            "position",
            "our_score",
            "overall_rank",
            "position_rank",
            "dynasty_ecr",
            "boone_rank",
        ]
    ].copy()
    compact["movement_rank"] = movement_rank(rankings)
    compact = compact[SNAPSHOT_COLUMNS]
    return compact.sort_values("player_id").reset_index(drop=True)


def rank_fingerprint(snapshot: pd.DataFrame) -> str:
    rank_state = snapshot[
        ["player_id", "position", "overall_rank", "position_rank"]
    ].astype("string")
    payload = rank_state.fillna("").to_csv(
        index=False,
        lineterminator="\n",
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_index(league_id: str) -> tuple[Path, dict[str, Any]]:
    index_path = SNAPSHOT_ROOT / league_id / "snapshot_index.json"
    if not index_path.exists():
        return (
            index_path,
            {
                "schema_version": "1.0",
                "league_id": league_id,
                "preseason_baseline_snapshot_id": "",
                "snapshots": [],
            },
        )
    value = json.loads(index_path.read_text(encoding="utf-8"))
    value.setdefault("schema_version", "1.0")
    value.setdefault("league_id", league_id)
    value.setdefault("preseason_baseline_snapshot_id", "")
    value.setdefault("snapshots", [])
    value["snapshots"] = sorted(
        value["snapshots"],
        key=lambda row: row["snapshot_at"],
    )
    return index_path, value


def load_snapshot(entry: dict[str, Any] | None) -> pd.DataFrame | None:
    if not entry:
        return None
    path = PROJECT_ROOT / entry["path"].replace("\\", "/")
    if not path.exists():
        raise FileNotFoundError(f"ranking snapshot is missing: {path}")
    return pd.read_csv(path, dtype=str).fillna("")


def movement_from_reference(
    current: pd.DataFrame,
    reference: pd.DataFrame | None,
) -> pd.Series:
    result = pd.Series(pd.NA, index=current.index, dtype="Int64")
    if reference is None:
        return result
    reference_rank = (
        reference.set_index("player_id")["movement_rank"]
        .replace("", pd.NA)
    )
    prior = pd.to_numeric(
        current["player_id"].map(reference_rank),
        errors="coerce",
    )
    current_rank = pd.to_numeric(
        current["movement_rank"],
        errors="coerce",
    )
    valid = prior.notna() & current_rank.notna()
    result.loc[valid] = (
        prior.loc[valid] - current_rank.loc[valid]
    ).astype("Int64")
    return result


def source_freshness(status: dict[str, Any]) -> dict[str, str]:
    sources = status.get("sources", {})
    return {
        source: str(sources.get(source, {}).get("data_as_of", ""))
        for source in ("sleeper_projections", "dynastyprocess", "boone")
    }


def canonical_inputs_complete(
    status: dict[str, Any],
    snapshot: pd.DataFrame,
) -> bool:
    sources = status.get("sources", {})
    source_successes_exist = all(
        bool(sources.get(source, {}).get("last_success_at"))
        for source in ("sleeper_projections", "dynastyprocess", "boone")
    )
    projected = int(snapshot["movement_rank"].notna().sum())
    return source_successes_exist and projected >= 600


def prepare_snapshot_plan(
    rankings: pd.DataFrame,
    status: dict[str, Any],
    league_id: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    index_path, index = load_index(league_id)
    entries = list(index["snapshots"])
    current = compact_snapshot(rankings)
    fingerprint = rank_fingerprint(current)
    now = utc_now()
    create_snapshot = not entries or entries[-1]["rank_fingerprint"] != fingerprint

    if create_snapshot:
        snapshot_id = now.strftime("%Y%m%dT%H%M%S%fZ")
        snapshot_path = (
            SNAPSHOT_ROOT / league_id / f"{snapshot_id}.csv"
        )
        complete = canonical_inputs_complete(status, current)
        current_entry = {
            "snapshot_id": snapshot_id,
            "snapshot_at": iso_utc(now),
            "path": snapshot_path.relative_to(PROJECT_ROOT).as_posix(),
            "rank_fingerprint": fingerprint,
            "complete": complete,
            "player_rows": len(current),
            "ranked_rows": int(current["movement_rank"].notna().sum()),
            "source_data_as_of": source_freshness(status),
        }
        prior_entry = entries[-1] if entries else None
        entries.append(current_entry)
        if complete and not index["preseason_baseline_snapshot_id"]:
            index["preseason_baseline_snapshot_id"] = snapshot_id
            current_entry["preseason_baseline"] = True
        else:
            current_entry["preseason_baseline"] = False
        index["snapshots"] = entries
    else:
        current_entry = entries[-1]
        snapshot_id = current_entry["snapshot_id"]
        snapshot_path = PROJECT_ROOT / current_entry["path"].replace("\\", "/")
        prior_entry = entries[-2] if len(entries) > 1 else None

    current_time = parse_timestamp(current_entry["snapshot_at"])
    seven_day_cutoff = current_time - timedelta(days=7)
    seven_day_candidates = [
        entry
        for entry in entries
        if entry["snapshot_id"] != current_entry["snapshot_id"]
        and parse_timestamp(entry["snapshot_at"]) <= seven_day_cutoff
    ]
    seven_day_entry = seven_day_candidates[-1] if seven_day_candidates else None
    baseline_id = index.get("preseason_baseline_snapshot_id", "")
    baseline_entry = next(
        (
            entry
            for entry in entries
            if entry["snapshot_id"] == baseline_id
        ),
        None,
    )

    prior = load_snapshot(prior_entry)
    seven_day = load_snapshot(seven_day_entry)
    baseline = (
        current
        if baseline_entry
        and baseline_entry["snapshot_id"] == current_entry["snapshot_id"]
        else load_snapshot(baseline_entry)
    )

    ranked = rankings.copy()
    current_by_id = current.set_index("player_id")
    ranked["movement_rank"] = (
        ranked["player_id"]
        .map(current_by_id["movement_rank"])
        .astype("Int64")
    )

    def aligned_change(reference: pd.DataFrame | None) -> pd.Series:
        change = movement_from_reference(current, reference)
        by_id = pd.Series(
            change.array,
            index=current["player_id"],
            dtype="Int64",
        )
        return pd.Series(
            ranked["player_id"].map(by_id).array,
            index=ranked.index,
            dtype="Int64",
        )

    ranked["change_since_prior_refresh"] = aligned_change(prior)
    ranked["seven_day_change"] = aligned_change(seven_day)
    ranked["preseason_change"] = aligned_change(baseline)
    ranked["current_snapshot_id"] = current_entry["snapshot_id"]
    ranked["prior_snapshot_id"] = (
        prior_entry["snapshot_id"] if prior_entry else ""
    )
    ranked["seven_day_snapshot_id"] = (
        seven_day_entry["snapshot_id"] if seven_day_entry else ""
    )
    ranked["preseason_baseline_snapshot_id"] = baseline_id

    plan = {
        "create_snapshot": create_snapshot,
        "snapshot_frame": current,
        "snapshot_path": snapshot_path,
        "index_path": index_path,
        "index": index,
        "current_entry": current_entry,
        "prior_entry": prior_entry,
        "seven_day_entry": seven_day_entry,
        "baseline_entry": baseline_entry,
    }
    return ranked, plan


def commit_snapshot_plan(plan: dict[str, Any]) -> None:
    if plan["create_snapshot"]:
        atomic_write_csv(plan["snapshot_frame"], plan["snapshot_path"])
        atomic_write_json(plan["index"], plan["index_path"])
