# J-Adams Nerdy Fantasy NFL App

A Streamlit app built from `sleeper_current_standings.py`. Type in **any** Sleeper
username(s) and it pulls every league for that season, then adds calculated columns,
filters, charts and CSV export.

## Run it on your computer

```bash
pip install -r requirements.txt
streamlit run app.py
```

Your browser opens at http://localhost:8501.

## Put it online (free, shareable link)

1. Push this folder to a GitHub repo.
2. Go to share.streamlit.io, choose **Create app**, pick the repo and set the main file to `app.py`.
3. Deploy. Anyone with the link can look up their own Sleeper username.

## Look and feel

The cyberpunk theme lives in `.streamlit/config.toml` (colours and fonts: Orbitron headings, Chakra Petch body text,
loaded from Google Fonts). Keep the `.streamlit` folder next to `app.py`, including when you deploy. Some systems hide
folders starting with a dot, so check it came across. Chart colours are at the top of `app.py` (`SERIES`, `TIER_COLOURS`).

## Files

| File | What it does |
|---|---|
| `app.py` | The user interface: search, filters, metrics, tabs, charts, downloads |
| `sleeper_data.py` | Sleeper API calls, standings, all calculated / case-logic columns. Usable without Streamlit |
| `requirements.txt` | Python packages |
| `check_clinched.py` | Prints the clinched teams for a username, to compare with Sleeper: `python check_clinched.py jamieadams` |
| `.streamlit/config.toml` | Cyberpunk colour theme and fonts |

## Seasons

- **Current season** (default): loads the season Sleeper says is current, which moves on by itself each year.
- **Multiple seasons**: pick any seasons from 2017 onwards in the sidebar. This adds a **Season** filter, a Season column,
  "Season" as a grouping option on the Win % chart, and a **Seasons** tab with trend charts (leagues played, win %,
  playoff qualification rate, average finish percentile) plus a per-season table. More seasons take longer to load.

## Gameweek data

With **Load gameweek data** ticked (on by default), the app also builds row-level gameweek data: one row per team per
regular-season week. It appears in the **Gameweeks** tab, the **Gameweek** sidebar filter and its own CSV export.

Columns: `gameweek`, `week_status` (Final / In progress / Upcoming), `points`, `opponent_team`, `opponent_points`,
`result` (W / L / T), `margin`, `week_rank` (where the score ranked in the league that week), `top_score_of_week`,
`beat_median`, `all_play_week_wins` (teams the score would have beaten), `week_avg_points`, `week_median_points`,
`week_high_points`, `pts_vs_week_avg_pct`, plus league, team, season and competition.

The Gameweek filter applies to the gameweek data. Season tables and headline tiles always cover the full season.

## Calculated columns

**Case-logic labels**
- `competition` (main filter, buttons at the top of the page), first match wins:
  - Weekly: "week" followed by a number ("Week 5" or "Week5"), or "slate", or "thanksgiving" (also matches the "thanksgving" spelling)
  - Summer Slam: name starts with "Pod" and contains "Summer" or "Slam" (e.g. "Pod 4 Summer Slam", "Pod 2 Slam"; not "Summer Pod 2")
  - Pre Draft: "Pod", a number, then "Pre Draft Contest", single spaces between words (e.g. "Pod 12 Pre Draft Contest")
  - Standard: everything else
- `league_format`: Redraft / Keeper / Dynasty / Chopped (from `settings.type` 0 / 1 / 2 / 3; anything else is Unknown)
- `draft_style`: Best ball / Managed
- `scoring_format`: Standard / Half PPR / PPR (+ TEP when tight ends get a reception bonus)
- `qb_format`: 1QB / Superflex / 2QB
- `league_size_band`: Small (≤8) / Standard (10-12) / Large (13+)
- `standing_tier`: 1st place / Playoff spot / In the hunt (within 2 places) / Mid-table / Bottom quarter
- `scoring_tier`: Elite scorer (≥10% above league avg) / Above average / Below average / Struggling (≤-10%)
- `luck`: Lucky / Fair / Unlucky. Uses actual vs expected wins (±1.5) when all-play is on, otherwise standings position vs points-for rank (±3 places)

