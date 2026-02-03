"""
Resolve picks by fetching actual NBA stats and marking hit/miss.
Run the morning after games: python resolve.py [YYYY-MM-DD]
Defaults to yesterday's date.
"""

import sys
import time
import difflib
from datetime import date, timedelta

from nba_api.stats.static import players as nba_players
from nba_api.stats.endpoints import playergamelog

from db import init_db, get_connection

# PrizePicks stat type -> NBA box score column
STAT_MAP = {
    "Points":          "PTS",
    "Rebounds":        "REB",
    "Assists":         "AST",
    "3-Pointers Made": "FG3M",
    "Pts+Reb+Ast":     "PRA",
    "Pts+Rebs+Asts":   "PRA",
    "Blocks":          "BLK",
    "Steals":          "STL",
    "Turnovers":       "TOV",
    "Rebs+Asts":       "RA",
    "Pts+Reb":         "PR",
    "Pts+Ast":         "PA",
    "Blks+Stls":       "BS",
}

# Cache player ID lookups within a single run
_player_cache = {}


def normalize_name(name):
    return name.lower().replace("'", "").replace(".", "").replace("-", " ").strip()


def find_player_id(name):
    """Look up NBA.com player ID by name (exact then fuzzy)."""
    if name in _player_cache:
        return _player_cache[name]

    results = nba_players.find_players_by_full_name(name)
    if results:
        pid = results[0]["id"]
        _player_cache[name] = pid
        return pid

    # Fuzzy match
    all_active = nba_players.get_active_players()
    all_names = [p["full_name"] for p in all_active]
    norm_all = [normalize_name(n) for n in all_names]
    matches = difflib.get_close_matches(normalize_name(name), norm_all, n=1, cutoff=0.82)

    if matches:
        idx = norm_all.index(matches[0])
        pid = all_active[idx]["id"]
        _player_cache[name] = pid
        return pid

    _player_cache[name] = None
    return None


def season_for_date(d):
    """Convert date to NBA season string like '2025-26'."""
    if d.month >= 10:
        return f"{d.year}-{str(d.year + 1)[-2:]}"
    return f"{d.year - 1}-{str(d.year)[-2:]}"


def fetch_player_stats(player_id, game_date, season):
    """Fetch a player's box score stats for a specific game date."""
    time.sleep(0.7)  # rate limit
    try:
        log = playergamelog.PlayerGameLog(
            player_id=player_id,
            season=season,
            season_type_all_star="Regular Season",
            date_from_nullable=game_date.strftime("%m/%d/%Y"),
            date_to_nullable=game_date.strftime("%m/%d/%Y"),
        )
        df = log.get_data_frames()[0]
        if df.empty:
            return None
        row = df.iloc[0]
        return {
            "PTS": int(row.get("PTS", 0)),
            "REB": int(row.get("REB", 0)),
            "AST": int(row.get("AST", 0)),
            "FG3M": int(row.get("FG3M", 0)),
            "BLK": int(row.get("BLK", 0)),
            "STL": int(row.get("STL", 0)),
            "TOV": int(row.get("TOV", 0)),
            "PRA": int(row.get("PTS", 0)) + int(row.get("REB", 0)) + int(row.get("AST", 0)),
            "RA":  int(row.get("REB", 0)) + int(row.get("AST", 0)),
            "PR":  int(row.get("PTS", 0)) + int(row.get("REB", 0)),
            "PA":  int(row.get("PTS", 0)) + int(row.get("AST", 0)),
            "BS":  int(row.get("BLK", 0)) + int(row.get("STL", 0)),
        }
    except Exception as e:
        print(f"    Warning: API error for player {player_id}: {e}")
        return None


def main():
    init_db()

    # Parse target date
    if len(sys.argv) > 1:
        try:
            target = date.fromisoformat(sys.argv[1])
        except ValueError:
            print(f"ERROR: Invalid date format '{sys.argv[1]}'. Use YYYY-MM-DD.")
            sys.exit(1)
    else:
        target = date.today() - timedelta(days=1)

    target_str = target.isoformat()
    print(f"Resolving picks for {target_str}...")

    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM picks WHERE date = ? AND hit IS NULL", (target_str,)
    ).fetchall()

    if not rows:
        print(f"Nothing to resolve for {target_str} (no unresolved picks).")
        conn.close()
        return

    print(f"Found {len(rows)} unresolved picks.\n")

    season = season_for_date(target)
    # Fetch stats for each unique player
    player_stats = {}
    unique_players = list(set(row["player_name"] for row in rows))

    for i, name in enumerate(unique_players, 1):
        print(f"  [{i}/{len(unique_players)}] {name}...", end=" ", flush=True)

        pid = find_player_id(name)
        if pid is None:
            print("not found in NBA.com")
            player_stats[name] = None
            continue

        stats = fetch_player_stats(pid, target, season)
        player_stats[name] = stats

        if stats is None:
            print("DNP")
        else:
            print(f"PTS={stats['PTS']} REB={stats['REB']} AST={stats['AST']}")

    # Resolve each pick
    resolved = 0
    unresolved = 0
    today = date.today().isoformat()

    for row in rows:
        name = row["player_name"]
        stat_type = row["stat_type"]
        line = row["line_score"]

        nba_col = STAT_MAP.get(stat_type)
        if nba_col is None:
            print(f"  Skipping unsupported stat type: {stat_type}")
            unresolved += 1
            continue

        stats = player_stats.get(name)
        if stats is None:
            unresolved += 1
            continue

        actual = stats.get(nba_col)
        if actual is None:
            unresolved += 1
            continue

        # All popular picks treated as Over (API doesn't expose direction)
        hit = 1 if actual > line else (0 if actual < line else None)

        conn.execute(
            "UPDATE picks SET actual_stat = ?, hit = ?, resolved_date = ? WHERE id = ?",
            (actual, hit, today, row["id"]),
        )
        resolved += 1

    conn.commit()
    conn.close()

    print(f"\nResolved: {resolved}/{len(rows)} picks")
    if unresolved:
        print(f"Unresolved: {unresolved} (unsupported stat type, DNP, or player not found)")


if __name__ == "__main__":
    main()
