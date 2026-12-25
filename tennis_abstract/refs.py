"""Reference resolvers and link builders for /tennis-abstract/*.

ONE param per input: each accepts the site's own id OR any link of the page.
Resolvers raise ValueError with a message for the caller (RefField turns it
into a 400).

  player       `CarlosAlcaraz` (the name as the site writes it in its links:
               every word capitalised, no spaces; "Carlos Alcaraz" is joined
               for the caller), `207989/CarlosAlcaraz` (players/search gives
               it; the site needs it where two players share a name), the
               bare number `207989`, or a link of the player's page.
               Lower-case names are unknown to the site.
  tournament   `2026-0352` (year-event), with or without the name the site
               adds (`2026-0352/Paris-Masters`), the site's short form
               (`2026Paris`), or a link of the results page. A women's link
               (wtourney.cgi) resolves to "wta:<id>" so the tour travels with
               the reference.
  report       the page name under /reports/ (`atp_elo_ratings`) or its link.
  forecast     the page name under /current/ (`2026WTAAngers125`) or its link.
  match        a charted match: `20250126-M-Australian_Open-F-Jannik_Sinner-
               Alexander_Zverev` or its /charting/ link.
"""
import re
from urllib.parse import parse_qs, quote, unquote, urlparse

SITE = "https://www.tennisabstract.com"

TOURS = ("atp", "wta")
TOUR_OF_LETTER = {"M": "atp", "W": "wta"}
LETTER_OF_TOUR = {"atp": "M", "wta": "W"}

_PLAYER_PAGES = ("player.cgi", "wplayer.cgi", "player-classic.cgi", "wplayer-classic.cgi",
                 "player-more.cgi", "wplayer-more.cgi")
_TOURNEY_PAGES = ("tourney.cgi", "wtourney.cgi")

# A name as the site writes it in links: letters (accents too), digits,
# apostrophes, dots and hyphens, no spaces.
_NAME_RE = re.compile(r"^[^\W_][\w'.\-]{1,79}$", re.UNICODE)
_ID_NAME_RE = re.compile(r"^(\d{1,7})(?:/([\w'.\-]{0,80}))?$", re.UNICODE)
# "+" in the name: the site's own links of ITF events read ".../2026-M25%2BH-Tauste" (2026-12-05).
_TOURNEY_RE = re.compile(r"^(?:W_)?\d{4}[\w'.()\-]{1,80}(?:/[\w'.()&,+\-]{0,120})?$", re.UNICODE)
_REPORT_RE = re.compile(r"^[A-Za-z0-9_\-]{2,80}$")
_CURRENT_RE = re.compile(r"^\d{4}[\w'.()&,\-]{1,100}$", re.UNICODE)
# A space is allowed: the site names one page "...-US_Open-R64 -Emma_Raducanu-Janice_Tjen" (2026-12-05).
_MATCH_RE = re.compile(r"^\d{8}-[MW]-(?:[^/\s?#]| ){3,200}$")
_WOMEN_TOURNEY_RE = re.compile(r"^(?:W_|\d{4}-W-)")
_MEN_TOURNEY_RE = re.compile(r"^\d{4}-M-")


def _is_link(value):
    return value.startswith(("http://", "https://", "//")) or value.lower().startswith(
        ("www.tennisabstract.com/", "tennisabstract.com/"))


def _parsed(value):
    """A pasted link -> its parsed form; ValueError for another site."""
    if value.startswith("//"):
        value = "https:" + value
    elif not value.startswith(("http://", "https://")):
        value = "https://" + value
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if host != "tennisabstract.com" and not host.endswith(".tennisabstract.com"):
        raise ValueError("Must be a tennisabstract.com link.")
    return parsed


def _query_value(parsed, name):
    """One query value of a link, as written (the site's ids hold '/')."""
    values = parse_qs(parsed.query, keep_blank_values=True).get(name)
    return values[0].strip() if values else ""


