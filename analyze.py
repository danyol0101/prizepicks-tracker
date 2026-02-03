"""
Analyze resolved picks and print trend reports.
Run anytime: python analyze.py
"""

from datetime import datetime
from collections import defaultdict

from db import init_db, get_connection


def fetch_resolved():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM picks WHERE hit IS NOT NULL ORDER BY date, popularity_rank"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def print_header(title):
    print(f"\n{'=' * 60}")
    print(f"  {title}")
    print(f"{'=' * 60}")


def report_overall(picks):
    hits = sum(1 for p in picks if p["hit"] == 1)
    total = len(picks)
    rate = hits / total * 100
    print_header("OVERALL HIT RATE")
    print(f"  {hits}/{total} = {rate:.1f}%")


def report_by_stat_type(picks):
    groups = defaultdict(lambda: {"hits": 0, "total": 0})
    for p in picks:
        g = groups[p["stat_type"]]
        g["total"] += 1
        g["hits"] += p["hit"]

    print_header("HIT RATE BY STAT TYPE")
    print(f"  {'Stat Type':<22}{'Picks':>7}{'Hits':>7}{'Rate':>8}")
    print(f"  {'-' * 44}")

    for stat, g in sorted(groups.items(), key=lambda x: x[1]["total"], reverse=True):
        rate = g["hits"] / g["total"] * 100
        print(f"  {stat:<22}{g['total']:>7}{g['hits']:>7}{rate:>7.1f}%")


def report_by_rank(picks):
    groups = defaultdict(lambda: {"hits": 0, "total": 0})
    for p in picks:
        g = groups[p["popularity_rank"]]
        g["total"] += 1
        g["hits"] += p["hit"]

    print_header("HIT RATE BY POPULARITY RANK")
    print(f"  {'Rank':>6}{'Picks':>7}{'Hits':>7}{'Rate':>8}")
    print(f"  {'-' * 28}")

    for rank in sorted(groups.keys()):
        g = groups[rank]
        rate = g["hits"] / g["total"] * 100
        print(f"  {rank:>6}{g['total']:>7}{g['hits']:>7}{rate:>7.1f}%")


def report_by_day(picks):
    groups = defaultdict(lambda: {"hits": 0, "total": 0})
    for p in picks:
        day = datetime.strptime(p["date"], "%Y-%m-%d").strftime("%a")
        g = groups[day]
        g["total"] += 1
        g["hits"] += p["hit"]

    print_header("HIT RATE BY DAY OF WEEK")
    print(f"  {'Day':<6}{'Picks':>7}{'Hits':>7}{'Rate':>8}")
    print(f"  {'-' * 28}")

    day_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for day in day_order:
        if day in groups:
            g = groups[day]
            rate = g["hits"] / g["total"] * 100
            print(f"  {day:<6}{g['total']:>7}{g['hits']:>7}{rate:>7.1f}%")


def report_cumulative(picks):
    by_date = defaultdict(lambda: {"hits": 0, "total": 0})
    for p in picks:
        g = by_date[p["date"]]
        g["total"] += 1
        g["hits"] += p["hit"]

    print_header("CUMULATIVE HIT RATE OVER TIME")
    print(f"  {'Date':<14}{'Day Picks':>10}{'Day Hits':>10}{'Cum Rate':>10}")
    print(f"  {'-' * 44}")

    cum_hits = 0
    cum_total = 0
    for dt in sorted(by_date.keys()):
        g = by_date[dt]
        cum_hits += g["hits"]
        cum_total += g["total"]
        cum_rate = cum_hits / cum_total * 100
        print(f"  {dt:<14}{g['total']:>10}{g['hits']:>10}{cum_rate:>9.1f}%")


def main():
    init_db()
    picks = fetch_resolved()

    if len(picks) < 5:
        total = len(picks)
        print(f"Only {total} resolved pick(s) so far. Need at least 5 for analysis.")
        print("Keep running collect.py daily and resolve.py after games!")
        return

    print(f"\nAnalyzing {len(picks)} resolved picks...\n")

    report_overall(picks)
    report_by_stat_type(picks)
    report_by_rank(picks)
    report_by_day(picks)
    report_cumulative(picks)

    print()


if __name__ == "__main__":
    main()
