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

EXPECTED_DATA_VERSION = "2026-12-24.1"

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
TIER_ORDER = ["1st place", "Playoff spot", "In the hunt", "Mid-table", "Bottom quarter", "Not started"]
TIER_COLOURS = ["#5ce1f5", "#00c4e0", "#00a3bd", "#00829a", "#006478", "#3a2a66"]  # one hue: brightest = best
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


@st.cache_data(ttl=86400, show_spinner=False)
def player_index():
    """Player names (Sleeper asks for this big list to be fetched at most once a day)."""
    try:
        return sd.get_player_index()
    except Exception:
        return {}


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


# Thumbnail for the donation button, built into this file so it can't go missing on deploy.
DONATE_IMAGE_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0d"
    "Hx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4e"
    "Hh4eHh4eHh7/wAARCAC3APADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDe8QTppHhLU7uBMzFQilvlYZODtHc1n+INMurzwNZ2WlWcdrICszpO2CwHJAPbOevvVjVI"
    "o/Efiy30394bOzUTzAjhmHQY/wAa6uZRcB5EWRrOFDh9mNox0x7Vz6S9B7HjsWpX2o3GseH9at7RINNgDvLDJh5VP3QAeC3Ndt8F"
    "7u0vvAVjCdyyIWXaVK9CeSR/PvXmWuWl7q8mp6q1sIY5byO2WTlSqbgAxI+ua9k8Maf/AGVolhaQoxCombhRuBA6Csqb95smSPOf"
    "EV5d+AfigdTsSZbeeUyTqSTGC6jKlu2R09wKr6v4tsNR8faFrEa3qA2RMwUb8IzsFJI/h55rtvFml28mi30TOJ5plkJ3H7oPr7An"
    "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"
)


def donate_button():
    import html
    img = "data:image/jpeg;base64," + DONATE_IMAGE_B64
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


# ---------------------------------------------------------------------------
# Seasonal: grumpy Santa flying across the top of the page (switches itself off on 1 Jan 2027)
# ---------------------------------------------------------------------------
SANTA_UNTIL = date(2027, 1, 1)


def _uk_today() -> date:
    try:
        from zoneinfo import ZoneInfo
        from datetime import datetime
        return datetime.now(ZoneInfo("Europe/London")).date()
    except Exception:
        return date.today()