def _page_name(parsed):
    return parsed.path.rsplit("/", 1)[-1]


# ---- players ---------------------------------------------------------------------

def resolve_player(value):
    """A player's name id, number id or page link -> the site's `p` value
    ("CarlosAlcaraz", "207989/CarlosAlcaraz", "207989/")."""
    value = (value or "").strip()
    if _is_link(value):
        parsed = _parsed(value)
        page = _page_name(parsed)
        if page in _PLAYER_PAGES:
            value = _query_value(parsed, "p")
            if not value:
                raise ValueError("The player link has no p= value.")
        elif parsed.path.startswith("/charting/") and page.endswith(".html") \
                and not _MATCH_RE.match(page[:-5]) and page not in ("meta.html", "index.html"):
            value = unquote(page[:-5])
        else:
            raise ValueError("Must be a tennisabstract.com player link "
                             f"({SITE}/cgi-bin/player.cgi?p=CarlosAlcaraz).")
    match = _ID_NAME_RE.match(value)
    if match:
        return f"{match.group(1)}/{match.group(2) or ''}"
    joined = "".join(value.split())
    if _NAME_RE.match(joined) and not joined.isdigit():
        return joined
    raise ValueError("Must be a player id as the site writes it (CarlosAlcaraz or "
                     "207989/CarlosAlcaraz; /tennis-abstract/players/search finds it) or a "
                     "tennisabstract.com player link.")


def player_number(ref):
    """The number of a "207989/Carlos-Alcaraz" reference, else None."""
    match = _ID_NAME_RE.match(ref or "")
    return match.group(1) if match else None


def player_name_param(ref):
    """The name part of a reference with hyphens taken out ("CarlosAlcaraz"),
    None when the reference carries no usable name ("207989/", "207989/x")."""
    match = _ID_NAME_RE.match(ref or "")
    name = match.group(2) if match else ref
    name = (name or "").replace("-", "")
    return name if len(name) > 2 else None


def spaced_name(name_param):
    """"CarlosAlcaraz" / "Carlos-Alcaraz" -> "Carlos Alcaraz": the words a
    search for the player uses."""
    text = re.sub(r"[-_]+", " ", name_param or "")
    text = re.sub(r"(?<=[^\W\d_])(?=[A-Z])", " ", text)
    return " ".join(text.split())


def player_link(ref, tour="atp"):
    page = "wplayer.cgi" if tour == "wta" else "player.cgi"
    return f"{SITE}/cgi-bin/{page}?p={quote(ref, safe='/')}"


def player_ref_of_link(link):
    """The `p` value of a player link found on a page, else None."""
    if not link or ".cgi" not in link:
        return None
    parsed = urlparse(link)
    if _page_name(parsed) not in _PLAYER_PAGES:
        return None
    return _query_value(parsed, "p") or None


def tour_of_link(link):
    """"wta" for a women's page link (wplayer.cgi, wtourney.cgi ...), "atp"
    for a men's one, None for anything else."""
    page = _page_name(urlparse(link or ""))
    if not page.endswith(".cgi"):
        return None
    return "wta" if page.startswith("w") else "atp"


# ---- tournaments -----------------------------------------------------------------

def resolve_tournament(value):
    """A tournament id or results link -> the site's `t` value; a women's
    link gives "wta:<t>" and a men's link "atp:<t>"."""
    value = (value or "").strip()
    prefix = ""
    if _is_link(value):
        parsed = _parsed(value)
        page = _page_name(parsed)
        if page not in _TOURNEY_PAGES:
            raise ValueError("Must be a tennisabstract.com tournament results link "
                             f"({SITE}/cgi-bin/tourney.cgi?t=2026-0352/Paris-Masters).")
        value = _query_value(parsed, "t")
        prefix = "wta:" if page == "wtourney.cgi" else "atp:"
    if not _TOURNEY_RE.match(value):
        raise ValueError("Must be a tournament id (2026-0352 or 2026-0352/Paris-Masters; "
                         "/tennis-abstract/tournaments/list gives it) or a tennisabstract.com "
                         "tournament results link.")
    if re.match(r"^\d{4}-[^/]+$", value):
        value += "/x"      # the site answers 404 for the bare id; any name after it works
    return prefix + value


