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

import time

import pandas as pd
import requests

# Bumped whenever this file's outputs change; app.py checks it matches.
DATA_VERSION = "2026-12-24.1"

BASE_URL = "https://api.sleeper.app/v1"
SPORT = "nfl"
EXCLUDE_NAME_TEXT = "playoff"  # leagues whose name contains this are left out entirely
# Leagues whose name contains any of these (capitals ignored) are also left out entirely
EXCLUDE_NAME_CONTAINS = ["#championship and sb pod", "#conference week only"]
# Specific leagues to leave out entirely (exact name; capitals and extra spaces ignored)
EXCLUDE_LEAGUE_NAMES = {
    "Bestball Fast Draft Hub",
    "Bestballers #56 Draftking hub",
}


def _norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


_EXCLUDED = {_norm(n) for n in EXCLUDE_LEAGUE_NAMES}


# Manual playoff formats, for leagues whose real playoffs differ from what is set up in Sleeper.
# Key: league name (capitals and extra spaces ignored). Teams are matched by owner display name.
# semi_finals are played in start_week; the winners meet in the final (and the losers in a 3rd place
# game) the week after. Sleeper's own bracket and consolation bracket are ignored for these leagues.
PLAYOFF_OVERRIDES = {
    "lord dike": {
        "start_week": 16,
        "semi_finals": [["jamieadams", "WelshFFBaller"], ["AaronGPFF", "Drdre211"]],
    },
}


def playoff_override(league: dict) -> dict | None:
    return PLAYOFF_OVERRIDES.get(" ".join((league.get("name") or "").lower().split()))


def override_bracket(ov: dict, table: pd.DataFrame) -> list[dict] | None:
    """Build a Sleeper-style bracket from an override; None if a named team can't be found."""
    who = {str(n).lower(): r for n, r in zip(table["owner_display_name"], table["roster_id"])}
    who.update({str(n).lower(): r for n, r in zip(table["team_name"], table["roster_id"])})
    pairs = [[who.get(str(x).lower()) for x in pair] for pair in ov["semi_finals"]]
    if any(r is None for pair in pairs for r in pair):
        return None
    return [
        {"m": 1, "r": 1, "t1": pairs[0][0], "t2": pairs[0][1], "w": None, "l": None},
        {"m": 2, "r": 1, "t1": pairs[1][0], "t2": pairs[1][1], "w": None, "l": None},
        {"m": 3, "r": 2, "p": 1, "t1": None, "t2": None, "t1_from": {"w": 1}, "t2_from": {"w": 2},
         "w": None, "l": None},
        {"m": 4, "r": 2, "p": 3, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2},
         "w": None, "l": None},
    ]


def is_excluded(league_name: str | None) -> bool:
    n = _norm(league_name)
    squashed = n.replace("# ", "#")        # treat "# Championship" like "#Championship"
    return (EXCLUDE_NAME_TEXT in n or n in _EXCLUDED
            or any(t in squashed for t in EXCLUDE_NAME_CONTAINS))
MAX_WORKERS = 8 # Sleeper allows ~1000 calls/min; 8 parallel calls stays well inside that

# One shared connection pool, with automatic retries for slow or dropped connections
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_retry = Retry(
    total=5, connect=5, read=5, status=5,
    backoff_factor=0.6,                       # waits 0.6s, 1.2s, 2.4s, 4.8s… between attempts
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=("GET",),
    respect_retry_after_header=True,
)
_session = requests.Session()
_session.mount("https://", HTTPAdapter(max_retries=_retry, pool_connections=4, pool_maxsize=MAX_WORKERS * 2))
TIMEOUT = (10, 30)  # seconds to connect, seconds to wait for data


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def sleeper_api(endpoint: str):
    response = _session.get(f"{BASE_URL}/{endpoint}", timeout=TIMEOUT)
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


def get_losers_bracket(league_id: str) -> list[dict]:
    """Consolation bracket (teams that missed the playoffs)."""
    try:
        return sleeper_api(f"league/{league_id}/losers_bracket") or []
    except Exception:
        return []


_POS_CACHE: dict = {"t": 0, "data": {}}


def get_player_positions() -> dict[str, list[str]]:
    """{player_id: eligible fantasy positions}, cached for 24 hours (Sleeper asks for at most one fetch a day)."""
    if time.time() - _POS_CACHE["t"] > 86400 or not _POS_CACHE["data"]:
        raw = sleeper_api("players/nfl") or {}
        _POS_CACHE["data"] = {pid: (p.get("fantasy_positions") or [p.get("position")] if p.get("position") else [])
                              for pid, p in raw.items()}
        _POS_CACHE["teams"] = {pid: p.get("team") for pid, p in raw.items()}
        _POS_CACHE["t"] = time.time()
    return _POS_CACHE["data"]


def get_player_teams() -> dict[str, str]:
    get_player_positions()
    return _POS_CACHE.get("teams", {})


def score_stats(stat_line: dict, scoring: dict) -> float:
    """Fantasy points for a stat line under a league's scoring settings (matches Sleeper's own figures)."""
    return sum(v * scoring[k] for k, v in (stat_line or {}).items()
               if k in scoring and isinstance(v, (int, float)))


def get_week_projection_inputs(season: int, week: int) -> dict:
    """This week's player projections and live stats (one call each, shared by every league)."""
    try:
        proj = sleeper_api(f"projections/nfl/regular/{season}/{week}") or {}
    except Exception:
        proj = {}
    try:
        stats = sleeper_api(f"stats/nfl/regular/{season}/{week}") or {}
    except Exception:
        stats = {}
    # NFL game status by team this week: pre_game / in_game / complete
    status: dict[str, str] = {}
    try:
        r = _session.get(f"https://api.sleeper.app/schedule/nfl/regular/{season}", timeout=TIMEOUT)
        if r.ok:
            for g in r.json() or []:
                if g.get("week") == week:
                    for side in ("home", "away"):
                        status[g.get(side)] = g.get("status")
    except Exception:
        pass
    return {"proj": proj, "stats": stats, "game_status": status}


