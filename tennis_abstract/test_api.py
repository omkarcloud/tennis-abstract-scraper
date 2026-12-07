"""Offline tests for the /tennis-abstract/* endpoint functions: which upstream
pages an endpoint reads, the match filters and the paging this API applies,
and the not-found answers.

    python -m pytest tennis_abstract/test_api.py -q

No network and no cache: the fetchers answer from tennis_abstract/fixtures/.
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tennis_abstract import api, fetch  # noqa: E402
from tennis_abstract.schemas import PAGE_SIZE  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
SITE = "https://www.tennisabstract.com"
MATCH = "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev"


def fixture(name):
    path = os.path.join(FX, name)
    opener = gzip.open if os.path.exists(path + ".gz") else open
    with opener(path + ".gz" if opener is gzip.open else path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return json.loads(text) if name.endswith(".json") else text


class Site:
    """The fetchers, answered from fixtures; `calls` lists what was asked."""

    def __init__(self):
        self.calls = []

    def _not_found(self, what):
        raise fetch.TennisAbstractNotFound(f"{what} not found")

    def fetch_search(self, query, tour_letter=None):
        self.calls.append(("search", query))
        if query == "alcaraz":
            return fixture("search_alcaraz.json")
        full = fixture("search_alcaraz.json")
        if query == "Carlos Alcaraz":
            return [row for row in full if "CarlosAlcaraz" in json.dumps(row)][:1]
        if query == "Iga Swiatek":
            return self.swiatek_search
        return []

    swiatek_search = []

    def fetch_player(self, ref, women=False):
        self.calls.append(("wplayer" if women else "player", ref))
        if "Alcaraz" in ref:
            return fixture("player_alcaraz.html")
        # As the site: the men's page finds a woman by her name, not by her number.
        if "Swiatek" in ref and (women or not ref[:1].isdigit()):
            return fixture("player_swiatek.html")
        self._not_found("player")

    def fetch_player_classic(self, ref):
        self.calls.append(("classic", ref))
        if "Alcaraz" in ref:
            return fixture("classic_alcaraz.html")
        if "Swiatek" in ref:
            return fixture("classic_swiatek.html")
        self._not_found("player")

    def fetch_match_file(self, name_param, career=False):
        self.calls.append(("match_file", name_param, career))
        if name_param != "IgaSwiatek":
            return None
        return fixture("match_file_swiatek_career.js" if career else "match_file_swiatek.js")

    def fetch_player_more(self, ref, table, tour):
        self.calls.append(("more", ref, table, tour))
        if "Alcaraz" in ref and tour == "atp" and table == "serve-speed":
            return fixture("stat_table_alcaraz_serve_speed.html")
        return fixture("stat_table_unknown_table.html")

    def fetch_charting_player(self, name_param):
        self.calls.append(("charting_player", name_param))
        if name_param == "CarlosAlcaraz":
            return fixture("charting_player_alcaraz.html")
        self._not_found("charting page")

    def fetch_report(self, slug):
        self.calls.append(("report", slug))
        pages = {"atpRankings": "report_atp_rankings.html", "wta_elo_ratings": "report_wta_elo_ratings.html",
                 "h2hMatrix": "report_h2h_matrix.html"}
        if slug in pages:
            return fixture(pages[slug])
        self._not_found("report")

    def fetch_home(self):
        self.calls.append(("home",))
        return fixture("home.html")

    def fetch_navbar(self):
        self.calls.append(("navbar",))
        return fixture("navbar.js")

    def fetch_season(self, tour, year):
        self.calls.append(("season", tour, year))
        if tour == "atp" and year == 2026:
            return fixture("season_men_2026.html")
        self._not_found("season")

    def fetch_tournament(self, ref, tour):
        self.calls.append(("tournament", ref, tour))
        if ref.startswith("2026-0352") and tour == "atp":
            return fixture("tournament_paris_2026.html")
        if ref.startswith("2026-1075") and tour == "wta":
            return fixture("tournament_paris_2026.html")           # any real results page will do
        self._not_found("tournament")

    def fetch_forecast(self, slug):
        self.calls.append(("forecast", slug))
        if slug == "2026WTAAngers125":
            return fixture("forecast_wta_angers.html")
        self._not_found("forecast")

    def fetch_charting_index(self):
        self.calls.append(("charting_index",))
        return fixture("charting_index.html")

    def fetch_charted_match(self, match_id):
        self.calls.append(("charted_match", match_id))
        if match_id == MATCH:
            return fixture("charted_match_sinner_zverev.html")
        self._not_found("charted match")


@pytest.fixture
def site(monkeypatch):
    fake = Site()
    for name in dir(fake):
        if name.startswith("fetch_"):
            monkeypatch.setattr(api.fetch, name, getattr(fake, name))
    memo = {}

    def cached_call(namespace, data, fn, ttl, **kwargs):
        key = (namespace, json.dumps(data, sort_keys=True, default=str))
        if key not in memo:
            memo[key] = fn(**data)
            row_ttl = ttl(data, memo[key]) if callable(ttl) else ttl
            assert row_ttl, namespace
        return memo[key]
    monkeypatch.setattr(api, "cached_call", cached_call)
    monkeypatch.setattr(api, "_shared", lambda name, params, build, cache_ttl: cached_call(
        f"shared.{name}", params, lambda **_: build(), cache_ttl))
    monkeypatch.setattr(api, "_memoized", lambda key, fn, ttl=None: cached_call(
        f"memo.{key}", {}, lambda **_: fn(), ttl or 1))
    return fake


def kinds(site):
    return [call[0] for call in site.calls]


# ---- helpers ------------------------------------------------------------------------------

def test_page_of():
    rows = list(range(250))
    page, block = api._page_of(rows, 3)
    assert page == list(range(200, 250))
    assert block == {"page": 3, "items_per_page": PAGE_SIZE, "total_pages": 3, "total_count": 250}
    page, block = api._page_of(rows, 4)                       # a page past the end is empty, not an error
    assert page == [] and block["total_pages"] == 3
    assert api._page_of([], 1) == ([], {"page": 1, "items_per_page": PAGE_SIZE, "total_pages": 0,
                                        "total_count": 0})


def test_folded():
    assert api._folded("Félix Auger-Aliassime") == "felixaugeraliassime"
    assert api._folded("Van De Zandschulp") == api._folded("van de zandschulp")
    assert api._folded(None) == ""


# ---- players/search -------------------------------------------------------------------------

def test_players_search(site):
    answer = api.players_search(query="alcaraz", tour=None)
    assert answer["query"] == "alcaraz" and answer["count"] == 7
    assert answer["results"][0]["id"] == "207989/CarlosAlcaraz"
    assert api.players_search(query="zzzz", tour="wta") == {"query": "zzzz", "tour": "wta", "count": 0,
                                                            "results": []}


# ---- players/profile ------------------------------------------------------------------------

def test_player_profile(site):
    answer = api.player_profile(player="CarlosAlcaraz")
    assert answer["id"] == "207989/CarlosAlcaraz" and answer["current_rank"] == 3
    assert "stat_table_ref" not in answer
    assert kinds(site) == ["player"]                         # one upstream page
    api.player_profile(player="CarlosAlcaraz")
    assert kinds(site) == ["player"]                         # and it is cached


def test_player_profile_not_found(site):
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.player_profile(player="NoSuchPlayer")
    assert kinds(site) == ["player"]                         # a name the men's page does not know: no second page


def test_player_profile_of_a_woman_by_number(site):
    # The men's page answers "No player found." for a woman's number (200033/SerenaWilliams,
    # 2026-12-07); the women's page has her.
    answer = api.player_profile(player="206252/IgaSwiatek")
    assert answer["name"] == "Iga Swiatek" and answer["tour"] == "wta"
    assert kinds(site) == ["player", "wplayer"]
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.player_profile(player="999999/NoSuchPlayer")


# ---- players/matches ------------------------------------------------------------------------

def test_player_matches_of_a_man(site):
    answer = api.player_matches(player="CarlosAlcaraz")
    assert answer["player"]["id"] == "207989/CarlosAlcaraz" and answer["player"]["tour"] == "atp"
    assert answer["player"]["name"] == "Carlos Alcaraz" and answer["player"]["height_cm"] == 183
    assert answer["player"]["link"] == SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz"
    assert list(answer["player"])[:5] == ["id", "name", "tour", "country", "link"]
    assert "name_param" not in answer["player"] and "has_career_file" not in answer["player"]
    assert len(answer["matches"]) == PAGE_SIZE
    assert answer["pagination"] == {"page": 1, "items_per_page": PAGE_SIZE, "total_pages": 5, "total_count": 494}
    assert answer["matches"][0]["date"] == "2026-11-24"
    assert kinds(site) == ["search", "classic"]
    last = api.player_matches(player="CarlosAlcaraz", page=5)
    assert len(last["matches"]) == 94 and last["matches"][-1]["date"] == "2018-02-12"
    assert api.player_matches(player="CarlosAlcaraz", page=6)["matches"] == []
    assert kinds(site) == ["search", "classic"]             # every page is cut from the one cached list


def test_player_matches_of_a_woman_found_by_search(site):
    site.swiatek_search = [{"name": "Iga Swiatek", "tour": "W",
                            "url": SITE + "/cgi-bin/wplayer.cgi?p=216347/IgaSwiatek"}]
    answer = api.player_matches(player="IgaSwiatek")
    assert answer["player"]["tour"] == "wta" and answer["player"]["name"] == "Iga Swiatek"
    assert answer["player"]["id"] == "216347/IgaSwiatek"
    assert answer["player"]["link"] == SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek"
    assert answer["pagination"]["total_count"] == 140 + 418
    assert "classic" not in kinds(site)                     # no rate-limited page for a woman the search places
    assert [c for c in site.calls if c[0] == "match_file"] == [("match_file", "IgaSwiatek", False),
                                                               ("match_file", "IgaSwiatek", True)]


def test_player_matches_of_a_woman_through_her_classic_page(site):
    answer = api.player_matches(player="IgaSwiatek")          # the search places nobody here
    assert answer["player"]["tour"] == "wta" and answer["pagination"]["total_count"] == 558
    assert kinds(site) == ["search", "classic", "match_file", "match_file"]


@pytest.mark.parametrize("filters,check", [
    ({"surface": "Clay"}, lambda m: m["surface"] == "Clay"),
    ({"surface": "Grass"}, lambda m: m["surface"] == "Grass"),
    ({"level": "G"}, lambda m: m["level"] == "G"),
    ({"level": "M"}, lambda m: m["level"] == "M"),
    ({"round": "F"}, lambda m: m["round"] == "F"),
    ({"result": "L"}, lambda m: m["result"] == "L"),
    ({"result": "W"}, lambda m: m["result"] == "W"),
    ({"opponent": "sinner"}, lambda m: "Sinner" in m["opponent"]["name"]),
    ({"opponent": "Jannik Sinner"}, lambda m: m["opponent"]["name"] == "Jannik Sinner"),
    ({"from_date": "2025-01-01"}, lambda m: m["date"] >= "2025-01-01"),
    ({"to_date": "2020-12-31"}, lambda m: m["date"] <= "2020-12-31"),
    ({"from_date": "2024-01-01", "to_date": "2024-12-31"}, lambda m: m["date"].startswith("2024")),
    ({"surface": "Hard", "level": "G", "result": "W"},
     lambda m: (m["surface"], m["level"], m["result"]) == ("Hard", "G", "W")),
])
def test_player_matches_filters(site, filters, check):
    answer = api.player_matches(player="CarlosAlcaraz", **filters)
    every = api.player_matches(player="CarlosAlcaraz", page=1)["pagination"]["total_count"]
    assert answer["matches"] and all(check(m) for m in answer["matches"])
    assert 0 < answer["pagination"]["total_count"] < every
    assert kinds(site).count("classic") == 1                # the filters are applied here, on the cached rows


def test_player_matches_filter_with_no_match(site):
    answer = api.player_matches(player="CarlosAlcaraz", surface="Carpet")
    assert answer["matches"] == [] and answer["pagination"]["total_count"] == 0
    assert answer["player"]["name"] == "Carlos Alcaraz"


def test_player_matches_opponent_that_can_match_nobody(site):
    for name in ("--", "\u0418\u0432\u0430\u043d\u043e\u0432"):       # nothing left once folded to Latin letters
        answer = api.player_matches(player="CarlosAlcaraz", opponent=name)
        assert answer["matches"] == [] and answer["pagination"]["total_count"] == 0


def test_player_matches_head_to_head_count(site):
    answer = api.player_matches(player="CarlosAlcaraz", opponent="Jannik Sinner")
    profile = api.player_profile(player="CarlosAlcaraz")
    head = profile["tables"]["head_to_heads"]["rows"][0]
    assert head["opponent"]["name"] == "Jannik Sinner"
    assert answer["pagination"]["total_count"] >= head["meetings"]      # the list counts every level


def test_player_matches_not_found(site):
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.player_matches(player="NoSuchPlayer")


# ---- players/match-stats ---------------------------------------------------------------------

def test_match_stats(site):
    answer = api.player_match_stats(player="CarlosAlcaraz", table="serve-speed")
    assert answer["player"] == {"id": "207989/CarlosAlcaraz", "name": "Carlos Alcaraz", "tour": "atp",
                                "country": "ESP", "link": SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz"}
    assert answer["table"]["id"] == "serve-speed" and len(answer["table"]["rows"]) == 39
    assert ("more", "207989/CarlosAlcaraz", "serve-speed", "atp") in site.calls
    assert "player" not in kinds(site)                      # the search gave the number: no player page read


def test_match_stats_with_a_number_tries_both_tours(site):
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.player_match_stats(player="999999/NoSuchPlayer", table="serve-speed")
    assert [c[3] for c in site.calls if c[0] == "more"] == ["atp", "wta"]


def test_match_stats_table_the_player_does_not_have(site):
    with pytest.raises(fetch.TennisAbstractNotFound) as caught:
        api.player_match_stats(player="CarlosAlcaraz", table="mcp-rally")
    assert "mcp-rally" in str(caught.value)


# ---- players/charting ------------------------------------------------------------------------

def test_player_charting(site):
    answer = api.player_charting(player="207989/CarlosAlcaraz")
    assert answer["id"] == "207989/CarlosAlcaraz" and answer["charted_matches"] == 291
    assert answer["charting_link"] == SITE + "/charting/CarlosAlcaraz.html"
    assert api.player_charting(player="CarlosAlcaraz")["id"] == "207989/CarlosAlcaraz"    # the search gives the number
    assert "player" not in kinds(site) and "classic" not in kinds(site)                # no rate-limited page


def test_player_charting_not_found(site):
    with pytest.raises(fetch.TennisAbstractNotFound) as caught:
        api.player_charting(player="AlbertAlcarazIvorra")
    assert "two or more charted matches" in str(caught.value)


# ---- rankings, reports -----------------------------------------------------------------------

def test_rankings_official(site):
    first = api.rankings_official(tour="atp", page=1)
    assert first["tour"] == "atp" and first["last_update"] == "2026-11-30"
    assert first["link"] == SITE + "/reports/atpRankings.html"
    assert len(first["rankings"]) == PAGE_SIZE and first["rankings"][0]["rank"] == 1
    assert first["pagination"] == {"page": 1, "items_per_page": PAGE_SIZE, "total_pages": 24, "total_count": 2323}
    assert api.rankings_official(tour="atp", page=24)["rankings"][-1]["name"] == "Zach Stephens"
    assert api.rankings_official(tour="atp", page=25)["rankings"] == []
    assert kinds(site) == ["report"]


def test_rankings_elo(site):
    answer = api.rankings_elo(tour="wta", page=5)
    assert len(answer["rankings"]) == 98 and answer["pagination"]["total_count"] == 498
    assert answer["link"] == SITE + "/reports/wta_elo_ratings.html"
    assert answer["rankings"][0]["elo_rank"] == 401


def test_reports_list_and_details(site):
    listed = api.reports_list()
    assert listed["count"] == 47 and listed["reports"][0]["id"] == "wta_elo_ratings"
    report = api.report_details(report="h2hMatrix")
    assert report["id"] == "h2hMatrix" and report["tables"][0]["cells"]
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.report_details(report="nope")


# ---- tournaments ------------------------------------------------------------------------------

def test_tournaments_list(site):
    answer = api.tournaments_list(tour="atp", year=2026)
    assert answer["tour"] == "atp" and answer["year"] == 2026 and answer["count"] == 712     # each major once
    assert answer["link"] == SITE + "/cgi-bin/season.cgi?y=2026"
    assert answer["tournaments"][0]["name"] == "Australian Open"
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.tournaments_list(tour="wta", year=1877)


def test_tournament_results(site):
    answer = api.tournament_results(tournament="2026-0352/x", tour=None)
    assert answer["id"] == "2026-0352" and answer["results"][0]["winner"]["name"] == "Carlos Alcaraz"
    assert [c[1:] for c in site.calls] == [("2026-0352/x", "atp")]


def test_tournament_results_tries_the_womens_page(site):
    api.tournament_results(tournament="2026-1075/x", tour=None)
    assert [c[2] for c in site.calls] == ["atp", "wta"]
    site.calls.clear()
    api.tournament_results(tournament="2026-1075/x", tour="wta")
    assert [c[2] for c in site.calls] == ["wta"]


def test_tournament_results_not_found(site):
    with pytest.raises(fetch.TennisAbstractNotFound) as caught:
        api.tournament_results(tournament="2026-9999/x", tour=None)
    assert "2026-9999" in str(caught.value) and "/x" not in str(caught.value)


def test_tournaments_current_and_forecast(site):
    current = api.tournaments_current()
    assert current["count"] == 8 and current["tournaments"][0]["id"] == "2026WTAAngers125"
    forecast = api.tournament_forecast(tournament=current["tournaments"][0]["id"])
    assert forecast["name"] == "2026 WTA Angers 125" and forecast["upcoming_matches"]
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.tournament_forecast(tournament="2026ATPNowhere")


# ---- charted matches ---------------------------------------------------------------------------

def test_charted_matches_list(site):
    answer = api.charted_matches_list()
    assert len(answer["matches"]) == PAGE_SIZE
    assert answer["pagination"] == {"page": 1, "items_per_page": PAGE_SIZE, "total_pages": 187,
                                    "total_count": 18658}
    assert api.charted_matches_list(page=187)["matches"][-1]["id"] == "19590704-M-Wimbledon-F-Rod_Laver-Alex_Olmedo"
    assert api.charted_matches_list(page=188)["matches"] == []
    assert kinds(site) == ["charting_index"]                 # the list is read once for every page and filter


@pytest.mark.parametrize("filters,check", [
    ({"tour": "wta"}, lambda m: m["tour"] == "wta"),
    ({"tour": "atp"}, lambda m: m["tour"] == "atp"),
    ({"year": 2025}, lambda m: m["date"].startswith("2025")),
    ({"player": "Sinner"}, lambda m: "Sinner" in m["player_1"] + m["player_2"]),
    ({"player": "JannikSinner"}, lambda m: "Jannik Sinner" in (m["player_1"], m["player_2"])),
    ({"player": "Sinner", "year": 2025, "tour": "atp"},
     lambda m: "Sinner" in m["player_1"] + m["player_2"] and m["date"].startswith("2025")),
])
def test_charted_matches_list_filters(site, filters, check):
    answer = api.charted_matches_list(**filters)
    assert answer["matches"] and all(check(m) for m in answer["matches"])
    assert 0 < answer["pagination"]["total_count"] < 18658


def test_charted_matches_list_no_match(site):
    answer = api.charted_matches_list(player="zzzzzz")
    assert answer["matches"] == [] and answer["pagination"]["total_count"] == 0
    # a name with no Latin letter folds to nothing: nobody's matches, not everybody's
    assert api.charted_matches_list(player="\u0418\u0432\u0430\u043d\u043e\u0432")["pagination"]["total_count"] == 0


def test_charted_matches_list_year_is_the_whole_year(site):
    assert api.charted_matches_list(year=20)["pagination"]["total_count"] == 0       # not every year 20xx
    assert api.charted_matches_list(year=199)["pagination"]["total_count"] == 0
    assert api.charted_matches_list(year=2025)["pagination"]["total_count"] > 0


def test_charted_match_details_and_points(site):
    details = api.charted_match_details(match=MATCH)
    assert details["id"] == MATCH and details["points_count"] == 190 and "points" not in details
    points = api.charted_match_points(match=MATCH)
    assert points["count"] == 190 and len(points["points"]) == 190
    assert points["players"] == [{"name": "Jannik Sinner", "link": SITE + "/cgi-bin/player.cgi?p=JannikSinner"},
                                 {"name": "Alexander Zverev",
                                  "link": SITE + "/cgi-bin/player.cgi?p=AlexanderZverev"}]
    assert kinds(site) == ["charted_match"]                 # both endpoints share the one cached page


def test_charted_match_not_found(site):
    with pytest.raises(fetch.TennisAbstractNotFound):
        api.charted_match_details(match="20250126-M-Nowhere-F-A-B")
