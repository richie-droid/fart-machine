from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import pandas as pd
import requests

from parse_boone_rankings import (
    EXPECTED_HEADERS,
    clean_text,
    normalize_name,
    numeric,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = PROJECT_ROOT / "00_admin"
DATABASE_DIR = PROJECT_ROOT / "02_system" / "database"
RAW_DIR = PROJECT_ROOT / "02_system" / "raw" / "yahoo"
LOG_DIR = PROJECT_ROOT / "logs"

SOURCE_CONFIG_PATH = ADMIN_DIR / "source_config.json"
ALIAS_OVERRIDES_PATH = ADMIN_DIR / "player_alias_overrides.csv"
PLAYER_MASTER_PATH = DATABASE_DIR / "player_master.csv"
RANKINGS_PATH = DATABASE_DIR / "boone_dynasty_rankings.csv"
STATUS_PATH = DATABASE_DIR / "source_status.json"
RAW_CACHE_PATH = RAW_DIR / "boone_dynasty_tables.json"
EXCEPTIONS_PATH = LOG_DIR / "boone_ranking_match_exceptions.csv"
REPORT_PATH = LOG_DIR / "boone_ranking_update_validation.txt"

POSITIONS = ("QB", "RB", "WR", "TE")
MINIMUM_POSITION_COUNTS = {
    "QB": 50,
    "RB": 70,
    "WR": 90,
    "TE": 60,
}


class YahooArticleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self.tables: list[list[list[str]]] = []
        self.title = ""
        self.published = ""

        self._anchor_href = ""
        self._anchor_parts: list[str] | None = None
        self._heading_parts: list[str] | None = None
        self._time_parts: list[str] | None = None
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell_parts: list[str] | None = None

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        tag = tag.lower()
        attributes = dict(attrs)
        if tag == "a":
            self._anchor_href = clean_text(attributes.get("href"))
            self._anchor_parts = []
        elif tag == "h1":
            self._heading_parts = []
        elif tag == "time":
            self._time_parts = []
        elif tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"th", "td"} and self._row is not None:
            self._cell_parts = []

    def handle_data(self, data: str) -> None:
        if self._anchor_parts is not None:
            self._anchor_parts.append(data)
        if self._heading_parts is not None:
            self._heading_parts.append(data)
        if self._time_parts is not None:
            self._time_parts.append(data)
        if self._cell_parts is not None:
            self._cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "a" and self._anchor_parts is not None:
            text = clean_text(" ".join(self._anchor_parts))
            if self._anchor_href:
                self.links.append({"text": text, "href": self._anchor_href})
            self._anchor_href = ""
            self._anchor_parts = None
        elif tag == "h1" and self._heading_parts is not None:
            if not self.title:
                self.title = clean_text(" ".join(self._heading_parts))
            self._heading_parts = None
        elif tag == "time" and self._time_parts is not None:
            if not self.published:
                self.published = clean_text(" ".join(self._time_parts))
            self._time_parts = None
        elif tag in {"th", "td"} and self._cell_parts is not None:
            if self._row is not None:
                self._row.append(clean_text(" ".join(self._cell_parts)))
            self._cell_parts = None
        elif tag == "tr" and self._row is not None:
            if self._table is not None and self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Discover, capture, and normalize Justin Boone's current Yahoo "
            "dynasty ranking tables while preserving last-successful data."
        )
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Promote the existing JSON capture without making live requests.",
    )
    return parser.parse_args()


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
    prior = status["sources"].get("boone", {})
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
    status["sources"]["boone"] = prior
    atomic_write_json(status, STATUS_PATH)


def source_settings() -> dict[str, Any]:
    config = json.loads(SOURCE_CONFIG_PATH.read_text(encoding="utf-8"))
    source = config["required_sources"]["boone"]
    if not source.get("enabled"):
        raise ValueError("Boone is disabled in source_config.json")
    return source


