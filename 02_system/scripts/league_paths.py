"""Shared path resolution for global vs. per-league canonical data.

Global data (player identity, raw external source data, product-level
config) lives directly under DATABASE_DIR/ADMIN_DIR. Data whose content
depends on a specific league's roster or scoring rules -- scored
projections, crosswalk, rankings, EAV, league analysis, roster, Hot/Cold
flags, and My Team notes -- lives under a per-league subdirectory, named
after the league's `league_id`. This mirrors the convention
`ranking_snapshots/<league_id>/`
and `01_input/rosters/<league_id>/` already used before this module existed.

A league becomes visible to the system the moment a config file exists at
`00_admin/leagues/<league_id>.json` -- see `list_league_ids()`.
"""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADMIN_DIR = PROJECT_ROOT / "00_admin"
DATABASE_DIR = PROJECT_ROOT / "02_system" / "database"
LOG_DIR = PROJECT_ROOT / "logs"
ROSTER_INPUT_DIR = PROJECT_ROOT / "01_input" / "rosters"
LEAGUES_DIR = ADMIN_DIR / "leagues"

# Global (shared across every league)
FART_CONFIG_PATH = ADMIN_DIR / "fart_config.json"
SOURCE_CONFIG_PATH = ADMIN_DIR / "source_config.json"
ALIASES_PATH = ADMIN_DIR / "player_aliases.csv"
ALIAS_OVERRIDES_PATH = ADMIN_DIR / "player_alias_overrides.csv"
LEAGUE_TYCOON_SCHEMA_PATH = ADMIN_DIR / "schemas" / "league_tycoon_player_export.json"

PLAYER_MASTER_PATH = DATABASE_DIR / "player_master.csv"
PLAYER_REGISTRY_PATH = DATABASE_DIR / "player_registry.csv"
SLEEPER_PROJECTIONS_PATH = DATABASE_DIR / "sleeper_current_projections.csv"
DYNASTYPROCESS_PATH = DATABASE_DIR / "dynastyprocess_current_rankings.csv"
BOONE_PATH = DATABASE_DIR / "boone_dynasty_rankings.csv"
SOURCE_STATUS_PATH = DATABASE_DIR / "source_status.json"

SNAPSHOT_ROOT = DATABASE_DIR / "ranking_snapshots"


def list_league_ids() -> list[str]:
    """Every league_id with a config file under 00_admin/leagues/.

    A new league becomes selectable throughout the system as soon as its
    config file exists here -- no other registration step is needed.
    """
    if not LEAGUES_DIR.exists():
        return []
    return sorted(path.stem for path in LEAGUES_DIR.glob("*.json"))


def league_config_path(league_id: str) -> Path:
    return LEAGUES_DIR / f"{league_id}.json"


def load_league_config(league_id: str) -> dict:
    path = league_config_path(league_id)
    if not path.exists():
        raise FileNotFoundError(
            f"No league config found for '{league_id}' at {path}"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def roster_tracking_enabled(league_config: dict) -> bool:
    """Whether this league owns rosters, salaries, and contracts.

    Contract/salary-cap leagues (League Tycoon) track who owns whom, so FART
    splits the player universe into rostered vs. free agents and can build
    League Analysis and EAV on top of real salaries. A `roster_tracking:
    false` league -- e.g. an ESPN redraft league used purely to project
    points under its own scoring -- has no roster to import: the whole
    player pool is treated as available, and the roster-dependent outputs
    are skipped rather than built from nothing.
    """
    return bool(league_config.get("roster_tracking", True))


def league_db_dir(league_id: str) -> Path:
    return DATABASE_DIR / league_id


def league_db_path(league_id: str, filename: str) -> Path:
    return league_db_dir(league_id) / filename


def league_log_dir(league_id: str) -> Path:
    return LOG_DIR / league_id


def league_log_path(league_id: str, filename: str) -> Path:
    return league_log_dir(league_id) / filename


def league_roster_dir(league_id: str) -> Path:
    return ROSTER_INPUT_DIR / league_id


def league_snapshot_dir(league_id: str) -> Path:
    return SNAPSHOT_ROOT / league_id
