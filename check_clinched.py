"""
Quick check of the Clinched playoffs calculation for one or more Sleeper users.

Run from this folder:   python check_clinched.py jamieadams
(Mac: python3 check_clinched.py jamieadams)

Prints how many teams the app counts as clinched, then lists them, plus any leagues where
it could not check (so you can compare with Sleeper's green arrows).
"""
import sys

import sleeper_data as sd

names = sys.argv[1:] or ["jamieadams"]
state = sd.get_nfl_state()
season = int(state.get("season") or 2026)
print(f"Season {season}, NFL week {state.get('week')} ({state.get('season_type')})")
my_teams, standings, users, errors, _ = sd.build_dataset(names, season, include_all_play=False)
for e in errors:
    print("Note:", e)
if my_teams.empty:
    sys.exit("No leagues found.")

std = my_teams[my_teams["competition"] == "Standard"]
clinched = std[std["clinched_playoffs"] == "Yes"]
print(f"\nStandard leagues: {std['league_id'].nunique()}  |  "
      f"currently qualified: {(std['qualified_for_playoffs'] == 'Yes').sum()}  |  "
      f"CLINCHED: {len(clinched)}")
print("\nClinched teams:")
for _, r in clinched.sort_values("league_name").iterrows():
    print(f"  🔒 {r.league_name:40.40}  {r.record:>7}  pos {r.current_position}/{r.league_size}  ({r.playoff_status})")
inpos = std[(std["qualified_for_playoffs"] == "Yes") & (std["clinched_playoffs"] == "No")]
print(f"\nIn a playoff place but NOT clinched ({len(inpos)}):")
for _, r in inpos.sort_values("league_name").iterrows():
    print(f"     {r.league_name:40.40}  {r.record:>7}  pos {r.current_position}/{r.league_size}  "
          f"games left {r.regular_season_games_left}")
