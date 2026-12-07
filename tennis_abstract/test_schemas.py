"""Offline tests for the /tennis-abstract/* request schemas.

    python -m pytest tennis_abstract/test_schemas.py -q
"""
import os
import sys
from datetime import date

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tennis_abstract import schemas  # noqa: E402
from tennis_abstract.parsers import STAT_TABLES  # noqa: E402

SITE = "https://www.tennisabstract.com"
MATCH = "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev"

ALL_SCHEMAS = [
    schemas.PlayersSearchSchema, schemas.PlayerSchema, schemas.PlayerMatchesSchema,
    schemas.PlayerMatchStatsSchema, schemas.RankingsSchema, schemas.EmptySchema, schemas.ReportSchema,
    schemas.TournamentsListSchema, schemas.TournamentResultsSchema, schemas.TournamentForecastSchema,
    schemas.ChartedMatchesListSchema, schemas.ChartedMatchSchema,
]


def errors_of(schema, data):
    with pytest.raises(ValidationError) as caught:
        schema().load(data)
    return caught.value.messages


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_every_field_is_described(schema):
    for name, field in schema().fields.items():
        assert field.metadata.get("description"), f"{schema.__name__}.{name}"


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_one_param_per_input(schema):
    names = set(schema().fields)
    assert not names & {"url", "link", "id", "player_id", "player_url", "tournament_id", "match_id"}


# ---- players/search ---------------------------------------------------------------------

def test_search_schema():
    assert schemas.PlayersSearchSchema().load({"query": "  alcaraz "}) == {"query": "alcaraz", "tour": None}
    assert schemas.PlayersSearchSchema().load({"query": "iga", "tour": "WTA"})["tour"] == "wta"


@pytest.mark.parametrize("data,field", [
    ({}, "query"), ({"query": ""}, "query"), ({"query": "a"}, "query"), ({"query": "x" * 81}, "query"),
    ({"query": "alcaraz", "tour": "itf"}, "tour"),
])
def test_search_schema_rejects(data, field):
    assert field in errors_of(schemas.PlayersSearchSchema, data)


# ---- player -------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("CarlosAlcaraz", "CarlosAlcaraz"),
    ("207989/CarlosAlcaraz", "207989/CarlosAlcaraz"),
    ("207989", "207989/"),
    (SITE + "/cgi-bin/player.cgi?p=207989/Carlos-Alcaraz", "207989/Carlos-Alcaraz"),
    (SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek", "IgaSwiatek"),
])
def test_player_schema(value, expected):
    assert schemas.PlayerSchema().load({"player": value}) == {"player": expected}


@pytest.mark.parametrize("value", ["", "a", "https://example.com/cgi-bin/player.cgi?p=CarlosAlcaraz",
                                   SITE + "/reports/atpRankings.html"])
def test_player_schema_rejects(value):
    assert "player" in errors_of(schemas.PlayerSchema, {"player": value})


def test_player_schema_requires_player_and_refuses_siblings():
    assert "player" in errors_of(schemas.PlayerSchema, {})
    assert "player_id" in errors_of(schemas.PlayerSchema, {"player": "CarlosAlcaraz", "player_id": "207989"})


# ---- players/matches ----------------------------------------------------------------------

def test_matches_schema_defaults():
    assert schemas.PlayerMatchesSchema().load({"player": "CarlosAlcaraz"}) == {
        "player": "CarlosAlcaraz", "surface": None, "level": None, "round": None, "result": None,
        "opponent": None, "from_date": None, "to_date": None, "page": 1}


def test_matches_schema_filters():
    loaded = schemas.PlayerMatchesSchema().load({
        "player": "CarlosAlcaraz", "surface": "CLAY", "level": "g", "round": "sf", "result": "win",
        "opponent": " Sinner ", "from_date": "2024-01-01", "to_date": "2024-12-31", "page": "2"})
    assert loaded == {"player": "CarlosAlcaraz", "surface": "Clay", "level": "G", "round": "SF", "result": "W",
                      "opponent": "Sinner", "from_date": "2024-01-01", "to_date": "2024-12-31", "page": 2}


@pytest.mark.parametrize("surface,expected", [("hard", "Hard"), ("clay", "Clay"), ("grass", "Grass"),
                                              ("carpet", "Carpet"), ("wood", "Wood"), ("canvas", "Canvas")])
def test_matches_schema_every_surface(surface, expected):
    assert schemas.PlayerMatchesSchema().load({"player": "RodLaver", "surface": surface})["surface"] == expected


@pytest.mark.parametrize("round_name", schemas.ROUNDS)
def test_matches_schema_every_round(round_name):
    loaded = schemas.PlayerMatchesSchema().load({"player": "RodLaver", "round": round_name.lower()})
    assert loaded["round"] == round_name


@pytest.mark.parametrize("value,expected", [("win", "W"), ("w", "W"), ("loss", "L"), ("L", "L")])
def test_matches_schema_result(value, expected):
    assert schemas.PlayerMatchesSchema().load({"player": "RodLaver", "result": value})["result"] == expected


