# J-Adams Nerdy Fantasy NFL App – Streamlit app
# Run locally:   streamlit run app.py

import hashlib
from datetime import date

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import importlib

import sleeper_data as sd

EXPECTED_DATA_VERSION = "2026-12-12.2"

# ---------------------------------------------------------------------------
# Donation button – put your PayPal link between the quotes, e.g. "https://www.paypal.com/paypalme/yourname"
# ---------------------------------------------------------------------------
PAYPAL_URL = "https://paypal.me/jamieadams82"
if getattr(sd, "DATA_VERSION", None) != EXPECTED_DATA_VERSION:
    sd = importlib.reload(sd)  # the server may still hold an old copy in memory: load the file again

st.set_page_config(page_title="J-Adams Nerdy Fantasy NFL App", page_icon="🏈", layout="wide")

# Validated categorical palette (fixed order – colour follows the user, never their rank)
# Cyberpunk palette – validated on the #0d0221 background (lightness band, contrast and
# colour-blind separation). Colour follows the user, never their rank.
SERIES = ["#00aacc", "#ff2a6d", "#a89a00", "#a970ff", "#22a83c"]  # cyan, pink, yellow, violet, green
BG, INK, MUTED, GRID = "#0d0221", "#e8e6ff", "#b3acd6", "rgba(0,229,255,0.12)"
PLAYOFF_ORDER = ["Qualified", "Clinched", "In position", "Chasing", "Missed playoffs", "Not started", "No playoffs"]
TIER_ORDER = ["1st place", "Playoff spot", "In the hunt", "Mid-table", "Bottom quarter"]
TIER_COLOURS = ["#5ce1f5", "#00c4e0", "#00a3bd", "#00829a", "#006478"]  # one hue: brightest = best
POS, NEG, NEUTRAL = "#00aacc", "#ff2a6d", "#6f6690"
# League formats keep a fixed colour each (same validated palette, fixed order)
FORMAT_ORDER = ["Redraft", "Keeper", "Dynasty", "Chopped", "Unknown"]
FORMAT_COLOURS = dict(zip(FORMAT_ORDER, ["#00aacc", "#ff2a6d", "#a89a00", "#a970ff", "#22a83c"]))
DIM = "#3a2a66"  # other teams, drawn behind the searched ones


def style(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None),
        hoverlabel=dict(font_size=13, bgcolor="#1b0b3b", bordercolor="#00e5ff", font_color=INK),
        bargap=0.25, barcornerradius=4, font=dict(color=MUTED),
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


# ---------------------------------------------------------------------------
# Data loading (cached for 10 minutes so filters don't re-hit the API)
# ---------------------------------------------------------------------------

def _data_code_version() -> str:
    """Fingerprint of sleeper_data.py, so saved results are thrown away whenever the data code changes."""
    try:
        return hashlib.md5(open(sd.__file__, "rb").read()).hexdigest()
    except Exception:
        return "unknown"


@st.cache_data(ttl=600, show_spinner=False)
def load(usernames: tuple[str, ...], seasons: tuple[int, ...], all_play: bool, code_version: str):
    return sd.build_dataset(usernames, seasons, all_play)


@st.cache_data(ttl=3600, show_spinner=False)
def nfl_state():
    return sd.get_nfl_state()


# ---------------------------------------------------------------------------
# Sidebar – search
# ---------------------------------------------------------------------------

state = nfl_state()
default_season = int(state.get("season") or date.today().year)

with st.sidebar:
    st.header("Search")
    raw = st.text_area("Sleeper usernames", key="raw_usernames",
                       placeholder="One per line, or separated by commas", height=110)
    mode = st.radio("Seasons", ["Current season", "Multiple seasons"], horizontal=True, key="season_mode")
    if mode == "Current season":
        seasons = (default_season,)
        st.caption(f"Loads the {default_season} season.")
    else:
        seasons = tuple(sorted(st.multiselect(
            "Choose seasons", list(range(default_season, 2016, -1)),
            default=[default_season, default_season - 1], key="multi_seasons",
            help="Choose two or more to see trends in the Seasons tab. More seasons take longer to load.",
        ))) or (default_season,)
    all_play = st.checkbox("Load gameweek data", key="all_play", value=True,
                           help="Week-by-week results (Gameweeks tab), all-play, expected wins and strength "
                                "of schedule. Fetches every week's matchups, so it's slower with lots of leagues.")
    if st.button("Load leagues", type="primary", width="stretch"):
        names = tuple(dict.fromkeys(n.strip() for n in raw.replace(",", "\n").splitlines() if n.strip()))
        st.session_state["query"] = (names, seasons, all_play)

query = st.session_state.get("query")

st.markdown("""
<style>
h1 { color: #e8e6ff; letter-spacing: 0.02em;
     text-shadow: 0 0 6px rgba(255,42,109,.55), 0 0 18px rgba(255,42,109,.35), 2px 0 0 rgba(0,229,255,.45); }
h2, h3 { color: #00e5ff; }
[data-testid="stMetricValue"] { color: #00e5ff; text-shadow: 0 0 10px rgba(0,229,255,.35); }
[data-testid="stMetricLabel"] p { text-transform: none; color: #b3acd6; }
[data-testid="stHeader"] { background: linear-gradient(90deg, #ff2a6d, #a970ff 50%, #00e5ff) top/100% 2px no-repeat, #0d0221; }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
</style>
""", unsafe_allow_html=True)
title_col, donate_col = st.columns([3, 1], vertical_alignment="center")
title_col.title("J-Adams Nerdy Fantasy NFL App")


