from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_PATH = (
    PROJECT_ROOT
    / "02_system"
    / "raw"
    / "yahoo"
    / "boone_dynasty_tables.json"
)
DATABASE_DIR = PROJECT_ROOT / "02_system" / "database"
LOG_DIR = PROJECT_ROOT / "logs"

OUTPUT_PATH = DATABASE_DIR / "boone_dynasty_rankings.csv"
REPORT_PATH = LOG_DIR / "boone_dynasty_parse.txt"

EXPECTED_HEADERS = {
    "QB": ["Rank", "Player", "1QB", "2QB"],
    "RB": ["Rank", "Player", "PPR"],
    "WR": ["Rank", "Player", "PPR"],
    "TE": ["Rank", "Player", "PPR", "TE Prem."],
}


def clean_text(value: object) -> str:
    if value is None:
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


def numeric(value: object) -> float | None:
    text = clean_text(value).replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def main() -> int:
    if not RAW_PATH.exists():
        print(f"Missing Boone browser capture: {RAW_PATH}")
        return 1

    payload = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    pages = payload.get("pages", {})
    records = []
    failures = []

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
            position_rank = numeric(mapped["Rank"])
            one_qb_value = numeric(mapped.get("1QB"))
            two_qb_value = numeric(mapped.get("2QB"))
            ppr_value = numeric(mapped.get("PPR"))
            te_premium_value = numeric(mapped.get("TE Prem."))

            if position == "QB":
                if one_qb_value is None or two_qb_value is None:
                    boone_value = None
                else:
                    boone_value = (one_qb_value + two_qb_value) / 2
            else:
                boone_value = ppr_value

            records.append(
                {
                    "player_name": mapped["Player"],
                    "normalized_name": normalize_name(mapped["Player"]),
                    "position": position,
                    "position_rank": position_rank,
                    "trade_value_1qb": one_qb_value,
                    "trade_value_2qb": two_qb_value,
                    "trade_value_ppr": ppr_value,
                    "trade_value_te_premium": te_premium_value,
                    "boone_value": boone_value,
                    "source": "Yahoo Sports / Justin Boone",
                    "ranking_type": "dynasty",
                    "published": clean_text(page.get("published")),
                    "captured_at": clean_text(payload.get("captured_at")),
                    "source_url": clean_text(page.get("url")),
                }
            )

    if failures:
        print("Boone ranking parse failed:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    rankings = pd.DataFrame(records)
    if rankings.empty:
        print("No Boone ranking rows were parsed.")
        return 1

    rankings["boone_overall_rank"] = (
        rankings["boone_value"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )
    rankings["position_rank"] = rankings["position_rank"].astype("Int64")
    rankings = rankings.sort_values(
        ["boone_overall_rank", "position", "position_rank", "player_name"]
    ).reset_index(drop=True)

    duplicate_keys = (
        rankings.groupby(["normalized_name", "position"])
        .size()
        .loc[lambda values: values > 1]
    )
    null_values = int(rankings["boone_value"].isna().sum())

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    rankings.to_csv(OUTPUT_PATH, index=False)

    report_lines = [
        "BOONE DYNASTY RANKINGS PARSE",
        "",
        f"Captured at: {payload.get('captured_at', '')}",
        f"Rows: {len(rankings)}",
        f"Rows missing Boone Value: {null_values}",
        f"Duplicate normalized name/position keys: {len(duplicate_keys)}",
        "",
        "ROWS BY POSITION",
        rankings.groupby("position").size().sort_index().to_string(),
        "",
        "VALUE METHOD",
        "QB: mean of 1QB and 2QB trade values",
        "RB/WR/TE: PPR trade value",
        "Overall rank: descending Boone Value; ties share the minimum rank",
        "",
        "VALIDATION RESULT",
        (
            "PASS"
            if duplicate_keys.empty and null_values == 0
            else "REVIEW REQUIRED"
        ),
    ]
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    print(f"Boone rows parsed: {len(rankings):,}")
    print(rankings.groupby("position").size().sort_index().to_string())
    print(f"Output: {OUTPUT_PATH}")
    print(f"Report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
