"""Streamlit dashboard for the Free Agent Rankings Table.

Rankings and scores are computed by the pipeline and read-only here. Three
exceptions, all persisted to per-league files under
`02_system/database/<league_id>/` that no pipeline script ever writes to,
so they survive projection refreshes and hosted redeploys:

- "Flag": a user-editable manual green/yellow/red bucket (`player_flags.csv`).
- "Estimated Auction Value": editable for QB/RB/WR/TE. A hand-entered value
  overrides `build_eav.py`'s computed value for that player on every
  render, including after a recompute (`eav_overrides.csv`). Clearing the
  cell, or retyping the current computed value, reverts to computed.
- "My Team" notes: free-form notes keyed by stable player ID
  (`player_notes.csv`).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import anthropic
import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from st_aggrid import AgGrid, GridOptionsBuilder

from scoring_detail import build_scoring_detail

load_dotenv()

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "02_system" / "scripts"))
import league_paths  # noqa: E402  (needs the sys.path insert above)

FART_CONFIG_PATH = league_paths.FART_CONFIG_PATH
SOURCE_STATUS_PATH = league_paths.SOURCE_STATUS_PATH
ROSTER_PROCESSOR_PATH = (
    ROOT / "02_system" / "scripts" / "process_roster_upload.py"
)
SOURCE_PROCESSOR_PATH = (
    ROOT / "02_system" / "scripts" / "process_source_update.py"
)

# Lives under 02_system/database/<league_id>/ deliberately: that directory
# is the one backed by the Railway persistent volume (see start.sh), and
# nothing in the pipeline ever writes to player_flags.csv, so a user's
# flag calls survive both local projection refreshes and hosted redeploys.
#
# The file stores readable names while the grid shows a colored dot: a CSV
# of "Green"/"Red" stays greppable and diffable, but scanning 500 rows on
# draft night is much faster against an icon than a word.
PLAYER_FLAG_VALUES = ("Green", "Yellow", "Red")
PLAYER_FLAG_ICONS = {"Green": "🟢", "Yellow": "🟡", "Red": "🔴"}
PLAYER_FLAG_BY_ICON = {icon: flag for flag, icon in PLAYER_FLAG_ICONS.items()}

# Flags saved before the three-bucket change used Hot/Cold. The hosted
# volume outlives any deploy, so those are translated on read rather than
# silently dropped: Hot was the buy signal, Cold the avoid, and neither had
# a middle state to map onto Yellow.
LEGACY_PLAYER_FLAGS = {"Hot": "Green", "Cold": "Red"}

# eav_overrides.csv lives alongside player_flags.csv for the same reason:
# build_eav.py recomputes estimated_auction_value on every pipeline rebuild,
# so a manual override has to live outside its output to survive that.
# Restricted to the positions build_eav.py actually models -- K/DST have no
# computed baseline to fall back to when an override is cleared.
EAV_OVERRIDE_POSITIONS = {"QB", "RB", "WR", "TE"}

MY_TEAM_RANKING_COLUMNS = [
    "player_id",
    "our_score",
    "boone_position_rank",
    "boone_value",
]


def format_scoring_label(scoring_format: str) -> str:
    """"half_ppr" -> "Half PPR", "full_ppr" -> "Full PPR", "standard" -> "Standard"."""
    words = scoring_format.replace("_", " ").split()
    return " ".join(word.upper() if word.lower() == "ppr" else word.capitalize() for word in words)


def discover_leagues() -> dict[str, dict[str, Any]]:
    """Build the league selector from every config under 00_admin/leagues/.

    A league becomes selectable the moment its config file exists -- no
    other registration step, and no code change, is needed.
    """
    leagues: dict[str, dict[str, Any]] = {}
    for league_id in league_paths.list_league_ids():
        config = league_paths.load_league_config(league_id)
        teams = config.get("teams", "?")
        league_type = str(config.get("league_type", "")).replace("_", " ")
        format_bits = [f"{teams}-team {league_type}".strip()]
        scoring_format = str(config.get("scoring_format", ""))
        if scoring_format:
            format_bits.append(format_scoring_label(scoring_format))
        is_superflex = (
            int(config.get("roster", {}).get("starters", {}).get("SUPERFLEX", 0)) > 0
        )
        if is_superflex:
            format_bits.append("Superflex")
        leagues[str(config["league_name"])] = {
            "league_id": league_id,
            "season": config.get("season", ""),
            "format": " · ".join(format_bits),
            "data_path": league_paths.league_db_path(league_id, "fart_rankings.csv"),
        }
    return dict(sorted(leagues.items()))

DISPLAY_COLUMN_MAP = {
    "name": "Name",
    "position": "Position",
    "nfl_team": "NFL Team",
    "hot_cold": "Flag",
    "estimated_auction_value": "Estimated Auction Value",
    "overall_rank": "Overall Rank",
    "position_rank": "Position Rank",
    "our_score": "Our Score",
    "dynasty_ecr": "Dynasty ECR",
    "boone_rank": "Boone Rank",
    "our_rank_vs_dynasty_ecr": "Our Rank vs Dynasty ECR",
    "change_since_prior_refresh": "Change Since Prior Refresh",
    "seven_day_change": "7-Day Change",
    "preseason_change": "Preseason Change",
    "bye_week": "Bye Week",
    "age": "Age",
    "experience": "Experience",
}

# Available through the grid's Columns panel but hidden by default. Our Score
# moved out of here and into DISPLAY_COLUMN_MAP on 2026-08-15: it's the value
# every rank is derived from, so hiding it made the ranks look like an opaque
# verdict rather than a number you can check.
OPTIONAL_COLUMN_MAP = {
    "score_complete": "Score Complete",
    "score_warning": "Score Warning",
    "is_rookie": "Rookie",
    "ranking_status": "Ranking Status",
}

NUMERIC_COLUMNS = {
    "estimated_auction_value",
    "our_score",
    "overall_rank",
    "position_rank",
    "boone_position_rank",
    "dynasty_ecr",
    "boone_rank",
    "our_rank_vs_dynasty_ecr",
    "change_since_prior_refresh",
    "seven_day_change",
    "preseason_change",
    "bye_week",
    "age",
    "experience",
}

# Dynasty market columns describe multi-year asset value. In a redraft
# league they invert the read you actually want: a 31-year-old with a strong
# projection is a fine buy for one season and a bad dynasty asset, so a poor
# Dynasty ECR next to a good Our Score reads as a warning it isn't. Dropped
# from the board rather than shown and mentally discounted every time.
DYNASTY_MARKET_COLUMNS = ("Dynasty ECR", "Boone Rank", "Our Rank vs Dynasty ECR")

POSITION_ORDER = ["QB", "RB", "WR", "TE", "K", "DST"]
DEFAULT_POSITION_FILTER = ["QB", "RB", "WR", "TE"]


@st.cache_data(show_spinner=False)
def load_json(path_string: str, modified_at: float) -> dict[str, Any]:
    """Load a JSON file; modified_at is part of the cache key."""
    del modified_at
    with Path(path_string).open(encoding="utf-8") as handle:
        return json.load(handle)


@st.cache_data(show_spinner=False)
def load_rankings(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load and normalize the canonical FART CSV."""
    del modified_at
    frame = pd.read_csv(path_string, dtype={"nfl_team": "string"})

    for column in NUMERIC_COLUMNS.intersection(frame.columns):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    for column in ("score_complete", "is_rookie"):
        if column in frame.columns:
            frame[column] = (
                frame[column]
                .astype("string")
                .str.strip()
                .str.lower()
                .map({"true": True, "false": False})
                .astype("boolean")
            )

    return frame