def donate_button():
    import base64, html, pathlib
    img_path = pathlib.Path(__file__).parent / "assets" / "fund_my_addiction.jpg"
    try:
        img = "data:image/jpeg;base64," + base64.b64encode(img_path.read_bytes()).decode()
    except Exception:
        img = ""
    thumb = f'<img src="{img}" alt="" class="donate-thumb">' if img else ""
    if PAYPAL_URL.startswith("https://"):
        inner = (f'<a class="donate" href="{html.escape(PAYPAL_URL, quote=True)}" target="_blank" '
                 f'rel="noopener noreferrer">{thumb}<span class="donate-btn">Fund my addiction</span></a>')
    else:
        inner = (f'<span class="donate off" title="PayPal link not set yet">{thumb}'
                 f'<span class="donate-btn">Fund my addiction</span></span>')
    return """
<style>
.donate { display:inline-flex; align-items:center; gap:12px; text-decoration:none !important; }
.donate-thumb { width:72px; height:55px; object-fit:cover; border-radius:6px;
                border:2px solid #ff2a6d; box-shadow:0 0 10px rgba(255,42,109,.45); }
.donate-btn { padding:10px 16px; border-radius:6px; background:#ff2a6d; color:#0d0221 !important;
              font-weight:700; white-space:nowrap; box-shadow:0 0 12px rgba(255,42,109,.5);
              transition:box-shadow .15s, transform .15s; }
a.donate:hover .donate-btn, a.donate:focus-visible .donate-btn { box-shadow:0 0 18px rgba(0,229,255,.8);
              transform:translateY(-1px); }
a.donate:focus-visible { outline:2px solid #00e5ff; outline-offset:4px; border-radius:8px; }
.donate.off { opacity:.55; cursor:not-allowed; }
</style>""" + f'<div style="text-align:right">{inner}</div>'


donate_col.markdown(donate_button(), unsafe_allow_html=True)

if not query or not query[0]:
    st.info("Enter one or more Sleeper usernames in the sidebar, then press **Load leagues**.")
    st.stop()

season_label = "-".join(map(str, sorted({query[1][0], query[1][-1]})))
with st.spinner(f"Pulling {season_label} leagues from Sleeper…"):
    result = load(*query, _data_code_version())
if len(result) != 5 or getattr(sd, "DATA_VERSION", None) != EXPECTED_DATA_VERSION:
    import os
    try:
        size = f"{os.path.getsize(sd.__file__) / 1024:.0f} KB"
    except Exception:
        size = "unknown size"
    st.error("The app files are out of step: **sleeper_data.py** is an older version than **app.py**. "
             "Upload the latest sleeper_data.py next to app.py (not inside a subfolder), commit, then "
             "reboot the app.")
    st.caption(f"The app is reading `{sd.__file__}` ({size}, version "
               f"{getattr(sd, 'DATA_VERSION', 'none')}). The latest is about 45 KB, version {EXPECTED_DATA_VERSION}.")
    st.stop()
my_teams, standings, users, errors, my_weeks = result

for err in errors:
    st.warning(err)
if my_teams.empty:
    st.stop()

# Main filter: competition (buttons across the top; none selected = all)
comp_options = [c for c in sd.COMPETITION_ORDER if c in set(my_teams["competition"])]
f_comp = st.pills("Competition", comp_options, selection_mode="multi", default=None,
                  help="Leave all unselected to include every competition.") or []

# ---------------------------------------------------------------------------
# Sidebar – filters
# ---------------------------------------------------------------------------

def multiselect(label: str, col: str, order: list | None = None):
    opts = [o for o in (order or sorted(my_teams[col].dropna().unique())) if o in set(my_teams[col])]
    return st.multiselect(label, opts, default=[], placeholder="All")


with st.sidebar:
    st.header("Filters")
    f_season = multiselect("Season", "season", sorted(my_teams["season"].unique(), reverse=True)) \
        if my_teams["season"].nunique() > 1 else []
    _weeks = [int(w) for w in sorted(my_weeks["gameweek"].unique())] if not my_weeks.empty else []
    f_week = st.multiselect(
        "Gameweek", _weeks, default=_weeks, placeholder="Choose gameweeks", disabled=my_weeks.empty,
        format_func=lambda w: f"Week {w}",
        help="Filters the week-by-week data in the Gameweeks tab. Season tables and totals always cover "
             "the whole season." if not my_weeks.empty else "Tick 'Load gameweek data' and load again.")
    f_user = multiselect("User", "username")
    # League picker: one entry per league (the year is added when several seasons are loaded)
    _multi_season = my_teams["season"].nunique() > 1
    _league_names = (my_teams[["league_id", "league_name", "season"]].drop_duplicates("league_id")
                     .assign(label=lambda d: d["league_name"] + ((" (" + d["season"].astype(str) + ")")
                                                                if _multi_season else ""))
                     .sort_values(["label"], key=lambda c: c.str.lower())
                     .set_index("league_id")["label"])
    f_league = st.multiselect("League", list(_league_names.index), default=[], placeholder="All",
                              format_func=lambda i: _league_names[i])
    f_format = multiselect("League format", "league_format", FORMAT_ORDER)
    f_style = multiselect("Draft style", "draft_style")
    f_scoring = multiselect("Scoring", "scoring_format")
    f_qb = multiselect("QB format", "qb_format", ["1QB", "Superflex", "2QB"])
    f_size = multiselect("League size", "league_size_band", ["Small (≤8)", "Standard (10-12)", "Large (13+)"])
    f_qual = multiselect("Qualified for playoffs", "qualified_for_playoffs", ["Yes", "No", "N/A"])
    f_clinch = multiselect("Clinched playoffs", "clinched_playoffs", ["Yes", "No", sd.NOT_CHECKED, "N/A"])
    f_pstatus = multiselect("Playoff status", "playoff_status", PLAYOFF_ORDER)
    f_bye = multiselect("Automatic bye", "automatic_bye", ["Yes", "No"])
    f_tier = multiselect("Standing", "standing_tier", TIER_ORDER)
    f_luck = multiselect("Luck", "luck", ["Lucky", "Fair", "Unlucky", "Not applicable"])
    f_sos = multiselect("Schedule ahead", "sos_remaining_tier",
                        ["Very tough", "Tough", "Average", "Easy", "Very easy"]) if query[2] else []
    f_status = multiselect("League status", "league_status")
    f_name = st.text_input("League name contains")

df = my_teams.copy()
for values, col in [(f_season, "season"), (f_comp, "competition"), (f_user, "username"), (f_format, "league_format"), (f_style, "draft_style"),
                    (f_scoring, "scoring_format"), (f_qb, "qb_format"), (f_size, "league_size_band"),
                    (f_qual, "qualified_for_playoffs"), (f_clinch, "clinched_playoffs"), (f_pstatus, "playoff_status"), (f_bye, "automatic_bye"), (f_tier, "standing_tier"), (f_luck, "luck"), (f_sos, "sos_remaining_tier"), (f_status, "league_status")]:
    if values:
        df = df[df[col].isin(values)]
