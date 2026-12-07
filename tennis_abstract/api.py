"""The /tennis-abstract/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

What is cached is the parsed upstream page, once, and each endpoint cuts its
answer from it (cache.cached_call, tofler-style):

  * tennis_abstract.matches       one row per player: the profile variables
                                  and every match row. /players/matches
                                  filters and pages it here, so a filter or a
                                  page change costs no upstream call.
  * tennis_abstract.charted_match one row per charted match:
                                  /charted-matches/details and
                                  /charted-matches/points both read it.
  * tennis_abstract.profile       the parsed player page; /players/match-stats
                                  reads the stat-table reference from it when
                                  the search cannot place the player.
  * rankings, Elo, the report list, the charted match list: whole lists,
    paged here (schemas.PAGE_SIZE rows a page).

Which pages cost a turn of the rate-limited /cgi-bin/ lane (fetch.py): the
player page, a man's classic page, a stat table, a season, a tournament.
A woman's matches come from her static match file, found through the
search (neither is rate-limited); the classic page is the fallback when the
search cannot place the name.
"""
import re
import threading
import unicodedata
from collections import OrderedDict
from datetime import date

from cache import cached_call
from scraper_utils import memo
from tennis_abstract import cache_config as ttl
from tennis_abstract import fetch, parsers, refs
from tennis_abstract.fetch import TennisAbstractNotFound
from tennis_abstract.schemas import PAGE_SIZE

# ---- in-process memo for the lists every page of an endpoint is cut from ----------

_memo = OrderedDict()
_memo_lock = threading.Lock()
MEMO_TTL = 600
MEMO_MAX = 16


def _memoized(key, fn, ttl=MEMO_TTL):
    return memo.memoized(_memo, _memo_lock, MEMO_MAX, key, fn, ttl)


def _shared(name, params, build, cache_ttl):
    """A whole list shared by every page of an endpoint: this process's
    memo, then the service's response cache, then build()."""
    return memo.shared_raw(_memoized, "tennis_abstract.raw.", MEMO_TTL, name, params, build, cache_ttl)


def _page_of(rows, page):
    """(the rows of one page, its pagination block); a page past the end is empty."""
    total = len(rows)
    start = (page - 1) * PAGE_SIZE
    return rows[start:start + PAGE_SIZE], {
        "page": page,
        "items_per_page": PAGE_SIZE,
        "total_pages": (total + PAGE_SIZE - 1) // PAGE_SIZE,
        "total_count": total,
    }


def _folded(value):
    """A name for comparing: no accents, no case, letters and digits only."""
    value = unicodedata.normalize("NFKD", value or "")
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in value if not unicodedata.combining(c)).lower())


# ---- players/search ------------------------------------------------------------------

def _search(query, tour):
    results = parsers.parse_search(fetch.fetch_search(query, refs.LETTER_OF_TOUR.get(tour)))
    return {"query": query, "tour": tour, "count": len(results), "results": results}


def players_search(**data):
    return cached_call("tennis_abstract.search", data, _search, ttl.SEARCH_CACHE)


# ---- who a `player` reference is ---------------------------------------------------------

def _identify(player):
    """Place a player reference through the site's search (not rate-limited):
    {"found", "tour", "ref" ("207989/CarlosAlcaraz"), "name_param"}. `found`
    is False when the reference carries no name to search, nobody matches,
    or two players share the name (the site's own page decides then)."""
    name_param = refs.player_name_param(player)
    number = refs.player_number(player)
    if not name_param:
        return {"found": False}
    results = parsers.parse_search(fetch.fetch_search(refs.spaced_name(name_param)))
    hits = []
    for result in results:
        hit_number = refs.player_number(result["id"])
        hit_name = refs.player_name_param(result["id"])
        if (number and hit_number == number) or (not number and hit_name == name_param):
            hits.append({"found": True, "tour": result["tour"], "ref": result["id"], "name_param": hit_name})
    return hits[0] if len(hits) == 1 else {"found": False}


def _identity(player):
    return cached_call("tennis_abstract.identity", {"player": player}, _identify, ttl.SEARCH_CACHE)


def _player_id(player, name_param, identity=None):
    """The id to hand back for a player: number and name when the number is
    known (from the caller's reference or the search), else the name."""
    if identity and identity.get("found"):
        return identity["ref"]
    number = refs.player_number(player)
    if number and name_param:
        return f"{number}/{name_param}"
    return name_param or player


# ---- players/profile ---------------------------------------------------------------------