def santa_banner() -> str:
    return """
<style>
.santa-sky { position:relative; height:136px; overflow:hidden; margin:-6px 0 4px; pointer-events:none;
             border-radius:10px; background:linear-gradient(180deg, rgba(169,112,255,.10), rgba(0,229,255,.03)); }
.santa-sky .star { position:absolute; width:2px; height:2px; background:#e8e6ff; border-radius:50%; opacity:.6;
                   animation:twinkle 2.6s ease-in-out infinite; }
.santa-fly { position:absolute; top:34px; left:-360px; width:340px; animation:fly 16s linear infinite; }
.santa-fly svg { width:340px; height:96px; overflow:visible; filter:drop-shadow(0 0 6px rgba(255,42,109,.45)); }
.santa-bob { animation:bob 1.4s ease-in-out infinite; transform-origin:center; }
.ball { animation:drop 16s linear infinite; transform-box:fill-box; transform-origin:center; }
.bubble { animation:say 16s linear infinite; }
@keyframes fly    { from { transform:translateX(0); } to { transform:translateX(calc(100vw + 420px)); } }
@keyframes bob    { 0%,100% { transform:translateY(0); } 50% { transform:translateY(5px); } }
@keyframes twinkle{ 0%,100% { opacity:.15; } 50% { opacity:.8; } }
@keyframes drop   { 0%,30% { transform:translate(0,0); opacity:0; } 31% { opacity:1; }
                    45% { transform:translate(-40px,70px) rotate(-200deg); opacity:1; } 46%,100% { opacity:0; } }
@keyframes say    { 0%,8% { opacity:0; } 12%,40% { opacity:1; } 44%,100% { opacity:0; } }
@media (prefers-reduced-motion: reduce) {
  .santa-fly { animation:none; left:auto; right:16px; }
  .santa-bob, .ball, .bubble, .santa-sky .star { animation:none; }
  .ball { opacity:0; } .bubble { opacity:1; }
}
</style>
<div class="santa-sky" aria-hidden="true">
  <span class="star" style="left:8%;top:18%"></span><span class="star" style="left:22%;top:62%;animation-delay:.6s"></span>
  <span class="star" style="left:37%;top:28%;animation-delay:1.2s"></span><span class="star" style="left:55%;top:70%;animation-delay:.3s"></span>
  <span class="star" style="left:68%;top:22%;animation-delay:1.8s"></span><span class="star" style="left:83%;top:55%;animation-delay:.9s"></span>
  <span class="star" style="left:93%;top:15%;animation-delay:2.1s"></span>
  <div class="santa-fly"><svg viewBox="0 0 340 96" role="img">
    <g class="santa-bob">
      <!-- reindeer (glowing red nose) -->
      <g transform="translate(250,30)">
        <path d="M0 30 q10-14 34-12 q16 2 22 12 l-6 4 q-8-6-18-5 q-18 2-26 6z" fill="#8a5a3c"/>
        <path d="M6 32 l-4 22 M16 34 l-2 20 M36 32 l4 22 M46 30 l6 20" stroke="#6b4429" stroke-width="4" stroke-linecap="round"/>
        <path d="M52 20 q8-10 16-6 q6 4 2 12 q-6 6-14 4z" fill="#8a5a3c"/>
        <path d="M58 12 l-4-10 m4 10 l6-9 m-10 2 l-4-4 m12 4 l5-4" stroke="#d8c3a5" stroke-width="2.5" stroke-linecap="round"/>
        <circle cx="72" cy="23" r="4" fill="#ff2a6d"><animate attributeName="opacity" values="1;.4;1" dur="1s" repeatCount="indefinite"/></circle>
        <circle cx="62" cy="17" r="1.6" fill="#0d0221"/>
      </g>
      <!-- reins -->
      <path d="M150 46 q60-18 104-6" stroke="#00e5ff" stroke-width="1.6" fill="none" opacity=".8"/>
      <!-- sleigh -->
      <path d="M40 58 h112 q14 0 14-14 v-6 h-10 v6 q0 4-4 4 h-102 q-10 0-14 10z" fill="#ff2a6d"/>
      <path d="M30 74 h126 q12 0 16-10" stroke="#e8e6ff" stroke-width="3" fill="none" stroke-linecap="round"/>
      <path d="M58 58 v16 M136 58 v16" stroke="#e8e6ff" stroke-width="3"/>
      <!-- sack of footballs -->
      <ellipse cx="62" cy="38" rx="20" ry="16" fill="#a970ff"/>
      <ellipse cx="58" cy="25" rx="9" ry="5" fill="#8b5a2b" transform="rotate(-20 58 25)"/>
      <path d="M54 24 h8" stroke="#fff" stroke-width="1.2"/>
      <!-- grumpy santa -->
      <rect x="96" y="30" width="34" height="20" rx="6" fill="#d7263d"/>
      <rect x="96" y="40" width="34" height="4" fill="#0d0221"/>
      <circle cx="113" cy="22" r="11" fill="#f2c9a5"/>
      <path d="M102 24 q11 22 22 0 q-3 10-11 12 q-8-2-11-12z" fill="#f4f4f8"/>
      <path d="M100 16 q13-18 28-2 l-6 2 q-8-8-17 2z" fill="#d7263d"/>
      <circle cx="129" cy="10" r="3.5" fill="#f4f4f8"/>
      <path d="M100 15 h26" stroke="#f4f4f8" stroke-width="4" stroke-linecap="round"/>
      <rect x="104" y="18" width="8" height="5" rx="1.5" fill="#00e5ff"/><rect x="114" y="18" width="8" height="5" rx="1.5" fill="#00e5ff"/>
      <path d="M112 20 h2" stroke="#00e5ff" stroke-width="1.5"/>
      <path d="M104 16 l7 1.5 M122 16 l-7 1.5" stroke="#4a2c1a" stroke-width="1.8" stroke-linecap="round"/>
      <path d="M109 28 q4-2 8 0" stroke="#7a2e2e" stroke-width="1.6" fill="none"/>
      <path d="M130 34 q12-2 18 8" stroke="#d7263d" stroke-width="6" stroke-linecap="round" fill="none"/>
    </g>
    <!-- fumbled football -->
    <g class="ball"><ellipse cx="70" cy="52" rx="8" ry="4.5" fill="#8b5a2b"/><path d="M66 52 h8" stroke="#fff" stroke-width="1.1"/></g>
    <!-- speech bubble -->
    <g class="bubble">
      <rect x="128" y="-22" width="104" height="24" rx="8" fill="#0d0221" stroke="#00e5ff" stroke-width="1.5"/>
      <path d="M140 2 l-6 10 l12-10z" fill="#0d0221" stroke="#00e5ff" stroke-width="1.5"/>
      <text x="180" y="-6" text-anchor="middle" font-size="12" font-weight="700" fill="#e8e6ff"
            font-family="sans-serif">Ho ho… NO.</text>
    </g>
  </svg></div>
</div>"""