if f_league:
    df = df[df["league_id"].isin(f_league)]
if f_name:
    df = df[df["league_name"].str.contains(f_name, case=False, na=False)]

if df.empty:
    st.info("No leagues match these filters.")
    st.stop()

multi_user = df["username"].nunique() > 1
multi_season = my_teams["season"].nunique() > 1
df["league_label"] = df["league_name"] + ((" (" + df["season"].astype(str) + ")") if multi_season else "")
user_colours = {u: SERIES[i % len(SERIES)] for i, u in enumerate(sorted(my_teams["username"].unique()))}

# ---------------------------------------------------------------------------
# Headline numbers
# ---------------------------------------------------------------------------

w, l, t = int(df["wins"].sum()), int(df["losses"].sum()), int(df["ties"].sum())
games = w + l + t
n_leagues = df["league_id"].nunique()
n_first = df.loc[df["current_position"] == 1, "league_id"].nunique()
n_bye = df.loc[df["automatic_bye"] == "Yes", "league_id"].nunique()
std_rows = df[df["competition"] == "Standard"]
n_std = std_rows["league_id"].nunique()                   # Standard leagues
n_std_teams = len(std_rows)                                # Standard teams (one per user per league)
n_qualified = std_rows.loc[std_rows["qualified_for_playoffs"] == "Yes", "league_id"].nunique()
n_clinched_teams = int((std_rows["clinched_playoffs"] == "Yes").sum())

# Row 1: overall results
k = st.columns(4)
k[0].metric("Leagues", n_leagues)
k[1].metric("Combined record", f"{w}-{l}" + (f"-{t}" if t else ""))
k[2].metric("Win %", f"{(w + 0.5 * t) / games:.1%}" if games else "–")
k[3].metric("In 1st place", f"{n_first} of {n_leagues}")
k[3].caption(f"{n_first / n_leagues:.0%} of leagues")

# Row 2: playoff picture (each counts distinct leagues)
p = st.columns(4)
p[0].metric("Automatic byes", f"{n_bye} of {n_leagues}",
            help="Leagues where a searched team is currently 1st or 2nd in the standings.")
p[0].caption(f"{n_bye / n_leagues:.0%} of leagues")
p[1].metric("Qualified for playoffs", f"{n_qualified} of {n_std}" if n_std else "–",
            help="Standard competitions only. Leagues where a searched team is in a playoff place right now "
                 "(or in Sleeper's playoff bracket once it exists). Mid-season this can still change.")
p[1].caption(f"{n_qualified / n_std:.0%} of Standard leagues" if n_std else "No Standard leagues in view")
n_unchecked = int((std_rows["clinched_playoffs"] == sd.NOT_CHECKED).sum())
p[2].metric("Teams clinched playoffs", f"{n_clinched_teams} of {n_std_teams}" if n_std_teams else "–",
            help="Standard competitions only. Counts teams (one per user per league) that can't miss the "
                 "playoffs whatever happens in the remaining fixtures: every win / loss / draw combination is "
                 f"checked. Only checked once a league has {sd.CLINCH_MAX_WEEKS_LEFT} or fewer regular-season "
                 "weeks left. Teams level on record across the cut-off count as not safe.")
p[2].caption((f"{n_clinched_teams / n_std_teams:.0%} of Standard teams" if n_std_teams else "No Standard leagues in view")
             + (f" · {n_unchecked} not checked yet" if n_unchecked else ""))
ss = df[df["competition"] == "Summer Slam"]
n_ss = ss["league_id"].nunique()
n_ss_adv = ss.loc[ss["summer_slam_advancing"] == "Yes", "league_id"].nunique()
p[3].metric("Summer Slam advancing", f"{n_ss_adv} of {n_ss}" if n_ss else "–",
            help="Summer Slam leagues where a searched team is currently 1st or 2nd (ranked by points for).")
p[3].caption(f"{n_ss_adv / n_ss:.0%} of Summer Slam leagues" if n_ss else "No Summer Slam leagues in view")

# Gameweek rows that match the sidebar filters (same users and leagues as the season view)
wk = my_weeks
if not wk.empty:
    keep = set(zip(df["username"], df["league_id"]))
    wk = wk[[k in keep for k in zip(wk["username"], wk["league_id"])]]
    wk = wk[wk["gameweek"].isin(f_week)]  # every week is selected by default
    wk = wk.assign(league_label=wk["league_name"] + ((" (" + wk["season"].astype(str) + ")")
                                                      if multi_season else ""))

tab_names = (["My leagues", "Gameweeks", "Charts", "League table", "Compare users"]
             + (["Seasons"] if multi_season else []) + ["Export"])
tabs = dict(zip(tab_names, st.tabs(tab_names)))
tab_leagues, tab_charts, tab_league, tab_users, tab_export = (
    tabs["My leagues"], tabs["Charts"], tabs["League table"], tabs["Compare users"], tabs["Export"])

# ---------------------------------------------------------------------------
# Tab: my leagues
# ---------------------------------------------------------------------------

