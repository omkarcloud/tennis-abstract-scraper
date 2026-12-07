"""Cache TTL per /tennis-abstract/* endpoint (cache.py, keyed on the validated
params). The site is a statistics archive: results arrive a day or so after
they are played, the rankings and every report once a week (each report
prints "Last update:"), and only the forecast pages move within a day. The
rate-limited /cgi-bin/ pages (3 requests per 10 seconds per address) are the
ones a long TTL saves most.
"""
from datetime import date, timedelta

# Name search: players are added slowly, a name never changes.
SEARCH_CACHE = timedelta(hours=12)
# One row per player: the parsed player page (recent results move daily at most).
PROFILE_CACHE = timedelta(hours=6)
# One row per player: every match row and the profile variables; the page and
# the filters of /players/matches are cut from it.
MATCHES_CACHE = timedelta(hours=6)
# A full per-match stat table: it grows when a match is charted.
MATCH_STATS_CACHE = timedelta(hours=12)
# A player's charting page: rebuilt by the site about weekly.
CHARTING_PLAYER_CACHE = timedelta(hours=24)
# Official rankings and Elo ratings: the site updates them weekly.
RANKINGS_CACHE = timedelta(hours=12)
# The list of reports: the site's menu.
REPORT_LIST_CACHE = timedelta(hours=24)
# A report: weekly.
REPORT_CACHE = timedelta(hours=12)
# The home page's tournaments in progress and their favorites.
CURRENT_CACHE = timedelta(minutes=30)
# A forecast page prints "Updated:" several times a day while play is on.
FORECAST_CACHE = timedelta(minutes=30)
# The charted match list: matches are added daily. Held in the process only
# (18,700 rows), not in the shared cache.
CHARTED_LIST_CACHE = timedelta(hours=1)
# A charted match never changes once it is published.
CHARTED_MATCH_CACHE = timedelta(days=7)

# A season or a tournament of an earlier year is history; this year's moves
# as tournaments finish.
_THIS_YEAR = timedelta(hours=6)
_EARLIER_YEAR = timedelta(days=7)


def season_cache(data, result):
    """TTL of a season page by its year."""
    year = data.get("year") or date.today().year
    return _THIS_YEAR if int(year) >= date.today().year else _EARLIER_YEAR


def tournament_cache(data, result):
    """TTL of a tournament's results by the year its id starts with."""
    reference = str(data.get("tournament") or "").split(":")[-1].lstrip("W_")
    year = reference[:4]
    if year.isdigit() and int(year) < date.today().year:
        return _EARLIER_YEAR
    return _THIS_YEAR
