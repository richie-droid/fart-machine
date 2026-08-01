from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "00_admin" / "leagues" / "rk_dynasty.json"

def main() -> int:
    if not CONFIG_PATH.exists():
        print(f"Config not found: {CONFIG_PATH}")
        return 1

    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON: {exc}")
        return 1

    errors = []
    checks = [
        (config.get("league_id") == "rk_dynasty", "league_id must be rk_dynasty"),
        (config.get("platform") == "League Tycoon", "platform must be League Tycoon"),
        (config.get("teams") == 12, "teams must equal 12"),
        (config.get("salary_cap", {}).get("cap") == 250, "salary cap must equal $250"),
        (config.get("salary_cap", {}).get("minimum_salary") == 1, "minimum salary must equal $1"),
        (config.get("roster", {}).get("bench") == 15, "bench must equal 15"),
        (config.get("roster", {}).get("ir") == 15, "IR slots must equal 15"),
        (config.get("scoring", {}).get("receiving", {}).get("reception") == 0.5, "reception scoring must equal 0.5"),
        (config.get("scoring", {}).get("passing", {}).get("touchdown") == 4, "passing TD must equal 4"),
        (config.get("scoring", {}).get("rushing", {}).get("touchdown") == 8, "rushing TD must equal 8"),
        (config.get("scoring", {}).get("receiving", {}).get("touchdown") == 8, "receiving TD must equal 8"),
        (config.get("contracts", {}).get("maximum_years") == 5, "maximum contract length must equal 5"),
        (config.get("rookie_draft", {}).get("rounds") == 3, "rookie draft must have 3 rounds"),
        (config.get("rookie_draft", {}).get("rookie_pay_scale_start_percent_of_cap") == 4.5, "rookie pay scale must start at 4.5%"),
        (config.get("ir", {}).get("salary_cap_percent") == 30, "IR salary cap percentage must equal 30%")
    ]

    for passed, message in checks:
        if not passed:
            errors.append(message)

    expected_starters = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 1, "DST": 1, "K": 1}
    if config.get("roster", {}).get("starters") != expected_starters:
        errors.append("starter configuration does not match RK Dynasty")

    if errors:
        print("RK Dynasty config validation failed:")
        for error in errors:
            print(f"  - {error}")
        return 1

    starter_count = sum(expected_starters.values())
    print("RK Dynasty config validation passed.")
    print(f"League: {config['league_name']}")
    print(f"Teams: {config['teams']}")
    print(f"Starting lineup slots: {starter_count}")
    print(f"Salary cap: ${config['salary_cap']['cap']}")
    print(f"Scoring format: {config['scoring_format']}")
    print(f"Config path: {CONFIG_PATH}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