def get_player_index() -> dict[str, dict]:
    """
    {player_id: {"name", "position", "team"}} for every NFL player Sleeper knows.
    Sleeper asks apps to fetch this large list at most once a day, so the app caches it for 24 hours.
    """
    out = {}
    for pid, p in (sleeper_api("players/nfl") or {}).items():
        name = p.get("full_name") or " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)
        if not name and p.get("position") == "DEF":
            name = f"{p.get('team') or pid} Defense"
        if name:
            out[pid] = {"name": name, "position": p.get("position") or "", "team": p.get("team") or "FA"}
    return out


def get_matchups(league_id: str, week: int) -> list[dict]:
    return sleeper_api(f"league/{league_id}/matchups/{week}") or []


# ---------------------------------------------------------------------------
# CASE-STATEMENT STYLE DERIVED COLUMNS
# ---------------------------------------------------------------------------

# Competitions whose standings are decided by total points for rather than win-loss record
POINTS_RANKED_COMPETITIONS = {"Summer Slam", "Points For"}

COMPETITION_ORDER = ["Standard", "Points For", "Weekly", "Summer Slam", "Pre Draft"]

_WEEKLY = re.compile(r"\bweek[\s#:_-]*\d+|\bslate|thanksgiving|thanksgving", re.IGNORECASE)  # "Week 15", "Week15", "Week  16", "Week-17"
_STARTS_WITH_POD = re.compile(r"^\s*pod(?![a-z])", re.IGNORECASE)  # "Pod 4…", "Pod4…" – not "Podcast…"


def _is_summer_slam(name: str) -> bool:
    """Name STARTS with 'Pod' AND contains 'summer' OR 'slam', any capitalisation."""
    n = name.lower()
    return bool(_STARTS_WITH_POD.match(name)) and ("summer" in n or "slam" in n)
_PRE_DRAFT = re.compile(r"\bpod \d+ pre draft contest\b", re.IGNORECASE)  # "Pod <number> Pre Draft Contest", single spaces


def competition(league_name: str | None, settings: dict | None = None) -> str:
    """
    CASE
      WHEN name has 'week' + number ('Week 5' or 'Week5'), 'slate' or 'thanksgiving' THEN 'Weekly'
      WHEN name starts with 'Pod' AND (name contains 'summer' OR 'slam')            THEN 'Summer Slam'
      WHEN name contains 'Pod <number> Pre Draft Contest'                            THEN 'Pre Draft'
      WHEN league has no playoffs (playoff_week_start = 0) AND is not Chopped        THEN 'Points For'
      ELSE 'Standard'
    END
    Rules are checked in that order, so the first match wins. 'Points For' leagues are won by
    whoever has the most points at the end of the season, so they are ranked on points for.
    """
    name = league_name or ""
    if _WEEKLY.search(name):
        return "Weekly"
    if _is_summer_slam(name):
        return "Summer Slam"
    if _PRE_DRAFT.search(name):
        return "Pre Draft"
    settings = settings or {}
    if settings.get("playoff_week_start") == 0 and settings.get("type") != 3:
        return "Points For"
    return "Standard"


def league_format(settings: dict) -> str:
    """CASE settings.type WHEN 0 'Redraft' WHEN 1 'Keeper' WHEN 2 'Dynasty' WHEN 3 'Chopped' ELSE 'Unknown'."""
    return {0: "Redraft", 1: "Keeper", 2: "Dynasty", 3: "Chopped"}.get(settings.get("type"), "Unknown")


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


def has_playoffs(league: dict) -> bool:
    """Sleeper uses playoff_week_start = 0 for leagues with no playoffs (e.g. season-long best ball)."""
    return (league.get("settings", {}) or {}).get("playoff_week_start") != 0


def regular_season_weeks(league: dict) -> int:
    """Week number of the last regular-season week (week 17 for leagues with no playoffs)."""
    pws = (league.get("settings", {}) or {}).get("playoff_week_start")
    if pws == 0:
        return 17
    return (pws or 15) - 1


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

    same_season = str(nfl_state.get("season")) == str(league.get("season"))
    current_week = (int(nfl_state.get("week") or 0)
                    if same_season and nfl_state.get("season_type") == "regular" else None)
    weekly_rows: list[dict] = []  # one row per team per gameweek (row-level gameweek data)

    for week in range(regular_season_start_week(league), reg_weeks + 1):
        matchups = get_matchups(league["league_id"], week)
        if not matchups:
            continue
        opp = _pairings(matchups)
        if week <= played:
            scores = {m["roster_id"]: (m.get("points") or 0) for m in matchups}
            if all(v == 0 for v in scores.values()):
                continue
            for rid, pts in scores.items():
                weekly_rows.append({"gameweek": week, "roster_id": rid, "points": round(pts, 2),
                                    "opponent_roster_id": opp.get(rid), "week_status": "Final"})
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
            live = week == current_week
            for m in matchups:
                weekly_rows.append({"gameweek": week, "roster_id": m["roster_id"],
                                    "points": round(m.get("points") or 0, 2) if live else None,
                                    "opponent_roster_id": opp.get(m["roster_id"]),
                                    "week_status": "In progress" if live else "Upcoming"})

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
    out["_weekly"] = weekly_rows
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


# ---------------------------------------------------------------------------
# CLINCHED PLAYOFFS (exact, using the real remaining fixtures)
# ---------------------------------------------------------------------------
# Based on the "play out every remaining result" approach: a team has clinched when there is NO
# combination of remaining results (win / loss / draw for every fixture) that leaves it outside the
# playoff places. Records are compared as 2*wins + ties. Teams level on record across the cut-off
# line count as NOT safe, because tiebreakers (points for) can't be known in advance.
#
# Speed-up: a team's worst case is always to lose all of its own remaining games (a win can only
# help it), so only the other fixtures are searched, with pruning. That keeps it fast even with
# several weeks left.

CLINCH_NODE_LIMIT = 1_500_000  # beyond this the search stops and the team counts as not clinched
# Only check clinching when this many regular-season weeks (or fewer) are left in a league.
# Earlier than that a clinch is practically impossible, and skipping saves calls to Sleeper.
CLINCH_MAX_WEEKS_LEFT = 4
NOT_CHECKED = "Not checked yet"