**Calculations**
- `record`, `win_pct` (ties count half), `points_per_week`, `point_diff`
- `pf_rank`, `pa_rank`, `pf_vs_avg_pct`, `pa_vs_avg_pct`: compared with the rest of the league
- `finish_percentile`: 100 = top, 0 = bottom, so you can compare a 10-team and a 14-team league fairly
- `qualified_for_playoffs` (Yes / No / N/A): **Standard competitions only**. In a playoff place **right now** (once Sleeper's bracket exists, in the bracket). Mid-season this can still change.
- `clinched_playoffs` (Yes / No / Not checked yet / N/A): **Standard competitions only** (N/A otherwise). Yes when the team can't miss the playoffs whatever happens in the **real remaining fixtures** from Sleeper's schedule: every win / loss / draw combination is checked, and teams level on record across the cut-off count as not safe (tiebreakers can't be known in advance). Remaining games come from teams' records, so a week still being played counts as remaining. Median-game leagues use a simpler safe check. Once the bracket exists or the season ends, Yes for teams that made it. Based on the "simulate every remaining result" approach, with a faster search that gives identical answers (cross-checked on 400 random leagues). **Only checked once a league has 4 or fewer regular-season weeks left** ("Not checked yet" before that; change `CLINCH_MAX_WEEKS_LEFT` in `sleeper_data.py`). It reuses the fixtures already downloaded for the gameweek data, so it adds no extra calls to Sleeper when "Load gameweek data" is ticked.
- `playoff_status`: Qualified / Missed playoffs once the bracket exists or the regular season is over; Clinched / In position / Chasing during the regular season; Not started before any games
- KPIs (Standard competitions only): **Qualified for playoffs** counts distinct leagues with a Yes; **Teams clinched playoffs** counts teams (one per user per league) with a Yes
- `summer_slam_advancing` (Yes / No, blank for other competitions): Summer Slam league and current position 1 or 2. The **Summer Slam advancing** KPI counts distinct Summer Slam leagues with a Yes
- `automatic_bye` (Yes / No): Yes when current position is 1 or 2. The **Automatic byes** KPI counts distinct leagues with a Yes
- `regular_season_games_left`, `in_playoff_position`, `games_back_of_playoffs`
- `lineup_efficiency_pct`: points scored ÷ max possible points (blank for best ball)
- Optional all-play: `all_play_record`, `all_play_win_pct`, `expected_wins`, `wins_vs_expected`
- Optional strength of schedule (same **Load gameweek data** option): how strong each team's opponents are, using each opponent's season average points per week (points, not record, so luck doesn't distort it), shown as % vs league average (positive = tougher)
  - `sos_played_pct`, `sos_played_rank` (1 = toughest), `sos_played_tier`: opponents already played
  - `sos_remaining_pct`, `sos_remaining_rank`, `sos_remaining_tier`, `sos_games_remaining`: opponents still to play in the regular season (Sleeper publishes future fixtures)
  - Tiers: Very tough (≥ +5%), Tough (≥ +2%), Average, Easy (≤ -2%), Very easy (≤ -5%)
  - Not calculated for Summer Slam (points-ranked) leagues, where opponents don't affect the standings

## Notes

- Fixes a bug in the original script: the ranking and append block was repeated, so every team appeared twice in the CSV.
- Any league with "playoff" in its name (any capitalisation) is left out of all data, charts and exports, as are the leagues listed in `EXCLUDE_LEAGUE_NAMES` (currently "Bestball Fast Draft Hub" and "Bestballers #56 Draftking hub", matched on the exact name). Both settings are near the top of `sleeper_data.py`.
- Co-owned teams are included and flagged with `co_owned`.
- Positions rank by wins, then points for. Summer Slam leagues rank by points for (then wins) instead: their luck shows "Not applicable", playoff status shows only In position / Chasing until the bracket or season end decides it, and "points back of playoffs" replaces games back. Add other competitions to `POINTS_RANKED_COMPETITIONS` in `sleeper_data.py` to rank them the same way. A league using head-to-head tiebreakers may order tied teams differently from Sleeper's own app.
- In median-scoring leagues, expected wins are compared with half the total wins (an approximation).
- Results are cached for 10 minutes, so changing filters doesn't call Sleeper again.