with tab_leagues:
    cols = (["username"] if multi_user else []) + (["season"] if multi_season else []) + [
        "league_name", "team_name", "current_position", "league_size", "qualified_for_playoffs", "clinched_playoffs", "playoff_status", "automatic_bye", "standing_tier", "record",
        "win_pct", "points_for", "points_against", "pf_vs_avg_pct", "pf_rank", "games_back_of_playoffs", "points_back_of_playoffs",
        "lineup_efficiency_pct", "expected_wins", "wins_vs_expected", "luck",
        "sos_played_pct", "sos_played_rank", "sos_remaining_pct", "sos_remaining_tier", "scoring_tier",
        "competition", "league_format", "draft_style", "scoring_format", "qb_format", "league_status"]
    if not query[2]:
        cols = [c for c in cols if c not in ("expected_wins", "wins_vs_expected", "sos_played_pct",
                                             "sos_played_rank", "sos_remaining_pct", "sos_remaining_tier")]
    st.dataframe(
        df.sort_values(["finish_percentile", "points_for"], ascending=False)[cols],
        hide_index=True, width="stretch", height=min(640, 38 + 35 * len(df)),
        column_config={
            "username": "User", "league_name": "League", "team_name": "Team",
            "current_position": st.column_config.NumberColumn("Pos", format="%d"),
            "league_size": st.column_config.NumberColumn("Teams", format="%d"),
            "qualified_for_playoffs": "Qualified", "clinched_playoffs": "Clinched", "playoff_status": "Playoff status",
            "automatic_bye": "Auto bye", "standing_tier": "Standing", "record": "Record",
            "win_pct": st.column_config.ProgressColumn("Win %", format="%.3f", min_value=0, max_value=1),
            "points_for": st.column_config.NumberColumn("PF", format="%.2f"),
            "points_against": st.column_config.NumberColumn("PA", format="%.2f"),
            "pf_vs_avg_pct": st.column_config.NumberColumn("PF vs avg", format="%+.1f%%"),
            "pf_rank": st.column_config.NumberColumn("PF rank", format="%d"),
            "games_back_of_playoffs": st.column_config.NumberColumn("GB playoffs", format="%.1f"),
            "points_back_of_playoffs": st.column_config.NumberColumn("Pts back of playoffs", format="%.2f"),
            "lineup_efficiency_pct": st.column_config.NumberColumn("Lineup eff.", format="%.1f%%"),
            "expected_wins": st.column_config.NumberColumn("xWins", format="%.2f"),
            "wins_vs_expected": st.column_config.NumberColumn("W vs xW", format="%+.2f"),
            "sos_played_pct": st.column_config.NumberColumn("SOS played", format="%+.1f%%",
                help="Opponents faced so far vs league average points per week. Positive = tougher."),
            "sos_played_rank": st.column_config.NumberColumn("SOS rank", format="%d", help="1 = toughest schedule so far"),
            "sos_remaining_pct": st.column_config.NumberColumn("SOS left", format="%+.1f%%",
                help="Opponents still to play in the regular season vs league average. Positive = tougher."),
            "sos_remaining_tier": "Schedule ahead",
            "luck": "Luck", "scoring_tier": "Scoring", "competition": "Competition",
            "season": st.column_config.NumberColumn("Season", format="%d"), "league_format": "Format",
            "draft_style": "Style", "scoring_format": "Scoring fmt", "qb_format": "QB",
            "league_status": "Status",
        },
    )
    st.caption("Positions rank by wins (ties count half), then points for. Summer Slam leagues rank by "
               "points for. Leagues using head-to-head or other tiebreakers in Sleeper may order tied "
               "teams differently.")

# ---------------------------------------------------------------------------
# Tab: gameweeks (row-level, one row per team per week)
# ---------------------------------------------------------------------------

with tabs["Gameweeks"]:
    if my_weeks.empty:
        st.info("Tick **Load gameweek data** in the sidebar and press **Load leagues** to see week-by-week results.")
    elif wk.empty:
        st.info("No gameweeks match these filters.")
    else:
        fin = wk[wk["week_status"] == "Final"]
        gw, gl, gt = (fin["result"] == "W").sum(), (fin["result"] == "L").sum(), (fin["result"] == "T").sum()
        gg = gw + gl + gt
        g = st.columns(4)
        g[0].metric("Weekly record", f"{gw}-{gl}" + (f"-{gt}" if gt else ""),
                    help="Head-to-head results in the selected gameweeks (finished weeks only).")
        g[1].metric("Win %", f"{(gw + 0.5 * gt) / gg:.1%}" if gg else "–")
        g[2].metric("Avg points", f"{fin['points'].mean():.1f}" if len(fin) else "–",
                    help="Average score per team-week in the selected gameweeks.")
        g[3].metric("Top score of the week", int((fin["top_score_of_week"] == "Yes").sum()),
                    help="Times a searched team was the highest scorer in its league that week.")
        if len(fin):
            g[3].caption(f"Beat the league median {(fin['beat_median'] == 'Yes').mean():.0%} of the time")

        if len(fin):
            st.subheader("Results by gameweek")
            res = (fin.groupby(["gameweek", "result"]).size().unstack(fill_value=0)
                     .reindex(columns=["W", "L", "T"], fill_value=0))
            res.index = res.index.astype(int)
            fig = go.Figure()
            for code, name, colour in [("W", "Wins", POS), ("L", "Losses", NEG), ("T", "Ties", "#a970ff")]:
                if res[code].sum() == 0:
                    continue
                fig.add_bar(name=name, x=[f"Wk {w}" for w in res.index], y=res[code],
                            marker=dict(color=colour, line=dict(color=BG, width=2)),
                            text=[str(v) if v else "" for v in res[code]], textposition="inside",
                            insidetextanchor="middle", textfont=dict(color=BG, size=13, weight="bold"),
                            hovertemplate=f"%{{x}} · {name}: %{{y}}<extra></extra>")
            style(fig, 340)
            fig.update_layout(barmode="stack", legend_traceorder="normal", bargap=0.3)
            fig.update_yaxes(title="Team-weeks", dtick=1 if res.sum(axis=1).max() <= 10 else None)
            fig.update_xaxes(title=None, type="category")
            st.plotly_chart(fig, width="stretch")

        st.subheader("Gameweek data")
        show = wk.sort_values(["season", "gameweek", "league_label"], ascending=[False, False, True])
        cols = (["username"] if multi_user else []) + [
            "gameweek", "league_label", "team_name", "week_status", "points", "opponent_team",
            "opponent_points", "result", "margin", "week_rank", "league_size", "top_score_of_week",
            "beat_median", "all_play_week_wins", "week_avg_points", "pts_vs_week_avg_pct", "competition"]
        st.dataframe(
            show[cols], hide_index=True, width="stretch", height=min(640, 38 + 35 * len(show)),
            column_config={
                "username": "User", "gameweek": st.column_config.NumberColumn("Week", format="%d"),
                "league_label": "League", "team_name": "Team", "week_status": "Status",
                "points": st.column_config.NumberColumn("Points", format="%.2f"),
                "opponent_team": "Opponent",
                "opponent_points": st.column_config.NumberColumn("Opp points", format="%.2f"),
                "result": "Result", "margin": st.column_config.NumberColumn("Margin", format="%+.2f"),
                "week_rank": st.column_config.NumberColumn("Week rank", format="%d",
                                                           help="Where the score ranked in the league that week"),
                "league_size": st.column_config.NumberColumn("Teams", format="%d"),
                "top_score_of_week": "Top score", "beat_median": "Beat median",
                "all_play_week_wins": st.column_config.NumberColumn(
                    "All-play wins", format="%d", help="Teams this score would have beaten that week"),
                "week_avg_points": st.column_config.NumberColumn("League avg", format="%.2f"),
                "pts_vs_week_avg_pct": st.column_config.NumberColumn("vs avg", format="%+.1f%%"),
                "competition": "Competition",
            },
        )
        st.caption("Upcoming weeks show the scheduled opponent. A week in progress shows live points "
                   "and no result until it finishes.")

