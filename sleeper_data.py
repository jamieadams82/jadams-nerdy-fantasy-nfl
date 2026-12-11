"""
Data layer for the Sleeper standings app.

Pulls leagues, rosters and members for any Sleeper username(s) and builds two
pandas DataFrames:

  * standings  - every team in every league found (one row per roster)
  * my_teams   - the rows from `standings` owned (or co-owned) by the
                 usernames that were searched, tagged with that username

All derived "case statement" columns and calculations live in this file so
they can be reused outside the Streamlit UI (e.g. in a notebook or a CSV job).
"""

from __future__ import annotations

import re

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

import pandas as pd
import requests

BASE_URL = "https://api.sleeper.app/v1"
SPORT = "nfl"
EXCLUDE_NAME_TEXT = "playoff"  # leagues whose name contains this are left out entirely
# Specific leagues to leave out entirely (exact name; capitals and extra spaces ignored)
EXCLUDE_LEAGUE_NAMES = {
    "Bestball Fast Draft Hub",
    "Bestballers #56 Draftking hub",
}


def _norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


_EXCLUDED = {_norm(n) for n in EXCLUDE_LEAGUE_NAMES}


def is_excluded(league_name: str | None) -> bool:
    return EXCLUDE_NAME_TEXT in _norm(league_name) or _norm(league_name) in _EXCLUDED
MAX_WORKERS = 8 # Sleeper allows ~1000 calls/min; 8 parallel calls stays well inside that

_session = requests.Session()


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def sleeper_api(endpoint: str):
    response = _session.get(f"{BASE_URL}/{endpoint}", timeout=30)
    response.raise_for_status()
    return response.json()


def get_nfl_state() -> dict:
    """Current NFL season / week according to Sleeper."""
    try:
        return sleeper_api("state/nfl") or {}
    except Exception:
        return {}


def get_user(username: str) -> dict | None:
    # Sleeper returns HTTP 200 with a null body for an unknown username
    return sleeper_api(f"user/{username.strip()}") or None


def get_user_leagues(user_id: str, season: int) -> list[dict]:
    return sleeper_api(f"user/{user_id}/leagues/{SPORT}/{season}") or []


def get_league_members_and_rosters(league_id: str) -> tuple[list, list]:
    members = sleeper_api(f"league/{league_id}/users") or []
    rosters = sleeper_api(f"league/{league_id}/rosters") or []
    return members, rosters


def get_winners_bracket(league_id: str) -> list[dict]:
    """Sleeper only builds the winners bracket once the regular season is over."""
    try:
        return sleeper_api(f"league/{league_id}/winners_bracket") or []
    except Exception:
        return []


def get_matchups(league_id: str, week: int) -> list[dict]:
    return sleeper_api(f"league/{league_id}/matchups/{week}") or []


# ---------------------------------------------------------------------------
# CASE-STATEMENT STYLE DERIVED COLUMNS
# ---------------------------------------------------------------------------

# Competitions whose standings are decided by total points for rather than win-loss record
POINTS_RANKED_COMPETITIONS = {"Summer Slam"}

COMPETITION_ORDER = ["Standard", "Weekly", "Summer Slam", "Pre Draft"]

_WEEKLY = re.compile(r"\bweek\s?\d+|\bslate|thanksgiving|thanksgving", re.IGNORECASE)
_STARTS_WITH_POD = re.compile(r"^\s*pod(?![a-z])", re.IGNORECASE)  # "Pod 4…", "Pod4…" – not "Podcast…"


def _is_summer_slam(name: str) -> bool:
    """Name STARTS with 'Pod' AND contains 'summer' OR 'slam', any capitalisation."""
    n = name.lower()
    return bool(_STARTS_WITH_POD.match(name)) and ("summer" in n or "slam" in n)
_PRE_DRAFT = re.compile(r"\bpod \d+ pre draft contest\b", re.IGNORECASE)  # "Pod <number> Pre Draft Contest", single spaces


def competition(league_name: str | None) -> str:
    """
    CASE
      WHEN name has 'week' + number ('Week 5' or 'Week5'), 'slate' or 'thanksgiving' THEN 'Weekly'
      WHEN name starts with 'Pod' AND (name contains 'summer' OR 'slam')            THEN 'Summer Slam'
      WHEN name contains 'Pod <number> Pre Draft Contest'                            THEN 'Pre Draft'
      ELSE 'Standard'
    END
    Rules are checked in that order, so the first match wins.
    """
    name = league_name or ""
    if _WEEKLY.search(name):
        return "Weekly"
    if _is_summer_slam(name):
        return "Summer Slam"
    if _PRE_DRAFT.search(name):
        return "Pre Draft"
    return "Standard"