def _profile_record(player):
    number = refs.player_number(player)
    try:
        html = fetch.fetch_player(player)
    except TennisAbstractNotFound:
        if not number:
            raise
        # The men's page finds no one by a woman's number: her page is the women's one.
        html = fetch.fetch_player(player, women=True)
    record = parsers.parse_player_page(html)
    if record is None:
        raise TennisAbstractNotFound(f"player {player} not found")
    number = refs.player_number(player)
    if number and record["id"] and "/" not in record["id"]:
        record["id"] = f"{number}/{record['id']}"
    record["stat_table_ref"] = parsers.stat_table_ref(html)
    return record


def _profile(player):
    return cached_call("tennis_abstract.profile", {"player": player}, _profile_record, ttl.PROFILE_CACHE)


def player_profile(player):
    """Everything the player page prints: the profile lines, every table
    and the prose sections."""
    record = dict(_profile(player))
    record.pop("stat_table_ref", None)
    return record


# ---- players/matches ---------------------------------------------------------------------

def _match_file_record(name_param):
    """A woman's profile and match rows from her static match file(s);
    None when the site has no file under that name."""
    text = fetch.fetch_match_file(name_param)
    if text is None:
        return None
    player = parsers.parse_player_vars(text)
    rows = parsers.js_array(text, "matchmx")
    if player is None or rows is None:
        return None
    if player.get("has_career_file"):
        older = fetch.fetch_match_file(name_param, career=True)
        rows = rows + (parsers.js_array(older or "", "morematchmx") or [])
    player["tour"] = "wta"
    player["name_param"] = name_param
    return {"player": player, "rows": rows}


def _matches_record(player):
    """{"player", "rows"}: the profile variables and the raw match rows."""
    identity = _identity(player)
    record = None
    if identity.get("found") and identity["tour"] == "wta":
        record = _match_file_record(identity["name_param"])
    if record is None:
        html = fetch.fetch_player_classic(player)
        rows = parsers.js_array(html, "matchmx")
        if rows is not None:
            older = parsers.js_array(html, "morematchmx") or []
            record = {"player": parsers.parse_player_vars(html), "rows": rows + older}
        else:
            # A woman's classic page: it names her match file.
            name_param = parsers.js_scalars(html).get("nameparam")
            record = _match_file_record(name_param) if name_param else None
    if record is None or record["player"] is None:
        raise TennisAbstractNotFound(f"player {player} not found")
    profile = record["player"]
    name_param = profile.pop("name_param", None) or refs.player_name_param(player)
    profile.pop("has_career_file", None)
    tour = profile.pop("tour")
    record["player"] = {
        "id": _player_id(player, name_param, identity),
        "name": profile.pop("name"),
        "tour": tour,
        "country": profile.pop("country"),
        "link": refs.player_link(name_param, tour) if name_param else None,
        **profile,
    }
    return record


def _matches(player):
    """A player's rows for every page and filter of /players/matches: this
    process's memo first (a caller paging through a career reads the cached
    row once), then the response cache, then the site."""
    return _shared("matches", {"player": player}, lambda: _matches_record(player), ttl.MATCHES_CACHE)


def _keeps(match, surface, level, round, result, opponent, from_date, to_date):
    if surface and match["surface"] != surface:
        return False
    if level and (match["level"] or "").upper() != level:
        return False
    if round and match["round"] != round:
        return False
    if result and match["result"] != result:
        return False
    # `opponent` is the folded name, None when no opponent was asked for; a name that folds to
    # nothing (no Latin letter or digit in it) matches nobody.
    if opponent is not None and (not opponent or opponent not in _folded(match["opponent"]["name"])):
        return False
    day = match["date"]
    if from_date and (not day or day < from_date):
        return False
    if to_date and (not day or day > to_date):
        return False
    return True


def player_matches(player, surface=None, level=None, round=None, result=None, opponent=None,
                   from_date=None, to_date=None, page=1):
    """A player's every recorded match, newest first, with the box score of
    both players where the site has one. The filters are applied here."""
    record = _matches(player)
    tour = record["player"]["tour"]
    matches = [m for m in (parsers.match_of(row, tour) for row in record["rows"]) if m]
    matches.sort(key=lambda m: m["date"] or "", reverse=True)
    wanted = _folded(opponent) if opponent else None
    matches = [m for m in matches if _keeps(m, surface, level, round, result, wanted, from_date, to_date)]
    rows, pagination = _page_of(matches, page)
    return {"player": record["player"], "matches": rows, "pagination": pagination}


# ---- players/match-stats -----------------------------------------------------------------