def split_tournament(ref, tour=None):
    """(t value, tours to try in order): the tour the caller named, else the
    one the link or the id itself says, else men first."""
    marked = None
    if ref.startswith(("atp:", "wta:")):
        marked, ref = ref[:3], ref[4:]
    if tour:
        return ref, (tour,)
    if marked:
        return ref, (marked,)
    if _WOMEN_TOURNEY_RE.match(ref):
        return ref, ("wta",)
    if _MEN_TOURNEY_RE.match(ref):
        return ref, ("atp",)
    return ref, TOURS


def tournament_link(ref, tour="atp"):
    page = "wtourney.cgi" if tour == "wta" else "tourney.cgi"
    return f"{SITE}/cgi-bin/{page}?t={quote(ref, safe='/()')}"


def tournament_id_of_link(link):
    """"2026-0352" from a tournament link found on a page (the year-event
    part of its `t` value), the whole value when it has another shape."""
    parsed = urlparse(link or "")
    if _page_name(parsed) not in _TOURNEY_PAGES:
        return None
    value = _query_value(parsed, "t")
    return value.split("/", 1)[0] or None


def season_link(tour, year):
    page = "wseason.cgi" if tour == "wta" else "season.cgi"
    return f"{SITE}/cgi-bin/{page}?y={year}"


# ---- reports, forecasts, charted matches -------------------------------------------

def _static_ref(value, folder, pattern, what, example):
    value = (value or "").strip()
    if _is_link(value):
        parsed = _parsed(value)
        if not parsed.path.startswith(f"/{folder}/") or not parsed.path.endswith(".html"):
            raise ValueError(f"Must be a tennisabstract.com {what} link ({SITE}/{folder}/{example}.html).")
        value = unquote(parsed.path[len(folder) + 2:-5])
    elif value.endswith(".html"):
        value = value[:-5]
    if not pattern.match(value):
        raise ValueError(f"Must be a {what} id ({example}) or its tennisabstract.com link.")
    return value


def resolve_report(value):
    return _static_ref(value, "reports", _REPORT_RE, "report", "atp_elo_ratings")


def resolve_forecast(value):
    return _static_ref(value, "current", _CURRENT_RE, "tournament forecast", "2026WTAAngers125")


def resolve_match(value):
    return _static_ref(value, "charting", _MATCH_RE, "charted match",
                       "20250126-M-Australian_Open-F-Jannik_Sinner-Alexander_Zverev")


def report_link(slug):
    return f"{SITE}/reports/{slug}.html"


def elo_link(tour):
    """The Elo ratings of a tour (a /cgi-bin/ page since 2026-12-23)."""
    return f"{SITE}/cgi-bin/elo-ratings.cgi?t={tour}&v=elo"


def forecast_link(slug):
    return f"{SITE}/current/{quote(slug, safe='()')}.html"


def match_link(match_id):
    return f"{SITE}/charting/{quote(match_id, safe='()')}.html"


def charting_player_link(name_param):
    return f"{SITE}/charting/{quote(name_param)}.html"


def absolute(link, base=SITE + "/"):
    """A link found on a page as an absolute https link on the www host."""
    if not link:
        return None
    link = link.strip()
    if link.startswith("//"):
        link = "https:" + link
    elif link.startswith("/"):
        link = SITE + link
    elif not link.startswith(("http://", "https://")):
        link = base.rsplit("/", 1)[0] + "/" + link
    link = re.sub(r"^http://", "https://", link)
    return re.sub(r"^https://tennisabstract\.com", SITE, link)