# ---------------------------------------------------------------------------
# Tab: charts
# ---------------------------------------------------------------------------

with tab_charts:
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Where you sit")
        formats = [f for f in FORMAT_ORDER if f in set(df["league_format"])]
        tiers = (df.groupby(["standing_tier", "league_format"]).size()
                   .reindex(pd.MultiIndex.from_product([TIER_ORDER, formats]), fill_value=0)
                   .rename("Teams").reset_index())
        tiers.columns = ["Standing", "League format", "Teams"]
        totals = tiers.groupby("Standing")["Teams"].sum().reindex(TIER_ORDER)
        fig = go.Figure()
        for fmt in formats:
            part = tiers[tiers["League format"] == fmt]
            fig.add_bar(name=fmt, y=part["Standing"], x=part["Teams"], orientation="h",
                        marker=dict(color=FORMAT_COLOURS[fmt], line=dict(color=BG, width=2)),
                        text=[str(v) if v else "" for v in part["Teams"]], textposition="inside",
                        insidetextanchor="middle", textangle=0,
                        textfont=dict(color=BG, size=13, weight="bold"),
                        customdata=totals.reindex(part["Standing"]).values,
                        hovertemplate=f"%{{y}} · {fmt}: %{{x}} teams<br>All formats: %{{customdata}}<extra></extra>")
        # total at the end of each bar
        for tier, total in totals.items():
            fig.add_annotation(y=tier, x=total, text=f"{total}", showarrow=False, xanchor="left",
                               xshift=6, font=dict(color=INK, size=13))
        style(fig)
        fig.update_layout(barmode="stack", bargap=0.35, xaxis_title="Teams",
                          showlegend=len(formats) > 1, legend_traceorder="normal")
        fig.update_yaxes(categoryorder="array", categoryarray=TIER_ORDER[::-1], title=None,
                         gridcolor="rgba(0,0,0,0)")
        fig.update_xaxes(dtick=1 if totals.max() <= 10 else None, gridcolor=GRID, showgrid=True,
                         range=[0, max(1, totals.max()) * 1.12])
        st.plotly_chart(fig, width="stretch")
        if len(formats) == 1:
            st.caption(f"All leagues in view are {formats[0]}.")

    with c2:
        st.subheader("Scoring vs record")
        sc = df.assign(win_pct_plot=df["win_pct"].fillna(0))
        fig = px.scatter(
            sc, x="pf_vs_avg_pct", y="win_pct_plot",
            color="username" if multi_user else None,
            color_discrete_map=user_colours,
            hover_name="league_label",
            hover_data={"record": True, "current_position": True, "league_size": True,
                        "pf_vs_avg_pct": ":+.1f", "win_pct_plot": False, "username": multi_user},
            labels={"pf_vs_avg_pct": "Points for vs league average (%)", "win_pct_plot": "Win %",
                    "username": "User", "record": "Record", "current_position": "Position",
                    "league_size": "Teams"},
        )
        if not multi_user:
            fig.update_traces(marker_color=SERIES[0])
        fig.update_traces(marker=dict(size=11, line=dict(width=2, color=BG), opacity=0.9))
        fig.add_vline(x=0, line_width=1, line_color=NEUTRAL, line_dash="dot")
        fig.add_hline(y=0.5, line_width=1, line_color=NEUTRAL, line_dash="dot")
        for x, y, txt, xa, ya in [(1, 1, "Scoring well, winning", "right", "top"),
                                  (0, 0, "Low scoring, losing", "left", "bottom"),
                                  (1, 0, "Unlucky: scoring well, losing", "right", "bottom"),
                                  (0, 1, "Lucky: low scoring, winning", "left", "top")]:
            fig.add_annotation(xref="paper", yref="paper", x=x, y=y, text=txt, showarrow=False,
                               xanchor=xa, yanchor=ya, font=dict(size=11, color=NEUTRAL),
                               bgcolor="rgba(13,2,33,0.75)")
        span = max(5.0, float(sc["pf_vs_avg_pct"].abs().max()) * 1.2)
        fig.update_xaxes(range=[-span, span])  # keep 0 (league average) in the middle
        fig.update_yaxes(tickformat=".0%", range=[-0.08, 1.12])
        st.plotly_chart(style(fig), width="stretch")
        if len(user_colours) > 3 and multi_user:
            st.caption("Tip: with more than three users, filter to a few to keep the colours easy to tell apart.")

    c3, c4 = st.columns(2)

    with c3:
        st.subheader("Win % by league type")
        dim_label = st.selectbox("Group by", (["Season"] if multi_season else []) + ["Competition", "League format", "Draft style", "Scoring", "QB format", "League size"])
        dim = {"Season": "season", "Competition": "competition", "League format": "league_format", "Draft style": "draft_style", "Scoring": "scoring_format",
               "QB format": "qb_format", "League size": "league_size_band"}[dim_label]
        g = (df.groupby(dim)
               .agg(leagues=("league_id", "nunique"), wins=("wins", "sum"), losses=("losses", "sum"),
                    ties=("ties", "sum"), finish=("finish_percentile", "mean"))
               .reset_index())
        g["win_pct"] = (g["wins"] + 0.5 * g["ties"]) / (g["wins"] + g["losses"] + g["ties"]).where(lambda s: s > 0)
        g = g.sort_values("win_pct", ascending=True)
        fig = px.bar(g, y=dim, x="win_pct", orientation="h", text=g["win_pct"].map(lambda v: f"{v:.0%}"),
                     custom_data=["leagues", "finish"])
        fig.update_traces(marker_color=SERIES[0], textposition="outside", cliponaxis=False,
                          hovertemplate="%{y}<br>Win %: %{x:.1%}<br>Leagues: %{customdata[0]}"
                                        "<br>Avg finish percentile: %{customdata[1]:.0f}<extra></extra>")
        fig.add_vline(x=0.5, line_width=1, line_color=NEUTRAL, line_dash="dot")
        fig.update_xaxes(tickformat=".0%", range=[0, 1.08], title=None)
        st.plotly_chart(style(fig, 70 * len(g) + 110).update_layout(yaxis_title=None), width="stretch")

    with c4:
        st.subheader("Luck vs currently qualified")
        lq_src = df[df["qualified_for_playoffs"] != "N/A"]
        luck_order = [x for x in ["Lucky", "Fair", "Unlucky", "Not applicable"] if x in set(lq_src["luck"])] or ["Fair"]
        lq = (lq_src.groupby(["luck", "qualified_for_playoffs"]).size()
                .reindex(pd.MultiIndex.from_product([luck_order, ["Yes", "No"]]), fill_value=0)
                .rename("Teams").reset_index())
        lq.columns = ["Luck", "Qualified", "Teams"]
        ltot = lq.groupby("Luck")["Teams"].sum().reindex(luck_order)
        lyes = lq[lq["Qualified"] == "Yes"].set_index("Luck")["Teams"].reindex(luck_order)
        fig = go.Figure()
        for q, colour, name in [("Yes", POS, "Qualified"), ("No", NEG, "Not qualified")]:
            part = lq[lq["Qualified"] == q]
            rate = (lyes / ltot.where(ltot > 0)).reindex(part["Luck"]).values
            fig.add_bar(name=name, y=part["Luck"], x=part["Teams"], orientation="h",
                        marker=dict(color=colour, line=dict(color=BG, width=2)),
                        text=[str(v) if v else "" for v in part["Teams"]], textposition="inside",
                        insidetextanchor="middle", textangle=0,
                        textfont=dict(color=BG, size=13, weight="bold"),
                        customdata=rate,
                        hovertemplate=f"%{{y}} · {name}: %{{x}} teams"
                                      "<br>Qualified rate for this group: %{customdata:.0%}<extra></extra>")
        for luck, total in ltot.items():
            fig.add_annotation(y=luck, x=total, text=f"{total}", showarrow=False, xanchor="left",
                               xshift=6, font=dict(color=INK, size=13))
        style(fig)
        fig.update_layout(barmode="stack", bargap=0.35, xaxis_title="Teams", legend_traceorder="normal")
        fig.update_yaxes(categoryorder="array", categoryarray=luck_order[::-1], title=None,
                         gridcolor="rgba(0,0,0,0)")
        fig.update_xaxes(dtick=1 if ltot.max() <= 10 else None, gridcolor=GRID, showgrid=True,
                         range=[0, max(1, ltot.max()) * 1.12])
        st.plotly_chart(fig, width="stretch")
        st.caption("Luck compares record with scoring: actual vs expected wins when all-play is on, otherwise "
                   "standings position vs points-for rank. Standard competition leagues only, as "
                   "qualification applies to them alone.")

    # Wins vs expected wins: full width underneath when all-play has been calculated
    if query[2] and df["wins_vs_expected"].notna().any():
        st.subheader("Wins vs expected wins")
        ex = df.dropna(subset=["wins_vs_expected"]).copy()
        ex["label"] = ex["league_label"] + ((" · " + ex["username"]) if multi_user else "")
        ex = ex.sort_values("wins_vs_expected").tail(25)
        ex["colour"] = ex["wins_vs_expected"].apply(lambda v: POS if v >= 0 else NEG)
        fig = go.Figure(go.Bar(
            y=ex["label"], x=ex["wins_vs_expected"], orientation="h", marker_color=ex["colour"],
            customdata=ex[["record", "expected_wins", "all_play_record"]],
            hovertemplate="%{y}<br>Record: %{customdata[0]}<br>Expected wins: %{customdata[1]:.2f}"
                          "<br>All-play: %{customdata[2]}<br>Difference: %{x:+.2f}<extra></extra>"))
        fig.add_vline(x=0, line_width=1, line_color=NEUTRAL)
        fig.update_xaxes(title="Actual wins − expected wins (positive = lucky)")
        st.plotly_chart(style(fig, max(320, 26 * len(ex) + 80)), width="stretch")

    # Strength of schedule: played so far (bar) and still to play (diamond)
    st.subheader("Strength of schedule")
    if not query[2]:
        st.caption("Tick **Calculate weekly metrics** in the sidebar and load again to see strength of schedule.")
    else:
        sos = df.dropna(subset=["sos_played_pct"]).copy()
        if sos.empty:
            st.caption("No head-to-head weeks played yet (Summer Slam leagues are ranked on points, so "
                       "schedule doesn't apply to them).")
        else:
            sos["label"] = sos["league_label"] + ((" · " + sos["username"]) if multi_user else "")
            sort_by = "sos_remaining_pct" if sos["sos_remaining_pct"].notna().any() else "sos_played_pct"
            sos = sos.sort_values(sort_by, na_position="first").tail(25)
            fig = go.Figure()
            for tough, colour, name in [(True, NEG, "Played so far: tougher than average"),
                                        (False, POS, "Played so far: easier than average")]:
                part = sos[(sos["sos_played_pct"] >= 0) == tough]
                fig.add_bar(name=name, y=part["label"], x=part["sos_played_pct"], orientation="h",
                            marker=dict(color=colour, line=dict(color=BG, width=1)),
                            customdata=part[["sos_played_rank", "league_size", "sos_played_tier"]],
                            hovertemplate="%{y}<br>Played so far: %{x:+.1f}% vs league average"
                                          "<br>Rank %{customdata[0]} of %{customdata[1]} (1 = toughest)"
                                          " · %{customdata[2]}<extra></extra>")
            left = sos.dropna(subset=["sos_remaining_pct"])
            if not left.empty:
                fig.add_scatter(name="Still to play", y=left["label"], x=left["sos_remaining_pct"], mode="markers",
                                marker=dict(symbol="diamond", size=13, color="#a89a00", line=dict(color=BG, width=2)),
                                customdata=left[["sos_games_remaining", "sos_remaining_tier", "sos_remaining_rank",
                                                 "league_size"]],
                                hovertemplate="%{y}<br>Still to play (%{customdata[0]} games): %{x:+.1f}%"
                                              "<br>%{customdata[1]} · rank %{customdata[2]} of %{customdata[3]}"
                                              "<extra></extra>")
            fig.add_vline(x=0, line_width=1, line_color=NEUTRAL)
            style(fig, max(340, 28 * len(sos) + 110))
            fig.update_layout(barmode="relative", legend_traceorder="normal")
            fig.update_xaxes(title="Opponents' points per week vs league average (%)  ·  positive = tougher",
                             ticksuffix="%", showgrid=True, gridcolor=GRID)
            fig.update_yaxes(gridcolor="rgba(0,0,0,0)", title=None,
                             categoryorder="array", categoryarray=sos["label"].tolist())
            st.plotly_chart(fig, width="stretch")
            st.caption("Strength = each opponent's season average points per week, so it reflects how good "
                       "opponents are rather than how lucky. Sorted by the schedule still to play "
                       "(toughest at the top) while the regular season is running.")