def _stat_table(player, table):
    identity = _identity(player)
    candidates = []
    if identity.get("found"):
        candidates.append((identity["ref"], identity["tour"]))
    elif refs.player_number(player) and refs.player_name_param(player):
        candidates += [(player, "atp"), (player, "wta")]
    else:
        profile = _profile(player)
        if profile.get("stat_table_ref"):
            candidates.append((profile["stat_table_ref"], profile["tour"]))
    for reference, tour in candidates:
        try:
            parsed = parsers.parse_player_more(fetch.fetch_player_more(reference, table, tour))
        except TennisAbstractNotFound:
            parsed = None
        if parsed is None:
            continue
        profile = parsed["player"] or {}
        name_param = profile.get("name_param") or refs.player_name_param(reference)
        return {
            "player": {
                "id": _player_id(reference, name_param, identity),
                "name": profile.get("name"),
                "tour": tour,
                "country": profile.get("country"),
                "link": refs.player_link(name_param, tour) if name_param else None,
            },
            "table": parsed["table"],
        }
    raise TennisAbstractNotFound(f"the {table} table of player {player} not found")


def player_match_stats(**data):
    """One full per-match stat table of a player (the player page shows its
    last 20 rows; this is every match the site has stats for)."""
    return cached_call("tennis_abstract.match_stats", data, _stat_table, ttl.MATCH_STATS_CACHE)


# ---- players/charting --------------------------------------------------------------------

def _charting(player):
    name_param = refs.player_name_param(player)
    if not name_param:
        link = _profile(player)["link"]
        name_param = refs.player_name_param(refs.player_ref_of_link(link) or "")
    if not name_param:
        raise TennisAbstractNotFound(f"player {player} not found")
    try:
        parsed = parsers.parse_charting_player(fetch.fetch_charting_player(name_param))
    except TennisAbstractNotFound:
        parsed = None
    if parsed is None:
        raise TennisAbstractNotFound(
            f"charting page of player {player} not found (the site makes one for a player with two or "
            "more charted matches)")
    return {"id": _player_id(player, name_param, _identity(player)), **parsed,
            "charting_link": refs.charting_player_link(name_param)}


def player_charting(**data):
    """A player's Match Charting Project aggregates: serve, return, rally,
    net and shot tables over every charted match."""
    return cached_call("tennis_abstract.charting_player", data, _charting, ttl.CHARTING_PLAYER_CACHE)


# ---- rankings ----------------------------------------------------------------------------

_RANKING_REPORTS = {
    ("official", "atp"): "atpRankings", ("official", "wta"): "wtaRankings",
    ("elo", "atp"): "atp_elo_ratings", ("elo", "wta"): "wta_elo_ratings",
}


def _ranking(kind, tour):
    slug = _RANKING_REPORTS[(kind, tour)]

    def build():
        parse = parsers.parse_rankings if kind == "official" else parsers.parse_elo
        rows, updated = parse(fetch.fetch_report(slug))
        return {"last_update": updated, "rows": rows}
    return _shared(f"ranking.{kind}", {"tour": tour}, build, ttl.RANKINGS_CACHE), slug


def _rankings(kind, tour, page):
    record, slug = _ranking(kind, tour)
    rows, pagination = _page_of(record["rows"], page)
    return {"tour": tour, "last_update": record["last_update"], "link": refs.report_link(slug),
            "rankings": rows, "pagination": pagination}


def rankings_official(tour="atp", page=1):
    """The official ATP / WTA ranking list as the site keeps it (every
    ranked player with country and birth date)."""
    return _rankings("official", tour, page)


def rankings_elo(tour="atp", page=1):
    """The site's Elo ratings: overall, per surface, peak, and the official rank."""
    return _rankings("elo", tour, page)


# ---- reports -----------------------------------------------------------------------------

def _report_list():
    reports = parsers.parse_report_links(fetch.fetch_home(), fetch.fetch_navbar())
    return {"count": len(reports), "reports": reports}


def reports_list():
    return _shared("reports", {}, _report_list, ttl.REPORT_LIST_CACHE)


def _report(report):
    parsed = parsers.parse_report(fetch.fetch_report(report), report)
    if parsed is None:
        raise TennisAbstractNotFound(f"report {report} not found")
    return parsed


def report_details(**data):
    """Any report of the site as its tables (leaderboards, rankings by
    country or age, milestones, bakery and lottery reports ...)."""
    return cached_call("tennis_abstract.report", data, _report, ttl.REPORT_CACHE)


# ---- tournaments -------------------------------------------------------------------------