def _team_can_miss(team: int, scores: dict[int, int], fixtures: list[tuple[int, int]], spots: int,
                   limit: int) -> bool | None:
    """True if some set of results leaves `team` out of the top `spots`; None if the search was cut short."""
    cur = dict(scores)
    others_games = []
    for a, b in fixtures:
        if team == a:
            cur[b] += 2          # team loses
        elif team == b:
            cur[a] += 2
        else:
            others_games.append((a, b))
    thr = cur[team]
    others = [t for t in cur if t != team]
    remaining = {t: 0 for t in cur}
    for a, b in others_games:
        remaining[a] += 1
        remaining[b] += 1
    nodes = 0

    def search(i: int) -> bool | None:
        nonlocal nodes
        nodes += 1
        if nodes > limit:
            return None
        if sum(1 for t in others if cur[t] >= thr) >= spots:
            return True          # enough teams level with or above it: it can miss out
        if i == len(others_games):
            return False
        if sum(1 for t in others if cur[t] + 2 * remaining[t] >= thr) < spots:
            return False         # even best case for the chasers isn't enough
        a, b = others_games[i]
        remaining[a] -= 1
        remaining[b] -= 1
        found = False
        for da, db in ((2, 0), (0, 2), (1, 1)):   # a wins, b wins, draw
            cur[a] += da
            cur[b] += db
            r = search(i + 1)
            cur[a] -= da
            cur[b] -= db
            if r is None or r:
                found = r
                break
        remaining[a] += 1
        remaining[b] += 1
        return found

    return search(0)


def clinched_teams(scores: dict[int, int], fixtures: list[tuple[int, int]], spots: int,
                   limit: int = CLINCH_NODE_LIMIT) -> dict[int, bool]:
    """
    scores:   {roster_id: 2*wins + ties} from current records
    fixtures: remaining regular-season games as (roster_id, roster_id)
    Returns {roster_id: True if clinched}.
    """
    games = {t: 0 for t in scores}
    for a, b in fixtures:
        games[a] += 1
        games[b] += 1
    out = {}
    for team in scores:
        # Quick safe check: fewer than `spots` teams can even reach its current record
        threats = sum(1 for o in scores if o != team and scores[o] + 2 * games[o] >= scores[team])
        if threats < spots:
            out[team] = True
            continue
        # Quick rejection: already `spots` teams level with or ahead of it now
        if sum(1 for o in scores if o != team and scores[o] >= scores[team]) >= spots:
            out[team] = False
            continue
        can_miss = _team_can_miss(team, scores, fixtures, spots, limit)
        out[team] = can_miss is False
    return out