# ---------------------------------------------------------------------------
# Tab: full league table
# ---------------------------------------------------------------------------

with tab_league:
    leagues = (df[["league_id", "league_label", "season"]].drop_duplicates()
               .sort_values(["season", "league_label"], ascending=[False, True])
               .set_index("league_id")["league_label"])
    league_id = st.selectbox("League", leagues.index, format_func=lambda i: leagues[i])
    lt = standings[standings["league_id"] == league_id].sort_values("current_position")
    info = lt.iloc[0]
    st.caption(f"{info.competition} (ranked by {info.ranking_basis.lower()}) · {info.league_format} · {info.draft_style} · {info.scoring_format} · {info.qb_format} · "
               f"{info.league_size} teams · top {info.playoff_teams} make the playoffs · {info.league_status}")

    lt_cols = ["current_position", "team_name", "owner_display_name", "qualified_for_playoffs", "clinched_playoffs", "playoff_status", "record", "win_pct", "points_for",
               "points_against", "point_diff", "pf_rank", "lineup_efficiency_pct", "expected_wins",
               "all_play_record", "luck", "sos_played_pct", "sos_played_rank", "sos_remaining_pct",
               "sos_remaining_tier", "is_searched_user"]
    if not query[2]:
        lt_cols = [c for c in lt_cols if c not in ("expected_wins", "all_play_record", "sos_played_pct",
                                                   "sos_played_rank", "sos_remaining_pct", "sos_remaining_tier")]
    st.dataframe(
        lt[lt_cols], hide_index=True, width="stretch", height=38 + 35 * len(lt),
        column_config={
            "current_position": st.column_config.NumberColumn("Pos", format="%d"),
            "team_name": "Team", "owner_display_name": "Manager", "record": "Record",
            "qualified_for_playoffs": "Qualified", "clinched_playoffs": "Clinched", "playoff_status": "Playoff status",
            "win_pct": st.column_config.ProgressColumn("Win %", format="%.3f", min_value=0, max_value=1),
            "points_for": st.column_config.NumberColumn("PF", format="%.2f"),
            "points_against": st.column_config.NumberColumn("PA", format="%.2f"),
            "point_diff": st.column_config.NumberColumn("Diff", format="%+.2f"),
            "pf_rank": st.column_config.NumberColumn("PF rank", format="%d"),
            "lineup_efficiency_pct": st.column_config.NumberColumn("Lineup eff.", format="%.1f%%"),
            "expected_wins": st.column_config.NumberColumn("xWins", format="%.2f"),
            "all_play_record": "All-play", "luck": "Luck",
            "sos_played_pct": st.column_config.NumberColumn("SOS played", format="%+.1f%%",
                help="Opponents faced so far vs league average points per week. Positive = tougher."),
            "sos_played_rank": st.column_config.NumberColumn("SOS rank", format="%d", help="1 = toughest schedule so far"),
            "sos_remaining_pct": st.column_config.NumberColumn("SOS left", format="%+.1f%%",
                help="Opponents still to play in the regular season vs league average. Positive = tougher."),
            "sos_remaining_tier": "Schedule ahead",
            "is_searched_user": st.column_config.CheckboxColumn("Searched"),
        },
    )

    bars = lt.sort_values("points_for")
    fig = go.Figure()
    fig.add_bar(name="Points for", y=bars["team_name"], x=bars["points_for"], orientation="h",
                marker_color=[SERIES[0] if s else DIM for s in bars["is_searched_user"]],
                hovertemplate="%{y}<br>PF %{x:.2f}<extra></extra>")
    fig.add_scatter(name="Points against", y=bars["team_name"], x=bars["points_against"], mode="markers",
                    marker=dict(color=SERIES[1], size=10, symbol="line-ns-open", line=dict(width=3)),
                    hovertemplate="%{y}<br>PA %{x:.2f}<extra></extra>")
    fig.update_layout(title="Points for (bars) and against (ticks) — searched teams in cyan",
                      title_font_size=14)
    st.plotly_chart(style(fig, 30 * len(bars) + 120), width="stretch")