def _season(tour, year):
    season = year or date.today().year
    tournaments = parsers.parse_season(fetch.fetch_season(tour, season), tour)
    if tournaments is None:
        raise TennisAbstractNotFound(f"{tour.upper()} season {season} not found")
    return {"tour": tour, "year": season, "link": refs.season_link(tour, season),
            "count": len(tournaments), "tournaments": tournaments}


def tournaments_list(**data):
    """Every tournament of a season with its winner, runner-up and final score."""
    return cached_call("tennis_abstract.season", data, _season, ttl.season_cache)


def _tournament(tournament, tour):
    reference, tours = refs.split_tournament(tournament, tour)
    for candidate in tours:
        try:
            parsed = parsers.parse_tournament(fetch.fetch_tournament(reference, candidate), candidate)
        except TennisAbstractNotFound:
            continue
        if parsed is not None:
            if not parsed["link"]:
                parsed["link"] = refs.tournament_link(reference, candidate)
            if not parsed["id"]:
                parsed["id"] = reference.split("/", 1)[0]
            return parsed
    raise TennisAbstractNotFound(f"tournament {reference.split('/x')[0]} not found")


def tournament_results(**data):
    """A tournament's every match with both players' serve stats, the seed
    outcomes, each player's stat summary and the extreme performances."""
    return cached_call("tennis_abstract.tournament", data, _tournament, ttl.tournament_cache)


def _current():
    tournaments = parsers.parse_current(fetch.fetch_home())
    if tournaments is None:
        raise fetch.TennisAbstractUpstreamError("the home page came back without its current-events table")
    return {"count": len(tournaments), "tournaments": tournaments}


def tournaments_current():
    """The tournaments in progress, each with the forecast's favorite."""
    return cached_call("tennis_abstract.current", {}, _current, ttl.CURRENT_CACHE)


def _forecast(tournament):
    try:
        parsed = parsers.parse_forecast(fetch.fetch_forecast(tournament), tournament)
    except TennisAbstractNotFound:
        parsed = None
    if parsed is None:
        raise TennisAbstractNotFound(f"tournament forecast {tournament} not found")
    return parsed


def tournament_forecast(**data):
    """A tournament in progress: upcoming matches with win chances, every
    player's chance of reaching each round, and the results so far."""
    return cached_call("tennis_abstract.forecast", data, _forecast, ttl.FORECAST_CACHE)


# ---- charted matches ---------------------------------------------------------------------

def _charted_index():
    return _memoized(("charted_index",), lambda: parsers.parse_charting_index(fetch.fetch_charting_index()),
                     ttl.CHARTED_LIST_CACHE.total_seconds())


def charted_matches_list(player=None, tour=None, year=None, page=1):
    """The Match Charting Project's matches, newest first, optionally only
    one player's, one tour's or one year's."""
    matches = _charted_index()
    wanted = _folded(player) if player else None
    year_text = str(year) if year else None
    if wanted is not None or tour or year_text:
        # A name that folds to nothing (no Latin letter or digit in it) matches nobody.
        matches = [m for m in matches
                   if (not tour or m["tour"] == tour)
                   and (not year_text or m["date"][:4] == year_text)
                   and (wanted is None or (wanted and (wanted in _folded(m["player_1"])
                                                       or wanted in _folded(m["player_2"]))))]
    rows, pagination = _page_of(matches, page)
    return {"player": player, "tour": tour, "year": year, "matches": rows, "pagination": pagination}


def _charted_match(match):
    parsed = parsers.parse_charted_match(fetch.fetch_charted_match(match), match)
    if parsed is None:
        raise TennisAbstractNotFound(f"charted match {match} not found")
    return parsed


def _charted(match):
    return cached_call("tennis_abstract.charted_match", {"match": match}, _charted_match,
                       ttl.CHARTED_MATCH_CACHE)


def charted_match_details(match):
    """A charted match's stat tables: overview, serve, return, rally, net
    play, shot types and directions, for the match and for each player."""
    record = dict(_charted(match))
    points = record.pop("points", None) or []
    record["points_count"] = len(points)
    return record


def charted_match_points(match):
    """The point-by-point log of a charted match: who served, the score
    before the point and every shot of it in words."""
    record = _charted(match)
    points = record.get("points") or []
    return {
        "id": record["id"], "title": record["title"], "date": record["date"], "tour": record["tour"],
        "tournament": record["tournament"], "round": record["round"],
        "winner": record["winner"], "score": record["score"], "link": record["link"],
        "players": [{"name": p["name"], "link": p["link"]} for p in record["players"]],
        "count": len(points),
        "points": points,
    }