def remaining_fixtures(league: dict, games_played: list[int], median: bool,
                       weekly_rows: list[dict] | None = None) -> list[tuple[int, int]] | None:
    """
    Head-to-head fixtures not yet in teams' records (from Sleeper's schedule).
    Uses records rather than the calendar, so a week still being played counts as remaining.
    Reuses matchups already downloaded for the gameweek data; only fetches weeks it doesn't have.
    """
    start, last = regular_season_start_week(league), regular_season_weeks(league)
    done_weeks = int(min(games_played) // (2 if median else 1)) if games_played else 0
    known: dict[int, set] = {}
    for r in weekly_rows or []:
        if r.get("opponent_roster_id") is not None:
            known.setdefault(r["gameweek"], set()).add(tuple(sorted((r["roster_id"], r["opponent_roster_id"]))))
    fixtures = []
    for week in range(start + done_weeks, last + 1):
        if week in known:
            pairs = known[week]
        else:
            matchups = get_matchups(league["league_id"], week)
            if not matchups:
                return None
            pairs = {tuple(sorted((a, b))) for a, b in _pairings(matchups).items()}
        fixtures += sorted(pairs)
    return fixtures


def playoff_qualification(df: pd.DataFrame, league: dict, nfl_state: dict,
                          bracket_ids: set[int], playoff_teams: int, median: bool,
                          points_ranked: bool = False, competition: str = "Standard",
                          fixtures: list[tuple[int, int]] | None = None,
                          clinch_checked: bool = True) -> pd.DataFrame:
    """
    Qualified-for-playoffs calculation (standalone).

    qualified_for_playoffs = "Yes" when the team is in a playoff place right now (standings position
                             <= playoff_teams). Once Sleeper has built the playoff bracket, the bracket
                             decides instead. Mid-season this can still change week to week.

    playoff_status describes where the team stands:
      Qualified / Missed playoffs - once the bracket exists or the regular season is over
      In position / Chasing       - during the regular season
      Not started                 - before any games
    """
    status = (league.get("status") or "").lower()
    # Games left come from each team's own record: total regular-season games minus games already
    # in its record. A week still being played isn't in anyone's record yet, so it counts as left.
    total_games = regular_season_game_weeks(league) * (2 if median else 1)
    games_left = [max(0, total_games - int(g)) for g in df["games_played"]]
    season_over = status in ("post_season", "complete") or (total_games > 0 and max(games_left) == 0)
    # Sleeper returns a PROJECTED bracket (from current standings) during the regular season,
    # so the bracket is only trusted once the regular season is actually over.
    if not season_over:
        bracket_ids = set()
    df["regular_season_games_left"] = (games_left if status in ("in_season", "complete", "post_season")
                                       else pd.NA)

    not_started = status in ("pre_draft", "drafting") or (sum(df["games_played"]) == 0 and not bracket_ids)
    if bracket_ids:
        qualified = df["roster_id"].isin(bracket_ids)
    elif not_started:
        qualified = pd.Series(False, index=df.index)
    else:
        qualified = df["current_position"] <= playoff_teams
    # Qualified (and clinched below) only apply to Standard competition leagues that have playoffs
    playoffs = has_playoffs(league)
    df["qualified_for_playoffs"] = (qualified.map({True: "Yes", False: "No"})
                                    if competition == "Standard" and playoffs else "N/A")

    # --- clinched (Standard competitions only) ------------------------------------
    clinched = pd.Series(False, index=df.index)
    applies = competition == "Standard" and not points_ranked and playoffs
    basis = ""
    if applies and not not_started:
        if season_over:
            clinched = qualified.copy()
            basis = ("Playoff bracket" if bracket_ids else "League complete" if status == "complete"
                     else "All regular-season games played")
        elif clinch_checked:
            scores = dict(zip(df["roster_id"], (2 * df["wins"] + df["ties"]).astype(int)))
            if fixtures is not None:
                per_team = {t: 0 for t in scores}
                for x, y in fixtures:
                    per_team[x] = per_team.get(x, 0) + 1
                    per_team[y] = per_team.get(y, 0) + 1
                if any(per_team.get(t, 0) < g for t, g in zip(df["roster_id"], games_left)):
                    fixtures = None  # schedule doesn't cover every game left: use the safe bound instead
            if fixtures is not None and not median:
                # exact: every combination of the real remaining fixtures
                res = clinched_teams(scores, fixtures, playoff_teams)
                basis = "Remaining fixtures"
            else:
                basis = "Safe bound (median league)" if median else "Safe bound (no schedule)"
                # median leagues (or schedule unavailable): safe bound using games left from records
                left = dict(zip(df["roster_id"], games_left))
                res = {t: sum(1 for o in scores if o != t and scores[o] + 2 * left[o] >= scores[t]) < playoff_teams
                       for t in scores}
            clinched = df["roster_id"].map(res).fillna(False).astype(bool) if clinch_checked else clinched
    df["clinch_basis"] = basis
    df["playoff_week_start"] = (league.get("settings", {}) or {}).get("playoff_week_start")
    if not applies:
        df["clinched_playoffs"] = "N/A"
    elif not clinch_checked and not season_over and not not_started:
        df["clinched_playoffs"] = NOT_CHECKED  # more than CLINCH_MAX_WEEKS_LEFT weeks left
    else:
        df["clinched_playoffs"] = clinched.map({True: "Yes", False: "No"})

    if not playoffs:
        df["playoff_status"] = "No playoffs"
    elif not_started:
        df["playoff_status"] = "Not started"
    elif season_over:
        df["playoff_status"] = qualified.map({True: "Qualified", False: "Missed playoffs"})
    else:
        df["playoff_status"] = [("Clinched" if c else "In position") if q else "Chasing"
                                for q, c in zip(qualified, clinched)]
    return df


def league_standings(league: dict, members: list, rosters: list,
                     allplay: dict[int, dict] | None = None, nfl_state: dict | None = None,
                     bracket: list[dict] | None = None, fixtures_loader=None) -> pd.DataFrame:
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
            "players": list(roster.get("players") or []),   # current roster (Sleeper player ids)
            "team_name": metadata.get("team_name") or member.get("display_name") or f"Team {roster['roster_id']}",
            "wins": wins, "losses": losses, "ties": ties,
            "points_for": _pts(s, "fpts"),
            "points_against": _pts(s, "fpts_against"),
            # Max PF: best possible lineup each week (Sleeper's "ppts"); 0 means Sleeper doesn't provide it
            "max_points_for": _pts(s, "ppts") or None,
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    df["max_points_for"] = pd.to_numeric(df["max_points_for"], errors="coerce")
    n = len(df)
    playoff_teams = settings.get("playoff_teams") or max(1, n // 2)

    # --- league-level columns -------------------------------------------------
    df["league_id"] = league["league_id"]
    df["league_name"] = league.get("name")
    df["season"] = int(league.get("season") or 0)
    df["league_status"] = (league.get("status") or "").replace("_", " ").title()
    df["competition"] = competition(league.get("name"), settings)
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
    league_avg_ppw = None
    if allplay:
        allplay = dict(allplay)
        league_avg_ppw = allplay.pop("_league_avg_ppw", None)
        allplay.pop("_weekly", None)
        # A league that is still drafting (or has no games yet) has no weekly results at all
        allplay = {k: v for k, v in allplay.items() if isinstance(v, dict)} or None
    if allplay:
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
    fixtures = None
    status_now = (league.get("status") or "").lower()
    # Weeks left in this league's regular season, from teams' records
    games_per_week = 2 if median else 1
    weeks_left = (regular_season_game_weeks(league) * games_per_week
                  - int(df["games_played"].min())) / games_per_week
    clinch_checked = weeks_left <= CLINCH_MAX_WEEKS_LEFT
    if (clinch_checked and fixtures_loader and df["competition"].iloc[0] == "Standard" and not points_ranked
            and not median and status_now == "in_season"):
        try:
            fixtures = fixtures_loader(league, df["games_played"].astype(int).tolist(), median)
        except Exception:
            fixtures = None
    df = playoff_qualification(df, league, nfl_state or {}, bracket_roster_ids(bracket),
                               playoff_teams, median, points_ranked, df["competition"].iloc[0], fixtures,
                               clinch_checked)

    # A league with no games played yet (e.g. still drafting): positions are just list order,
    # so don't count anyone as 1st, on a bye or advancing
    df["season_started"] = int(df["games_played"].sum()) > 0
    if not df["season_started"].iloc[0]:
        df["standing_tier"] = "Not started"
        df["automatic_bye"] = "No"
        df["luck"] = "Not applicable"
        if df["competition"].iloc[0] == "Summer Slam":
            df["summer_slam_advancing"] = "No"
    return df.drop(columns=["win_score"])


# ---------------------------------------------------------------------------
# GAMEWEEK (ROW-LEVEL) DATA
# ---------------------------------------------------------------------------

def build_gameweeks(weekly_rows: list[dict], standings: pd.DataFrame) -> pd.DataFrame:
    """One row per team per gameweek, with result, opponent and how the score ranked that week."""
    if not weekly_rows or standings.empty:
        return pd.DataFrame()
    wk = pd.DataFrame(weekly_rows)
    teams = standings.set_index("roster_id")
    wk["team_name"] = wk["roster_id"].map(teams["team_name"])
    wk["owner_id"] = wk["roster_id"].map(teams["owner_id"])
    wk["co_owner_ids"] = wk["roster_id"].map(teams["co_owner_ids"])
    wk["opponent_team"] = wk["opponent_roster_id"].map(teams["team_name"])
    for col in ["league_id", "league_name", "season", "competition", "league_format", "draft_style",
                "league_size"]:
        wk[col] = standings[col].iloc[0]

    opp_pts = wk.set_index(["gameweek", "roster_id"])["points"]
    wk["opponent_points"] = [opp_pts.get((w, o)) if pd.notna(o) else None
                             for w, o in zip(wk["gameweek"], wk["opponent_roster_id"])]

    scored = wk["week_status"].isin(["Final", "In progress"])
    grp = wk[scored].groupby("gameweek")["points"]
    wk["week_avg_points"] = wk["gameweek"].map(grp.mean()).where(scored).round(2)
    wk["week_median_points"] = wk["gameweek"].map(grp.median()).where(scored).round(2)
    wk["week_high_points"] = wk["gameweek"].map(grp.max()).where(scored)
    wk["week_rank"] = wk[scored].groupby("gameweek")["points"].rank(ascending=False, method="min")
    wk["week_rank"] = wk["week_rank"].astype("Int64")
    wk["pts_vs_week_avg_pct"] = ((wk["points"] / wk["week_avg_points"] - 1) * 100).round(1)
    teams_in_week = wk[scored].groupby("gameweek")["roster_id"].count()
    wk["all_play_week_wins"] = (wk["gameweek"].map(teams_in_week) - wk["week_rank"]).where(scored)

    final = wk["week_status"].eq("Final")
    has_opp = wk["opponent_points"].notna()

    def result(r):
        if r.week_status != "Final" or pd.isna(r.opponent_points):
            return None
        return "W" if r.points > r.opponent_points else "L" if r.points < r.opponent_points else "T"
    wk["result"] = wk.apply(result, axis=1)
    wk["margin"] = (wk["points"] - wk["opponent_points"]).where(final & has_opp).round(2)
    wk["top_score_of_week"] = (wk["week_rank"] == 1).map({True: "Yes", False: "No"}).where(final)
    wk["beat_median"] = (wk["points"] > wk["week_median_points"]).map({True: "Yes", False: "No"}).where(final)
    return wk.sort_values(["gameweek", "week_rank"]).reset_index(drop=True)


GAMEWEEK_COLUMNS = [
    "username", "season", "league_name", "league_id", "competition", "league_format", "team_name",
    "gameweek", "week_status", "points", "opponent_team", "opponent_points", "result", "margin",
    "week_rank", "league_size", "top_score_of_week", "beat_median", "all_play_week_wins",
    "week_avg_points", "week_median_points", "week_high_points", "pts_vs_week_avg_pct",
]


# ---------------------------------------------------------------------------
# PLAYOFFS (winners and consolation brackets)
# ---------------------------------------------------------------------------

def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def bracket_rows(bracket: list[dict], bracket_name: str, week_points: dict[int, float]) -> list[dict]:
    """
    One row per team in a Sleeper bracket, describing where it stands right now.
    Sleeper bracket matches: r = round, m = match id, t1/t2 = roster ids (None until decided),
    w/l = winner/loser once played, p = placement match (1 = final, 3 = 3rd place, 5 = 5th place…).
    """
    if not bracket:
        return []
    teams = {m[k] for m in bracket for k in ("t1", "t2") if isinstance(m.get(k), int)}
    main = [m for m in bracket if m.get("p") in (None, 1)]
    last_round = max(m["r"] for m in main) if main else max(m["r"] for m in bracket)
    undecided = [m for m in bracket if m.get("w") is None]
    current_round = min(m["r"] for m in undecided) if undecided else None
    consolation = bracket_name == "Consolation"

    def round_name(r: int) -> str:
        gap = last_round - r
        return {0: "Final", 1: "Semi-final", 2: "Quarter-final"}.get(gap, f"Round {r}")

    rows = []
    for t in teams:
        ms = sorted([m for m in bracket if t in (m.get("t1"), m.get("t2"))], key=lambda m: m["r"])
        final = [m for m in ms if m.get("p") == 1]
        placement = [m for m in ms if m.get("p") not in (None, 1)]
        lost_main = [m for m in ms if m.get("l") == t and m.get("p") in (None, 1)]
        live = [m for m in ms if m.get("w") is None]
        status, stage, match = "Through", "", None
        if final and final[0].get("w") == t:
            status, stage = ("Consolation winner" if consolation else "Champion"), "Final"
        elif final and final[0].get("l") == t:
            status, stage = ("Consolation runner-up" if consolation else "Runner-up"), "Final"
        elif placement:
            pm = placement[-1]
            stage = f"{_ordinal(pm['p'])} place game"
            if pm.get("w") == t:
                status = f"Finished {_ordinal(pm['p'])}"
            elif pm.get("l") == t:
                status = f"Finished {_ordinal(pm['p'] + 1)}"
            else:
                status, match = f"Playing {stage}", pm
        elif lost_main:
            status, stage = "Eliminated", round_name(lost_main[-1]["r"])
        elif live:
            nxt = live[0]
            if current_round is not None and nxt["r"] > current_round:
                status, stage = "Bye", round_name(current_round)
            else:
                status, stage, match = "Playing", round_name(nxt["r"]), nxt
            if nxt["r"] == last_round and nxt.get("p") == 1 and status == "Playing":
                stage = "Final"
        if status == "Through" and ms:          # won, next opponent not set yet
            stage = round_name(min(max(m["r"] for m in ms) + 1, last_round))
        opp = None
        if match is not None:
            opp = match.get("t2") if match.get("t1") == t else match.get("t1")
            opp = opp if isinstance(opp, int) else None
        alive = status in ("Playing", "Bye", "Through", "Champion", "Consolation winner") and not (
            status == "Playing" and match is not None and match.get("p") not in (None, 1))
        rows.append({
            "roster_id": t, "bracket": bracket_name, "playoff_round": stage, "playoff_stage_status": status,
            "still_alive": "Yes" if (alive and not consolation and status != "Champion") else "No",
            "playing_this_week": "Yes" if match is not None and match.get("w") is None else "No",
            "opponent_roster_id": opp,
            "points_this_week": week_points.get(t) if match is not None else None,
            "opponent_points_this_week": week_points.get(opp) if opp is not None else None,
            "rounds_in_bracket": last_round,
        })
    return rows


SLOT_ELIGIBLE = {
    "QB": {"QB"}, "RB": {"RB"}, "WR": {"WR"}, "TE": {"TE"}, "K": {"K"}, "DEF": {"DEF"},
    "FLEX": {"RB", "WR", "TE"}, "WRRB_FLEX": {"WR", "RB"}, "REC_FLEX": {"WR", "TE"},
    "SUPER_FLEX": {"QB", "RB", "WR", "TE"}, "DL": {"DL", "DE", "DT"}, "LB": {"LB"}, "DB": {"DB", "CB", "S"},
    "IDP_FLEX": {"DL", "DE", "DT", "LB", "DB", "CB", "S"},
}


def projected_team_points(matchup: dict, league: dict, inputs: dict, positions: dict) -> float | None:
    """
    Projected final score this week, updating through the gameweek:
      game complete     -> the player's actual points
      game in progress  -> actual points so far, or his projection if that is higher
      game not started  -> his projection (0 if Sleeper has none, e.g. ruled out)
    Best ball: best possible lineup from the roster. Managed: the starters that were set.
    """
    if not matchup or not inputs.get("proj"):
        return None
    sc = league.get("scoring_settings") or {}
    stats, proj = inputs.get("stats", {}), inputs.get("proj", {})
    game_status, teams = inputs.get("game_status", {}), get_player_teams()

    def pts(pid):
        actual = score_stats(stats.get(pid), sc)
        projected = score_stats(proj.get(pid), sc)
        state = game_status.get(teams.get(pid))
        if state == "complete":
            return actual
        if state == "in_game":
            return max(actual, projected)
        if state == "pre_game":
            return projected
        return actual if (stats.get(pid) or {}).get("gp") else projected   # status unknown

    starters = [pid for pid in (matchup.get("starters") or []) if pid and pid != "0"]
    # Best ball, or a managed league whose lineup isn't set yet this week: use the best possible lineup
    if (league.get("settings") or {}).get("best_ball") == 1 or not starters:
        slots = [s for s in (league.get("roster_positions") or []) if s in SLOT_ELIGIBLE]
        slots.sort(key=lambda s: len(SLOT_ELIGIBLE[s]))            # fill the strictest slots first
        pool = {pid: pts(pid) for pid in (matchup.get("players") or [])}
        total = 0.0
        for slot in slots:
            ok = [pid for pid in pool if set(positions.get(pid) or []) & SLOT_ELIGIBLE[slot]]
            if ok:
                best = max(ok, key=pool.get)
                total += pool.pop(best)
        return round(total, 2)
    return round(sum(pts(pid) for pid in starters), 2)


def current_week_number(league: dict, nfl_state: dict) -> int | None:
    """The NFL week being played now, if this league is in the current season."""
    if str(nfl_state.get("season")) != str(league.get("season")):
        return None
    if nfl_state.get("season_type") not in ("regular", "post") or not nfl_state.get("week"):
        return None
    return int(nfl_state["week"])


def add_current_opponents(table: pd.DataFrame, week_matchups: list[dict], week: int | None) -> pd.DataFrame:
    """Add this week's opponent (roster id, team name, roster) to every team; blank with no opponent."""
    table["current_week"] = week
    if table.empty or not week_matchups:
        table["opp_this_week_roster_id"] = None
        table["opp_this_week_team"] = None
        table["opp_this_week_players"] = [[] for _ in range(len(table))]
        return table
    opp = _pairings(week_matchups)
    players_now = {m["roster_id"]: list(m.get("players") or []) for m in week_matchups}
    names = dict(zip(table["roster_id"], table["team_name"]))
    table["opp_this_week_roster_id"] = table["roster_id"].map(opp)
    table["opp_this_week_team"] = table["opp_this_week_roster_id"].map(names)
    table["opp_this_week_players"] = [players_now.get(o, []) if pd.notna(o) else []
                                      for o in table["opp_this_week_roster_id"]]
    return table


def playoff_round_weeks(league: dict, r: int, last_round: int) -> list[int]:
    """NFL weeks a playoff round is played over (Sleeper playoff_round_type: 0 = one week per round,
    1 = two-week final, 2 = two weeks per round)."""
    st = league.get("settings") or {}
    start, kind = int(st.get("playoff_week_start") or 15), int(st.get("playoff_round_type") or 0)
    if kind == 2:
        w = start + 2 * (r - 1)
        return [w, w + 1]
    w = start + (r - 1)
    return [w, w + 1] if (kind == 1 and r == last_round) else [w]


def resolve_bracket(bracket: list[dict], league: dict, nfl_state: dict, seeds: dict[int, int],
                    cache: dict) -> tuple[list[dict], bool]:
    """
    Sleeper can take a day or so to record playoff results after a week ends. Fill in any match whose
    week(s) are finished but has no winner yet, from the final scores (higher score wins; a tie goes to
    the better seed), then move teams into the next matches. Returns (bracket, provisional?).
    """
    if not bracket:
        return bracket, False
    same_season = str(nfl_state.get("season")) == str(league.get("season"))
    current = int(nfl_state.get("week") or 0) if same_season else 99
    br = [dict(m) for m in bracket]
    by_id = {m["m"]: m for m in br}
    main = [m for m in br if m.get("p") in (None, 1)]
    last_round = max((m["r"] for m in main), default=max(m["r"] for m in br))
    provisional = False

    def week_points(week):
        if week not in cache:
            cache[week] = {x["roster_id"]: (x.get("points") or 0) for x in get_matchups(league["league_id"], week)}
        return cache[week]

    def feed():   # place known winners / losers into the matches they lead to
        for m in br:
            for side in ("t1", "t2"):
                src = m.get(f"{side}_from")
                if m.get(side) is None and isinstance(src, dict):
                    (kind, mid), = src.items()
                    s_m = by_id.get(mid)
                    if s_m and s_m.get(kind) is not None:
                        m[side] = s_m[kind]

    for r in sorted({m["r"] for m in br}):
        feed()
        weeks = playoff_round_weeks(league, r, last_round)
        if max(weeks) >= current:            # round not finished yet
            continue
        for m in [x for x in br if x["r"] == r and x.get("w") is None]:
            a, b = m.get("t1"), m.get("t2")
            if not (isinstance(a, int) and isinstance(b, int)):
                continue
            pa = sum(week_points(w).get(a, 0) for w in weeks)
            pb = sum(week_points(w).get(b, 0) for w in weeks)
            if pa == pb == 0:
                continue                     # no scores yet: leave it for Sleeper
            a_wins = pa > pb or (pa == pb and seeds.get(a, 99) <= seeds.get(b, 99))
            m["w"], m["l"] = (a, b) if a_wins else (b, a)
            provisional = True
    feed()
    return br, provisional


def build_playoffs(league: dict, table: pd.DataFrame, nfl_state: dict,
                   projection_inputs: dict | None = None,
                   week_matchups: list[dict] | None = None) -> pd.DataFrame:
    """Playoff rows for a Standard league whose regular season is over and bracket is set."""
    if table.empty or table["competition"].iloc[0] != "Standard" or not has_playoffs(league):
        return pd.DataFrame()
    if not table["playoff_status"].isin(["Qualified", "Missed playoffs"]).any():
        return pd.DataFrame()            # regular season not finished: bracket is only a projection
    lid = league["league_id"]
    ov = playoff_override(league)
    ov_bracket = override_bracket(ov, table) if ov else None
    if ov_bracket:
        league = {**league, "settings": {**(league.get("settings") or {}),
                                          "playoff_week_start": ov["start_week"], "playoff_round_type": 0}}
        winners, losers = ov_bracket, []
    else:
        winners, losers = get_winners_bracket(lid), get_losers_bracket(lid)
    seeds = dict(zip(table["roster_id"], table["current_position"]))
    score_cache: dict = {}
    winners, prov_w = resolve_bracket(winners, league, nfl_state, seeds, score_cache)
    losers, prov_l = resolve_bracket(losers, league, nfl_state, seeds, score_cache)
    week_points: dict[int, float] = {}
    week_proj: dict[int, float | None] = {}
    same_season = str(nfl_state.get("season")) == str(league.get("season"))
    if same_season and nfl_state.get("week"):
        positions = get_player_positions() if projection_inputs else {}
        for m in (week_matchups if week_matchups is not None else get_matchups(lid, int(nfl_state["week"]))):
            week_points[m["roster_id"]] = round(m.get("points") or 0, 2)
            if projection_inputs:
                week_proj[m["roster_id"]] = projected_team_points(m, league, projection_inputs, positions)
    rows = bracket_rows(winners, "Winners", week_points) + bracket_rows(losers, "Consolation", week_points)
    for r in rows:
        if r["playing_this_week"] == "Yes" and r["opponent_roster_id"] is not None:
            mine, theirs = week_proj.get(r["roster_id"]), week_proj.get(r["opponent_roster_id"])
            r["projected_points"], r["opponent_projected_points"] = mine, theirs
            r["projected_result"] = (None if mine is None or theirs is None
                                     else "Win" if mine > theirs else "Lose" if mine < theirs else "Too close")
        else:
            r["projected_points"] = r["opponent_projected_points"] = r["projected_result"] = None
        # projected to advance: on a bye, or projected to win a title-race match this week
        r["projected_to_advance"] = ("Yes" if r["playoff_stage_status"] in ("Bye", "Through")
                                     or (r["playoff_stage_status"] == "Playing" and r["projected_result"] == "Win")
                                     else "No" if r["playoff_stage_status"] == "Playing" and r["projected_result"]
                                     else None)
    if not rows:
        return pd.DataFrame()
    po = pd.DataFrame(rows)
    teams = table.set_index("roster_id")
    po["team_name"] = po["roster_id"].map(teams["team_name"])
    po["owner_id"] = po["roster_id"].map(teams["owner_id"])
    po["co_owner_ids"] = po["roster_id"].map(teams["co_owner_ids"])
    po["seed"] = po["roster_id"].map(teams["current_position"])          # regular-season finish
    po["record"] = po["roster_id"].map(teams["record"])
    po["opponent_team"] = po["opponent_roster_id"].map(teams["team_name"])
    po["opponent_seed"] = po["opponent_roster_id"].map(teams["current_position"])
    po["playoff_week"] = int(nfl_state.get("week") or 0) if same_season else None
    po["results_provisional"] = [("Yes" if (prov_w if b == "Winners" else prov_l) else "No") for b in po["bracket"]]
    po["playoff_format"] = "Manual override" if ov_bracket else "Sleeper"
    for col in ["league_id", "league_name", "season", "competition", "league_format", "league_size",
                "playoff_teams"]:
        po[col] = table[col].iloc[0]
    return po


PLAYOFF_COLUMNS = [
    "username", "season", "league_name", "league_id", "bracket", "team_name", "seed", "record",
    "playoff_round", "playoff_stage_status", "still_alive", "playing_this_week", "playoff_week",
    "opponent_team", "opponent_seed", "points_this_week", "opponent_points_this_week",
    "projected_points", "opponent_projected_points", "projected_result", "projected_to_advance",
    "results_provisional", "playoff_format",
    "league_size", "playoff_teams", "league_format",
]


# ---------------------------------------------------------------------------
# FULL PIPELINE
# ---------------------------------------------------------------------------

def build_dataset(usernames: Iterable[str], seasons: int | Iterable[int], include_all_play: bool = False,
                  progress: Callable[[float, str], None] | None = None):
    """
    `seasons` is one season (e.g. 2026) or several (e.g. [2024, 2025, 2026]).
    Returns (my_teams_df, standings_df, found_users, errors, my_gameweeks_df, my_playoffs_df).
    my_gameweeks_df is only filled when include_all_play (weekly data) is True.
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
        return pd.DataFrame(), pd.DataFrame(), users, errors, pd.DataFrame(), pd.DataFrame()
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
        return pd.DataFrame(), pd.DataFrame(), users, errors, pd.DataFrame(), pd.DataFrame()
    progress(0.10, f"Found {len(leagues)} league(s)")

    # 3. members, rosters (and optionally all-play) for each league
    proj_inputs = None
    if nfl_state.get("season_type") in ("regular", "post") and nfl_state.get("week") \
            and int(nfl_state.get("season") or 0) in seasons:
        proj_inputs = get_week_projection_inputs(int(nfl_state["season"]), int(nfl_state["week"]))

    def process(league: dict):
        members, rosters = get_league_members_and_rosters(league["league_id"])
        ap = all_play(league, nfl_state) if include_all_play else None
        weekly_rows = ap.get("_weekly", []) if ap else []
        status = (league.get("status") or "").lower()
        bracket = get_winners_bracket(league["league_id"]) if status in ("in_season", "post_season", "complete") else []
        def loader(lg, games_played, median):
            return remaining_fixtures(lg, games_played, median, weekly_rows)
        table = league_standings(league, members, rosters, ap, nfl_state, bracket, loader)
        ov = playoff_override(league)
        ov_teams = set()
        if ov and not table.empty:
            ob = override_bracket(ov, table)
            if ob:
                ov_teams = {ob[0]["t1"], ob[0]["t2"], ob[1]["t1"], ob[1]["t2"]}
                q = table["roster_id"].isin(ov_teams)
                table["qualified_for_playoffs"] = q.map({True: "Yes", False: "No"})
                table["clinched_playoffs"] = q.map({True: "Yes", False: "No"})
                table["playoff_status"] = q.map({True: "Qualified", False: "Missed playoffs"})
        week = current_week_number(league, nfl_state)
        week_matchups = get_matchups(league["league_id"], week) if week and not table.empty else []
        table = add_current_opponents(table, week_matchups, week)
        playoffs = build_playoffs(league, table, nfl_state, proj_inputs, week_matchups if week else None)
        if playoffs is not None and not playoffs.empty and not table.empty:
            live = playoffs[(playoffs["playing_this_week"] == "Yes") & playoffs["opponent_roster_id"].notna()]
            bopp = dict(zip(live["roster_id"], live["opponent_roster_id"].astype(int)))
            players_now = {x["roster_id"]: list(x.get("players") or []) for x in week_matchups}
            names = dict(zip(table["roster_id"], table["team_name"]))
            for i, rid in zip(table.index, table["roster_id"]):
                if rid in bopp and (pd.isna(table.at[i, "opp_this_week_roster_id"]) or rid in ov_teams):
                    o = bopp[rid]
                    table.at[i, "opp_this_week_roster_id"] = o
                    table.at[i, "opp_this_week_team"] = names.get(o)
                    table.at[i, "opp_this_week_players"] = players_now.get(o, [])
        # A head-to-head game that matters this week: Standard league still in its regular season,
        # or a team playing a playoff / consolation bracket match this week (not a bye)
        if not table.empty:
            regular = (table["competition"] == "Standard") & table["playoff_status"].isin(
                ["In position", "Chasing", "Clinched"])
            in_bracket = set()
            if playoffs is not None and not playoffs.empty:
                live = playoffs[(playoffs["playing_this_week"] == "Yes") & playoffs["opponent_roster_id"].notna()]
                in_bracket = set(live["roster_id"])
            table["game_this_week"] = table["opp_this_week_roster_id"].notna() & (
                regular | table["roster_id"].isin(in_bracket))
        return table, build_gameweeks(weekly_rows, table), playoffs

    frames, week_frames, playoff_frames, failed = [], [], [], []
    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        futures = {pool.submit(process, lg): lg for lg in leagues.values()}
        for i, fut in enumerate(futures, 1):
            lg = futures[fut]
            try:
                table, weeks, playoffs = fut.result()
                frames.append(table)
                week_frames.append(weeks)
                playoff_frames.append(playoffs)
            except Exception:
                failed.append(lg)
            progress(0.10 + 0.85 * i / len(futures), f"Processed {i}/{len(futures)} leagues")

    # Second chance for any league that still failed: one at a time, after a short pause
    if failed:
        time.sleep(2)
        for j, lg in enumerate(failed, 1):
            for attempt in range(2):          # up to two more tries per league
                try:
                    table, weeks, playoffs = process(lg)
                    frames.append(table)
                    week_frames.append(weeks)
                    playoff_frames.append(playoffs)
                    break
                except Exception as exc:
                    if attempt == 1:
                        errors.append(f"Skipped league '{lg.get('name')}' after retrying: {type(exc).__name__}")
                    else:
                        time.sleep(3)
            progress(0.95 + 0.05 * j / len(failed), f"Retried {j}/{len(failed)} leagues")

    standings = pd.concat([f for f in frames if not f.empty], ignore_index=True) if frames else pd.DataFrame()
    if standings.empty:
        return pd.DataFrame(), standings, users, errors, pd.DataFrame(), pd.DataFrame()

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

    # 5. gameweek rows for the searched users' teams
    gameweeks = pd.concat([w for w in week_frames if not w.empty], ignore_index=True) if any(
        not w.empty for w in week_frames) else pd.DataFrame()
    my_weeks = pd.DataFrame()
    if not gameweeks.empty:
        parts = []
        for uid, user in users.items():
            mask = (gameweeks["owner_id"] == uid) | gameweeks["co_owner_ids"].apply(
                lambda c: isinstance(c, list) and uid in c)
            part = gameweeks[mask].copy()
            part.insert(0, "username", user.get("username"))
            parts.append(part)
        my_weeks = pd.concat(parts, ignore_index=True)

    # 6. playoff rows for the searched users' teams
    my_playoffs = pd.DataFrame()
    allpo = [f for f in playoff_frames if f is not None and not f.empty]
    if allpo:
        po = pd.concat(allpo, ignore_index=True)
        parts = []
        for uid, user in users.items():
            mask = (po["owner_id"] == uid) | po["co_owner_ids"].apply(lambda c: isinstance(c, list) and uid in c)
            part = po[mask].copy()
            part.insert(0, "username", user.get("username"))
            parts.append(part)
        my_playoffs = pd.concat(parts, ignore_index=True)
    return my_teams, standings, users, errors, my_weeks, my_playoffs


EXPORT_COLUMNS = [
    "username", "display_name", "user_id", "league_name", "league_id", "season", "league_status", "competition",
    "league_format", "draft_style", "best_ball", "scoring_format", "qb_format", "league_size",
    "league_size_band", "playoff_teams", "median_game", "roster_id", "team_name", "co_owned",
    "ranking_basis", "current_position", "standing_tier", "automatic_bye", "summer_slam_advancing", "qualified_for_playoffs", "clinched_playoffs", "clinch_basis", "playoff_status",
    "regular_season_games_left", "in_playoff_position", "games_back_of_playoffs", "points_back_of_playoffs",
    "finish_percentile", "record", "wins", "losses", "ties", "win_pct", "points_for", "max_points_for",
    "points_against", "point_diff", "points_per_week", "pf_rank", "pa_rank", "pf_vs_avg_pct",
    "pa_vs_avg_pct", "scoring_tier", "lineup_efficiency_pct",
    "expected_wins", "all_play_record", "all_play_win_pct", "wins_vs_expected", "luck",
    "sos_played_pct", "sos_played_rank", "sos_played_tier",
    "sos_remaining_pct", "sos_remaining_rank", "sos_remaining_tier", "sos_games_remaining",
]
