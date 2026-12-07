"""Marshmallow request schemas for every /tennis-abstract/* route.

ONE param per input (never a sibling `url` / `id` pair):

    player       the site's player id (`CarlosAlcaraz`, `207989/CarlosAlcaraz`
                 as /players/search gives it, or the bare number) OR any
                 tennisabstract.com link of the player
    tournament   a tournament id (`2026-0352`, as /tournaments/list gives
                 it) OR a results link; on /tournaments/forecast the page
                 name (`2026WTAAngers125`, as /tournaments/current gives it)
                 OR the forecast link
    report       a report's page name (`atp_elo_ratings`) OR its link
    match        a charted match id OR its /charting/ link

The match filters of /players/matches are applied by this API on the
player's full list: the site's own filter links answer a challenge to every
client (tennis_abstract/fetch.py). An unknown filter value is a 400.
"""
import re
from datetime import date

from marshmallow import ValidationError, missing, pre_load, validate, validates_schema

from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, DateField, PageField, PositiveInt, QueryField,
                           RefField, StrippedString)
from scraper_utils.schema import max_length
from tennis_abstract import refs
from tennis_abstract.parsers import STAT_TABLES

PAGE_SIZE = 100            # rows a page of every long list (cut by this API; the site prints them whole)
MAX_PAGE = 1000            # the charted match list is the longest: 18,700 rows, 187 pages
FIRST_SEASON = 1877        # the first Wimbledon; the site answers 404 for a year it has no page for

SURFACES = {"hard": "Hard", "clay": "Clay", "grass": "Grass", "carpet": "Carpet", "wood": "Wood",
            "canvas": "Canvas"}
ROUNDS = ("F", "SF", "QF", "R16", "R32", "R64", "R128", "RR", "BR", "Q1", "Q2", "Q3", "Q4", "ER")
RESULTS = {"win": "W", "w": "W", "loss": "L", "l": "L"}
# The level codes the site keeps on match rows (seen 2026-12-05 on 5,300 rows of
# both tours): men G M A F D C S O Q QS E J, women G PM P I W F D O T1-T5, and
# an ITF event's prize money in thousands (15, 25, 60, "35+H").
LEVELS = ("G", "M", "A", "F", "D", "C", "S", "O", "Q", "QS", "E", "J", "PM", "P", "I", "W",
          "T1", "T2", "T3", "T4", "T5")
_PRIZE_LEVEL_RE = re.compile(r"^\d{2,3}(\+H)?$", re.I)


class PlayerRefField(RefField):
    resolver = staticmethod(refs.resolve_player)


class TournamentRefField(RefField):
    resolver = staticmethod(refs.resolve_tournament)


class ForecastRefField(RefField):
    resolver = staticmethod(refs.resolve_forecast)


class ReportRefField(RefField):
    resolver = staticmethod(refs.resolve_report)


class MatchRefField(RefField):
    resolver = staticmethod(refs.resolve_match)


class LevelField(StrippedString):
    """A tournament level as the site codes it on match rows."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        code = value.upper().replace(" ", "+")     # "35+H" typed into a query string arrives as "35 H"
        if code in LEVELS or _PRIZE_LEVEL_RE.match(code):
            return code
        raise ValidationError(f"Must be one of: {', '.join(LEVELS)}, or an ITF prize level (15, 25, 60 ...).")


class PlayerTextField(StrippedString):
    """A player's name, or part of it; a player id or link gives its name."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        if value.startswith(("http://", "https://", "//")) or re.match(r"^\d+/", value):
            try:
                reference = refs.resolve_player(value)
            except ValueError as e:
                raise ValidationError(str(e))
            value = refs.player_name_param(reference) or ""
        if len(re.sub(r"[\W_]+", "", value)) < 2:
            raise ValidationError("Must be at least 2 letters of a player's name.")
        return value


def _tour(default="atp", description="atp or wta"):
    return ChoiceField(list(refs.TOURS), load_default=default, metadata={"description": description})


_PLAYER = {"description": "player id (CarlosAlcaraz or 207989/CarlosAlcaraz) or a tennisabstract.com player link"}