if _uk_today() < SANTA_UNTIL:
    st.markdown(santa_banner(), unsafe_allow_html=True)

if not query or not query[0]:
    st.info("Enter one or more Sleeper usernames in the sidebar, then press **Load leagues**.")
    st.stop()

season_label = "-".join(map(str, sorted({query[1][0], query[1][-1]})))
with st.spinner(f"Pulling {season_label} leagues from Sleeper…"):
    result = load(*query, _data_code_version())
if len(result) != 6 or getattr(sd, "DATA_VERSION", None) != EXPECTED_DATA_VERSION:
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
my_teams, standings, users, errors, my_weeks, my_playoffs = result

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
    st.header("Player search")
    _pidx = player_index()
    _owned = sorted({pid for ps in my_teams["players"] for pid in (ps or [])},
                    key=lambda pid: (_pidx.get(pid, {}).get("name") or pid).lower())

    def _player_label(pid):
        p = _pidx.get(pid)
        return f"{p['name']} ({p['position']}, {p['team']})" if p else f"Player {pid}"

    f_player = st.selectbox("Player", _owned, index=None, placeholder="Type a player's name",
                            format_func=_player_label,
                            help="Players on any of the loaded teams. Shows how many of your teams have him.")
    only_player = st.toggle("Only show teams with this player", value=False, disabled=f_player is None)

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

# Player search: how many teams have the chosen player (counted before the "only these teams" switch)
has_player = None
player_name = None
if f_player:
    player_name = _pidx.get(f_player, {}).get("name") or f_player
    has_player = df["players"].apply(lambda ps: f_player in (ps or []))
    exp_all, n_all = int(has_player.sum()), len(df)
    q_mask = df["qualified_for_playoffs"] == "Yes"
    exp_q, n_q = int((has_player & q_mask).sum()), int(q_mask.sum())
    # This week's opponents: only head-to-head games that matter this week
    g_mask = df["game_this_week"].fillna(False).astype(bool) if "game_this_week" in df else pd.Series(False, index=df.index)
    opp_has = g_mask & df["opp_this_week_players"].apply(lambda ps: f_player in (ps or []))
    exp_opp, n_games = int(opp_has.sum()), int(g_mask.sum())
    cur_week = (int(df["current_week"].dropna().iloc[0])
                if "current_week" in df and df["current_week"].notna().any() else None)
    if only_player:
        df = df[has_player]
        has_player = has_player[has_player]
        if df.empty:
            st.info(f"None of the teams in view have {player_name}.")
            st.stop()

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
n_first = df.loc[(df["current_position"] == 1) & df["season_started"], "league_id"].nunique()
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

# Row 3: player search (only when a player is picked)
if f_player:
    pct = lambda a, b: f"{a / b:.0%}" if b else "–"
    pr = st.columns(4)
    pr[0].metric(f"Teams with {player_name}", f"{exp_all} ({pct(exp_all, n_all)})",
                 help="Teams in view (after the sidebar filters) whose current roster has this player.")
    pr[0].caption(f"of {n_all} teams")
    pr[1].metric(f"Qualified teams with {player_name}", f"{exp_q} ({pct(exp_q, n_q)})" if n_q else "–",
                 help="Standard-competition teams qualified for the playoffs that have this player.")
    pr[1].caption(f"of {n_q} qualified teams" if n_q else "No qualified teams in view")
    wk_label = f" (week {cur_week})" if cur_week else ""
    pr[2].metric(f"Opponents with {player_name}{wk_label}",
                 f"{exp_opp} ({pct(exp_opp, n_games)})" if n_games else "–",
                 help="Your teams whose opponent THIS WEEK has this player. Counts only head-to-head games that "
                      "matter: Standard leagues in their regular season, and playoff or consolation matches "
                      "(not byes, and not points-only leagues).")
    pr[2].caption(f"of {n_games} teams with a game this week" if n_games else "No head-to-head games this week")