@pytest.mark.parametrize("value,expected", [("G", "G"), ("m", "M"), ("pm", "PM"), ("t1", "T1"), ("25", "25"),
                                            ("35+h", "35+H"), ("35 h", "35+H"), ("qs", "QS")])
def test_matches_schema_level(value, expected):
    assert schemas.PlayerMatchesSchema().load({"player": "RodLaver", "level": value})["level"] == expected


@pytest.mark.parametrize("data,field", [
    ({"surface": "ice"}, "surface"), ({"level": "ZZ"}, "level"), ({"level": "1"}, "level"),
    ({"round": "R7"}, "round"), ({"result": "draw"}, "result"), ({"opponent": "x" * 81}, "opponent"),
    ({"from_date": "01/02/2024"}, "from_date"), ({"to_date": "2024-13-01"}, "to_date"),
    ({"from_date": "2024-06-01", "to_date": "2024-01-01"}, "from_date"),
    ({"page": "0"}, "page"), ({"page": str(schemas.MAX_PAGE + 1)}, "page"), ({"sort": "date"}, "sort"),
])
def test_matches_schema_rejects(data, field):
    assert field in errors_of(schemas.PlayerMatchesSchema, {"player": "CarlosAlcaraz", **data})


# ---- players/match-stats ------------------------------------------------------------------

@pytest.mark.parametrize("table", STAT_TABLES)
def test_match_stats_schema_every_table(table):
    loaded = schemas.PlayerMatchStatsSchema().load({"player": "207989/CarlosAlcaraz", "table": table.upper()})
    assert loaded == {"player": "207989/CarlosAlcaraz", "table": table}


@pytest.mark.parametrize("data,field", [
    ({"player": "CarlosAlcaraz"}, "table"), ({"player": "CarlosAlcaraz", "table": "aces"}, "table"),
    ({"table": "serve-speed"}, "player"),
])
def test_match_stats_schema_rejects(data, field):
    messages = errors_of(schemas.PlayerMatchStatsSchema, data)
    assert field in messages
    if data.get("table") == "aces":
        assert "serve-speed" in str(messages["table"])           # the message lists the tables


# ---- rankings, reports ---------------------------------------------------------------------

def test_rankings_schema():
    assert schemas.RankingsSchema().load({}) == {"tour": "atp", "page": 1}
    assert schemas.RankingsSchema().load({"tour": "WTA", "page": "3"}) == {"tour": "wta", "page": 3}
    assert "tour" in errors_of(schemas.RankingsSchema, {"tour": "itf"})
    assert "page" in errors_of(schemas.RankingsSchema, {"page": "first"})


def test_empty_schema():
    assert schemas.EmptySchema().load({}) == {}
    assert "tour" in errors_of(schemas.EmptySchema, {"tour": "atp"})


def test_report_schema():
    assert schemas.ReportSchema().load({"report": "atp_elo_ratings"}) == {"report": "atp_elo_ratings"}
    assert schemas.ReportSchema().load({"report": SITE + "/reports/atpRankings.html"}) == {"report": "atpRankings"}
    assert "report" in errors_of(schemas.ReportSchema, {})
    assert "report" in errors_of(schemas.ReportSchema, {"report": "../cgi-bin/player"})
    assert "report" in errors_of(schemas.ReportSchema, {"report": SITE + "/current/2026WTAAngers125.html"})


# ---- tournaments ----------------------------------------------------------------------------

def test_tournaments_list_schema():
    assert schemas.TournamentsListSchema().load({}) == {"tour": "atp", "year": None}
    assert schemas.TournamentsListSchema().load({"tour": "wta", "year": "1980"}) == {"tour": "wta", "year": 1980}
    assert schemas.TournamentsListSchema().load({"year": str(date.today().year)})["year"] == date.today().year


@pytest.mark.parametrize("data,field", [
    ({"year": "1800"}, "year"), ({"year": str(date.today().year + 2)}, "year"), ({"year": "next"}, "year"),
    ({"tour": "challenger"}, "tour"),
])
def test_tournaments_list_schema_rejects(data, field):
    assert field in errors_of(schemas.TournamentsListSchema, data)


def test_tournament_results_schema():
    load = schemas.TournamentResultsSchema().load
    assert load({"tournament": "2026-0352"}) == {"tournament": "2026-0352/x", "tour": None}
    assert load({"tournament": "2026-1075", "tour": "wta"}) == {"tournament": "2026-1075/x", "tour": "wta"}
    assert load({"tournament": SITE + "/cgi-bin/wtourney.cgi?t=W_2026Wuhan"})["tournament"] == "wta:W_2026Wuhan"
    assert load({"tournament": SITE + "/cgi-bin/tourney.cgi?t=2026-0352/Paris-Masters"})["tournament"] == \
        "atp:2026-0352/Paris-Masters"
    # the link /tournaments/list gives for an ITF event with hospitality ("+H" in its name)
    assert load({"tournament": SITE + "/cgi-bin/tourney.cgi?t=2026-M-ITF-ESP-2026-023/2026-M25%2BH-Tauste"})[
        "tournament"] == "atp:2026-M-ITF-ESP-2026-023/2026-M25+H-Tauste"
    assert "tournament" in errors_of(schemas.TournamentResultsSchema, {})
    assert "tournament" in errors_of(schemas.TournamentResultsSchema, {"tournament": "paris"})
    assert "tour" in errors_of(schemas.TournamentResultsSchema, {"tournament": "2026-0352", "tour": "men"})