class BaseSchema(_SharedBaseSchema):
    """The base of every /tennis-abstract/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`page=`, `sort=`: a form or an
        automation that sends every field) is the absent param. Left in, it
        lost its default, a number or a flag was refused as not valid, and a
        text with a length check was a 500 (the check got None). A required
        param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class PlayersSearchSchema(BaseSchema):
    query = QueryField(max_length=80, validate=validate.Length(min=2, max=80),
                       metadata={"description": "player name, 2 letters or more"})
    tour = ChoiceField(list(refs.TOURS), metadata={"description": "atp or wta; both when left out"})


class PlayerSchema(BaseSchema):
    player = PlayerRefField(metadata=_PLAYER)


class PlayerMatchesSchema(BaseSchema):
    player = PlayerRefField(metadata=_PLAYER)
    surface = ChoiceField(SURFACES, metadata={"description": "hard, clay, grass, carpet, wood or canvas"})
    level = LevelField(load_default=None, metadata={
        "description": "tournament level code: G (Grand Slam), M (Masters), A (tour), C (Challenger), "
                       "S (Futures), D (Davis / BJK Cup), PM, P, I (women's tour) ..."})
    round = ChoiceField({r: r for r in ROUNDS}, metadata={"description": "F, SF, QF, R16, R32, R64, R128, RR, Q1 ..."})
    result = ChoiceField(RESULTS, metadata={"description": "win or loss"})
    opponent = StrippedString(load_default=None, validate=max_length(80),
                              metadata={"description": "opponent's name or part of it"})
    from_date = DateField(metadata={"description": "tournaments that began on or after this day (YYYY-MM-DD)"})
    to_date = DateField(metadata={"description": "tournaments that began on or before this day (YYYY-MM-DD)"})
    page = PageField(max_page=MAX_PAGE, metadata={"description": f"page number, {PAGE_SIZE} matches a page"})

    @validates_schema
    def _dates_in_order(self, data, **kwargs):
        if data.get("from_date") and data.get("to_date") and data["from_date"] > data["to_date"]:
            raise ValidationError("from_date must not be after to_date.", "from_date")


class PlayerMatchStatsSchema(BaseSchema):
    player = PlayerRefField(metadata=_PLAYER)
    table = ChoiceField(list(STAT_TABLES), required=True, load_default=missing, metadata={
        "description": "which per-match table: " + ", ".join(STAT_TABLES)})


class RankingsSchema(BaseSchema):
    tour = _tour()
    page = PageField(max_page=MAX_PAGE, metadata={"description": f"page number, {PAGE_SIZE} players a page"})


class EmptySchema(BaseSchema):
    pass


class ReportSchema(BaseSchema):
    report = ReportRefField(metadata={
        "description": "report id (atp_elo_ratings, as /tennis-abstract/reports/list gives it) or its link"})


class TournamentsListSchema(BaseSchema):
    tour = _tour()
    year = PositiveInt(metadata={"description": "season, 4 digits; the current one when left out"})

    @validates_schema
    def _year_in_range(self, data, **kwargs):
        year = data.get("year")
        if year is not None and not FIRST_SEASON <= year <= date.today().year + 1:
            raise ValidationError(f"Must be a year from {FIRST_SEASON} on.", "year")


class TournamentResultsSchema(BaseSchema):
    tournament = TournamentRefField(metadata={
        "description": "tournament id (2026-0352, as /tennis-abstract/tournaments/list gives it) or a "
                       "tennisabstract.com results link"})
    tour = ChoiceField(list(refs.TOURS), metadata={
        "description": "atp or wta; needed for a women's id given without a link (the men's page is tried first)"})


class TournamentForecastSchema(BaseSchema):
    tournament = ForecastRefField(metadata={
        "description": "forecast id (2026WTAAngers125, as /tennis-abstract/tournaments/current gives it) "
                       "or its tennisabstract.com/current/ link"})


class ChartedMatchesListSchema(BaseSchema):
    player = PlayerTextField(load_default=None, validate=max_length(80), metadata={
        "description": "only matches of this player: a name or part of it, a player id or a player link"})
    tour = ChoiceField(list(refs.TOURS), metadata={"description": "atp or wta; both when left out"})
    year = PositiveInt(metadata={"description": "only matches played in this year"})
    page = PageField(max_page=MAX_PAGE, metadata={"description": f"page number, {PAGE_SIZE} matches a page"})


class ChartedMatchSchema(BaseSchema):
    match = MatchRefField(metadata={
        "description": "charted match id (as /tennis-abstract/charted-matches/list gives it) or its link"})