@st.cache_data(show_spinner=False)
def load_scored_projections(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load the canonical component-level scoring dataset."""
    del modified_at
    return pd.read_csv(path_string, dtype=str).fillna("")


@st.cache_data(show_spinner=False)
def load_player_flags(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load the user's manual green/yellow/red flags, keyed by player_id.

    Legacy Hot/Cold values are translated forward. Only rows with a
    recognized flag are kept; the file itself is never written by any
    pipeline script, so this survives projection refreshes and (via the
    Railway volume mount on 02_system/database) hosted redeploys.
    """
    del modified_at
    path = Path(path_string)
    if not path.exists():
        return pd.DataFrame(columns=["player_id", "flag"])
    frame = pd.read_csv(path, dtype=str).fillna("")
    frame["flag"] = frame["flag"].str.strip().replace(LEGACY_PLAYER_FLAGS)
    return frame[frame["flag"].isin(PLAYER_FLAG_VALUES)][["player_id", "flag"]]


def save_player_flags(flags: pd.DataFrame, flags_path: Path) -> None:
    """Atomically overwrite one league's player flags file with the given rows."""
    flags_path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".tmp",
        prefix="player_flags_",
        dir=flags_path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        handle.close()
        flags.to_csv(temp_path, index=False)
        os.replace(temp_path, flags_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


@st.cache_data(show_spinner=False)
def load_eav_overrides(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load the user's manual EAV overrides, keyed by player_id.

    Like player_flags.csv, this file is never written by any pipeline
    script (build_eav.py included), so a hand-set value survives every
    projection refresh and EAV recompute.
    """
    del modified_at
    path = Path(path_string)
    if not path.exists():
        return pd.DataFrame(columns=["player_id", "value"])
    frame = pd.read_csv(path, dtype=str).fillna("")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame.dropna(subset=["value"])[["player_id", "value"]]


def save_eav_overrides(overrides: pd.DataFrame, overrides_path: Path) -> None:
    """Atomically overwrite one league's EAV overrides file with the given rows."""
    overrides_path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".tmp",
        prefix="eav_overrides_",
        dir=overrides_path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        handle.close()
        overrides.to_csv(temp_path, index=False)
        os.replace(temp_path, overrides_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def collect_eav_form_overrides(
    edited: pd.DataFrame,
    existing_eav_overrides: pd.DataFrame,
) -> dict[str, float]:
    """Apply one submitted multi-row EAV form to the complete override set."""
    updated_overrides = dict(
        zip(existing_eav_overrides["player_id"], existing_eav_overrides["value"])
    )

    for row in edited.itertuples(index=False):
        player_id = str(row.player_id)
        if str(row.position) not in EAV_OVERRIDE_POSITIONS:
            continue
        parsed = pd.to_numeric(
            pd.Series([row.eav_override]), errors="coerce"
        ).iloc[0]
        computed_value = pd.to_numeric(
            pd.Series([row.eav_computed]), errors="coerce"
        ).iloc[0]
        if pd.isna(parsed):
            updated_overrides.pop(player_id, None)
            continue
        if pd.notna(computed_value) and abs(parsed - computed_value) < 0.005:
            updated_overrides.pop(player_id, None)
            continue
        updated_overrides[player_id] = float(parsed)

    return updated_overrides


@st.cache_data(show_spinner=False)
def load_player_notes(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load persistent per-league My Team notes keyed by player_id."""
    del modified_at
    path = Path(path_string)
    if not path.exists():
        return pd.DataFrame(columns=["player_id", "note"])
    frame = pd.read_csv(path, dtype=str).fillna("")
    if not {"player_id", "note"}.issubset(frame.columns):
        return pd.DataFrame(columns=["player_id", "note"])
    frame["player_id"] = frame["player_id"].str.strip()
    frame["note"] = frame["note"].str.strip()
    return frame[frame["player_id"].ne("")][["player_id", "note"]]


def save_player_notes(notes: pd.DataFrame, notes_path: Path) -> None:
    """Atomically save notes outside every pipeline-generated dataset."""
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        suffix=".tmp",
        prefix="player_notes_",
        dir=notes_path.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        handle.close()
        notes.to_csv(temp_path, index=False)
        os.replace(temp_path, notes_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


@st.cache_data(show_spinner=False)
def load_roster(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load a canonical per-league roster."""
    del modified_at
    return pd.read_csv(path_string, dtype=str).fillna("")


@st.cache_data(show_spinner=False)
def load_contract_year_fallback(
    path_string: str,
    modified_at: float,
    fantasy_team: str,
) -> pd.DataFrame:
    """Read Years from the persisted source export for pre-migration rosters."""
    del modified_at
    path = Path(path_string)
    if not path.exists():
        return pd.DataFrame(columns=["player_name", "contract_years_remaining"])
    frame = pd.read_csv(path, dtype=str).fillna("")
    if not {"Team", "Player", "Years"}.issubset(frame.columns):
        return pd.DataFrame(columns=["player_name", "contract_years_remaining"])
    frame = frame[frame["Team"].str.strip().eq(fantasy_team)].copy()
    frame["player_name"] = frame["Player"].str.strip()
    frame["contract_years_remaining"] = pd.to_numeric(
        frame["Years"], errors="coerce"
    )
    return frame[["player_name", "contract_years_remaining"]].drop_duplicates(
        "player_name"
    )


def build_my_team_table(
    roster: pd.DataFrame,
    rankings: pd.DataFrame,
    notes: pd.DataFrame,
    fantasy_team: str,
) -> pd.DataFrame:
    """Join one configured fantasy roster to projections, Boone, and notes."""
    team = roster[roster["fantasy_team"].eq(fantasy_team)].copy()
    if team.empty:
        return pd.DataFrame()

    for column in ("contract_years_remaining", "real_salary"):
        if column not in team.columns:
            team[column] = ""

    ranking_columns = [
        column for column in MY_TEAM_RANKING_COLUMNS if column in rankings.columns
    ]
    ranking_values = rankings[ranking_columns].drop_duplicates("player_id")
    team = team.merge(ranking_values, on="player_id", how="left")

    notes_by_player = (
        notes.drop_duplicates("player_id", keep="last").set_index("player_id")["note"]
        if not notes.empty
        else pd.Series(dtype="string")
    )
    team["note"] = team["player_id"].map(notes_by_player).fillna("")
    team["contract_years_remaining"] = pd.to_numeric(
        team["contract_years_remaining"], errors="coerce"
    )
    team["real_salary"] = pd.to_numeric(team["real_salary"], errors="coerce")
    team["our_score"] = pd.to_numeric(team.get("our_score"), errors="coerce")
    team["boone_position_rank"] = pd.to_numeric(
        team.get("boone_position_rank"), errors="coerce"
    )
    team["boone_value"] = pd.to_numeric(team.get("boone_value"), errors="coerce")

    position_sort = {position: index for index, position in enumerate(POSITION_ORDER)}
    team["_position_sort"] = team["position"].map(position_sort).fillna(999)
    team = team.sort_values(
        ["_position_sort", "our_score", "player_name"],
        ascending=[True, False, True],
        na_position="last",
    )
    return team[
        [
            "player_id",
            "player_name",
            "position",
            "nfl_team",
            "contract_years_remaining",
            "real_salary",
            "our_score",
            "boone_position_rank",
            "boone_value",
            "note",
        ]
    ]


LEAGUE_ANALYSIS_NUMERIC_COLUMNS = [
    "power_rank",
    "power_score",
    "qb_starters",
    "rb_starters",
    "wr_starters",
    "te_starters",
    "starters_filled",
    "starter_salary",
    "points_per_dollar",
    "roster_size",
    "total_salary",
    "remaining_cap",
    "cap_used_pct",
]


@st.cache_data(show_spinner=False)
def load_league_analysis(path_string: str, modified_at: float) -> pd.DataFrame:
    """Load the canonical per-team power rank and budget summary."""
    del modified_at
    frame = pd.read_csv(path_string, dtype=str).fillna("")
    for column in LEAGUE_ANALYSIS_NUMERIC_COLUMNS:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.sort_values("power_rank")


def build_supply_demand_table(
    rankings: pd.DataFrame,
    league_config: dict[str, Any],
) -> pd.DataFrame:
    """Count starter-ranked free-agent supply and unfilled base demand."""
    free_agent_mask = (
        rankings["is_free_agent"].astype("string").str.lower().eq("true")
    )
    rostered = rankings[
        ~free_agent_mask & rankings["fantasy_team"].astype("string").ne("")
    ]
    position_ranks = pd.to_numeric(
        rankings["position_rank"], errors="coerce"
    )
    teams = int(league_config.get("teams", 0))
    starter_config = league_config.get("roster", {}).get("starters", {})

    rows = []
    for position in POSITION_ORDER:
        required_per_team = int(starter_config.get(position, 0))
        required = teams * required_per_team
        if required_per_team:
            rostered_counts = (
                rostered[rostered["position"].eq(position)]
                .groupby("fantasy_team")
                .size()
            )
            filled = int(rostered_counts.clip(upper=required_per_team).sum())
        else:
            filled = 0
        supply = int(
            (
                free_agent_mask
                & rankings["position"].eq(position)
                & position_ranks.le(required)
            ).sum()
        )
        rows.append(
            {
                "Position": position,
                "Supply": supply,
                "Demand": max(required - filled, 0),
            }
        )
    return pd.DataFrame(rows)


def apply_position_limits(
    frame: pd.DataFrame,
    selected_positions: list[str],
    position_limits: dict[str, int],
    show_all: bool,
) -> pd.DataFrame:
    """Filter positions and keep the best N available players at each position."""
    filtered = frame[frame["position"].isin(selected_positions)].copy()

    if not show_all:
        position_frames: list[pd.DataFrame] = []
        for position in selected_positions:
            limit = int(position_limits.get(position, len(filtered)))
            at_position = filtered[filtered["position"] == position].copy()
            at_position = at_position.sort_values(
                ["position_rank", "our_score", "name"],
                ascending=[True, False, True],
                na_position="last",
            )
            position_frames.append(at_position.head(limit))
        filtered = (
            pd.concat(position_frames, ignore_index=True)
            if position_frames
            else filtered.iloc[0:0]
        )

    position_sort = {position: index for index, position in enumerate(POSITION_ORDER)}
    filtered["_position_sort"] = filtered["position"].map(position_sort)
    filtered["_overall_sort"] = filtered["overall_rank"].fillna(float("inf"))
    filtered = filtered.sort_values(
        ["_overall_sort", "_position_sort", "position_rank", "name"],
        ascending=[True, True, True, True],
        na_position="last",
    )
    return filtered.drop(columns=["_position_sort", "_overall_sort"])


def format_timestamp(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return "Not available"
    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(parsed):
        return str(value)
    formatted = parsed.strftime("%b %d, %Y · %I:%M %p UTC")
    return formatted.replace(" 0", " ")


def process_source_update(source_key: str, league_id: str) -> dict[str, Any]:
    """Run one live source update through the shared safe pipeline."""
    with tempfile.TemporaryDirectory(prefix="fart-source-update-") as temp_directory:
        result_path = Path(temp_directory) / "result.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(SOURCE_PROCESSOR_PATH),
                source_key,
                "--league",
                league_id,
                "--result-json",
                str(result_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        if result_path.exists():
            return json.loads(result_path.read_text(encoding="utf-8"))
        return {
            "status": "error",
            "source": source_key,
            "message": "The source update ended without a readable result.",
            "details": completed.stdout.strip() or completed.stderr.strip(),
        }


def render_source_result() -> None:
    result = st.session_state.pop("source_update_result", None)
    if not result:
        return
    is_all_update = bool(result.get("sources"))
    if result.get("status") == "success":
        st.success(result.get("message", "The source update completed."))
    elif result.get("status") == "partial":
        st.warning(result.get("message", "The source update partially completed."))
    else:
        st.error(
            result.get(
                "message",
                "The source update failed. Existing successful data was preserved.",
            )
        )

    if is_all_update:
        source_columns = st.columns(3)
        for column, source_result in zip(source_columns, result["sources"]):
            with column:
                succeeded = source_result.get("status") == "success"
                st.markdown(
                    f"**{source_result.get('source_label', 'Source')}**  \n"
                    f"{'Updated' if succeeded else 'Preserved previous data'}"
                )
                st.caption(
                    f"{source_result.get('rows', 0):,} rows · "
                    f"As of {source_result.get('data_as_of', 'unknown')}"
                )
        result_metrics = st.columns(2)
        result_metrics[0].metric("FART rows", f"{result.get('fart_rows', 0):,}")
        result_metrics[1].metric(
            "New rank state",
            "Yes" if result.get("snapshot_created") else "No",
        )
        failed_details = [
            source_result
            for source_result in result["sources"]
            if source_result.get("status") != "success"
            and source_result.get("details")
        ]
        if result.get("details") or failed_details:
            with st.expander("Update All details"):
                if result.get("details"):
                    st.code(result["details"], language="text")
                for source_result in failed_details:
                    st.markdown(f"**{source_result['source_label']}**")
                    st.code(source_result["details"], language="text")
        return

    if result.get("status") == "success":
        result_columns = st.columns(4)
        result_columns[0].metric("Source rows", f"{result.get('rows', 0):,}")
        result_columns[1].metric("FART rows", f"{result.get('fart_rows', 0):,}")
        result_columns[2].metric("Data as of", result.get("data_as_of", "—"))
        result_columns[3].metric(
            "New rank state",
            "Yes" if result.get("snapshot_created") else "No",
        )
    else:
        if result.get("details"):
            with st.expander("Source update details"):
                st.code(result["details"], language="text")


def render_source_status(source_status: dict[str, Any], league_id: str) -> None:
    source_labels = {
        "sleeper_projections": (
            "Sleeper",
            "Projections",
            "Makes one live projection request.",
        ),
        "dynastyprocess": (
            "DynastyProcess",
            "Dynasty ECR",
            "Downloads the current weekly rankings file.",
        ),
        "boone": (
            "Justin Boone",
            "Trade values",
            "Discovers and reads four Yahoo position pages.",
        ),
    }

    source_header, update_all_column = st.columns([4, 1])
    with source_header:
        st.markdown(
            '<div class="section-label">DATA SOURCES</div>',
            unsafe_allow_html=True,
        )
    with update_all_column:
        update_all_clicked = st.button(
            "Update All",
            type="primary",
            help=(
                "Refreshes Sleeper, DynastyProcess, and Boone sequentially, "
                "then rebuilds FART once. A full live run makes up to six page requests."
            ),
            width="stretch",
        )
    render_source_result()
    columns = st.columns(3)
    clicked_source = "all" if update_all_clicked else None
    for column, (source_key, (label, role, button_help)) in zip(
        columns, source_labels.items()
    ):
        status = source_status.get("sources", {}).get(source_key, {})
        healthy = status.get("last_attempt_status") == "success"
        row_count = status.get("projection_rows", status.get("ranking_rows", "—"))
        with column:
            st.markdown(
                f"""
                <div class="source-card">
                    <div class="source-card-top">
                        <span class="status-dot {'healthy' if healthy else 'error'}"></span>
                        <span class="source-name">{label}</span>
                    </div>
                    <div class="source-role">{role}</div>
                    <div class="source-meta">
                        <span>{row_count} rows</span>
                        <span>As of {status.get('data_as_of', 'unknown')}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.caption(
                "Last successful refresh: "
                f"{format_timestamp(status.get('last_success_at'))}"
            )
            if st.button(
                f"Update {label}",
                key=f"update_{source_key}",
                help=button_help,
                width="stretch",
            ):
                clicked_source = source_key

    if clicked_source:
        source_label = (
            "all sources"
            if clicked_source == "all"
            else source_labels[clicked_source][0]
        )
        with st.spinner(f"Updating {source_label} and rebuilding FART…"):
            try:
                result = process_source_update(clicked_source, league_id)
            except subprocess.TimeoutExpired:
                result = {
                    "status": "error",
                    "source": clicked_source,
                    "message": (
                        f"{source_label} processing exceeded five minutes. "
                        "Review source status before trying again."
                    ),
                }
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                result = {
                    "status": "error",
                    "source": clicked_source,
                    "message": (
                        f"{source_label} could not be updated. "
                        "Existing successful data was preserved."
                    ),
                    "details": str(exc),
                }
        st.session_state["source_update_result"] = result
        st.cache_data.clear()
        st.rerun()


def process_roster_upload(uploaded_bytes: bytes, league_id: str) -> dict[str, Any]:
    """Run the validated single-current-roster workflow in a child process."""
    with tempfile.TemporaryDirectory(prefix="fart-dashboard-upload-") as temp_directory:
        temp_root = Path(temp_directory)
        upload_path = temp_root / "league_tycoon_upload.csv"
        result_path = temp_root / "result.json"
        upload_path.write_bytes(uploaded_bytes)

        completed = subprocess.run(
            [
                sys.executable,
                str(ROSTER_PROCESSOR_PATH),
                str(upload_path),
                "--league-id",
                league_id,
                "--result-json",
                str(result_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )

        if result_path.exists():
            return json.loads(result_path.read_text(encoding="utf-8"))
        return {
            "status": "error",
            "message": "The roster process ended without a readable result.",
            "details": completed.stdout.strip() or completed.stderr.strip(),
        }


def current_roster_caption(league_id: str) -> str:
    roster_path = league_paths.league_db_path(league_id, "roster.csv")
    if not roster_path.exists():
        return "No current roster has been processed."
    roster = pd.read_csv(roster_path, dtype=str).fillna("")
    rostered = int(len(roster))
    teams = int(roster["fantasy_team"].nunique()) if not roster.empty else 0
    imported_at = (
        roster["imported_at"].iloc[0]
        if "imported_at" in roster.columns and not roster.empty
        else ""
    )
    return (
        f"Current roster: {rostered:,} players across {teams} teams"
        + (f" · Imported {format_timestamp(imported_at)}" if imported_at else "")
    )


def render_roster_management(league: dict[str, Any]) -> None:
    result = st.session_state.pop("roster_upload_result", None)
    if result:
        if result.get("status") == "success":
            st.success(result.get("message", "The current roster was updated."))
            result_columns = st.columns(5)
            result_columns[0].metric("Rostered", f"{result.get('rostered_rows', 0):,}")
            result_columns[1].metric("Matched", f"{result.get('matched_rows', 0):,}")
            result_columns[2].metric("Exceptions", f"{result.get('match_exceptions', 0):,}")
            result_columns[3].metric("Fantasy teams", f"{result.get('fantasy_teams', 0):,}")
            result_columns[4].metric("Free agents", f"{result.get('free_agents', 0):,}")
        else:
            st.error(
                result.get(
                    "message",
                    "The roster upload could not be processed. The current roster was preserved.",
                )
            )
            if result.get("details"):
                with st.expander("Roster validation details"):
                    st.code(result["details"], language="text")

    with st.expander("Replace current League Tycoon roster"):
        st.markdown(
            """
            Upload League Tycoon's **season projected players CSV**. FART validates
            the complete file before replacing the current roster, then rebuilds
            availability and rankings. Failed uploads leave the current roster
            untouched; successful uploads retain no roster history.
            """
        )
        st.caption(current_roster_caption(league["league_id"]))
        uploaded_file = st.file_uploader(
            "League Tycoon roster CSV",
            type=["csv"],
            accept_multiple_files=False,
            help="Required columns: Team, Player, Position, and NFL Team.",
        )
        process_clicked = st.button(
            "Validate and replace current roster",
            type="primary",
            disabled=uploaded_file is None,
            width="content",
        )
        if process_clicked and uploaded_file is not None:
            if uploaded_file.size > 10 * 1024 * 1024:
                st.error("The selected file exceeds the 10 MB safety limit.")
                return
            with st.spinner("Validating roster and rebuilding FART…"):
                try:
                    upload_result = process_roster_upload(
                        uploaded_file.getvalue(),
                        str(league["league_id"]),
                    )
                except subprocess.TimeoutExpired:
                    upload_result = {
                        "status": "error",
                        "message": (
                            "Roster processing exceeded three minutes. "
                            "The current roster was preserved."
                        ),
                    }
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    upload_result = {
                        "status": "error",
                        "message": (
                            "The roster could not be processed. "
                            "The current roster was preserved."
                        ),
                        "details": str(exc),
                    }
            st.session_state["roster_upload_result"] = upload_result
            st.cache_data.clear()
            st.rerun()


STRATEGY_LABELS = ("All-in", "Balanced", "Complete Rebuild")


def generate_strategy_analysis(
    user_team: str,
    league_table: pd.DataFrame,
    cap: float,
) -> dict[str, Any]:
    """Ask Claude for an All-in / Balanced / Complete Rebuild read on one team."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return {
            "status": "error",
            "message": (
                "ANTHROPIC_API_KEY is not set. Add it to .env locally or as a "
                "Railway variable to enable strategy analysis."
            ),
        }

    user_row = league_table[league_table["fantasy_team"].eq(user_team)]
    if user_row.empty:
        return {
            "status": "error",
            "message": f"{user_team} was not found in the league analysis table.",
        }
    row = user_row.iloc[0]

    league_context = league_table[
        ["power_rank", "fantasy_team", "power_score", "remaining_cap"]
    ].to_dict("records")

    prompt = f"""You are a fantasy football dynasty league strategy advisor.

League: 12-team contract dynasty, half PPR, superflex, ${cap:.0f} salary cap per team.
Power Score is each team's optimal starting QB/RB/WR/TE lineup (including FLEX/
SUPERFLEX) by projected points this season. Remaining cap is unspent salary-cap
space available to spend on free agents or trades.

Full league standings (power rank, team, power score, remaining cap):
{json.dumps(league_context, indent=2)}

The user's team is "{user_team}", currently ranked {int(row['power_rank'])} of \
{len(league_table)} with a power score of {row['power_score']:.1f} and \
${row['remaining_cap']:.0f} remaining cap space.

Classify the user's team into exactly one of these three strategies for the
upcoming season:
- "All-in": team should aggressively trade future assets for immediate contention
- "Balanced": team should make measured moves, neither buying nor selling aggressively
- "Complete Rebuild": team should sell veteran/win-now assets for future draft capital and youth

Call the submit_strategy tool with your classification and rationale.
"""

    submit_strategy_tool = {
        "name": "submit_strategy",
        "description": "Submit the team's classified strategy and rationale.",
        "input_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "enum": list(STRATEGY_LABELS),
                },
                "rationale": {
                    "type": "string",
                    "description": (
                        "2-3 sentence explanation referencing the team's rank, "
                        "score, and cap position relative to the league"
                    ),
                },
            },
            "required": ["label", "rationale"],
        },
    }

    try:
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model="claude-sonnet-5",
            max_tokens=400,
            tools=[submit_strategy_tool],
            tool_choice={"type": "tool", "name": "submit_strategy"},
            messages=[{"role": "user", "content": prompt}],
        )
        tool_use_block = next(
            (block for block in response.content if block.type == "tool_use"),
            None,
        )
        if tool_use_block is None:
            return {
                "status": "error",
                "message": "Claude did not return a strategy classification.",
                "details": str(response.content),
            }
        label = str(tool_use_block.input.get("label", "")).strip()
        rationale = str(tool_use_block.input.get("rationale", "")).strip()
        if label not in STRATEGY_LABELS or not rationale:
            return {
                "status": "error",
                "message": "Claude returned an unexpected response format.",
                "details": str(tool_use_block.input),
            }
        return {"status": "success", "label": label, "rationale": rationale}
    except anthropic.AnthropicError as exc:
        return {
            "status": "error",
            "message": "Strategy analysis request failed.",
            "details": str(exc),
        }
    except (KeyError, AttributeError, ValueError) as exc:
        return {
            "status": "error",
            "message": "Claude returned a response that could not be parsed.",
            "details": str(exc),
        }


def render_league_analysis(league_config: dict[str, Any]) -> None:
    st.markdown('<div class="section-label">LEAGUE ANALYSIS</div>', unsafe_allow_html=True)

    league_analysis_path = league_paths.league_db_path(
        league_config["league_id"], "league_analysis.csv"
    )
    if not league_analysis_path.exists():
        st.info(
            "League analysis has not been built yet. Run an Update from the "
            "Free Agent Rankings tab to generate it."
        )
        return

    table = load_league_analysis(
        str(league_analysis_path), league_analysis_path.stat().st_mtime
    )

    required_efficiency_columns = {"starter_salary", "points_per_dollar"}
    has_efficiency = required_efficiency_columns.issubset(table.columns)
    rankings_path = league_paths.league_db_path(
        league_config["league_id"], "all_player_rankings.csv"
    )
    if has_efficiency:
        league_points = float(table["power_score"].sum())
        league_starter_salary = float(table["starter_salary"].sum())
        league_points_per_dollar = (
            league_points / league_starter_salary
            if league_starter_salary > 0
            else 0.0
        )
        efficiency_column, market_column = st.columns([1, 2])
        with efficiency_column:
            st.metric("League Starter Pts/$", f"{league_points_per_dollar:.2f}")
            st.caption(
                f"{league_points:,.1f} projected starter points ÷ "
                f"${league_starter_salary:,.0f} starter salary"
            )
        with market_column:
            if rankings_path.exists():
                rankings = load_rankings(
                    str(rankings_path), rankings_path.stat().st_mtime
                )
                supply_demand = build_supply_demand_table(
                    rankings, league_config
                )
                st.markdown("**POSITION SUPPLY / DEMAND**")
                st.dataframe(
                    supply_demand,
                    hide_index=True,
                    width="stretch",
                    height=250,
                )
                st.caption(
                    "Supply counts free agents ranked within the league-wide "
                    "base starter cutoff at their position. Demand is required "
                    "base starter slots minus filled slots; FLEX/SUPERFLEX is ignored."
                )
    else:
        st.info(
            "Run Update All once to add starter salary and Pts/$ to this "
            "league's existing analysis data."
        )

    st.caption(
        "Power Score is each team's optimal QB/RB/WR/TE starting lineup "
        "(including FLEX/SUPERFLEX) by Our Score. K/DST are excluded. "
        "Positional counts reflect that same optimal lineup, so a team's FLEX "
        "or SUPERFLEX pick can push a count above its base roster requirement."
    )

    display_columns = {
        "power_rank": "Power Rank",
        "fantasy_team": "Team",
        "power_score": "Power Score",
        "qb_starters": "QB",
        "rb_starters": "RB",
        "wr_starters": "WR",
        "te_starters": "TE",
        "starter_salary": "Starter Salary",
        "points_per_dollar": "Pts/$",
        "total_salary": "Salary Used",
        "remaining_cap": "Cap Remaining",
        "cap_used_pct": "Cap Used %",
    }
    available_display_columns = [
        column for column in display_columns if column in table.columns
    ]
    display = table[available_display_columns].rename(columns=display_columns)
    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        column_config={
            "Power Score": st.column_config.NumberColumn(format="%.1f"),
            "Starter Salary": st.column_config.NumberColumn(format="$%.0f"),
            "Pts/$": st.column_config.NumberColumn(format="%.2f"),
            "Salary Used": st.column_config.NumberColumn(format="$%.0f"),
            "Cap Remaining": st.column_config.NumberColumn(format="$%.0f"),
            "Cap Used %": st.column_config.NumberColumn(format="%.1f%%"),
        },
    )

    user_team = str(league_config.get("user_fantasy_team", ""))
    user_row = table[table["fantasy_team"].eq(user_team)]
    if not user_team or user_row.empty:
        return

    row = user_row.iloc[0]
    st.markdown(
        f'<div class="section-label">{user_team.upper()} STRATEGY</div>',
        unsafe_allow_html=True,
    )
    metric_columns = st.columns(3)
    metric_columns[0].metric("Power Rank", f"{int(row['power_rank'])} of {len(table)}")
    metric_columns[1].metric("Power Score", f"{row['power_score']:.1f}")
    metric_columns[2].metric("Cap Remaining", f"${row['remaining_cap']:.0f}")

    generate_clicked = st.button(
        "Generate Strategy Analysis",
        type="primary",
        help=(
            "Sends this team's power rank, score, and cap position, plus the "
            "full league table for context, to Claude for an All-in / "
            "Balanced / Complete Rebuild read."
        ),
    )
    if generate_clicked:
        cap = float(league_config.get("salary_cap", {}).get("cap", 0))
        with st.spinner("Asking Claude for a strategy read…"):
            st.session_state["strategy_result"] = generate_strategy_analysis(
                user_team, table, cap
            )

    strategy_result = st.session_state.get("strategy_result")
    if strategy_result:
        if strategy_result.get("status") == "success":
            st.success(strategy_result["label"])
            st.write(strategy_result["rationale"])
        else:
            st.error(strategy_result.get("message", "Strategy analysis failed."))
            if strategy_result.get("details"):
                with st.expander("Details"):
                    st.code(strategy_result["details"], language="text")


def render_my_team(league_config: dict[str, Any]) -> None:
    """Render the configured user's current roster with persistent notes."""
    st.markdown('<div class="section-label">MY TEAM</div>', unsafe_allow_html=True)

    league_id = str(league_config["league_id"])
    fantasy_team = str(league_config.get("user_fantasy_team", "")).strip()
    if not fantasy_team:
        st.info("Set user_fantasy_team in this league's config to use My Team.")
        return

    roster_path = league_paths.league_db_path(league_id, "roster.csv")
    rankings_path = league_paths.league_db_path(league_id, "all_player_rankings.csv")
    if not roster_path.exists() or not rankings_path.exists():
        st.info(
            "My Team needs a current roster and rankings. Upload a roster and "
            "run Update All to populate this tab."
        )
        return

    roster = load_roster(str(roster_path), roster_path.stat().st_mtime).copy()

    # Roster files created before contract-year support can still display Years
    # immediately from the persisted League Tycoon source export. The next
    # source update promotes the same value into canonical roster.csv.
    current_roster_path = league_paths.league_roster_dir(league_id) / "current_roster.csv"
    if current_roster_path.exists():
        fallback_years = load_contract_year_fallback(
            str(current_roster_path),
            current_roster_path.stat().st_mtime,
            fantasy_team,
        )
        if not fallback_years.empty:
            years_by_player = fallback_years.set_index("player_name")[
                "contract_years_remaining"
            ]
            fallback_values = roster["player_name"].map(years_by_player)
            if "contract_years_remaining" not in roster.columns:
                roster["contract_years_remaining"] = fallback_values
            else:
                existing_years = pd.to_numeric(
                    roster["contract_years_remaining"], errors="coerce"
                )
                roster["contract_years_remaining"] = existing_years.combine_first(
                    fallback_values
                )

    rankings = load_rankings(
        str(rankings_path), rankings_path.stat().st_mtime
    )
    notes_path = league_paths.league_db_path(league_id, "player_notes.csv")
    notes_mtime = notes_path.stat().st_mtime if notes_path.exists() else 0.0
    notes = load_player_notes(str(notes_path), notes_mtime)
    team = build_my_team_table(roster, rankings, notes, fantasy_team)
    if team.empty:
        st.warning(f'No roster rows matched the configured team "{fantasy_team}".')
        return

    display_columns = {
        "player_name": "Player",
        "position": "Position",
        "nfl_team": "NFL Team",
        "contract_years_remaining": "Years Remaining",
        "real_salary": "Salary",
        "our_score": "Our Points",
        "boone_position_rank": "Boone Position Rank",
        "boone_value": "Boone Trade Value",
        "note": "Notes",
    }
    grid_frame = team[["player_id", *display_columns]].rename(
        columns=display_columns
    )

    builder = GridOptionsBuilder.from_dataframe(grid_frame)
    builder.configure_default_column(
        sortable=True,
        filter=True,
        resizable=True,
        minWidth=105,
    )
    builder.configure_column("player_id", hide=True)
    builder.configure_column("Player", pinned="left", minWidth=190)
    builder.configure_column("Position", pinned="left", width=105)
    builder.configure_column("NFL Team", width=110)
    builder.configure_column("Years Remaining", width=140, type=["numericColumn"])
    builder.configure_column("Salary", width=105, type=["numericColumn"])
    builder.configure_column("Our Points", width=115, type=["numericColumn"])
    builder.configure_column(
        "Boone Position Rank", width=165, type=["numericColumn"]
    )
    builder.configure_column(
        "Boone Trade Value", width=155, type=["numericColumn"]
    )
    builder.configure_column(
        "Notes",
        editable=True,
        minWidth=300,
        flex=1,
        wrapText=True,
        autoHeight=True,
    )
    grid_options = builder.build()
    grid_options["animateRows"] = False
    grid_options["suppressCellFocus"] = False
    grid_options["stopEditingWhenCellsLoseFocus"] = True

    grid_return = AgGrid(
        grid_frame,
        gridOptions=grid_options,
        height=min(760, max(430, 37 * (len(grid_frame) + 1))),
        theme="streamlit",
        fit_columns_on_grid_load=False,
        allow_unsafe_jscode=False,
        enable_enterprise_modules=False,
        key=f"my_team_grid_{league_id}",
    )

    returned = grid_return.data
    if returned is None or not {"player_id", "Notes"}.issubset(returned.columns):
        return

    current_notes = dict(zip(notes["player_id"], notes["note"]))
    updated_notes = dict(current_notes)
    for player_id, note_value in zip(returned["player_id"], returned["Notes"]):
        player_id = str(player_id).strip()
        if not player_id:
            continue
        note = "" if pd.isna(note_value) else str(note_value).strip()
        if note:
            updated_notes[player_id] = note
        else:
            updated_notes.pop(player_id, None)

    if updated_notes != current_notes:
        ordered_notes = sorted(updated_notes.items())
        save_player_notes(
            pd.DataFrame(ordered_notes, columns=["player_id", "note"]),
            notes_path,
        )


def uses_tier_pricing(league_config: dict[str, Any]) -> bool:
    return (
        str(league_config.get("auction", {}).get("pricing_model", ""))
        == "historical_cost_tiers"
    )


def board_columns(
    default_columns: list[str],
    league_config: dict[str, Any],
) -> list[str]:
    """Trim the global default column set to what this league can support."""
    if str(league_config.get("league_type", "")) != "redraft":
        return list(default_columns)
    return [
        column
        for column in default_columns
        if column not in DYNASTY_MARKET_COLUMNS
    ]


def build_grid(
    frame: pd.DataFrame,
    default_columns: list[str],
    existing_flags: pd.DataFrame,
    flags_path: Path,
    eav_overrides_path: Path,
) -> None:
    available_display = {
        source: label
        for source, label in DISPLAY_COLUMN_MAP.items()
        if source in frame.columns and label in default_columns
    }
    available_optional = {
        source: label
        for source, label in OPTIONAL_COLUMN_MAP.items()
        if source in frame.columns
    }
    # Carried through unrenamed (not part of either display map) purely so
    # cellClassRules can style overridden EAV cells differently on load.
    extra_source_columns = [
        column for column in ("eav_is_override",) if column in frame.columns
    ]

    grid_frame = frame[
        ["player_id"]
        + extra_source_columns
        + list(available_display.keys())
        + list(available_optional.keys())
    ].rename(columns={**available_display, **available_optional})
    grid_frame["_overall_sort_value"] = frame["overall_rank"].fillna(1_000_000.0)

    builder = GridOptionsBuilder.from_dataframe(grid_frame)
    builder.configure_default_column(
        sortable=True,
        filter=True,
        resizable=True,
        minWidth=105,
    )
    builder.configure_column("player_id", hide=True)
    builder.configure_column(
        "_overall_sort_value", hide=True, sort="asc", sortIndex=0
    )
    if "eav_is_override" in grid_frame.columns:
        builder.configure_column("eav_is_override", hide=True)
    builder.configure_column("Name", pinned="left", minWidth=190)
    builder.configure_column("Position", pinned="left", width=105)
    builder.configure_column("NFL Team", width=110)
    if "Flag" in grid_frame.columns:
        builder.configure_column(
            "Flag",
            editable=True,
            cellEditor="agSelectCellEditor",
            # The dropdown offers the icons themselves rather than the
            # names: allow_unsafe_jscode is off, so a custom cell renderer
            # isn't available and the value has to be what's displayed.
            cellEditorParams={"values": ["", *PLAYER_FLAG_ICONS.values()]},
            cellClass="flag-cell",
            width=85,
        )
    builder.configure_column(
        "Estimated Auction Value",
        header_name="EAV",
        width=95,
        cellClassRules={"eav-override-cell": "data.eav_is_override == true"},
    )
    builder.configure_column("Overall Rank", width=125)
    builder.configure_column("Position Rank", width=125)
    builder.configure_column(
        "Our Score", width=110, type=["numericColumn"], precision=1
    )
    builder.configure_column("Dynasty ECR", width=120, type=["numericColumn"])
    builder.configure_column("Boone Rank", width=115)
    builder.configure_column("Our Rank vs Dynasty ECR", header_name="Our vs ECR", width=120)
    builder.configure_column(
        "Change Since Prior Refresh", header_name="Prior Δ", width=105
    )
    builder.configure_column("7-Day Change", header_name="7-Day Δ", width=105)
    builder.configure_column("Preseason Change", header_name="Preseason Δ", width=125)
    builder.configure_column("Bye Week", width=105)
    builder.configure_column("Age", width=85, precision=1)
    builder.configure_column("Experience", header_name="Exp.", width=85)

    for optional_label in available_optional.values():
        builder.configure_column(optional_label, hide=True)

    grid_options = builder.build()
    grid_options["sideBar"] = {
        "toolPanels": [
            {
                "id": "columns",
                "labelDefault": "Columns",
                "iconKey": "columns",
                "toolPanel": "agColumnsToolPanel",
            },
            {
                "id": "filters",
                "labelDefault": "Filters",
                "iconKey": "filter",
                "toolPanel": "agFiltersToolPanel",
            },
        ],
        "defaultToolPanel": "",
    }
    grid_options["animateRows"] = False
    grid_options["suppressCellFocus"] = False

    grid_return = AgGrid(
        grid_frame,
        gridOptions=grid_options,
        height=min(760, max(430, 37 * (len(grid_frame) + 1))),
        theme="streamlit",
        fit_columns_on_grid_load=False,
        allow_unsafe_jscode=False,
        enable_enterprise_modules=False,
        key=f"rankings_grid_{eav_overrides_path.parent.name}",
        custom_css={
            ".flag-cell": {"text-align": "center", "font-size": "15px"},
            ".eav-override-cell": {"color": "#f0b429", "font-weight": "700"},
        },
    )

    returned = grid_return.data
    if returned is None or "player_id" not in returned.columns:
        return

    if "Flag" in grid_frame.columns:
        current_flags = dict(zip(existing_flags["player_id"], existing_flags["flag"]))
        updated_flags = dict(current_flags)
        for player_id, icon in zip(returned["player_id"], returned["Flag"]):
            # Translate the displayed icon back to the name the file stores.
            flag_value = PLAYER_FLAG_BY_ICON.get(str(icon).strip(), "")
            if flag_value in PLAYER_FLAG_VALUES:
                updated_flags[player_id] = flag_value
            elif player_id in updated_flags:
                del updated_flags[player_id]

        if updated_flags != current_flags:
            save_player_flags(
                pd.DataFrame(
                    {
                        "player_id": list(updated_flags.keys()),
                        "flag": list(updated_flags.values()),
                    }
                ),
                flags_path,
            )


def render_eav_override_editor(
    frame: pd.DataFrame,
    existing_eav_overrides: pd.DataFrame,
    eav_overrides_path: Path,
) -> None:
    """Batch-edit manual EAV overrides and persist only on form submission."""
    eligible = frame[frame["position"].isin(EAV_OVERRIDE_POSITIONS)].copy()
    if eligible.empty:
        return

    league_key = eav_overrides_path.parent.name
    result_key = f"eav_batch_save_result_{league_key}"
    save_result = st.session_state.pop(result_key, None)
    with st.expander("Edit EAV Overrides", expanded=save_result is not None):
        if save_result:
            st.success(save_result)
        st.caption(
            "Enter overrides for any number of players, then save once. Leave an "
            "override blank—or clear it—to use the computed EAV."
        )

        override_by_player_id = existing_eav_overrides.set_index("player_id")[
            "value"
        ]
        editor = eligible[
            ["player_id", "name", "position", "position_rank", "eav_computed"]
        ].copy()
        editor["eav_override"] = editor["player_id"].map(override_by_player_id)
        editor = editor.sort_values(
            ["position_rank", "name"], ascending=[True, True]
        ).reset_index(drop=True)

        with st.form(
            key=f"eav_override_form_{league_key}",
            clear_on_submit=False,
        ):
            edited = st.data_editor(
                editor,
                column_config={
                    "player_id": None,
                    "name": st.column_config.TextColumn("Player", width="large"),
                    "position": st.column_config.TextColumn("Position", width="small"),
                    "position_rank": st.column_config.NumberColumn(
                        "Position Rank",
                        format="%d",
                        width="small",
                    ),
                    "eav_computed": st.column_config.NumberColumn(
                        "Computed EAV",
                        format="%.0f",
                        width="small",
                    ),
                    "eav_override": st.column_config.NumberColumn(
                        "EAV Override",
                        min_value=0.0,
                        step=1.0,
                        format="%.0f",
                        width="small",
                    ),
                },
                disabled=[
                    "player_id",
                    "name",
                    "position",
                    "position_rank",
                    "eav_computed",
                ],
                hide_index=True,
                width="stretch",
                height=min(560, max(260, 36 * (len(editor) + 1))),
                key=f"eav_override_editor_{league_key}",
            )
            save_clicked = st.form_submit_button(
                "Save EAV Changes",
                type="primary",
                width="content",
            )

        if save_clicked:
            current_overrides = dict(
                zip(
                    existing_eav_overrides["player_id"],
                    existing_eav_overrides["value"],
                )
            )
            updated_overrides = collect_eav_form_overrides(
                edited,
                existing_eav_overrides,
            )
            if updated_overrides != current_overrides:
                ordered_overrides = sorted(updated_overrides.items())
                save_eav_overrides(
                    pd.DataFrame(
                        ordered_overrides,
                        columns=["player_id", "value"],
                    ),
                    eav_overrides_path,
                )
                message = (
                    f"Saved {len(updated_overrides):,} manual EAV override(s)."
                )
            else:
                message = "No EAV changes needed saving."
            st.session_state[result_key] = message
            st.cache_data.clear()
            st.rerun()


def render_methodology(
    source_status: dict[str, Any],
    fart_status: dict[str, Any],
) -> None:
    with st.expander("How these rankings work"):
        left, right = st.columns(2)
        with left:
            st.markdown(
                """
                **Our Score**

                Sleeper's season projection scored under Raymond Key LoF rules.
                It does not include age, positional scarcity, ECR, Boone values,
                market adjustments, or auction value.

                **Ranking scope**

                QB, RB, WR, and TE Overall Ranks are calculated across every
                projected player before rostered players are removed. K and DST
                receive Position Ranks only.
                """
            )
        with right:
            st.markdown(
                """
                **Market references**

                Dynasty ECR is the mean of DynastyProcess 1QB and 2QB ECR.
                Boone Rank compares positional trade values across the player
                pool; QB value is the mean of his 1QB and 2QB values.

                **Movement**

                Positive movement means improvement. Prior and 7-day movement
                remain blank until qualifying distinct snapshots exist.
                """
            )

        st.caption(
            "Current ranking snapshot: "
            f"{fart_status.get('current_snapshot_id', 'not available')} · "
            "Ranking build: "
            f"{format_timestamp(fart_status.get('last_success_at'))} · "
            "Sleeper source success: "
            f"{format_timestamp(source_status.get('sources', {}).get('sleeper_projections', {}).get('last_success_at'))}"
        )


def movement_availability_notes(fart_status: dict[str, Any]) -> list[str]:
    """Explain movement windows that do not yet have a comparison state."""
    notes = []
    if not fart_status.get("prior_snapshot_id"):
        if fart_status.get("snapshot_created") is False:
            notes.append(
                "Prior Δ is blank because only one distinct rank state exists; "
                "the latest refresh left every rank unchanged."
            )
        else:
            notes.append("Prior Δ needs a second distinct rank state.")
    if not fart_status.get("seven_day_snapshot_id"):
        notes.append("7-Day Δ needs a snapshot at least seven days older.")
    if (
        fart_status.get("preseason_baseline_snapshot_id")
        and fart_status.get("preseason_baseline_snapshot_id")
        == fart_status.get("current_snapshot_id")
    ):
        notes.append("Preseason Δ is 0 while the current state is the baseline.")
    return notes


def render_scoring_validation(
    visible_rankings: pd.DataFrame,
    league_config: dict[str, Any],
    fart_config: dict[str, Any],
) -> None:
    st.markdown(
        '<div class="section-label">OUR SCORE VALIDATION</div>',
        unsafe_allow_html=True,
    )

    scored_projections_path = league_paths.league_db_path(
        league_config["league_id"], "scored_projections.csv"
    )
    scored = load_scored_projections(
        str(scored_projections_path),
        scored_projections_path.stat().st_mtime,
    )
    eligible = visible_rankings[visible_rankings["our_score"].notna()].copy()
    if eligible.empty:
        st.info("No projected player is available in the current view.")
        return

    eligible = eligible.drop_duplicates("player_id").set_index("player_id")
    scored_lookup = scored.drop_duplicates("player_id").set_index("player_id")
    player_ids = [
        player_id
        for player_id in eligible.index
        if player_id in scored_lookup.index
    ]
    if not player_ids:
        st.info("No scoring detail is available for the current view.")
        return

    def player_label(player_id: str) -> str:
        player = eligible.loc[player_id]
        team = str(player.get("nfl_team", "")).strip() or "FA"
        return (
            f"{player['name']} · {player['position']} · {team} · "
            f"Our Score {float(player['our_score']):.2f}"
        )

    with st.expander("Inspect a player’s Our Score", expanded=False):
        selected_player_id = st.selectbox(
            "Player",
            options=player_ids,
            format_func=player_label,
            help="Search by typing a player's name.",
        )
        detail = build_scoring_detail(
            scored_lookup.loc[selected_player_id],
            league_config,
            fart_config,
        )

        status_text = "Complete" if detail["score_complete"] else "Provisional"
        metric_columns = st.columns(4)
        metric_columns[0].metric("Our Score", f"{detail['our_score']:.2f}")
        metric_columns[1].metric(
            "Sleeper half-PPR",
            f"{detail['source_points_half_ppr']:.2f}",
            help=(
                "Sleeper's generic half-PPR total is shown only as source context. "
                "It is not used in Our Score."
            ),
        )
        metric_columns[2].metric("Score status", status_text)
        metric_columns[3].metric(
            "Math check",
            "Passed" if detail["math_matches"] else "Review",
        )

        if detail["score_warning"]:
            st.warning(detail["score_warning"])
        elif detail["math_matches"]:
            st.success(
                "The displayed components independently sum to the canonical Our Score."
            )
        else:
            st.error(
                "The displayed component math does not match the canonical Our Score."
            )

        component_frame = pd.DataFrame(detail["components"]).drop(
            columns=["component_matches"]
        )
        st.dataframe(
            component_frame,
            hide_index=True,
            width="stretch",
            column_config={
                "Sleeper Projection": st.column_config.NumberColumn(
                    format="%.2f"
                ),
                "Points": st.column_config.NumberColumn(format="%.2f"),
            },
        )
        st.markdown(
            f"**Component total:** `{detail['component_total']:.2f}` "
            f"→ **Our Score:** `{detail['our_score']:.2f}`"
        )
        st.caption(
            f"Projection source: Sleeper · Source data: "
            f"{format_timestamp(detail['source_updated_at'])}"
        )

        if detail["limitations"]:
            st.markdown("**Excluded or approximated for this position**")
            for limitation in detail["limitations"]:
                st.markdown(f"- {limitation}")


def main() -> None:
    st.set_page_config(
        page_title="FART · Free Agent Rankings",
        page_icon="F",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    st.markdown(
        """
        <style>
            .stApp {
                background:
                    radial-gradient(circle at 8% 0%, rgba(224, 167, 70, .12), transparent 26rem),
                    #0f171d;
            }
            .block-container {
                max-width: 1540px;
                padding-top: 2.25rem;
                padding-bottom: 3rem;
            }
            #MainMenu, footer { visibility: hidden; }
            [data-testid="stHeader"] { background: transparent; }
            .brand-lockup {
                display: flex;
                align-items: center;
                gap: 1rem;
                margin-bottom: 1.4rem;
            }
            .fart-logo {
                display: inline-grid;
                place-items: center;
                min-width: 7.5rem;
                padding: .45rem .75rem .38rem;
                border: 2px solid #e0a746;
                color: #e0a746;
                font-size: 2rem;
                line-height: 1;
                font-weight: 900;
                letter-spacing: .04em;
            }
            .product-name {
                color: #f4f0e7;
                font-size: clamp(1.1rem, 2.2vw, 1.65rem);
                font-weight: 760;
                letter-spacing: -.025em;
            }
            .section-label {
                color: #e0a746;
                font-size: .72rem;
                font-weight: 750;
                letter-spacing: .16em;
            }
            .league-context {
                color: #9eacb5;
                font-size: .82rem;
                margin-top: -.7rem;
                margin-bottom: .75rem;
            }
            .source-card {
                border: 1px solid #2b3942;
                background: rgba(22, 34, 42, .78);
                padding: 1rem 1.05rem;
                min-height: 7.1rem;
                margin-top: .5rem;
            }
            .source-card-top {
                display: flex;
                align-items: center;
                gap: .55rem;
            }
            .status-dot {
                width: .5rem;
                height: .5rem;
                border-radius: 50%;
                display: inline-block;
            }
            .status-dot.healthy { background: #63c49b; box-shadow: 0 0 0 4px rgba(99, 196, 155, .1); }
            .status-dot.error { background: #f17967; box-shadow: 0 0 0 4px rgba(241, 121, 103, .1); }
            .source-name { color: #f4f0e7; font-weight: 700; }
            .source-role { color: #82929c; font-size: .78rem; margin: .35rem 0 1rem 1.05rem; }
            .source-meta {
                display: flex;
                justify-content: space-between;
                gap: 1rem;
                border-top: 1px solid #29363f;
                padding-top: .65rem;
                color: #a9b5bc;
                font-size: .72rem;
            }
            .section-label { margin-top: 1.65rem; }
            div[data-testid="stMetric"] {
                border-left: 2px solid #d59f43;
                padding: .2rem 0 .2rem .8rem;
            }
            div[data-testid="stMetricLabel"] { color: #8d9ca6; }
            div[data-testid="stMetricValue"] { color: #f4f0e7; letter-spacing: -.035em; }
            div[data-testid="stAlert"] { border-radius: 0; }
            div[data-baseweb="select"] > div { border-radius: 0; }
            button { border-radius: 0 !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="brand-lockup">
            <span class="fart-logo">FART</span>
            <span class="product-name">Free Agent Rankings Table</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    leagues = discover_leagues()
    if not leagues:
        st.error(
            "No league is configured. Add a config under 00_admin/leagues/ "
            "before running the dashboard."
        )
        st.stop()

    st.markdown('<div class="section-label">ADMIN</div>', unsafe_allow_html=True)
    selector_column, spacer = st.columns([1.7, 3.3])
    with selector_column:
        selected_league_name = st.selectbox(
            "Select league",
            options=list(leagues),
            index=0,
        )
    del spacer

    league = leagues[selected_league_name]
    st.markdown(
        f'<div class="league-context">{league["season"]} · {league["format"]}</div>',
        unsafe_allow_html=True,
    )

    data_path = league["data_path"]
    league_config_path = league_paths.league_config_path(league["league_id"])
    scored_projections_path = league_paths.league_db_path(
        league["league_id"], "scored_projections.csv"
    )
    # These three are true prerequisites for this league to be configured at
    # all -- if missing, that's a setup error worth stopping for.
    hard_required_paths = [
        FART_CONFIG_PATH,
        SOURCE_STATUS_PATH,
        league_config_path,
    ]
    missing_paths = [path for path in hard_required_paths if not path.exists()]
    if missing_paths:
        st.error(
            "The dashboard cannot load because a canonical project file is missing: "
            + ", ".join(path.name for path in missing_paths)
        )
        st.stop()

    fart_config = load_json(str(FART_CONFIG_PATH), FART_CONFIG_PATH.stat().st_mtime)
    league_config = load_json(
        str(league_config_path),
        league_config_path.stat().st_mtime,
    )
    source_status = load_json(
        str(SOURCE_STATUS_PATH), SOURCE_STATUS_PATH.stat().st_mtime
    )

    # data_path/scored_projections_path are NOT hard-required: a brand-new
    # league (see docs/adding-a-league.md) or a hosted volume that predates
    # this league's data legitimately won't have them yet. Render the
    # source-refresh and roster-upload controls in Free Agent Rankings regardless, so the
    # user has a way to actually generate this data instead of hitting a
    # dead page.
    has_league_data = data_path.exists() and scored_projections_path.exists()

    # My Team and League Analysis both answer "who owns what, at what
    # salary". A league without roster tracking has no answer to give, so
    # those tabs are omitted rather than rendered empty.
    tracks_rosters = league_paths.roster_tracking_enabled(league_config)
    if tracks_rosters:
        rankings_tab, my_team_tab, league_analysis_tab = st.tabs(
            ["Free Agent Rankings", "My Team", "League Analysis"]
        )
    else:
        (rankings_tab,) = st.tabs(["Free Agent Rankings"])
        my_team_tab = None
        league_analysis_tab = None

    with rankings_tab:
        render_source_status(source_status, league["league_id"])
        if tracks_rosters:
            render_roster_management(league)
        if not has_league_data:
            st.info(
                f"No rankings have been built yet for {league['league_id']}. "
                + (
                    "Upload a roster above (if you haven't yet) and click "
                    "Update All to populate this league's data."
                    if tracks_rosters
                    else "Click Update All to populate this league's data."
                )
            )
        else:
            rankings = load_rankings(str(data_path), data_path.stat().st_mtime)

            player_flags_path = league_paths.league_db_path(
                league["league_id"], "player_flags.csv"
            )
            player_flags_mtime = (
                player_flags_path.stat().st_mtime
                if player_flags_path.exists()
                else 0.0
            )
            player_flags = load_player_flags(
                str(player_flags_path), player_flags_mtime
            )
            flag_by_player_id = player_flags.set_index("player_id")["flag"]
            rankings["hot_cold"] = (
                rankings["player_id"]
                .map(flag_by_player_id)
                .map(PLAYER_FLAG_ICONS)
                .fillna("")
            )

            eav_overrides_path = league_paths.league_db_path(
                league["league_id"], "eav_overrides.csv"
            )
            eav_overrides_mtime = (
                eav_overrides_path.stat().st_mtime
                if eav_overrides_path.exists()
                else 0.0
            )
            eav_overrides = load_eav_overrides(
                str(eav_overrides_path), eav_overrides_mtime
            )
            eav_override_by_player_id = eav_overrides.set_index("player_id")["value"]
            rankings["eav_computed"] = rankings["estimated_auction_value"]
            rankings["estimated_auction_value"] = (
                rankings["player_id"]
                .map(eav_override_by_player_id)
                .combine_first(rankings["estimated_auction_value"])
            )
            rankings["eav_is_override"] = rankings["player_id"].isin(
                eav_override_by_player_id.index
            )

            fart_status = (
                source_status.get("derived_outputs", {})
                .get(league["league_id"], {})
                .get("fart_rankings", {})
            )
            kicker_incomplete = (
                source_status.get("sources", {})
                .get("sleeper_projections", {})
                .get("incomplete_kicker_scores", 0)
            )

            st.markdown(
                '<div class="section-label">RANKING BOARD</div>',
                unsafe_allow_html=True,
            )
            filter_column, all_column, context_column = st.columns([2.2, 1, 1.8])
            with filter_column:
                selected_positions = st.multiselect(
                    "Positions",
                    options=POSITION_ORDER,
                    default=DEFAULT_POSITION_FILTER,
                )
            with all_column:
                show_all = st.toggle("Show every free agent", value=False)
            with context_column:
                st.caption(
                    "Default view keeps the highest-ranked available players at each "
                    "position. Use the grid's Columns and Filters panels for deeper cuts."
                )

            visible_rankings = apply_position_limits(
                rankings,
                selected_positions,
                fart_config["default_position_limits"],
                show_all,
            )

            projected_count = int(visible_rankings["our_score"].notna().sum())
            rookie_count = (
                int(visible_rankings["is_rookie"].fillna(False).sum())
                if "is_rookie" in visible_rankings
                else 0
            )
            metrics = st.columns(4)
            metrics[0].metric("Free agents shown", f"{len(visible_rankings):,}")
            metrics[1].metric("With projections", f"{projected_count:,}")
            metrics[2].metric("Rookies shown", f"{rookie_count:,}")
            metrics[3].metric(
                "Last ranking build",
                format_timestamp(fart_status.get("last_success_at")).split(" · ")[0],
            )

            if kicker_incomplete and "K" in selected_positions:
                st.warning(
                    f"Kicker projections are provisional for all {kicker_incomplete} "
                    "projected kickers. Sleeper does not break field-goal attempts out by "
                    "distance, so the current model awards 3 points per projected make."
                )

            if not selected_positions:
                st.info("Select at least one position to populate the ranking board.")
            else:
                build_grid(
                    visible_rankings,
                    board_columns(fart_config["default_columns"], league_config),
                    player_flags,
                    player_flags_path,
                    eav_overrides_path,
                )
                movement_notes = movement_availability_notes(fart_status)
                if movement_notes:
                    st.caption("Movement availability — " + " ".join(movement_notes))
                render_eav_override_editor(
                    visible_rankings,
                    eav_overrides,
                    eav_overrides_path,
                )

            render_scoring_validation(
                visible_rankings,
                league_config,
                fart_config,
            )
            render_methodology(source_status, fart_status)
            eav_editing_note = (
                " Flag is a green/yellow/red bucket you set directly in the ranking "
                "grid. Use Edit EAV "
                "Overrides to change any number of QB/RB/WR/TE values, then save "
                "the batch once. Overrides appear in amber and persist across "
                "projection updates; clear an override to return to the computed "
                "value."
            )
            if uses_tier_pricing(league_config):
                st.caption(
                    "Estimated Auction Value prices each free agent from this "
                    "league's own draft history. Players are ranked by Our Score, "
                    "bucketed into cost tiers, and charged what that tier has "
                    "actually gone for. Because scoring rules have shifted between "
                    "seasons, each draft's dollar figures are ranked only against "
                    "the other picks in that same draft, and the per-season tier "
                    "averages are then averaged together." + eav_editing_note
                )
            else:
                st.caption(
                    "Estimated Auction Value predicts what a free agent would fetch in "
                    "the upcoming auction, using only current-season data (Our Score, "
                    "Dynasty ECR, and current rostered salaries). Free agents are ranked "
                    "against each other, not the full rostered pool, then priced by "
                    "decay from a ceiling anchored to the top of the real rostered "
                    "salary market. Historical draft salaries aren't used since a past "
                    "cap change makes them incomparable across years." + eav_editing_note
                )

    if my_team_tab is not None:
        with my_team_tab:
            render_my_team(league_config)

    if league_analysis_tab is not None:
        with league_analysis_tab:
            render_league_analysis(league_config)


if __name__ == "__main__":
    main()