# ---------------------------------------------------------------------------
# Tab: compare users
# ---------------------------------------------------------------------------

with tab_users:
    cmp = (df.groupby("username")
             .agg(leagues=("league_id", "nunique"), wins=("wins", "sum"), losses=("losses", "sum"),
                  ties=("ties", "sum"), first_place=("current_position", lambda s: int((s == 1).sum())),
                  playoff_spot_pct=("in_playoff_position", "mean"),
                  avg_finish_pct=("finish_percentile", "mean"), avg_pf_vs_avg=("pf_vs_avg_pct", "mean"),
                  avg_efficiency=("lineup_efficiency_pct", lambda s: pd.to_numeric(s, errors="coerce").mean()))
             .reset_index())
    cmp["win_pct"] = (cmp["wins"] + 0.5 * cmp["ties"]) / (cmp["wins"] + cmp["losses"] + cmp["ties"]).where(lambda s: s > 0)
    cmp = cmp.sort_values("avg_finish_pct", ascending=False)
    st.dataframe(
        cmp, hide_index=True, width="stretch",
        column_order=["username", "leagues", "wins", "losses", "ties", "win_pct", "first_place",
                      "playoff_spot_pct", "avg_finish_pct", "avg_pf_vs_avg", "avg_efficiency"],
        column_config={
            "username": "User", "leagues": "Leagues", "wins": "W", "losses": "L", "ties": "T",
            "win_pct": st.column_config.ProgressColumn("Win %", format="%.3f", min_value=0, max_value=1),
            "first_place": "In 1st",
            "playoff_spot_pct": st.column_config.NumberColumn("Playoff spot", format="percent"),
            "avg_finish_pct": st.column_config.NumberColumn("Avg finish pct", format="%.0f"),
            "avg_pf_vs_avg": st.column_config.NumberColumn("PF vs avg", format="%+.1f%%"),
            "avg_efficiency": st.column_config.NumberColumn("Lineup eff.", format="%.1f%%"),
        },
    )
    if len(cmp) > 1:
        fig = px.bar(cmp.sort_values("avg_finish_pct"), y="username", x="avg_finish_pct", orientation="h",
                     color="username", color_discrete_map=user_colours,
                     text=cmp.sort_values("avg_finish_pct")["avg_finish_pct"].map(lambda v: f"{v:.0f}"))
        fig.update_traces(textposition="outside", cliponaxis=False,
                          hovertemplate="%{y}: average finish percentile %{x:.0f}<extra></extra>")
        fig.update_layout(showlegend=False, yaxis_title=None)
        fig.update_xaxes(range=[0, 108], title="Average finish percentile (100 = always top)")
        st.plotly_chart(style(fig, 60 * len(cmp) + 100), width="stretch")
    else:
        st.caption("Search for two or more usernames to compare them here.")