def request_page(url: str) -> tuple[str, str]:
    response = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": "fantasy-helper/1.0 (personal fantasy rankings tool)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )
    response.raise_for_status()
    return response.text, response.url


def parse_article(html: str, final_url: str) -> dict[str, Any]:
    parser = YahooArticleParser()
    parser.feed(html)
    return {
        "url": final_url,
        "title": parser.title,
        "published": parser.published,
        "tables": parser.tables,
        "links": parser.links,
    }


def identify_position(page: dict[str, Any]) -> str:
    if len(page["tables"]) != 1 or not page["tables"][0]:
        return ""
    headers = [clean_text(value) for value in page["tables"][0][0]]
    if headers == EXPECTED_HEADERS["QB"]:
        return "QB"
    if headers == EXPECTED_HEADERS["TE"]:
        return "TE"
    if headers == EXPECTED_HEADERS["RB"]:
        title = f" {clean_text(page.get('title')).upper()} "
        url = clean_text(page.get("url")).lower()
        if " RB " in title or "-rb-" in url or "running-back" in url:
            return "RB"
        if " WR " in title or "-wr-" in url or "wide-receiver" in url:
            return "WR"
    return ""


def discover_and_capture(seed_url: str) -> tuple[dict[str, Any], int]:
    seed_html, seed_final_url = request_page(seed_url)
    seed_page = parse_article(seed_html, seed_final_url)
    seed_position = identify_position(seed_page)
    if not seed_position:
        raise ValueError("Boone discovery seed does not contain a recognized table")

    discovered: dict[str, str] = {}
    for link in seed_page["links"]:
        label = clean_text(link["text"]).upper()
        href = clean_text(link["href"])
        if label in POSITIONS and "/fantasy/article/" in href:
            discovered.setdefault(label, urljoin(seed_final_url, href))

    if set(discovered) != set(POSITIONS):
        missing = sorted(set(POSITIONS) - set(discovered))
        raise ValueError(
            "Boone discovery seed is missing positional links: "
            + ", ".join(missing)
        )

    pages: dict[str, dict[str, Any]] = {
        seed_position: {
            "position": seed_position,
            "url": seed_page["url"],
            "published": seed_page["published"],
            "tables": seed_page["tables"],
            "title": seed_page["title"],
        }
    }
    request_count = 1

    for position in POSITIONS:
        if position in pages:
            continue
        html, final_url = request_page(discovered[position])
        request_count += 1
        page = parse_article(html, final_url)
        actual_position = identify_position(page)
        if actual_position != position:
            raise ValueError(
                f"{position} link returned a {actual_position or 'unrecognized'} table"
            )
        pages[position] = {
            "position": position,
            "url": page["url"],
            "published": page["published"],
            "tables": page["tables"],
            "title": page["title"],
        }

    captured_at = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    return (
        {
            "captured_at": captured_at,
            "source": "Yahoo Sports / Justin Boone dynasty rankings",
            "discovery_seed_url": seed_url,
            "pages": pages,
        },
        request_count,
    )