# Gameweek rows that match the sidebar filters (same users and leagues as the season view)
wk = my_weeks
if not wk.empty:
    keep = set(zip(df["username"], df["league_id"]))
    wk = wk[[k in keep for k in zip(wk["username"], wk["league_id"])]]
    wk = wk[wk["gameweek"].isin(f_week)]  # every week is selected by default
    wk = wk.assign(league_label=wk["league_name"] + ((" (" + wk["season"].astype(str) + ")")
                                                      if multi_season else ""))

# Playoff rows that match the sidebar filters
po = my_playoffs
if not po.empty:
    keep_po = set(zip(df["username"], df["league_id"]))
    po = po[[k in keep_po for k in zip(po["username"], po["league_id"])]]
    po = po.assign(league_label=po["league_name"] + ((" (" + po["season"].astype(str) + ")")
                                                      if multi_season else ""))

tab_names = (["My leagues", "Playoffs", "Gameweeks", "Charts", "League table", "Compare users"]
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
        "win_pct", "points_for", "max_points_for", "points_against", "pf_vs_avg_pct", "pf_rank", "games_back_of_playoffs", "points_back_of_playoffs",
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
            "max_points_for": st.column_config.NumberColumn(
                "Max PF", format="%.2f",
                help="Most points possible with the best lineup each week (blank if Sleeper doesn't provide it)"),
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

# ---------------------------------------------------------------------------
# Tab: playoffs (Standard leagues whose regular season is over)
# ---------------------------------------------------------------------------

PO_STATUS_ORDER = ["Playing", "Bye", "Through", "Champion", "Runner-up", "Playing 3rd place game",
                   "Playing 5th place game", "Finished 3rd", "Finished 4th", "Finished 5th", "Finished 6th",
                   "Eliminated", "Consolation winner", "Consolation runner-up"]
PO_COLOURS = {"Winners": "#00aacc", "Consolation": "#a970ff"}

with tabs["Playoffs"]:
    if my_playoffs.empty:
        st.info("No playoff brackets yet. This tab fills in once a Standard league's regular season is over "
                "and Sleeper has set its playoff bracket.")
    elif po.empty:
        st.info("No playoff teams match these filters.")
    else:
        if "playoff_format" in po and (po["playoff_format"] == "Manual override").any():
            ov_names = ", ".join(sorted(po.loc[po["playoff_format"] == "Manual override", "league_name"].unique()))
            st.caption(f"Manual playoff format: **{ov_names}**. The league's real playoffs differ from its Sleeper "
                       "setup, so the app uses the agreed pairings instead of Sleeper's bracket and works out "
                       "results from the scores.")
        sleeper_fmt = po[po["playoff_format"] != "Manual override"] if "playoff_format" in po else po
        if "results_provisional" in sleeper_fmt and (sleeper_fmt["results_provisional"] == "Yes").any():
            st.info("Sleeper hasn't recorded last week's playoff results yet, so the app has worked them out "
                    "from the final scores (higher score wins; a tie goes to the better seed). They'll be "
                    "replaced by Sleeper's official results once its bracket updates. A team showing *Through* "
                    "is through to the next round with its opponent still to be set.")
        show_cons = st.toggle("Show consolation bracket", value=False,
                              help="Also show teams that missed the playoffs and are playing in the consolation "
                                   "bracket.")
        view = po if show_cons else po[po["bracket"] == "Winners"]
        win = po[po["bracket"] == "Winners"]
        week_txt = f" (week {int(win['playoff_week'].dropna().iloc[0])})" if win["playoff_week"].notna().any() else ""

        t = st.columns(6)
        t[0].metric("Still alive", f"{int((win['still_alive'] == 'Yes').sum())} of {len(win)}",
                    help="Teams still in with a chance of the title (playing or on a bye).")
        t[1].metric("Playing this week" + week_txt, int(((win["playing_this_week"] == "Yes")
                                                         & (win["playoff_stage_status"] == "Playing")).sum()))
        t[2].metric("Bye this round", int((win["playoff_stage_status"] == "Bye").sum()))
        t[3].metric("Eliminated", int(((win["still_alive"] == "No")
                                        & (win["playoff_stage_status"] != "Champion")).sum()),
                    help="Out of the title race, including teams now in a 3rd or 5th place game.")
        t[4].metric("Champion", int((win["playoff_stage_status"] == "Champion").sum()))
        n_adv = int((win["projected_to_advance"] == "Yes").sum()) if "projected_to_advance" in win else 0
        n_alive_now = int((win["still_alive"] == "Yes").sum())
        t[5].metric("Projected to advance", f"{n_adv} ({n_adv / n_alive_now:.0%})" if n_alive_now else "–",
                    help="Teams on a bye plus teams projected to win this week's match. Projected score = points "
                         "already scored + projections for players still to play (each league's own scoring; "
                         "best ball uses the best possible lineup). Updates through the gameweek.")
        if n_alive_now:
            n_bye_now = int((win["playoff_stage_status"] == "Bye").sum())
            t[5].caption(f"of {n_alive_now} still alive · {n_bye_now} on a bye, {n_adv - n_bye_now} projected wins")
        if f_player:
            roster_of = {(lid, rid): ps for lid, rid, ps in zip(my_teams["league_id"], my_teams["roster_id"],
                                                                 my_teams["players"])}
            win_has = [f_player in (roster_of.get((lid, rid)) or [])
                       for lid, rid in zip(win["league_id"], win["roster_id"])]
            alive = win["still_alive"] == "Yes"
            n_alive = int(alive.sum())
            a_has = int((alive & pd.Series(win_has, index=win.index)).sum())
            q_has = int(sum(win_has))
            pt = st.columns(5)
            pt[0].metric(f"Still-alive teams with {player_name}",
                         f"{a_has} ({a_has / n_alive:.0%})" if n_alive else "–")
            pt[0].caption(f"of {n_alive} still alive")
            pt[1].metric(f"Playoff teams with {player_name}", f"{q_has} ({q_has / len(win):.0%})" if len(win) else "–")
            pt[1].caption(f"of {len(win)} in the playoffs")
            opp_of = {(lid, rid): ps for lid, rid, ps in zip(my_teams["league_id"], my_teams["roster_id"],
                                                              my_teams["opp_this_week_players"])} \
                if "opp_this_week_players" in my_teams else {}
            playing = win[(win["playoff_stage_status"] == "Playing") & win["opponent_roster_id"].notna()]
            n_play = len(playing)
            o_has = sum(f_player in (opp_of.get((lid, rid)) or [])
                        for lid, rid in zip(playing["league_id"], playing["roster_id"]))
            pt[2].metric(f"Playoff opponents with {player_name}" + week_txt,
                         f"{o_has} ({o_has / n_play:.0%})" if n_play else "–",
                         help="Teams playing a title-race match this week whose opponent has this player.")
            pt[2].caption(f"of {n_play} playoff matches this week" if n_play else "No playoff matches this week")
        if show_cons:
            cons = po[po["bracket"] == "Consolation"]
            st.caption(f"Consolation bracket: {len(cons)} teams, "
                       f"{int((cons['playoff_stage_status'] == 'Playing').sum())} playing this week.")

        # chart: where the playoff teams stand
        statuses = [x for x in PO_STATUS_ORDER if x in set(view["playoff_stage_status"])] + sorted(
            set(view["playoff_stage_status"]) - set(PO_STATUS_ORDER))
        counts = view.groupby(["playoff_stage_status", "bracket"]).size().unstack(fill_value=0)
        counts = counts.reindex(statuses, fill_value=0)
        fig = go.Figure()
        for br in [b for b in ["Winners", "Consolation"] if b in counts.columns]:
            vals = counts[br]
            fig.add_bar(name=br, y=counts.index, x=vals, orientation="h",
                        marker=dict(color=PO_COLOURS[br], line=dict(color=BG, width=2)),
                        text=[str(v) if v else "" for v in vals], textposition="inside",
                        insidetextanchor="middle", textangle=0,
                        textfont=dict(color=BG, size=13, weight="bold"),
                        hovertemplate=f"%{{y}} · {br}: %{{x}} teams<extra></extra>")
        totals = counts.sum(axis=1)
        for status, total in totals.items():
            fig.add_annotation(y=status, x=total, text=str(int(total)), showarrow=False, xanchor="left",
                               xshift=6, font=dict(color=INK, size=13))
        style(fig, 60 + 38 * len(statuses))
        fig.update_layout(barmode="stack", bargap=0.3, legend_traceorder="normal",
                          showlegend=len(counts.columns) > 1, xaxis_title="Teams")
        fig.update_yaxes(categoryorder="array", categoryarray=statuses[::-1], title=None,
                         gridcolor="rgba(0,0,0,0)")
        fig.update_xaxes(gridcolor=GRID, showgrid=True, range=[0, max(1, totals.max()) * 1.12])
        st.subheader("Where your playoff teams stand")
        st.plotly_chart(fig, width="stretch")

        f_po = st.multiselect("Playoff status", statuses, default=[], placeholder="All statuses")
        table_rows = view[view["playoff_stage_status"].isin(f_po)] if f_po else view
        order = {x: i for i, x in enumerate(PO_STATUS_ORDER)}
        table_rows = table_rows.assign(_o=table_rows["playoff_stage_status"].map(order).fillna(99)).sort_values(
            ["bracket", "_o", "league_label"], ascending=[False, True, True])
        po_cols = (["username"] if multi_user else []) + [
            "league_label", "team_name", "bracket", "seed", "record", "playoff_round", "playoff_stage_status",
            "opponent_team", "opponent_seed", "points_this_week", "opponent_points_this_week",
            "projected_points", "opponent_projected_points", "projected_result"]
        st.dataframe(
            table_rows[po_cols], hide_index=True, width="stretch", height=min(640, 38 + 35 * len(table_rows)),
            column_config={
                "username": "User", "league_label": "League", "team_name": "Team", "bracket": "Bracket",
                "seed": st.column_config.NumberColumn("Seed", format="%d",
                                                      help="Regular-season finish as calculated by the app"),
                "record": "Record", "playoff_round": "Round", "playoff_stage_status": "Status",
                "opponent_team": "Opponent",
                "opponent_seed": st.column_config.NumberColumn("Opp seed", format="%d"),
                "points_this_week": st.column_config.NumberColumn("Points", format="%.2f",
                                                                  help="Live score this week"),
                "opponent_points_this_week": st.column_config.NumberColumn("Opp points", format="%.2f"),
                "projected_points": st.column_config.NumberColumn(
                    "Projected", format="%.2f", help="Points scored so far + projections for players still to play"),
                "opponent_projected_points": st.column_config.NumberColumn("Opp projected", format="%.2f"),
                "projected_result": "Projected result",
            },
        )
        st.caption("Standard competition leagues only. Seeds are the regular-season finish as the app ranks it, "
                   "so a tie could be seeded differently in Sleeper. Points are live for this week's games. "
                   "Projections use Sleeper's player projections: a player Sleeper hasn't projected (for example "
                   "questionable or ruled out) counts as 0 until his game starts.")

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
               "max_points_for", "points_against", "point_diff", "pf_rank", "lineup_efficiency_pct", "expected_wins",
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
            "max_points_for": st.column_config.NumberColumn(
                "Max PF", format="%.2f",
                help="Most points possible with the best lineup each week (blank if Sleeper doesn't provide it)"),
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
                  ties=("ties", "sum"), first_place=("standing_tier", lambda s: int((s == "1st place").sum())),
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
                        ties=("ties", "sum"), first_place=("standing_tier", lambda s: int((s == "1st place").sum())),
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
    full = standings[standings["league_id"].isin(df["league_id"])].drop(columns=["co_owner_ids", "players", "opp_this_week_players"], errors="ignore")
    st.download_button("Download full league tables (CSV)", full.to_csv(index=False).encode(),
                       f"sleeper_full_standings_{season_label}.csv", "text/csv")
    if not wk.empty:
        st.download_button("Download gameweek data (CSV)",
                           wk.reindex(columns=sd.GAMEWEEK_COLUMNS).to_csv(index=False).encode(),
                           f"sleeper_gameweeks_{season_label}.csv", "text/csv")
    if not po.empty:
        st.download_button("Download playoff data (CSV)",
                           po.reindex(columns=sd.PLAYOFF_COLUMNS).to_csv(index=False).encode(),
                           f"sleeper_playoffs_{season_label}.csv", "text/csv")
