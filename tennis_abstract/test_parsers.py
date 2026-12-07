"""Offline tests for the Tennis Abstract parsers, the table reader and the
reference resolvers.

    python -m pytest tennis_abstract/test_parsers.py -q

Fixtures are real www.tennisabstract.com answers captured 2026-12-05
(tennis_abstract/fixtures/; the large ones are kept packed as `.gz`):

  search_alcaraz.json / search_no_match.json     the search box's JSON
  player_alcaraz / player_swiatek / player_laver the player page: an active
                                                 man, an active woman, a
                                                 retired player with doubles
  player_sparse.html                             a player with few tables
  player_not_found.txt                           the site's answer for no player
  classic_alcaraz.html                           a man's every match (inline rows)
  classic_swiatek.html                           a woman's classic page (no rows:
                                                 hers are in the match files)
  match_file_swiatek.js / ..._career.js          a woman's two match files
  stat_table_alcaraz_serve_speed.html            a full per-match stat table
  stat_table_swiatek_mcp_serve.html              the same, a charting table
  stat_table_unknown_table.html                  a `table=` the site does not have
  stat_table_traceback.txt                       the site's own error text
  charting_player_alcaraz.html                   a player's charting page
  charting_index.html                            the charted match list
  charted_match_sinner_zverev.html               one charted match
  report_atp_rankings / report_wta_elo_ratings   the two ranking reports
  report_h2h_matrix.html                         a report that is a grid
  report_atp_ranking_milestones.html             a report of several tables
  static_not_found.html                          the 404 page of a static path
  home.html / navbar.js                          current tournaments, report links
  season_men_2026.html / season_not_found.txt    a season
  tournament_paris_2026 / _davis_cup_2026 /      a tour event, a team event,
  _wimbledon_1980 / tournament_not_found.txt     an old event, no such event
  forecast_wta_angers.html                       a forecast in progress
  forecast_earlier_layout.html                   a forecast page of the earlier layout
  refused_challenge.html / refused_rate_limit.html   Cloudflare's two refusals

No network.
"""
import gzip
import json
import os
import re
import sys

import pytest
from lxml import html as LH

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tennis_abstract import parsers as P, refs, tables as T  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
SITE = "https://www.tennisabstract.com"
_SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def fixture(name):
    path = os.path.join(FX, name)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rb") as f:
            raw = f.read()
    else:
        with open(path, "rb") as f:
            raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return json.loads(text) if name.endswith(".json") else text


def keys_of(value, found=None):
    """Every dict key anywhere inside `value`."""
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, inner in value.items():
            found.add(key)
            keys_of(inner, found)
    elif isinstance(value, list):
        for inner in value:
            keys_of(inner, found)
    return found