def normalize_capture(payload: dict[str, Any]) -> pd.DataFrame:
    pages = payload.get("pages", {})
    records: list[dict[str, Any]] = []
    failures: list[str] = []

    for position, expected_headers in EXPECTED_HEADERS.items():
        page = pages.get(position)
        if not isinstance(page, dict):
            failures.append(f"missing {position} page")
            continue

        tables = page.get("tables", [])
        if len(tables) != 1 or not tables[0]:
            failures.append(f"{position} page does not contain exactly one table")
            continue

        rows = tables[0]
        headers = [clean_text(value) for value in rows[0]]
        if headers != expected_headers:
            failures.append(
                f"{position} headers changed: {headers}; expected {expected_headers}"
            )
            continue

        for row in rows[1:]:
            values = [clean_text(value) for value in row]
            if len(values) != len(headers):
                failures.append(
                    f"{position} row has {len(values)} cells; expected {len(headers)}"
                )
                continue

            mapped = dict(zip(headers, values))
            one_qb_value = numeric(mapped.get("1QB"))
            two_qb_value = numeric(mapped.get("2QB"))
            ppr_value = numeric(mapped.get("PPR"))
            if position == "QB":
                boone_value = (
                    None
                    if one_qb_value is None or two_qb_value is None
                    else (one_qb_value + two_qb_value) / 2
                )
            else:
                boone_value = ppr_value

            records.append(
                {
                    "player_name": mapped["Player"],
                    "normalized_name": normalize_name(mapped["Player"]),
                    "position": position,
                    "position_rank": numeric(mapped["Rank"]),
                    "trade_value_1qb": one_qb_value,
                    "trade_value_2qb": two_qb_value,
                    "trade_value_ppr": ppr_value,
                    "trade_value_te_premium": numeric(mapped.get("TE Prem.")),
                    "boone_value": boone_value,
                    "source": "Yahoo Sports / Justin Boone",
                    "ranking_type": "dynasty",
                    "published": clean_text(page.get("published")),
                    "captured_at": clean_text(payload.get("captured_at")),
                    "source_url": clean_text(page.get("url")),
                }
            )

    if failures:
        raise ValueError("; ".join(failures))
    rankings = pd.DataFrame(records)
    if rankings.empty:
        raise ValueError("No Boone ranking rows were parsed")

    rankings["boone_overall_rank"] = (
        rankings["boone_value"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )
    rankings["position_rank"] = rankings["position_rank"].astype("Int64")
    return rankings.sort_values(
        ["boone_overall_rank", "position", "position_rank", "player_name"]
    ).reset_index(drop=True)


def make_player_id(name: str, position: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_name(name)).strip("_")
    return f"{slug}_{position.lower()}"


def load_alias_overrides(
    valid_ids: set[str],
) -> dict[tuple[str, str], str]:
    overrides = pd.read_csv(ALIAS_OVERRIDES_PATH, dtype=str).fillna("")
    source_rows = overrides[overrides["source"].eq("Boone")]
    result: dict[tuple[str, str], str] = {}
    for row in source_rows.itertuples(index=False):
        if row.player_id not in valid_ids:
            raise ValueError(
                f"Boone alias override references unknown player_id: {row.player_id}"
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
    player_ids: list[str] = []
    match_statuses: list[str] = []
    new_rows: list[dict[str, str]] = []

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
            player_id = f"{player_id}_boone_{len(new_rows) + 1}"
        existing_ids.add(player_id)
        existing_keys[key] = player_id
        player_ids.append(player_id)
        match_statuses.append("new_boone_identity")
        new_rows.append(
            {
                "player_id": player_id,
                "canonical_name": row.player_name,
                "normalized_name": row.normalized_name,
                "position": row.position,
                "team": "",
                "identity_source": "Boone",
            }
        )

    result = rankings.copy()
    result["player_id"] = player_ids
    result["match_status"] = match_statuses
    if new_rows:
        master = pd.concat([master, pd.DataFrame(new_rows)], ignore_index=True)
    master = (
        master.drop_duplicates("player_id", keep="first")
        .sort_values(["position", "canonical_name", "player_id"])
        .reset_index(drop=True)
    )
    return result, master, len(new_rows)


def validate_outputs(
    payload: dict[str, Any],
    rankings: pd.DataFrame,
) -> list[str]:
    errors: list[str] = []
    if set(payload.get("pages", {})) != set(POSITIONS):
        errors.append("capture does not contain exactly QB, RB, WR, and TE pages")
    for position, minimum in MINIMUM_POSITION_COUNTS.items():
        count = int(rankings["position"].eq(position).sum())
        if count < minimum:
            errors.append(f"{position} has {count} rows; expected at least {minimum}")
    if len(rankings) < 300:
        errors.append(f"only {len(rankings)} rows; expected at least 300")
    if rankings["player_id"].eq("").any():
        errors.append("one or more ranking rows lack a canonical player ID")
    if rankings["player_id"].duplicated().any():
        errors.append("ranking rows contain duplicate canonical player IDs")
    if rankings["boone_value"].isna().any():
        errors.append("one or more ranking rows lack Boone Value")
    duplicate_keys = rankings.duplicated(
        subset=["normalized_name", "position"],
        keep=False,
    )
    if duplicate_keys.any():
        errors.append("ranking rows contain duplicate normalized name/position keys")
    if rankings["published"].eq("").any():
        errors.append("one or more ranking rows lack a published date")
    return errors


def main() -> int:
    args = parse_args()
    attempted_at = datetime.now().isoformat(timespec="seconds")

    try:
        settings = source_settings()
        if args.cache_only:
            if not RAW_CACHE_PATH.exists():
                raise FileNotFoundError(
                    f"--cache-only requested but no cache exists: {RAW_CACHE_PATH}"
                )
            payload = json.loads(RAW_CACHE_PATH.read_text(encoding="utf-8"))
            response_source = "cache"
            request_count = 0
        else:
            payload, request_count = discover_and_capture(
                clean_text(settings["discovery_seed_url"])
            )
            response_source = "live"

        rankings = normalize_capture(payload)
        rankings, master, new_identity_count = assign_canonical_ids(rankings)
        errors = validate_outputs(payload, rankings)
        if errors:
            raise RuntimeError("; ".join(errors))

        exceptions = rankings[rankings["player_id"].eq("")].copy()
        position_counts = {
            position: int(rankings["position"].eq(position).sum())
            for position in POSITIONS
        }
        published_dates = sorted(set(rankings["published"]))
        data_as_of = " | ".join(published_dates)

        atomic_write_json(payload, RAW_CACHE_PATH)
        atomic_write_csv(rankings, RANKINGS_PATH)
        atomic_write_csv(master, PLAYER_MASTER_PATH)
        atomic_write_csv(exceptions, EXCEPTIONS_PATH)

        status = load_status()
        status["sources"]["boone"] = {
            "enabled": True,
            "last_attempt_at": attempted_at,
            "last_attempt_status": "success",
            "last_success_at": attempted_at,
            "last_error": "",
            "data_as_of": data_as_of,
            "response_source": response_source,
            "request_count": request_count,
            "ranking_rows": len(rankings),
            "position_counts": position_counts,
            "new_player_identities": new_identity_count,
            "discovery_seed_url": clean_text(settings["discovery_seed_url"]),
            "canonical_ranking_path": RANKINGS_PATH.relative_to(
                PROJECT_ROOT
            ).as_posix(),
            "raw_cache_path": RAW_CACHE_PATH.relative_to(PROJECT_ROOT).as_posix(),
            "page_urls": {
                position: clean_text(payload["pages"][position]["url"])
                for position in POSITIONS
            },
        }
        atomic_write_json(status, STATUS_PATH)

        report_lines = [
            "BOONE/YAHOO RANKING UPDATE VALIDATION",
            "",
            f"Attempted at: {attempted_at}",
            f"Response source: {response_source}",
            f"Live requests: {request_count}",
            f"Data as of: {data_as_of}",
            f"Ranking rows: {len(rankings)}",
            f"New player identities: {new_identity_count}",
            f"Unmatched rows: {len(exceptions)}",
            "",
            "POSITION COUNTS",
            "\n".join(
                f"{position}: {count}"
                for position, count in position_counts.items()
            ),
            "",
            "VALUE METHOD",
            "QB: mean of 1QB and 2QB trade values",
            "RB/WR/TE: PPR trade value",
            "Overall rank: descending Boone Value; ties share the minimum rank",
            "",
            "VALIDATION RESULT",
            "PASS",
        ]
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

        print("Boone/Yahoo production ranking update passed.")
        print(f"Response source: {response_source}")
        print(f"Live requests: {request_count}")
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
        print("Boone/Yahoo production ranking update failed safely.")
        print(message)
        print("Last successful capture and canonical rankings were preserved.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
