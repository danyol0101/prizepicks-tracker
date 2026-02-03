"""
Fetch today's top 10 most popular NBA picks from PrizePicks and save to DB.
Run once daily before games: python collect.py
"""

import sys
from datetime import date, datetime

from curl_cffi import requests

from db import init_db, get_connection

PRIZEPICKS_URL = "https://api.prizepicks.com/projections"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://app.prizepicks.com/",
}
NBA_LEAGUE_ID = 7


def fetch_projections():
    """Fetch all current NBA projections from PrizePicks API."""
    resp = requests.get(PRIZEPICKS_URL, headers=HEADERS, params={
        "league_id": NBA_LEAGUE_ID,
        "per_page": 250,
        "single_stat": "true",
    }, timeout=15, impersonate="chrome")
    resp.raise_for_status()
    return resp.json()


def parse_top_10(raw):
    """Parse JSONAPI response, return top 10 picks sorted by trending_count."""
    data = raw.get("data", [])
    included = raw.get("included", [])

    # Build player name lookup from included resources
    players = {
        item["id"]: item["attributes"].get("name", "Unknown")
        for item in included if item["type"] == "new_player"
    }

    picks = []
    for proj in data:
        attr = proj.get("attributes", {})
        rels = proj.get("relationships", {})
        player_id = (rels.get("new_player", {}).get("data") or {}).get("id", "")
        trending = int(attr.get("trending_count") or 0)

        if trending == 0:
            continue

        picks.append({
            "projection_id": proj["id"],
            "player_name": players.get(player_id, "Unknown"),
            "stat_type": attr.get("stat_type", ""),
            "line_score": float(attr.get("line_score", 0)),
            "trending_count": trending,
            "game_start_time": attr.get("start_time", ""),
        })

    # Sort by trending_count descending, take top 10
    picks.sort(key=lambda x: x["trending_count"], reverse=True)
    return picks[:10]


def save_picks(picks, today):
    """Insert picks into DB. UNIQUE constraint prevents duplicates."""
    conn = get_connection()
    inserted = 0
    skipped = 0

    for rank, pick in enumerate(picks, start=1):
        try:
            conn.execute(
                """INSERT INTO picks (date, projection_id, player_name, stat_type,
                   line_score, trending_count, popularity_rank, game_start_time)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (today, pick["projection_id"], pick["player_name"], pick["stat_type"],
                 pick["line_score"], pick["trending_count"], rank, pick["game_start_time"]),
            )
            inserted += 1
        except Exception:
            skipped += 1

    conn.commit()
    conn.close()
    return inserted, skipped


def main():
    init_db()
    today = date.today().isoformat()

    print(f"Collecting top 10 popular NBA picks for {today}...")

    try:
        raw = fetch_projections()
    except Exception as e:
        print(f"ERROR: Failed to fetch from PrizePicks API: {e}")
        sys.exit(1)

    picks = parse_top_10(raw)
    if not picks:
        print("No NBA picks with trending data found. Are there games today?")
        sys.exit(1)

    print(f"\nTop {len(picks)} popular picks:")
    print(f"{'Rank':<6}{'Player':<25}{'Stat':<20}{'Line':<8}{'Trending':>10}")
    print("-" * 69)
    for rank, pick in enumerate(picks, start=1):
        print(f"{rank:<6}{pick['player_name']:<25}{pick['stat_type']:<20}"
              f"{pick['line_score']:<8.1f}{pick['trending_count']:>10,}")

    inserted, skipped = save_picks(picks, today)
    print(f"\nSaved: {inserted} new picks, {skipped} already existed (idempotent)")


if __name__ == "__main__":
    main()