def strings_of(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for inner in value.values():
            strings_of(inner, found)
    elif isinstance(value, list):
        for inner in value:
            strings_of(inner, found)
    elif isinstance(value, str):
        found.append(value)
    return found


def assert_clean(value):
    """The response rules every answer keeps: snake_case keys, no `url`
    key, no empty string, no markup left in a value."""
    for key in keys_of(value):
        assert _SNAKE_RE.match(key), key
        assert key != "url" and not key.endswith("_url"), key
    for text in strings_of(value):
        assert text != "", "an empty string where null belongs"
        assert "&nbsp;" not in text and "&amp;" not in text, text[:80]
        assert not re.search(r"</?(?:a|b|i|td|tr|span|div|br|table)\b", text), text[:80]


@pytest.fixture(scope="module")
def alcaraz():
    return P.parse_player_page(fixture("player_alcaraz.html"))


@pytest.fixture(scope="module")
def swiatek():
    return P.parse_player_page(fixture("player_swiatek.html"))


@pytest.fixture(scope="module")
def laver():
    return P.parse_player_page(fixture("player_laver.html"))


@pytest.fixture(scope="module")
def sparse():
    return P.parse_player_page(fixture("player_sparse.html"))


@pytest.fixture(scope="module")
def charted():
    return P.parse_charted_match(fixture("charted_match_sinner_zverev.html"),
                                 "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev")


@pytest.fixture(scope="module")
def charting_player():
    return P.parse_charting_player(fixture("charting_player_alcaraz.html"))


@pytest.fixture(scope="module")
def paris():
    return P.parse_tournament(fixture("tournament_paris_2026.html"), "atp")


@pytest.fixture(scope="module")
def angers():
    return P.parse_forecast(fixture("forecast_wta_angers.html"), "2026WTAAngers125")


# ---- refs -------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("CarlosAlcaraz", "CarlosAlcaraz"),
    ("207989/CarlosAlcaraz", "207989/CarlosAlcaraz"),
    ("207989/Carlos-Alcaraz", "207989/Carlos-Alcaraz"),
    ("207989", "207989/"),
    ("Carlos Alcaraz", "CarlosAlcaraz"),
    (SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz", "CarlosAlcaraz"),
    (SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz", "207989/Carlos-Alcaraz"),
    (SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek", "IgaSwiatek"),
    (SITE + "/cgi-bin/player-classic.cgi?p=CarlosAlcaraz", "CarlosAlcaraz"),
    (SITE + "/cgi-bin/wplayer-more.cgi?p=216347/Iga-Swiatek&table=mcp-serve", "216347/Iga-Swiatek"),
    ("https://tennisabstract.com/charting/CarlosAlcaraz.html", "CarlosAlcaraz"),
])
def test_resolve_player(value, expected):
    assert refs.resolve_player(value) == expected


@pytest.mark.parametrize("value", ["", "a", "https://example.com/cgi-bin/player.cgi?p=CarlosAlcaraz",
                                   SITE + "/reports/atpRankings.html", "Carlos/../Alcaraz"])
def test_resolve_player_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_player(value)


def test_player_ref_parts():
    assert refs.player_number("207989/Carlos-Alcaraz") == "207989"
    assert refs.player_number("CarlosAlcaraz") is None
    assert refs.player_name_param("207989/Carlos-Alcaraz") == "CarlosAlcaraz"
    assert refs.player_name_param("207989/") is None
    assert refs.spaced_name("CarlosAlcaraz") == "Carlos Alcaraz"
    assert refs.player_link("IgaSwiatek", "wta") == SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek"
    assert refs.player_link("CarlosAlcaraz") == SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz"
    assert refs.player_ref_of_link(SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz") == "207989/Carlos-Alcaraz"
    assert refs.tour_of_link(SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek") == "wta"
    assert refs.tour_of_link(SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz") == "atp"


@pytest.mark.parametrize("value,expected", [
    ("2026-0352", "2026-0352/x"),
    ("2026-0352/Paris-Masters", "2026-0352/Paris-Masters"),
    ("W_2024Madrid", "W_2024Madrid"),
    (SITE + "/cgi-bin/tourney.cgi?t=2026-0352/Paris-Masters", "atp:2026-0352/Paris-Masters"),
    (SITE + "/cgi-bin/wtourney.cgi?t=W_2026Wuhan", "wta:W_2026Wuhan"),
    # an ITF event's link as the season page writes it: "+H" in the name
    (SITE + "/cgi-bin/tourney.cgi?t=2026-M-ITF-ESP-2026-023/2026-M25%2BH-Tauste",
     "atp:2026-M-ITF-ESP-2026-023/2026-M25+H-Tauste"),
])
def test_resolve_tournament(value, expected):
    assert refs.resolve_tournament(value) == expected


@pytest.mark.parametrize("value", ["", "paris", "26-0352", SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz",
                                   "https://example.com/cgi-bin/tourney.cgi?t=2026-0352/x"])
def test_resolve_tournament_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_tournament(value)


def test_split_tournament():
    assert refs.split_tournament("atp:2026-0352/Paris-Masters") == ("2026-0352/Paris-Masters", ("atp",))
    assert refs.split_tournament("wta:W_2026Wuhan") == ("W_2026Wuhan", ("wta",))
    assert refs.split_tournament("W_2024Madrid") == ("W_2024Madrid", ("wta",))
    assert refs.split_tournament("2026-0352/x") == ("2026-0352/x", ("atp", "wta"))
    assert refs.split_tournament("2026-1075/x", "wta") == ("2026-1075/x", ("wta",))
    assert refs.tournament_id_of_link(SITE + "/cgi-bin/tourney.cgi?t=2026-0352/Paris-Masters") == "2026-0352"
    assert refs.tournament_id_of_link(SITE + "/cgi-bin/wtourney.cgi?t=W_2026Wuhan") == "W_2026Wuhan"
    assert refs.season_link("wta", 2026) == SITE + "/cgi-bin/wseason.cgi?y=2026"


@pytest.mark.parametrize("resolver,value,expected", [
    (refs.resolve_report, "atp_elo_ratings", "atp_elo_ratings"),
    (refs.resolve_report, SITE + "/reports/atpRankings.html", "atpRankings"),
    (refs.resolve_forecast, "2026WTAAngers125", "2026WTAAngers125"),
    (refs.resolve_forecast, SITE + "/current/2026WTAAngers125.html", "2026WTAAngers125"),
    (refs.resolve_match, "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev",
     "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev"),
    (refs.resolve_match, SITE + "/charting/20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev.html",
     "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev"),
    # one page of the site has a space in its name (the charted match list hands it out)
    (refs.resolve_match, "20250827-W-US_Open-R64 -Emma_Raducanu-Janice_Tjen",
     "20250827-W-US_Open-R64 -Emma_Raducanu-Janice_Tjen"),
    (refs.resolve_match, SITE + "/charting/20250827-W-US_Open-R64%20-Emma_Raducanu-Janice_Tjen.html",
     "20250827-W-US_Open-R64 -Emma_Raducanu-Janice_Tjen"),
])
def test_static_refs(resolver, value, expected):
    assert resolver(value) == expected


@pytest.mark.parametrize("resolver,value", [
    (refs.resolve_report, ""), (refs.resolve_report, "../cgi-bin/x"),
    (refs.resolve_report, SITE + "/current/2026WTAAngers125.html"),
    (refs.resolve_forecast, "WTAAngers"), (refs.resolve_forecast, SITE + "/reports/atpRankings.html"),
    (refs.resolve_match, "sinner-zverev"), (refs.resolve_match, SITE + "/charting/CarlosAlcaraz.html"),
])
def test_static_refs_reject(resolver, value):
    with pytest.raises(ValueError):
        resolver(value)


# ---- the table reader's values ------------------------------------------------------------

@pytest.mark.parametrize("label,expected", [
    ("Win%", "win_percent"), ("Set W-L", "sets"), ("vRk", "opponent_rank"), ("Rally Wnr/Pt", "rally_wnr_pt"),
    ("BreakBack%", "break_back_percent"), ("Won---%", "won"), ("1stIn---%", "first_serve_in"),
    ("<=3 W%", "won_within_3_shots_percent"), ("1-3 W%", "rally_1_3_w_percent"), ("10+", "rally_10_plus"),
    ("1+ shots", "rally_1_plus_shots"), ("D-Lo Rank", "doubles_elo_rank"), ("FcdE----%", "forced_errors"),
    ("1st StDev", "first_st_dev"), ("T---%", "down_the_t"), ("wide&deep", "wide_and_deep"),
])
def test_key_of(label, expected):
    assert T.key_of(label) == expected


@pytest.mark.parametrize("value,expected", [
    ("24-Nov-2026", "2026-11-24"), ("20261124", "2026-11-24"), ("2026-11-24", "2026-11-24"),
    ("19680000", None), ("", None), ("soon", None),
])
def test_iso_date(value, expected):
    assert T.iso_date(value) == expected


def test_numbers_and_ratios():
    assert T.number("12,050") == 12050
    assert T.number("89.3") == 89.3
    assert T.number("-") is None
    assert T.minutes("2:49") == 169
    assert T.ratio("67% (8/12)") == {"percent": 67, "won": 8, "total": 12}
    assert T.ratio("0/1") == {"percent": 0.0, "won": 0, "total": 1}
    assert T.ratio("- (0/0)") == {"percent": None, "won": 0, "total": 0}
    assert T.seed_entry("WC") == (None, "WC")
    assert T.seed_entry("7") == (7, None)
    assert P.long_date("Peak rank 1 (September 12, 2022)") == "2022-09-12"


def test_player_cell():
    cell = LH.fromstring('<td>(8)<a href="https://www.tennisabstract.com/cgi-bin/wplayer.cgi?p=ClaraBurel">'
                         'Clara Burel</a> [FRA]</td>')
    assert T.player_of(cell) == {"name": "Clara Burel", "country": "FRA", "seed": 8, "entry": None,
                                 "link": SITE + "/cgi-bin/wplayer.cgi?p=ClaraBurel"}
    assert T.is_player_link(SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz")
    assert not T.is_player_link(SITE + "/cgi-bin/player-classic.cgi?p=CarlosAlcaraz&f=ACareerqq")
    assert not T.is_player_link(SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz&q=JannikSinner")


def test_script_values():
    text = "var fullname = 'Carlos Alcaraz';\nvar ht = 183;\nvar matchmx = [[\"20261124\", \"Davis Cup\"], [\"a\", 1]];"
    assert P.js_string(text, "fullname") == "Carlos Alcaraz"
    assert P.js_scalars(text)["ht"] == 183
    assert P.js_array(text, "matchmx") == [["20261124", "Davis Cup"], ["a", 1]]
    assert P.js_array(text, "nothing") is None


# ---- search --------------------------------------------------------------------------------

def test_search():
    rows = P.parse_search(fixture("search_alcaraz.json"))
    assert len(rows) == 7
    assert rows[0] == {"id": "207989/CarlosAlcaraz", "name": "Carlos Alcaraz", "tour": "atp",
                       "link": SITE + "/cgi-bin/player.cgi?p=207989/CarlosAlcaraz"}
    assert {r["tour"] for r in rows} <= {"atp", "wta"}
    assert all(refs.resolve_player(r["id"]) == r["id"] for r in rows)       # an id goes back in as `player`
    assert_clean(rows)


def test_search_no_match():
    assert P.parse_search(fixture("search_no_match.json")) == []
    assert P.parse_search(None) == []


# ---- the player page -----------------------------------------------------------------------

def test_player_profile(alcaraz):
    assert alcaraz["id"] == "207989/CarlosAlcaraz"
    assert alcaraz["name"] == "Carlos Alcaraz"
    assert alcaraz["tour"] == "atp"
    assert alcaraz["country"] == "ESP"
    assert alcaraz["link"] == SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz"
    assert alcaraz["birth_date"] == "2003-05-05"
    assert alcaraz["plays"] == "Right" and alcaraz["backhand"] == "two-handed"
    assert alcaraz["current_rank"] == 3
    assert alcaraz["peak_rank"] == 1 and alcaraz["peak_rank_date"] == "2022-09-12"
    assert alcaraz["elo_rank"] == 2 and alcaraz["elo_rating"] == 2223
    assert alcaraz["twitter"] == "carlosalcaraz"
    assert alcaraz["wikipedia_link"] == "https://en.wikipedia.org/wiki/Carlos_Alcaraz"
    assert alcaraz["photo_link"] == SITE + "/photos/carlos_alcaraz-350z33.jpg"
    assert alcaraz["photo_credit"] == "350z33"
    assert list(alcaraz)[:5] == ["id", "name", "tour", "country", "link"]
    assert_clean(alcaraz)


def test_player_tables_present_and_absent(alcaraz, laver, sparse):
    assert set(alcaraz["tables"]) == set(laver["tables"]) == set(sparse["tables"])      # the key always present
    for name in ("recent_results", "tour_years", "year_end_rankings", "career_splits", "head_to_heads",
                 "winners_errors", "serve_speed", "pbp_points", "mcp_serve", "mcp_tactics"):
        assert alcaraz["tables"][name]["rows"], name
    assert alcaraz["tables"]["doubles"] is None
    assert laver["tables"]["doubles"]["rows"] and laver["tables"]["mixed_doubles"]["rows"]
    assert laver["tables"]["recent_results"] is None and laver["tables"]["serve_speed"] is None
    assert sparse["tables"]["tour_years"] is None and sparse["tables"]["mcp_serve"] is None
    assert sparse["tables"]["chall_years"]["rows"]


def test_player_recent_results(alcaraz):
    table = alcaraz["tables"]["recent_results"]
    assert len(table["rows"]) == 24
    row = table["rows"][0]
    assert row["date"] == "2026-11-24"
    assert row["tournament"] == "Davis Cup Finals"
    assert row["tournament_link"] == SITE + "/cgi-bin/tourney.cgi?t=2026-D999/Davis-Cup-Finals"
    assert row["surface"] == "Hard" and row["round"] == "RR"
    assert row["rank"] == 3 and row["opponent_rank"] == 7
    assert row["result"] == "W"
    assert row["opponent"]["name"] == "Flavio Cobolli" and row["opponent"]["country"] == "ITA"
    assert row["score"] == "6-2 7-6(4)"
    assert isinstance(row["dominance_ratio"], float)
    assert isinstance(row["ace_percent"], float)
    assert row["duration_minutes"] == 95
    keys = [c["key"] for c in table["columns"]]
    assert len(keys) == len(set(keys))
    assert set(keys) == set(row) - {"tournament_link"}


def test_player_year_table_totals(alcaraz):
    table = alcaraz["tables"]["tour_years"]
    first = table["rows"][0]
    assert first["year"] == 2026 and first["matches"] == 56 and first["wins"] == 50 and first["losses"] == 6
    assert first["win_percent"] == 89.3
    assert first["sets"] == {"won": 110, "lost": 23}
    assert first["tiebreaks"] == {"won": 21, "lost": 9}
    assert all(isinstance(r["year"], int) for r in table["rows"])           # the Career line is not a row
    assert len(table["totals"]) == 1 and table["totals"][0]["year"] == "Career"
    assert table["totals"][0]["matches"] == sum(r["matches"] for r in table["rows"])


def test_player_year_end_rankings(alcaraz, swiatek):
    row = alcaraz["tables"]["year_end_rankings"]["rows"][0]
    assert (row["year"], row["atp_rank"], row["points"], row["elo_rank"], row["elo"]) == (2025, 1, 12050, 2, 2273)
    assert "doubles_elo_rank" in row and "doubles_elo" in row
    assert swiatek["tables"]["year_end_rankings"]["rows"][0]["wta_rank"] == 2
    described = {c["key"]: c["description"] for c in alcaraz["tables"]["year_end_rankings"]["columns"]}
    assert described["hard_elo"] == "Hard-court Elo rating at the end of the year."


def test_player_head_to_heads(alcaraz):
    row = alcaraz["tables"]["head_to_heads"]["rows"][0]
    assert row["meetings"] == 18 and row["wins"] == 11 and row["losses"] == 7
    assert row["opponent"] == {"name": "Jannik Sinner", "country": "ITA", "seed": None, "entry": None,
                               "link": SITE + "/cgi-bin/player.cgi?p=JannikSinner"}


def test_player_stat_tables(alcaraz):
    points = alcaraz["tables"]["pbp_points"]["rows"][0]
    assert points["match"] == "2026 Tour Finals F" and points["result"] == "W"
    assert points["opponent"] == {"name": "Zverev", "link": SITE + "/cgi-bin/player.cgi?p=AlexanderZverev"}
    assert points["gp_conv"] == {"percent": 67, "won": 8, "total": 12}
    serve = alcaraz["tables"]["mcp_serve"]["rows"][0]
    assert serve["match_link"] == SITE + "/charting/20261122-M-Tour_Finals-F-Alexander_Zverev-Carlos_Alcaraz.html"
    rally = alcaraz["tables"]["mcp_rally"]
    assert {"rally_1_3_w_percent", "rally_4_6_w_percent", "rally_7_9_w_percent",
            "rally_10_plus_w_percent"} <= {c["key"] for c in rally["columns"]}
    assert alcaraz["tables"]["serve_speed"]["note"].startswith("All speeds shown in miles per hour.")
    assert alcaraz["tables"]["serve_speed"]["rows"][0]["avg_speed"] == 108.6
    assert alcaraz["tables"]["winners_errors"]["totals"]


def test_player_sections(alcaraz):
    assert alcaraz["sections"] == [{
        "id": "almanac", "title": "Almanac", "text": "Coached by Juan Carlos Ferrero.",
        "links": [{"text": "Juan Carlos Ferrero", "link": SITE + "/cgi-bin/player.cgi?p=JuanCarlosFerrero"}]}]


def test_player_woman(swiatek):
    assert swiatek["id"] == "216347/IgaSwiatek" and swiatek["tour"] == "wta"
    assert swiatek["link"] == SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek"
    assert swiatek["current_rank"] == 9 and swiatek["peak_rank_date"] == "2022-04-04"
    first = swiatek["tables"]["recent_results"]["rows"][0]
    assert first["tournament_link"] == SITE + "/cgi-bin/wtourney.cgi?t=W_2026Wuhan"
    assert first["seed"] == 7
    assert_clean(swiatek)


def test_player_retired(laver):
    assert laver["id"] == "100029/RodLaver" and laver["plays"] == "Left" and laver["backhand"] == "one-handed"
    assert laver["birth_date"] == "1938-08-09"
    assert laver["current_rank"] is None and laver["elo_rating"] is None and laver["twitter"] is None
    doubles = laver["tables"]["doubles"]["rows"][0]
    assert doubles["date"] == "1970-09-02" and doubles["tournament"] == "US Open" and doubles["result"] == "L"
    assert doubles["partner"]["name"] == "Roy Emerson"
    assert len(doubles["opponents"]) == 2 and all(o["name"] for o in doubles["opponents"])
    assert laver["tables"]["titles_finals"]["rows"][0]["date"] == "1971-05-03"
    # no tiebreak in any of his three matches: "- (0/0)" in every row is still the counts, not text
    assert [r["tb_spw"] for r in laver["tables"]["pbp_points"]["rows"]] == [{"percent": None, "won": 0, "total": 0}] * 3
    assert_clean(laver)


def test_player_sparse(sparse):
    assert sparse["id"] == "AlbertAlcarazIvorra" and sparse["name"] == "Albert Alcaraz Ivorra"
    assert sparse["current_rank"] == 1664 and sparse["peak_rank"] == 377
    assert sparse["wikipedia_link"] is None and sparse["photo_link"] is None
    assert sparse["sections"] == []
    assert sparse["tables"]["titles_finals"]["rows"][0]["entry"] == "Q"
    assert_clean(sparse)


def test_player_page_not_found():
    assert P.parse_player_page(fixture("player_not_found.txt")) is None
    assert P.parse_player_page("") is None


def test_stat_table_ref(alcaraz):
    assert P.stat_table_ref(fixture("player_alcaraz.html")) == "207989/Carlos-Alcaraz"
    assert P.stat_table_ref(fixture("player_swiatek.html")) == "216347/Iga-Swiatek"
    assert P.stat_table_ref(fixture("player_sparse.html")) is None


# ---- match rows -----------------------------------------------------------------------------

def test_classic_page_rows():
    text = fixture("classic_alcaraz.html")
    rows = P.parse_match_rows(text, "atp")
    assert len(rows) == 494
    first = rows[0]
    assert first["match_id"] == "2026-D999-179" and first["date"] == "2026-11-24"
    assert first["tournament"] == "Davis Cup Finals" and first["tournament_id"] == "2026-D999"
    assert first["surface"] == "Hard" and first["level"] == "D" and first["level_name"] == "Davis Cup"
    assert first["round"] == "RR" and first["result"] == "W" and first["score"] == "6-2 7-6(4)"
    assert first["best_of"] == 3 and first["duration_minutes"] == 95 and first["rank"] == 3
    assert first["opponent"] == {
        "id": "207925", "name": "Flavio Cobolli", "country": "ITA", "rank": 7, "seed": None, "entry": None,
        "plays": "Right", "backhand": "two-handed", "birth_date": "2002-05-06", "height_cm": 183}
    assert first["stats"] == {
        "aces": 5, "double_faults": 0, "serve_points": 60, "first_serves_in": 39, "first_serve_points_won": 33,
        "second_serve_points_won": 12, "service_games": 10, "break_points_saved": 0, "break_points_faced": 1}
    assert first["opponent_stats"]["aces"] == 7
    last = rows[-1]
    assert last["date"] == "2018-02-12" and last["level_name"] == "Futures" and last["round_number"] == 1
    every = rows
    assert all(m["result"] in ("W", "L", None) for m in every)
    assert [m["date"] for m in every] == sorted((m["date"] for m in every), reverse=True)      # newest first
    raw = P.js_array(text, "matchmx")
    assert P.match_of(raw[0], "atp") == first and P.match_of([], "atp") is None
    assert all(re.match(r"^\d{4}-\d{2}-\d{2}$", m["date"]) for m in every if m["date"])
    assert_clean(every[:50])


def test_classic_page_profile():
    profile = P.parse_player_vars(fixture("classic_alcaraz.html"))
    assert profile["name"] == "Carlos Alcaraz" and profile["tour"] == "atp" and profile["country"] == "ESP"
    assert profile["height_cm"] == 183 and profile["birth_date"] == "2003-05-05"
    assert profile["peak_rank_first_date"] == "2022-09-12" and profile["peak_rank_last_date"] == "2026-04-06"
    assert profile["itf_id"] == "100274672" and profile["atp_id"] == "A0E2" and profile["wta_id"] is None
    assert profile["is_active"] is True
    assert profile["name_param"] == "CarlosAlcaraz"


def test_womans_classic_page_has_no_rows():
    text = fixture("classic_swiatek.html")
    assert P.parse_match_rows(text, "wta") is None


def test_match_files():
    recent = P.parse_match_rows(fixture("match_file_swiatek.js"), "wta")
    career = P.parse_match_rows(fixture("match_file_swiatek_career.js"), "wta")
    assert (len(recent), len(career)) == (140, 418)
    first = recent[0]
    assert first["date"] == "2026-10-12" and first["tournament"] == "Wuhan" and first["level"] == "PM"
    assert first["result"] == "L" and first["seed"] == 7
    assert first["opponent"]["name"] == "Maja Chwalinska" and first["opponent"]["birth_date"] == "2001-10-11"
    assert first["opponent"]["id"] is None                       # a woman's row carries no opponent number
    assert first["charted_match_id"] == "20261017-W-Wuhan-SF-Iga_Swiatek-Maja_Chwalinska"
    assert first["charted_match_link"] == SITE + "/charting/20261017-W-Wuhan-SF-Iga_Swiatek-Maja_Chwalinska.html"
    walkover = career[-1]
    assert walkover["score"] == "W/O" and walkover["level"] == "10" and walkover["level_name"] is None
    assert career[0]["level_name"] == "Fed Cup"
    profile = P.parse_player_vars(fixture("match_file_swiatek.js"))
    assert profile["name"] == "Iga Swiatek" and profile["tour"] == "wta" and profile["height_cm"] == 176
    assert profile["has_career_file"] is True
    assert P.parse_player_vars(fixture("match_file_swiatek_career.js")) is None


# ---- a full stat table -----------------------------------------------------------------------

def test_stat_table_page():
    parsed = P.parse_player_more(fixture("stat_table_alcaraz_serve_speed.html"))
    assert parsed["player"]["name"] == "Carlos Alcaraz" and parsed["player"]["height_cm"] == 183
    table = parsed["table"]
    assert table["id"] == "serve-speed" and table["title"] == "Serve Speed"
    assert table["note"].startswith("All speeds shown in miles per hour.")
    assert len(table["rows"]) == 39
    row = table["rows"][0]
    assert row["match"] == "2024 US Open R64" and row["result"] == "L"
    assert row["opponent"] == {"name": "Van De Zandschulp",
                               "link": SITE + "/cgi-bin/player.cgi?p=122298/Botic-Van-De-Zandschulp"}
    assert (row["avg_speed"], row["first_avg"], row["max_first"], row["min_second"]) == (108.6, 116.8, 130, 84)
    assert_clean(parsed)


def test_stat_table_page_charting():
    parsed = P.parse_player_more(fixture("stat_table_swiatek_mcp_serve.html"))
    table = parsed["table"]
    assert parsed["player"]["tour"] == "wta" and table["id"] == "mcp-serve" and len(table["rows"]) == 393
    assert table["rows"][0]["unreturned_percent"] == 9.7
    assert all(c["description"] != "" for c in table["columns"])
    assert_clean(table["rows"][:30])


def test_stat_table_page_unknown():
    assert P.parse_player_more(fixture("stat_table_unknown_table.html")) is None
    assert P.parse_player_more(fixture("stat_table_traceback.txt")) is None


# ---- charting ---------------------------------------------------------------------------------

def test_charting_player(charting_player):
    assert charting_player["name"] == "Carlos Alcaraz" and charting_player["tour"] == "atp"
    assert charting_player["link"] == SITE + "/cgi-bin/player.cgi?p=CarlosAlcaraz"
    assert charting_player["charted_matches"] == 291
    assert set(charting_player["charted_matches_by_surface"]) == {"hard", "clay", "grass", "carpet"}
    assert charting_player["contributors"][0] == {"name": "Ludo", "matches": 82}
    assert len(charting_player["contributors"]) == 21
    assert [t["title"] for t in charting_player["rally_outcomes"]] == ["Rally Outcomes", "Service Points",
                                                                       "Return Points"]
    outcomes = charting_player["rally_outcomes"][0]
    assert [c["key"] for c in outcomes["columns"]] == [
        "row", "points", "player_wins", "player_winners", "player_forced_errors", "player_unforced_errors",
        "opponent_wins", "opponent_winners", "opponent_forced_errors", "opponent_unforced_errors"]
    assert outcomes["rows"][0]["row"] == "Total" and outcomes["rows"][0]["points"] == 17502
    assert outcomes["rows"][0]["player_wins"] == {"count": 9433, "percent": 54}
    assert outcomes["rows"][0]["opponent_wins"] == {"count": 8069, "percent": 46}
    assert charting_player["overview"] is None                    # a match-only section
    assert charting_player["key_points"][0]["title"] == "Key Points: Serves"
    assert charting_player["net_points"][0]["title"] == "Net Points"
    assert_clean(charting_player)


def test_charting_player_no_page():
    assert P.parse_charting_player(fixture("static_not_found.html")) is None


def test_charting_index():
    rows = P.parse_charting_index(fixture("charting_index.html"))
    assert len(rows) == 18658
    assert rows[0] == {
        "id": "20261129-W-ITF_Trnava-F-Elizara_Yaneva-Suzan_Lamens", "date": "2026-11-29", "tour": "wta",
        "tournament": "ITF Trnava", "round": "F", "player_1": "Elizara Yaneva", "player_2": "Suzan Lamens",
        "link": SITE + "/charting/20261129-W-ITF_Trnava-F-Elizara_Yaneva-Suzan_Lamens.html"}
    assert rows[-1]["id"] == "19590704-M-Wimbledon-F-Rod_Laver-Alex_Olmedo" and rows[-1]["tour"] == "atp"
    assert all(r["player_1"] and r["player_2"] and r["round"] for r in rows)
    assert len({r["id"] for r in rows}) == len(rows)
    # an id goes back in as `match` (one old page name holds a stray non-breaking space byte)
    assert all(refs.resolve_match(r["id"]) == r["id"] for r in rows if "\xa0" not in r["id"])
    assert P.parse_charting_index("") == []


def test_charted_match(charted):
    assert charted["id"] == "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev"
    assert charted["title"] == "2025 Australian Open F: Jannik Sinner vs Alexander Zverev"
    assert charted["date"] == "2025-01-26" and charted["tour"] == "atp" and charted["year"] == 2025
    assert charted["tournament"] == "Australian Open" and charted["round"] == "F"
    assert charted["winner"] == "Jannik Sinner" and charted["score"] == "6-3 7-6(4) 6-3"
    assert charted["charted_by"] == "Isaac"
    assert charted["link"] == SITE + "/charting/20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev.html"
    assert [(p["name"], p["is_winner"]) for p in charted["players"]] == [("Jannik Sinner", True),
                                                                         ("Alexander Zverev", False)]
    assert charted["players"][0]["link"] == SITE + "/cgi-bin/player.cgi?p=JannikSinner"
    for player in charted["players"]:
        for section in ("serve_breakdown", "return_breakdown", "net_points", "shot_types", "shot_direction"):
            assert player[section], section
    assert charted["players"][0]["serve_breakdown"][0]["title"] == "JS Breakdown"
    assert charted["players"][1]["net_points"][0]["title"] == "AZ Net Points"
    assert charted["key_points"][0]["title"] == "Key Points: Serves"
    overview = charted["overview"][0]
    assert overview["rows"][0]["row"] == "Jannik Sinner"
    assert overview["rows"][0]["ace_percent"] == 6.3
    assert overview["rows"][1]["break_points_saved"] == {"percent": 80.0, "won": 8, "total": 10}
    assert overview["rows"][0]["winners_fh_bh"] == {"total": 29, "forehand": 12, "backhand": 10}
    influence = charted["serve_influence"][0]
    assert [c["key"] for c in influence["columns"]][:4] == ["row", "points", "rally_1_plus_shots", "rally_2_plus"]
    assert influence["rows"][0]["rally_1_plus_shots"] == 84.2
    outcomes = charted["rally_outcomes"][0]
    assert outcomes["rows"][0]["player_1_wins"] == {"count": 107, "percent": 56}
    assert outcomes["rows"][0]["player_2_unforced_errors"] == {"count": 39, "percent": 21}
    assert_clean({k: v for k, v in charted.items() if k != "points"})


def test_charted_match_points(charted):
    points = charted["points"]
    assert len(points) == 190
    assert points[0] == {"number": 1, "server": "Jannik Sinner", "sets": "0-0", "games": "0-0", "points": "0-0",
                         "description": "1st serve down the T, ace.", "outcome": "ace"}
    assert points[-1]["number"] == 190 and points[-1]["sets"] == "2-0" and points[-1]["games"] == "5-3"
    assert {p["server"] for p in points} == {"Jannik Sinner", "Alexander Zverev"}
    assert_clean(points)


def test_charted_match_no_page():
    assert P.parse_charted_match(fixture("static_not_found.html"), "x") is None


# ---- rankings and reports -----------------------------------------------------------------------

def test_official_rankings():
    rows, last_update = P.parse_rankings(fixture("report_atp_rankings.html"))
    assert last_update == "2026-11-30"
    assert len(rows) == 2323
    assert rows[0] == {"rank": 1, "name": "Alexander Zverev", "country": "GER", "birth_date": "1997-04-20",
                       "link": SITE + "/cgi-bin/player.cgi?p=AlexanderZverev"}
    assert [r["rank"] for r in rows[:5]] == [1, 2, 3, 4, 5]
    assert all(isinstance(r["rank"], int) and r["name"] for r in rows)
    assert_clean(rows[:100])


def test_elo_ratings():
    rows, last_update = P.parse_elo(fixture("report_wta_elo_ratings.html"))
    assert last_update == "2026-11-30" and len(rows) == 498
    assert rows[0] == {
        "elo_rank": 1, "name": "Elena Rybakina", "link": SITE + "/cgi-bin/wplayer.cgi?p=ElenaRybakina",
        "age": 27.3, "elo": 2159.2, "hard_elo_rank": 1, "hard_elo": 2143.1, "clay_elo_rank": 4,
        "clay_elo": 2020.0, "grass_elo_rank": 4, "grass_elo": 1902.3, "peak_elo": 2199.5,
        "peak_month": "2026-04", "log_diff": 0, "official_rank": 1}
    assert_clean(rows)


def test_report_of_tables():
    report = P.parse_report(fixture("report_atp_ranking_milestones.html"), "atp_ranking_milestones")
    assert report["id"] == "atp_ranking_milestones" and report["title"] == "ATP Ranking Milestones"
    assert report["link"] == SITE + "/reports/atp_ranking_milestones.html"
    assert report["last_update"] == "2026-11-30"
    assert report["description"].startswith("ATP Ranking Milestones. This report lists the players")
    first = report["tables"][0]
    assert first["id"] == "ny10" and first["title"] == "Top 10: Next Up"
    assert [c["key"] for c in first["columns"]] == ["current_rank", "player", "age", "peak_rank_date"]
    assert first["rows"][0]["current_rank"] == 14 and first["rows"][0]["player"]["name"] == "Jiri Lehecka"
    assert first["cells"] is None
    assert len(report["tables"]) > 5
    assert_clean(report)


def test_report_that_is_a_grid():
    report = P.parse_report(fixture("report_h2h_matrix.html"), "h2hMatrix")
    assert report["id"] == "h2hMatrix" and report["link"] == SITE + "/reports/h2hMatrix.html"
    assert report["title"] == "H2H Records of ATP Top 15" and report["last_update"] == "2026-11-30"
    grid = report["tables"][0]
    assert grid["columns"] is None and grid["rows"] is None
    assert grid["cells"][1][:4] == ["1", "Alexander Zverev", None, "4-11"]
    assert_clean(report)


def test_report_not_found():
    assert P.parse_report(fixture("static_not_found.html"), "nope") is None


def test_report_links():
    links = P.parse_report_links(fixture("home.html"), fixture("navbar.js"))
    assert len(links) == 47
    assert links[0] == {"id": "wta_elo_ratings", "title": "WTA Elo Leaders", "tour": "wta",
                        "link": SITE + "/reports/wta_elo_ratings.html"}
    assert len({r["id"] for r in links}) == 47
    by_id = {r["id"]: r for r in links}
    assert by_id["atp_ranking_milestones"]["title"] == "ATP Ranking Milestones"        # the menu's label
    assert by_id["leftyRankingsWta"]["title"] == "WTA Left-handers"                     # the home page's, with its tour
    assert by_id["atp_surface_speed"]["title"] == "ATP Surface Speed Ratings"
    # the home page's one-word links ("Career", "Serve") take the title their page gives itself
    assert by_id["winners_errors_leaders_women_career"]["title"] == "Women's Winners and Errors Leaders: Career"
    assert by_id["mcp_leaders_serve_men_last52"]["title"] == "Match Charting Project: Men's Serve Leaders: Last 52"
    assert by_id["challenger_lottery_matches"]["title"] == "Challenger Lottery Matches"
    assert by_id["mcp_leaders_serve_women_career"]["tour"] == "wta"
    assert by_id["mcp_leaders_serve_men_last52"]["tour"] == "atp"
    assert by_id["challenger_lottery_matches"]["tour"] == "atp"
    # a men's report with a bare id: its women's twin adds "Wta"
    for men in ("rankingsByAge", "countryRankings", "leftyRankings", "oneHandBackhandRankings", "h2hMatrix"):
        assert by_id[men]["tour"] == "atp" and by_id[men + "Wta"]["tour"] == "wta"
    assert by_id["countryRankings"]["title"] == "ATP Country-by-country"
    assert by_id["todays_birthdays"]["tour"] is None and by_id["todays_birthdays"]["title"] == "Today's Birthdays"
    assert all(r["title"] for r in links)
    assert len({r["title"] for r in links}) == 47                                      # no two alike
    home_only = P.parse_report_links(fixture("home.html"))
    assert [r["id"] for r in home_only] == [r["id"] for r in links][:len(home_only)]
    assert home_only[0]["title"] == "All Women's Elo Ratings"
    assert all(refs.resolve_report(r["id"]) == r["id"] for r in links)
    assert_clean(links)


# ---- tournaments -----------------------------------------------------------------------------

def test_tournament(paris):
    assert paris["id"] == "2026-0352" and paris["name"] == "2026 Paris" and paris["tour"] == "atp"
    assert paris["start_date"] == "2026-11-02" and paris["surface"] == "Hard" and paris["draw_size"] == 56
    assert paris["season_link"] == SITE + "/cgi-bin/season.cgi?y=2026"
    assert paris["summary"].startswith("In the final, second seed Carlos Alcaraz defeated third seed Ben Shelton")
    final = paris["results"][0]
    assert final["round"] == "F" and final["is_played"] is True and final["score"] == "7-6(5) 7-5"
    assert final["winner"] == {"name": "Carlos Alcaraz", "country": "ESP", "seed": 2, "entry": None, "rank": 3,
                               "link": SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz"}
    assert final["loser"]["name"] == "Ben Shelton" and final["loser"]["seed"] == 3
    assert len(paris["results"]) == 55                              # a 56 draw: 55 matches
    assert paris["qualifying_results"][0]["round"] == "Q2"
    assert paris["seed_outcomes"][1] == {
        "seed": 2, "rank": 3, "name": "Carlos Alcaraz", "link": SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz",
        "outcome": "Champion", "is_champion": True}
    summary = paris["stat_summaries"][0]
    assert summary["name"] == "Nuno Borges" and summary["entry"] == "LL" and summary["matches"] == 4
    assert summary["seed"] is None
    seeded = next(r for r in paris["stat_summaries"] if r["name"] == "Ben Shelton")
    assert seeded["seed"] == 3 and seeded["entry"] is None
    assert [c["key"] for c in paris["stat_summary_columns"]][:4] == ["seed", "entry", "name", "country"]
    assert {c["key"] for c in paris["stat_summary_columns"]} <= set(summary)
    assert summary["hold_percent"] == 97.2
    assert paris["stat_summary_totals"][0]["name"] == "All Main Draw Players"
    assert paris["extreme_performances"][0]["label"] == "Longest match"
    assert_clean(paris)


def test_team_tournament():
    cup = P.parse_tournament(fixture("tournament_davis_cup_2026.html"), "atp")
    assert cup["id"] == "2026-D001" and cup["surface"] == "Various" and cup["draw_size"] is None
    first = cup["results"][0]
    assert first["round"] == "Finals" and first["date"] == "2026-11-24"
    assert first["winner"]["name"] == "Carlos Alcaraz" and first["loser"]["country"] == "ITA"
    assert cup["other_results"][0]["tie"] == "ECU vs GBR"
    assert cup["seed_outcomes"] == []
    assert_clean(cup)


def test_old_tournament():
    old = P.parse_tournament(fixture("tournament_wimbledon_1980.html"), "atp")
    assert old["id"] == "1980-540" and old["start_date"] == "1980-06-23" and old["draw_size"] == 128
    assert old["results"][0]["winner"]["name"] == "Bjorn Borg"
    assert old["results"][0]["score"] == "1-6 7-5 6-3 6-7 8-6"
    assert len(old["results"]) == 127
    assert old["stat_summaries"] == [] and old["stat_summary_columns"] is None
    assert_clean(old)


def test_tournament_not_found():
    assert P.parse_tournament(fixture("tournament_not_found.txt"), "atp") is None


def test_season():
    rows = P.parse_season(fixture("season_men_2026.html"), "atp")
    # the page lists 717 rows: the 5 majors stand again among the tour events
    assert len(rows) == 712 and len({r["id"] for r in rows}) == 712
    assert [r["category"] for r in rows if r["id"] == "2026-540"] == ["majors"]
    first = rows[0]
    assert first["id"] == "2026-580" and first["name"] == "Australian Open" and first["category"] == "majors"
    assert first["start_date"] == "2026-01-19" and first["surface"] == "Hard"
    assert first["winner"] == {"name": "Carlos Alcaraz", "country": "ESP",
                               "link": SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz"}
    assert first["runner_up"]["name"] == "Novak Djokovic" and first["score"] == "2-6 6-2 6-3 7-5"
    assert first["link"].startswith(SITE + "/cgi-bin/tourney.cgi?t=2026-580/")
    assert rows[-1]["category"] == "futures"
    assert all(refs.resolve_tournament(r["id"]) for r in rows)             # an id goes back in as `tournament`
    assert all(refs.resolve_tournament(r["link"]) for r in rows)           # and so does its link
    assert_clean(rows)


def test_season_not_found():
    assert P.parse_season(fixture("season_not_found.txt"), "atp") is None


def test_current_tournaments():
    rows = P.parse_current(fixture("home.html"))
    assert len(rows) == 8
    assert rows[0] == {
        "id": "2026WTAAngers125", "name": "WTA Angers 125", "tour": "wta", "level": "tour",
        "favorite": {"name": "Shuai Zhang", "win_percent": 37.1,
                     "link": SITE + "/cgi-bin/wplayer.cgi?p=201533/Shuai-Zhang"},
        "link": SITE + "/current/2026WTAAngers125.html"}
    assert {r["tour"] for r in rows} == {"atp", "wta"}
    assert all(refs.resolve_forecast(r["id"]) == r["id"] for r in rows)
    assert_clean(rows)


def test_forecast(angers):
    assert angers["id"] == "2026WTAAngers125" and angers["name"] == "2026 WTA Angers 125"
    assert angers["tour"] == "wta" and angers["link"] == SITE + "/current/2026WTAAngers125.html"
    assert angers["start_date"] == "2026-11-30" and angers["surface"] == "Hard" and angers["draw_size"] == 32
    assert angers["updated_at"] == "2026-12-05T09:30:00Z"
    upcoming = angers["upcoming_matches"][0]
    assert upcoming["round"] == "SF"
    assert upcoming["player_1"]["name"] == "Clara Burel" and upcoming["player_1"]["win_percent"] == 62.3
    assert upcoming["player_2"]["win_percent"] == 37.7
    assert angers["forecast"][0] == {
        "player": {"name": "Clara Burel", "country": "FRA", "seed": 8, "entry": None,
                   "link": SITE + "/cgi-bin/wplayer.cgi?p=ClaraBurel"},
        "rank": 152, "chances": [{"round": "F", "percent": 62.3}, {"round": "W", "percent": 34.1}]}
    archived = angers["archived_forecasts"][0]
    assert archived["before_round"] == "R32"
    assert [c["round"] for c in archived["rows"][0]["chances"]] == ["R16", "QF", "SF", "F", "W"]
    assert angers["probable_matchups"][0]["round"] == "F"
    assert angers["results"][0]["round"] == "QF" and angers["results"][0]["winner"]["name"] == "Clara Burel"
    assert_clean(angers)


def test_forecast_earlier_layout():
    paris = P.parse_forecast(fixture("forecast_earlier_layout.html"), "2026ATPParis")
    assert paris["name"] == "2026 ATP Paris" and paris["tour"] == "atp"
    assert paris["results"][0]["round"] == "F"
    assert paris["results"][0]["winner"]["name"] == "Carlos Alcaraz" and paris["results"][0]["winner"]["seed"] == 2
    assert paris["archived_forecasts"][0]["before_round"] == "R64"
    assert paris["archived_forecasts"][0]["rows"][0]["chances"][0] == {"round": "R32", "percent": 100.0}
    # the page repeats its label row ("Player | R32 | R16 ...") inside each table: never a player
    assert [len(a["rows"]) for a in paris["archived_forecasts"]] == [64, 32, 16, 8, 4, 2]
    assert all(r["player"]["name"] != "Player" for a in paris["archived_forecasts"] for r in a["rows"])
    walkover = next(m for m in paris["results"] if m["loser"]["name"] == "Matteo Berrettini")
    assert walkover["winner"]["name"] == "Carlos Alcaraz" and walkover["score"] == "WO"
    # the old page prints the qualifying rounds in the same block: they are not main-draw results
    assert len(paris["results"]) == 55 and {m["round"] for m in paris["results"]} == {"F", "SF", "QF", "R16", "R32", "R64"}
    assert len(paris["qualifying_results"]) == 21 and {m["round"] for m in paris["qualifying_results"]} == {"Q1", "Q2"}
    assert set(paris) == set(P.parse_forecast(fixture("forecast_wta_angers.html"), "x"))
    assert_clean(paris)


def test_forecast_tour_is_never_read_off_the_search_script():
    # Both pages carry the site's search script, which names the women's player page (wplayer.cgi).
    wells = P.parse_forecast(fixture("forecast_earlier_layout_indian_wells.html"), "2026ATPIndianWells")
    assert wells["tour"] == "atp" and wells["name"] == "2026 ATP Indian Wells"
    assert len(wells["results"]) == 95 and len(wells["qualifying_results"]) == 36
    assert len(wells["archived_forecasts"]) == 7
    assert_clean(wells)
    # a Grand Slam's draw forecast: one plain table, no results
    draw = P.parse_forecast(fixture("forecast_slam_draw_men.html"), "2026WimbledonMenForecast")
    assert draw["tour"] == "atp" and draw["name"] == "2026 Wimbledon Men's Draw Forecast"
    assert draw["title"] == "2026 Wimbledon Men's Draw Forecast"           # the page's own says "Forecast Forecast"
    assert len(draw["forecast"]) == 128 and draw["results"] == []
    first = draw["forecast"][0]
    assert first["player"]["name"] == "Jannik Sinner" and first["player"]["country"] == "ITA"
    assert first["player"]["seed"] == 1
    assert first["chances"][0] == {"round": "R64", "percent": 97.2}
    assert first["chances"][-1] == {"round": "W", "percent": 58.6}
    assert P.parse_forecast(fixture("forecast_slam_draw_men.html"), None)["tour"] == "atp"   # its heading says Men's
    assert_clean(draw)


@pytest.mark.parametrize("slug,name,links,forecast,results,tour", [
    ("2026USOpenWomenForecast", "2026 US Open Womens' Draw Forecast", [], [], [], "wta"),
    ("2026TemucoChallenger", "2026 Temuco Challenger", [], [], [], "atp"),
    (None, "2026 W75 Trnava", [], [{"player": {"link": SITE + "/cgi-bin/wplayer.cgi?p=X"}}], [], "wta"),
    (None, "2026 M25 Trnava", [], [], [{"winner": {"link": SITE + "/cgi-bin/player.cgi?p=X"}, "loser": None}], "atp"),
    (None, "2026 Somewhere", [SITE + "/cgi-bin/wseason.cgi?y=2026"], [], [], "wta"),
    (None, "2026 Somewhere", [], [], [], None),
])
def test_forecast_tour(slug, name, links, forecast, results, tour):
    assert P._forecast_tour(slug, name, links, forecast, results) == tour


def test_forecast_not_found():
    assert P.parse_forecast(fixture("static_not_found.html"), "nope") is None