def league_format(settings: dict) -> str:
    """CASE settings.type WHEN 0 'Redraft' WHEN 1 'Keeper' WHEN 2 'Dynasty'."""
    return {0: "Redraft", 1: "Keeper", 2: "Dynasty"}.get(settings.get("type"), "Unknown")


def draft_style(settings: dict) -> str:
    return "Best ball" if settings.get("best_ball") == 1 else "Managed"


def scoring_format(scoring: dict) -> str:
    rec = scoring.get("rec")
    if rec is None or rec == 0:
        base = "Standard"
    elif rec == 1:
        base = "PPR"
    elif rec == 0.5:
        base = "Half PPR"
    else:
        base = f"{rec:g} PPR"
    if (scoring.get("bonus_rec_te") or 0) > 0:
        base += " + TEP"
    return base


def qb_format(roster_positions: list[str]) -> str:
    positions = roster_positions or []
    if "SUPER_FLEX" in positions:
        return "Superflex"
    if positions.count("QB") >= 2:
        return "2QB"
    return "1QB"


def league_size_band(n_teams: int) -> str:
    if n_teams <= 8:
        return "Small (≤8)"
    if n_teams <= 12:
        return "Standard (10-12)"
    return "Large (13+)"


def standing_tier(position: int, n_teams: int, playoff_teams: int) -> str:
    """Where a team sits in the table."""
    if position == 1:
        return "1st place"
    if position <= playoff_teams:
        return "Playoff spot"
    if position <= playoff_teams + 2:
        return "In the hunt"
    if position > n_teams - max(1, n_teams // 4):
        return "Bottom quarter"
    return "Mid-table"


def luck_label(row: pd.Series) -> str:
    """
    Lucky / Unlucky using expected wins when all-play was calculated,
    otherwise by comparing points-for rank with standings position.
    """
    if pd.notna(row.get("wins_vs_expected")):
        diff = row["wins_vs_expected"]
        if diff >= 1.5:
            return "Lucky"
        if diff <= -1.5:
            return "Unlucky"
        return "Fair"
    gap = row["current_position"] - row["pf_rank"]  # positive = record worse than scoring
    if gap >= 3:
        return "Unlucky"
    if gap <= -3:
        return "Lucky"
    return "Fair"


def scoring_tier(pf_vs_avg_pct: float) -> str:
    if pf_vs_avg_pct >= 10:
        return "Elite scorer"
    if pf_vs_avg_pct >= 0:
        return "Above average"
    if pf_vs_avg_pct >= -10:
        return "Below average"
    return "Struggling"


# ---------------------------------------------------------------------------
# ALL-PLAY (expected wins)
# ---------------------------------------------------------------------------

def bracket_roster_ids(bracket: list[dict]) -> set[int]:
    """Every roster that appears in the winners bracket (teams with a bye show up from round 2)."""
    ids = set()
    for match in bracket or []:
        for key in ("t1", "t2"):
            if isinstance(match.get(key), int):
                ids.add(match[key])
    return ids


def regular_season_weeks(league: dict) -> int:
    """Week number of the last regular-season week."""
    return ((league.get("settings", {}) or {}).get("playoff_week_start") or 15) - 1


def regular_season_start_week(league: dict) -> int:
    """Leagues can start after week 1 (Sleeper's start_week setting)."""
    return max(1, (league.get("settings", {}) or {}).get("start_week") or 1)


def regular_season_game_weeks(league: dict) -> int:
    """How many weeks of regular-season games the league has."""
    return max(0, regular_season_weeks(league) - regular_season_start_week(league) + 1)


def last_regular_season_week(league: dict, nfl_state: dict) -> int:
    settings = league.get("settings", {}) or {}
    playoff_start = settings.get("playoff_week_start") or 15
    last_reg = playoff_start - 1
    scored = settings.get("last_scored_leg")
    same_season = str(nfl_state.get("season")) == str(league.get("season"))
    if same_season and nfl_state.get("season_type") == "regular" and nfl_state.get("week"):
        # Only count weeks that are finished. Sleeper can report the week in progress as "scored"
        # while games are still being played, which would treat it as complete too early.
        completed = max(0, int(nfl_state["week"]) - 1)
        scored = min(scored, completed) if scored else completed
    elif not scored:
        scored = last_reg
    return max(0, min(scored, last_reg))


def _pairings(matchups: list[dict]) -> dict[int, int]:
    """{roster_id: opponent_roster_id} for one week (teams without an opponent are left out)."""
    groups: dict[int, list[int]] = {}
    for m in matchups:
        if m.get("matchup_id") is not None:
            groups.setdefault(m["matchup_id"], []).append(m["roster_id"])
    opp = {}
    for pair in groups.values():
        if len(pair) == 2:
            opp[pair[0]], opp[pair[1]] = pair[1], pair[0]
    return opp


def all_play(league: dict, nfl_state: dict) -> dict[int, dict]:
    """
    Weekly metrics from every regular-season week's matchups.

    All-play: each played week, compare every team's score with every other team's.
    Strength of schedule (SOS): how strong the opponents are, measured by each opponent's
    season average points per week (points, not record, so it isn't distorted by luck).
      sos_played_ppw    - average strength of opponents already played
      sos_remaining_ppw - average strength of opponents still to play in the regular season
                          (Sleeper publishes future fixtures, so this is known in advance)

    Returns {roster_id: {...}}.
    """
    played = last_regular_season_week(league, nfl_state)
    reg_weeks = regular_season_weeks(league)
    out: dict[int, dict] = {}
    points: dict[int, list[float]] = {}
    opponents_played: dict[int, list[int]] = {}
    opponents_left: dict[int, list[int]] = {}

    for week in range(regular_season_start_week(league), reg_weeks + 1):
        matchups = get_matchups(league["league_id"], week)
        if not matchups:
            continue
        opp = _pairings(matchups)
        if week <= played:
            scores = {m["roster_id"]: (m.get("points") or 0) for m in matchups}
            if all(v == 0 for v in scores.values()):
                continue
            n = len(scores)
            for rid, pts in scores.items():
                points.setdefault(rid, []).append(pts)
                if rid in opp:
                    opponents_played.setdefault(rid, []).append(opp[rid])
                beat = sum(1 for o, p in scores.items() if o != rid and pts > p)
                tied = sum(1 for o, p in scores.items() if o != rid and pts == p)
                rec = out.setdefault(rid, {"all_play_w": 0, "all_play_l": 0, "all_play_t": 0,
                                           "expected_wins": 0.0, "weeks": 0})
                rec["all_play_w"] += beat
                rec["all_play_t"] += tied
                rec["all_play_l"] += (n - 1) - beat - tied
                rec["expected_wins"] += (beat + 0.5 * tied) / (n - 1) if n > 1 else 0
                rec["weeks"] += 1
        else:
            for rid, o in opp.items():
                opponents_left.setdefault(rid, []).append(o)

    ppw = {rid: sum(v) / len(v) for rid, v in points.items() if v}

    def strength(opps: list[int]):
        vals = [ppw[o] for o in opps if o in ppw]
        return sum(vals) / len(vals) if vals else None

    for rid in set(out) | set(opponents_left):
        rec = out.setdefault(rid, {"all_play_w": 0, "all_play_l": 0, "all_play_t": 0,
                                   "expected_wins": 0.0, "weeks": 0})
        rec["sos_played_ppw"] = strength(opponents_played.get(rid, []))
        rec["sos_remaining_ppw"] = strength(opponents_left.get(rid, []))
        rec["sos_games_remaining"] = len(opponents_left.get(rid, []))
    out["_league_avg_ppw"] = sum(ppw.values()) / len(ppw) if ppw else None
    return out


def sos_tier(pct) -> str | None:
    """CASE on opponents' strength vs league average (%)."""
    if pct is None or pd.isna(pct):
        return None
    if pct >= 5:
        return "Very tough"
    if pct >= 2:
        return "Tough"
    if pct > -2:
        return "Average"
    if pct > -5:
        return "Easy"
    return "Very easy"


# ---------------------------------------------------------------------------
# STANDINGS FOR ONE LEAGUE
# ---------------------------------------------------------------------------

def _pts(settings: dict, key: str) -> float:
    return (settings.get(key, 0) or 0) + (settings.get(f"{key}_decimal", 0) or 0) / 100


def playoff_qualification(df: pd.DataFrame, league: dict, nfl_state: dict,
                          bracket_ids: set[int], playoff_teams: int, median: bool,
                          points_ranked: bool = False, competition: str = "Standard") -> pd.DataFrame:
    """
    Qualified-for-playoffs calculation.

    1. Playoff bracket exists      -> Qualified if the team is in Sleeper's winners bracket.
    2. Regular season finished but  -> Qualified if standings position <= playoff_teams.
       no bracket yet
    3. Regular season in progress  -> "Clinched" if fewer than `playoff_teams` other teams
                                      can still reach this team's win total, even if this
                                      team loses every remaining game (ties count as a threat,
                                      so a clinch never depends on tiebreakers).
                                      "Eliminated" if at least `playoff_teams` teams already
                                      have more wins than this team can possibly reach.

    Two flags come out of this:
      qualified_for_playoffs = "Yes" when the team is in a playoff place right now (once the bracket
                               exists, when it is in the bracket). Can still change mid-season.
      clinched_playoffs      = "Yes" only when it is mathematically impossible for the team NOT to make
                               the playoffs: status Clinched, or Qualified once the season is decided.
    """
    status = (league.get("status") or "").lower()
    # Games left come from each team's own record: total regular-season games minus games already
    # in its record. A week still being played isn't in anyone's record yet, so it counts as left.
    total_games = regular_season_game_weeks(league) * (2 if median else 1)
    games_left = [max(0, total_games - int(g)) for g in df["games_played"]]
    season_over = bool(bracket_ids) or status == "complete" or (total_games > 0 and max(games_left) == 0)
    clinch_applies = competition == "Standard" and not points_ranked

    df["regular_season_games_left"] = (games_left if status in ("in_season", "complete", "post_season")
                                       else pd.NA)
    ws = df["win_score"].tolist()
    max_ws = [w + g for w, g in zip(ws, games_left)]

    labels = []
    for i, (rid, pos) in enumerate(zip(df["roster_id"], df["current_position"])):
        if status in ("pre_draft", "drafting") or (sum(df["games_played"]) == 0 and not bracket_ids):
            labels.append("Not started")
        elif bracket_ids:
            labels.append("Qualified" if rid in bracket_ids else "Missed playoffs")
        elif season_over:
            labels.append("Qualified" if pos <= playoff_teams else "Missed playoffs")
        elif not clinch_applies:
            # Clinched / eliminated only applies to Standard competitions; elsewhere show position only
            labels.append("In position" if pos <= playoff_teams else "Chasing")
        else:
            threats = sum(1 for j, m in enumerate(max_ws) if j != i and m >= ws[i])
            ahead_for_sure = sum(1 for j, w in enumerate(ws) if j != i and w > max_ws[i])
            if threats < playoff_teams:
                labels.append("Clinched")
            elif ahead_for_sure >= playoff_teams:
                labels.append("Eliminated")
            elif pos <= playoff_teams:
                labels.append("In position")
            else:
                labels.append("Chasing")
    df["playoff_status"] = labels
    not_started = df["playoff_status"].eq("Not started")
    if bracket_ids:
        qualified = df["roster_id"].isin(bracket_ids)
    else:
        qualified = (df["current_position"] <= playoff_teams) & ~not_started
    df["qualified_for_playoffs"] = qualified.map({True: "Yes", False: "No"})
    if competition == "Standard":
        df["clinched_playoffs"] = df["playoff_status"].isin(["Qualified", "Clinched"]).map({True: "Yes", False: "No"})
    else:
        df["clinched_playoffs"] = "N/A"  # metric only applies to Standard competitions
    return df


def league_standings(league: dict, members: list, rosters: list,
                     allplay: dict[int, dict] | None = None, nfl_state: dict | None = None,
                     bracket: list[dict] | None = None) -> pd.DataFrame:
    settings = league.get("settings", {}) or {}
    scoring = league.get("scoring_settings", {}) or {}
    member_lookup = {m["user_id"]: m for m in members}
    median = settings.get("league_average_match") == 1
    best_ball = settings.get("best_ball") == 1

    rows = []
    for roster in rosters:
        s = roster.get("settings", {}) or {}
        owner_id = roster.get("owner_id")
        member = member_lookup.get(owner_id, {})
        metadata = member.get("metadata", {}) or {}
        wins, losses, ties = s.get("wins", 0) or 0, s.get("losses", 0) or 0, s.get("ties", 0) or 0
        rows.append({
            "owner_id": owner_id,
            "co_owner_ids": roster.get("co_owners") or [],
            "roster_id": roster["roster_id"],
            "owner_display_name": member.get("display_name"),
            "team_name": metadata.get("team_name") or member.get("display_name") or f"Team {roster['roster_id']}",
            "wins": wins, "losses": losses, "ties": ties,
            "points_for": _pts(s, "fpts"),
            "points_against": _pts(s, "fpts_against"),
            "max_points_for": _pts(s, "ppts"),
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    n = len(df)
    playoff_teams = settings.get("playoff_teams") or max(1, n // 2)

    # --- league-level columns -------------------------------------------------
    df["league_id"] = league["league_id"]
    df["league_name"] = league.get("name")
    df["season"] = int(league.get("season") or 0)
    df["league_status"] = (league.get("status") or "").replace("_", " ").title()
    df["competition"] = competition(league.get("name"))
    df["league_format"] = league_format(settings)
    df["draft_style"] = draft_style(settings)
    df["best_ball"] = best_ball
    df["scoring_format"] = scoring_format(scoring)
    df["qb_format"] = qb_format(league.get("roster_positions"))
    df["league_size"] = n
    df["league_size_band"] = league_size_band(n)
    df["playoff_teams"] = playoff_teams
    df["median_game"] = median

    # --- ranking ---------------------------------------------------------------
    # CASE WHEN competition = 'Summer Slam' THEN rank by points for (then wins)
    #      ELSE rank by wins (ties count half), then points for END
    df["win_score"] = df["wins"] + 0.5 * df["ties"]
    points_ranked = df["competition"].iloc[0] in POINTS_RANKED_COMPETITIONS
    df["ranking_basis"] = "Points for" if points_ranked else "Record"
    sort_cols = ["points_for", "win_score"] if points_ranked else ["win_score", "points_for"]
    df = df.sort_values(sort_cols, ascending=[False, False]).reset_index(drop=True)
    df["current_position"] = df.index + 1

    # --- calculations ---------------------------------------------------------
    df["games_played"] = df["wins"] + df["losses"] + df["ties"]
    df["weeks_played"] = df["games_played"] / (2 if median else 1)
    df["record"] = df.apply(
        lambda r: f"{r.wins}-{r.losses}" + (f"-{r.ties}" if r.ties else ""), axis=1)
    df["win_pct"] = (df["win_score"] / df["games_played"].where(df["games_played"] > 0)).round(3)
    df["points_per_week"] = (df["points_for"] / df["weeks_played"].where(df["weeks_played"] > 0)).round(2)
    df["point_diff"] = (df["points_for"] - df["points_against"]).round(2)

    pf_avg, pa_avg = df["points_for"].mean(), df["points_against"].mean()
    df["pf_vs_avg_pct"] = ((df["points_for"] / pf_avg - 1) * 100).round(1) if pf_avg else 0.0
    df["pa_vs_avg_pct"] = ((df["points_against"] / pa_avg - 1) * 100).round(1) if pa_avg else 0.0
    df["pf_rank"] = df["points_for"].rank(ascending=False, method="min").astype(int)
    df["pa_rank"] = df["points_against"].rank(ascending=False, method="min").astype(int)

    # Finish percentile: 100 = first, 0 = last; comparable across league sizes
    df["finish_percentile"] = (100 * (1 - (df["current_position"] - 1) / max(n - 1, 1))).round(1)

    # Lineup efficiency only means something when you set lineups yourself
    if best_ball:
        df["lineup_efficiency_pct"] = pd.NA
    else:
        df["lineup_efficiency_pct"] = (
            100 * df["points_for"] / df["max_points_for"].where(df["max_points_for"] > 0)).round(1)

    df["in_playoff_position"] = df["current_position"] <= playoff_teams
    # Automatic bye: CASE WHEN current_position IN (1, 2) THEN 'Yes' ELSE 'No' END
    df["automatic_bye"] = df["current_position"].isin([1, 2]).map({True: "Yes", False: "No"})
    # Summer Slam advancing: CASE WHEN competition = 'Summer Slam' AND current_position IN (1, 2) THEN 'Yes'
    #                             WHEN competition = 'Summer Slam' THEN 'No' ELSE NULL END
    if df["competition"].iloc[0] == "Summer Slam":
        df["summer_slam_advancing"] = df["automatic_bye"]
    else:
        df["summer_slam_advancing"] = pd.NA
    if points_ranked:
        # games back means nothing here, so show points back of the last playoff place instead
        cutoff = df["points_for"].iloc[min(playoff_teams, n) - 1]
        df["games_back_of_playoffs"] = pd.NA
        df["points_back_of_playoffs"] = (cutoff - df["points_for"]).clip(lower=0).round(2)
    else:
        cutoff = df["win_score"].iloc[min(playoff_teams, n) - 1]
        df["games_back_of_playoffs"] = (cutoff - df["win_score"]).clip(lower=0)
        df["points_back_of_playoffs"] = pd.NA

    # --- all-play -------------------------------------------------------------
    sos_cols = ["sos_played_pct", "sos_played_rank", "sos_played_tier", "sos_remaining_pct",
                "sos_remaining_rank", "sos_remaining_tier", "sos_games_remaining"]
    if allplay:
        allplay = dict(allplay)
        league_avg_ppw = allplay.pop("_league_avg_ppw", None)
        ap = pd.DataFrame.from_dict(allplay, orient="index")
        ap.index.name = "roster_id"
        df = df.merge(ap.reset_index(), on="roster_id", how="left")
        df["expected_wins"] = df["expected_wins"].round(2)
        df["all_play_record"] = df.apply(
            lambda r: f"{int(r.all_play_w)}-{int(r.all_play_l)}" if pd.notna(r.all_play_w) else None, axis=1)
        tot = df["all_play_w"] + df["all_play_l"] + df["all_play_t"]
        df["all_play_win_pct"] = ((df["all_play_w"] + 0.5 * df["all_play_t"]) / tot.where(tot > 0)).round(3)
        # head-to-head wins only (strip the median game) for a fair comparison
        h2h_wins = df["wins"] + 0.5 * df["ties"]
        if median:
            h2h_wins = h2h_wins / 2  # approximation: half of a median league's wins come from the median game
        df["wins_vs_expected"] = (h2h_wins - df["expected_wins"]).round(2)

        # --- strength of schedule (not used for points-ranked leagues: opponents don't matter there)
        if league_avg_ppw and not points_ranked:
            for kind in ("played", "remaining"):
                col = pd.to_numeric(df[f"sos_{kind}_ppw"], errors="coerce")
                df[f"sos_{kind}_pct"] = ((col / league_avg_ppw - 1) * 100).round(1)
                df[f"sos_{kind}_rank"] = df[f"sos_{kind}_pct"].rank(ascending=False, method="min").astype("Int64")
                df[f"sos_{kind}_tier"] = df[f"sos_{kind}_pct"].apply(sos_tier)
            df["sos_games_remaining"] = df["sos_games_remaining"].fillna(0).astype(int)
        else:
            for col in sos_cols:
                df[col] = pd.NA
        df = df.drop(columns=[c for c in ("sos_played_ppw", "sos_remaining_ppw", "weeks") if c in df])
    else:
        for col in ["expected_wins", "all_play_record", "all_play_win_pct", "wins_vs_expected"] + sos_cols:
            df[col] = pd.NA

    # --- case-statement labels ------------------------------------------------
    df["standing_tier"] = [standing_tier(p, n, playoff_teams) for p in df["current_position"]]
    df["scoring_tier"] = df["pf_vs_avg_pct"].apply(scoring_tier)
    df["luck"] = "Not applicable" if points_ranked else df.apply(luck_label, axis=1)
    df = playoff_qualification(df, league, nfl_state or {}, bracket_roster_ids(bracket),
                               playoff_teams, median, points_ranked, df["competition"].iloc[0])

    return df.drop(columns=["win_score"])


# ---------------------------------------------------------------------------
# FULL PIPELINE
# ---------------------------------------------------------------------------

def build_dataset(usernames: Iterable[str], seasons: int | Iterable[int], include_all_play: bool = False,
                  progress: Callable[[float, str], None] | None = None):
    """
    `seasons` is one season (e.g. 2026) or several (e.g. [2024, 2025, 2026]).
    Returns (my_teams_df, standings_df, found_users, errors).
    """
    seasons = sorted({int(seasons)} if isinstance(seasons, (int, str)) else {int(x) for x in seasons})
    season_text = ", ".join(map(str, seasons))
    progress = progress or (lambda *_: None)
    errors: list[str] = []
    nfl_state = get_nfl_state()

    # 1. users
    users: dict[str, dict] = {}
    for name in dict.fromkeys(u.strip() for u in usernames if u and u.strip()):
        try:
            user = get_user(name)
            if user:
                users[user["user_id"]] = user
            else:
                errors.append(f"No Sleeper user called '{name}'")
        except Exception as exc:  # network / HTTP issues
            errors.append(f"Could not look up '{name}': {exc}")
    if not users:
        return pd.DataFrame(), pd.DataFrame(), users, errors
    progress(0.05, f"Found {len(users)} user(s)")

    # 2. leagues for every user and season (each season of a league has its own league_id)
    leagues: dict[str, dict] = {}
    pairs = [(uid, yr) for uid in users for yr in seasons]
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        results = pool.map(lambda pair: (pair[0], get_user_leagues(*pair)), pairs)
        for uid, user_leagues in results:
            for lg in user_leagues:
                leagues[lg["league_id"]] = lg

    # Drop leagues with "playoff" in the name, plus the specific leagues in EXCLUDE_LEAGUE_NAMES
    leagues = {lid: lg for lid, lg in leagues.items() if not is_excluded(lg.get("name"))}
    if not leagues:
        errors.append(f"No {season_text} leagues found for these users")
        return pd.DataFrame(), pd.DataFrame(), users, errors
    progress(0.10, f"Found {len(leagues)} league(s)")

    # 3. members, rosters (and optionally all-play) for each league
    def process(league: dict):
        members, rosters = get_league_members_and_rosters(league["league_id"])
        ap = all_play(league, nfl_state) if include_all_play else None
        status = (league.get("status") or "").lower()
        bracket = get_winners_bracket(league["league_id"]) if status in ("in_season", "post_season", "complete") else []
        return league_standings(league, members, rosters, ap, nfl_state, bracket)

    frames = []
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        futures = {pool.submit(process, lg): lg for lg in leagues.values()}
        for i, fut in enumerate(futures, 1):
            lg = futures[fut]
            try:
                frames.append(fut.result())
            except Exception as exc:
                errors.append(f"Skipped league '{lg.get('name')}': {exc}")
            progress(0.10 + 0.9 * i / len(futures), f"Processed {i}/{len(futures)} leagues")

    standings = pd.concat([f for f in frames if not f.empty], ignore_index=True) if frames else pd.DataFrame()
    if standings.empty:
        return pd.DataFrame(), standings, users, errors

    # 4. tag the searched users' teams (owner or co-owner)
    tagged = []
    for uid, user in users.items():
        mask = (standings["owner_id"] == uid) | standings["co_owner_ids"].apply(lambda c: uid in c)
        part = standings[mask].copy()
        part.insert(0, "user_id", uid)
        part.insert(0, "display_name", user.get("display_name"))
        part.insert(0, "username", user.get("username"))
        part["co_owned"] = part["owner_id"] != uid
        tagged.append(part)
    my_teams = pd.concat(tagged, ignore_index=True) if tagged else pd.DataFrame()

    standings["is_searched_user"] = standings["owner_id"].isin(users) | standings["co_owner_ids"].apply(
        lambda c: any(u in users for u in c))
    return my_teams, standings, users, errors


EXPORT_COLUMNS = [
    "username", "display_name", "user_id", "league_name", "league_id", "season", "league_status", "competition",
    "league_format", "draft_style", "best_ball", "scoring_format", "qb_format", "league_size",
    "league_size_band", "playoff_teams", "median_game", "roster_id", "team_name", "co_owned",
    "ranking_basis", "current_position", "standing_tier", "automatic_bye", "summer_slam_advancing", "qualified_for_playoffs", "clinched_playoffs", "playoff_status",
    "regular_season_games_left", "in_playoff_position", "games_back_of_playoffs", "points_back_of_playoffs",
    "finish_percentile", "record", "wins", "losses", "ties", "win_pct", "points_for",
    "points_against", "point_diff", "points_per_week", "pf_rank", "pa_rank", "pf_vs_avg_pct",
    "pa_vs_avg_pct", "scoring_tier", "max_points_for", "lineup_efficiency_pct",
    "expected_wins", "all_play_record", "all_play_win_pct", "wins_vs_expected", "luck",
    "sos_played_pct", "sos_played_rank", "sos_played_tier",
    "sos_remaining_pct", "sos_remaining_rank", "sos_remaining_tier", "sos_games_remaining",
]