# ---------------------------------------------------------------------------
# Tab: seasons (only when more than one season is loaded)
# ---------------------------------------------------------------------------

if multi_season:
    with tabs["Seasons"]:
        by = ["season", "username"] if multi_user else ["season"]
        trend = (df.groupby(by)
                   .agg(leagues=("league_id", "nunique"), wins=("wins", "sum"), losses=("losses", "sum"),
                        ties=("ties", "sum"), first_place=("current_position", lambda s: int((s == 1).sum())),
                        finish=("finish_percentile", "mean"),
                        qualified=("qualified_for_playoffs", lambda s: (s == "Yes").sum()),
                        teams=("qualified_for_playoffs", lambda s: (s != "N/A").sum()))
                   .reset_index())
        trend["win_pct"] = (trend["wins"] + 0.5 * trend["ties"]) / (
            trend["wins"] + trend["losses"] + trend["ties"]).where(lambda s: s > 0)
        trend["playoff_rate"] = trend["qualified"] / trend["teams"].where(trend["teams"] > 0)
        trend["season_label"] = trend["season"].astype(str)
        seasons_shown = sorted(trend["season_label"].unique())

        def trend_chart(col, title, fmt=None, y_range=None):
            fig = px.line(trend, x="season_label", y=col, color="username" if multi_user else None,
                          color_discrete_map=user_colours, markers=True,
                          category_orders={"season_label": seasons_shown},
                          labels={"season_label": "Season", col: title, "username": "User"})
            if not multi_user:
                fig.update_traces(line_color=SERIES[0])
            fig.update_traces(line_width=2, marker=dict(size=9, line=dict(width=2, color=BG)))
            if fmt:
                fig.update_yaxes(tickformat=fmt)
            if y_range:
                fig.update_yaxes(range=y_range)
            else:
                fig.update_yaxes(rangemode="tozero")
            fig.update_layout(xaxis_title=None, yaxis_title=None, xaxis_type="category",
                              showlegend=multi_user)
            return style(fig, 300)

        charts = [("leagues", "Leagues played", None, None),
                  ("win_pct", "Win %", ".0%", [0, 1]),
                  ("playoff_rate", "Playoff qualification rate", ".0%", [0, 1]),
                  ("finish", "Average finish percentile", None, [0, 100])]
        for row in (charts[:2], charts[2:]):
            for box, (col, title, fmt, rng) in zip(st.columns(2), row):
                box.markdown(f"**{title}**")
                box.plotly_chart(trend_chart(col, title, fmt, rng), width="stretch")

        st.dataframe(
            trend.sort_values(by, ascending=[False] + [True] * (len(by) - 1)), hide_index=True, width="stretch",
            column_order=(["season"] + (["username"] if multi_user else []) +
                          ["leagues", "wins", "losses", "ties", "win_pct", "first_place", "qualified",
                           "playoff_rate", "finish"]),
            column_config={
                "season": st.column_config.NumberColumn("Season", format="%d"), "username": "User",
                "leagues": "Leagues", "wins": "W", "losses": "L", "ties": "T",
                "win_pct": st.column_config.ProgressColumn("Win %", format="%.3f", min_value=0, max_value=1),
                "first_place": "Finished 1st", "qualified": "Qualified",
                "playoff_rate": st.column_config.NumberColumn("Playoff rate", format="percent"),
                "finish": st.column_config.NumberColumn("Avg finish pct", format="%.0f"),
            },
        )
        st.caption("The current season is still in progress, so its playoff rate counts only teams "
                   "currently in a playoff place.")

# ---------------------------------------------------------------------------
# Tab: export
# ---------------------------------------------------------------------------

with tab_export:
    out = df.reindex(columns=sd.EXPORT_COLUMNS)
    st.write(f"{len(out)} rows with the current filters applied.")
    st.download_button("Download my leagues (CSV)", out.to_csv(index=False).encode(),
                       f"sleeper_standings_{season_label}.csv", "text/csv", type="primary")
    full = standings[standings["league_id"].isin(df["league_id"])].drop(columns=["co_owner_ids"])
    st.download_button("Download full league tables (CSV)", full.to_csv(index=False).encode(),
                       f"sleeper_full_standings_{season_label}.csv", "text/csv")
    if not wk.empty:
        st.download_button("Download gameweek data (CSV)",
                           wk.reindex(columns=sd.GAMEWEEK_COLUMNS).to_csv(index=False).encode(),
                           f"sleeper_gameweeks_{season_label}.csv", "text/csv")