def test_tournament_forecast_schema():
    load = schemas.TournamentForecastSchema().load
    assert load({"tournament": "2026WTAAngers125"}) == {"tournament": "2026WTAAngers125"}
    assert load({"tournament": SITE + "/current/2026WTAAngers125.html"}) == {"tournament": "2026WTAAngers125"}
    assert "tournament" in errors_of(schemas.TournamentForecastSchema, {"tournament": "Angers"})
    assert "tournament" in errors_of(schemas.TournamentForecastSchema,
                                     {"tournament": SITE + "/cgi-bin/tourney.cgi?t=2026-0352/Paris-Masters"})


# ---- charted matches -------------------------------------------------------------------------

def test_charted_list_schema():
    load = schemas.ChartedMatchesListSchema().load
    assert load({}) == {"player": None, "tour": None, "year": None, "page": 1}
    assert load({"player": "Sinner", "tour": "atp", "year": "2025", "page": "2"}) == {
        "player": "Sinner", "tour": "atp", "year": 2025, "page": 2}
    assert load({"player": "207989/CarlosAlcaraz"})["player"] == "CarlosAlcaraz"
    assert load({"player": SITE + "/cgi-bin/wplayer.cgi?p=IgaSwiatek"})["player"] == "IgaSwiatek"


@pytest.mark.parametrize("data,field", [
    ({"player": "x"}, "player"), ({"player": "https://example.com/x"}, "player"), ({"tour": "itf"}, "tour"),
    ({"year": "twenty"}, "year"), ({"page": "-1"}, "page"),
])
def test_charted_list_schema_rejects(data, field):
    assert field in errors_of(schemas.ChartedMatchesListSchema, data)


def test_charted_match_schema():
    assert schemas.ChartedMatchSchema().load({"match": MATCH}) == {"match": MATCH}
    assert schemas.ChartedMatchSchema().load({"match": f"{SITE}/charting/{MATCH}.html"}) == {"match": MATCH}
    spaced = "20250827-W-US_Open-R64 -Emma_Raducanu-Janice_Tjen"          # as the charted match list gives it
    assert schemas.ChartedMatchSchema().load({"match": spaced}) == {"match": spaced}
    assert schemas.ChartedMatchSchema().load(
        {"match": f"{SITE}/charting/20250827-W-US_Open-R64%20-Emma_Raducanu-Janice_Tjen.html"}) == {"match": spaced}
    assert "match" in errors_of(schemas.ChartedMatchSchema, {})
    assert "match" in errors_of(schemas.ChartedMatchSchema, {"match": "sinner-zverev"})
    assert "match" in errors_of(schemas.ChartedMatchSchema, {"match": SITE + "/charting/CarlosAlcaraz.html"})


# ---- empty params (a form or an automation that sends every field) -------------------

from marshmallow import Schema as _Schema  # noqa: E402
from schema_fields import load_query as _load_query  # noqa: E402

_REQUIRED = {"match": "20250827-W-US_Open-R64-Emma_Raducanu-Janice_Tjen",
             "player": "CarlosAlcaraz",
             "table": "serve-speed",
             "query": "alcaraz",
             "report": "atp_elo_ratings",
             "tournament": "2026-0352"}
# what a schema needs besides the values above before it loads at all
_ALSO = {}
_EVERY_SCHEMA = [value for value in vars(schemas).values()
                 if isinstance(value, type) and issubclass(value, _Schema) and value.__module__ == schemas.__name__
                 and value is not schemas.BaseSchema and not value.__name__.startswith("_")]


@pytest.mark.parametrize("schema", _EVERY_SCHEMA, ids=lambda s: s.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema):
    # `page=` was refused as not a valid integer, `sort=` lost its default, a text with a length check was a 500
    fields = {field.data_key or name: field for name, field in schema().fields.items()}
    also = _ALSO.get(schema.__name__, {})
    base = {**{key: _REQUIRED[key] for key, field in fields.items() if field.required}, **also}
    expected, error = _load_query(schema, base)
    assert error is None, error
    for key, field in fields.items():
        for empty in ("", "  "):
            data, error = _load_query(schema, dict(base, **{key: empty}))
            if field.required:
                assert data is None and key in error["errors"], key
            elif key not in also:
                assert error is None and data == expected, key
    everything = {key: "" for key in fields if key not in base}
    assert _load_query(schema, dict(base, **everything)) == (expected, None)
