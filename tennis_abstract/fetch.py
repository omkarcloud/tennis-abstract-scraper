"""Tennis Abstract transport: plain curl_cffi with browser-impersonated TLS.
No browser, no cookies, no token. The site is server-rendered HTML plus a
few static script files, behind Cloudflare, which lets a chrome TLS
handshake through without a challenge.

Egress (config.TENNIS_ABSTRACT_EXIT, notes/config/tennis_abstract.md): the
server's own address. Two kinds of page:

  * STATIC, not rate-limited (80 of 80 at 2-3 requests a second, 2026-12-05):
    /cgi-bin/search.cgi (the search box's JSON), /reports/<name>.html,
    /jsmatches/<Name>.js (a woman's match rows), /charting/ (the charted
    match list, each match page, each player's charting page), /current/
    (tournament forecasts), the home page and /navbar.js.

  * RATE-LIMITED: every other /cgi-bin/ page (player, player-classic,
    player-more, tourney, season and their women's twins). Cloudflare
    allows 3 requests per 10 seconds per address; the 4th answers HTTP 429
    (its "Error 1015" page, retry-after: 10) and the address is refused for
    10-13 seconds. Cached copies (cf-cache-status: HIT) count too.
    So these pages leave the own address one per
    config.TENNIS_ABSTRACT_CGI_SPACING_S; a call that would wait longer than
    config.TENNIS_ABSTRACT_CGI_MAX_WAIT_S for its turn, and every call after
    a 429, rides a fresh exit of config.TENNIS_ABSTRACT_OVERFLOW_EXIT (each
    exit has its own allowance; the session is closed after the one call).

Never sent: /cgi-bin/player-classic.cgi with `f=` or `q=` (the site's own
filter links). Cloudflare answers them with a challenge on every exit
(HTTP 403 "Just a moment...", 2026-12-05); the filters are applied here on
the rows instead (api.py). /jsmatches/ is never read for a man: his file is
years old or missing, his rows are inline in player-classic.cgi.

Not-found answers: a /cgi-bin/ page answers HTTP 404 with a line of text
("No player found."), a static path HTTP 404 with a small HTML page, the
search an empty list. player-more.cgi answers HTTP 200 without its table
for an unknown table or the other tour's player (parsers return None).

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  TennisAbstractUpstreamError  transport failure / 5xx           - retryable
  TennisAbstractBlocked        403 / 429 / challenge page         - retryable
  TennisAbstractBadRequest     upstream 400                       - never retried
  TennisAbstractNotFound       404 / unknown player, event, page  - never retried
"""
import codecs
import os
import sys
import threading
import time
from urllib.parse import quote

# Allow direct execution (python tennis_abstract/fetch.py): flat imports
# resolve like under the server. Idempotent when imported normally.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import responses, retry, sessions
from scraper_utils.pages import is_challenged as _is_challenged
from tennis_abstract.refs import SITE

IMPERSONATE = "chrome"
PAGE_TIMEOUT = 30      # a long career's match page is ~650 KB
OVERFLOW_TIMEOUT = 15  # one try on a fresh overflow exit: a real answer took 0.9 s (median of 30 exits) and
                       # 4 s for the 650 KB page, 2026-12-05; an exit slower than this is left for the next try
INDEX_TIMEOUT = 45     # the charted match list is 2.8 MB
SEARCH_TIMEOUT = 15

# One dict per kind of call, as Chrome sends them (the session adds the
# user-agent, the client hints, accept-encoding and its exit's language).
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,"
               "image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
SEARCH_HEADERS = {
    "accept": "*/*",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
SCRIPT_HEADERS = {
    "accept": "*/*",
    "referer": SITE + "/",
    "sec-fetch-dest": "script",
    "sec-fetch-mode": "no-cors",
    "sec-fetch-site": "same-origin",
}


class TennisAbstractUpstreamError(UpstreamError):
    """Transport failure or 5xx - retryable."""


class TennisAbstractBlocked(TennisAbstractUpstreamError, Blocked):
    """403 / 429 or a challenge page where the page was expected - retryable."""


class TennisAbstractBadRequest(BadRequest):
    """Upstream 400 - never retried."""


class TennisAbstractNotFound(NotFound):
    """Player / tournament / report / match does not exist - never retried."""


# A few old pages hold a stray Latin-1 byte (a non-breaking space inside
# "'s Hertogenbosch" on /charting/): read it as that character instead of
# losing the page.
def _latin1_fallback(error):
    return error.object[error.start:error.end].decode("latin-1"), error.end


codecs.register_error("tennis_abstract_latin1", _latin1_fallback)


def _text(resp):
    return resp.content.decode("utf-8", errors="tennis_abstract_latin1")


# ---- sessions ---------------------------------------------------------------------

# One session per cheroot worker thread: a curl handle must not be shared
# across threads; the GETs are stateless, so a thread-lifetime session with
# keep-alive is enough.
_local = threading.local()


def _session():
    return sessions.thread_session(_local, lambda: egress.exit_session(
        config.TENNIS_ABSTRACT_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so a poisoned connection (or exit) dies."""
    sessions.drop(_local)


def _retrying(fn):
    """Run fn() under the shared retry policy (TennisAbstractUpstreamError
    only; NotFound / BadRequest surface at once)."""
    return retry.run(fn, config, TennisAbstractUpstreamError, lambda e: _drop_session())


def _classify(resp, label):
    """Map an HTTP response to the error taxonomy; return the body text."""
    return responses.classify(resp, label, TennisAbstractNotFound, TennisAbstractBadRequest,
                              TennisAbstractBlocked, TennisAbstractUpstreamError)


def _read(sess, url, headers, timeout, label):
    """One GET -> the page text, or the site's error."""
    try:
        resp = sess.get(url, headers=headers, timeout=timeout)
    except Exception as e:
        raise TennisAbstractUpstreamError(f"request failed: {type(e).__name__}: {e}")
    if resp.status_code != 404 and _is_challenged(
            resp.status_code, resp.headers, resp.content[:4000].decode("latin-1")):
        raise TennisAbstractBlocked(f"challenge page for {label}")
    _classify(resp, label)
    return _text(resp)


def _get(path, label, headers=PAGE_HEADERS, timeout=PAGE_TIMEOUT):
    """A page that is not rate-limited, on the thread's session."""
    return _retrying(lambda: _read(_session(), SITE + path, headers, timeout, label))


# ---- the rate-limited /cgi-bin/ pages ------------------------------------------------

class Lane:
    """Turns on the server's own address for the rate-limited pages: one
    request per `spacing` seconds, handed out in order."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._next = 0.0

    def reserve(self, spacing, max_wait=None):
        """Seconds to sleep before this caller's request may leave, with the
        turn booked; None when that wait would be longer than `max_wait`
        (nothing is booked: the caller takes another exit)."""
        with self._lock:
            now = self._clock()
            wait = max(0.0, self._next - now)
            if max_wait is not None and wait > max_wait:
                return None
            self._next = max(now, self._next) + spacing
            return wait

    def rest(self, seconds):
        """The address was refused: no turn for `seconds` from now."""
        with self._lock:
            self._next = max(self._next, self._clock() + seconds)


_lane = Lane()


def _is_own_address(exit_name):
    return exit_name in (None, "direct")


def _fresh_exit(exit_name):
    """A new session on a pool or the gateway exit; an exit that cannot be
    handed out is a retryable failure, like one that does not answer."""
    try:
        return egress.exit_session(exit_name, impersonate=IMPERSONATE)
    except Exception as e:
        raise TennisAbstractUpstreamError(f"no {exit_name} exit: {type(e).__name__}: {e}")


def _cgi_session(refused):
    """(session, is it a throwaway, seconds to wait first) for one
    rate-limited request. `refused` = an earlier attempt of this call met a
    429, so this one goes straight to the overflow exit."""
    main, overflow = config.TENNIS_ABSTRACT_EXIT, config.TENNIS_ABSTRACT_OVERFLOW_EXIT
    if not _is_own_address(main):
        # A pool or the gateway exit: a fresh exit per call, each with its own allowance.
        return _fresh_exit(main), True, 0.0
    if _is_own_address(overflow):
        # No overflow (None), or one that is the own address again ("direct"): every call takes its turn.
        return _session(), False, _lane.reserve(config.TENNIS_ABSTRACT_CGI_SPACING_S)
    wait = None if refused else _lane.reserve(config.TENNIS_ABSTRACT_CGI_SPACING_S,
                                              config.TENNIS_ABSTRACT_CGI_MAX_WAIT_S)
    if wait is None:
        return _fresh_exit(overflow), True, 0.0
    return _session(), False, wait


def _get_cgi(path, label):
    """A rate-limited /cgi-bin/ page: the own address when its turn is near,
    else (and after any 429) a fresh overflow exit."""
    state = {"refused": False}

    def once():
        sess, throwaway, wait = _cgi_session(state["refused"])
        try:
            if wait:
                time.sleep(wait)
            return _read(sess, SITE + path, PAGE_HEADERS, OVERFLOW_TIMEOUT if throwaway else PAGE_TIMEOUT, label)
        except TennisAbstractBlocked:
            if not throwaway:
                _lane.rest(config.TENNIS_ABSTRACT_CGI_REST_S)
            state["refused"] = True
            raise
        finally:
            if throwaway:
                sessions.close_quietly(sess)
    return _retrying(once)


def _q(value):
    """A value inside a query string, as the site's own links write it
    (the "/" of "207989/Carlos-Alcaraz" stays)."""
    return quote(value, safe="/()'")


# ---- search ---------------------------------------------------------------------------

def fetch_search(query, tour_letter=None):
    """GET /cgi-bin/search.cgi -> the raw JSON list (up to 10 players,
    [] when nobody matches). `tour_letter` is "M", "W" or None for both."""
    path = f"/cgi-bin/search.cgi?q={quote(query, safe='')}"
    if tour_letter:
        path += f"&t={tour_letter}"

    def once():
        try:
            resp = _session().get(SITE + path, headers=SEARCH_HEADERS, timeout=SEARCH_TIMEOUT)
        except Exception as e:
            raise TennisAbstractUpstreamError(f"request failed: {type(e).__name__}: {e}")
        text = _classify(resp, "search")
        try:
            payload = resp.json()
        except Exception:
            raise TennisAbstractBlocked(f"non-JSON search response: {text[:120]}")
        if not isinstance(payload, list):
            raise TennisAbstractUpstreamError(f"unexpected search payload: {text[:120]}")
        return payload
    return _retrying(once)


# ---- players ---------------------------------------------------------------------------

def fetch_player(ref, women=False):
    """The player page. player.cgi serves men and women by name, but by number
    only men: a woman's "200033/SerenaWilliams" is "No player found." there,
    and her page is wplayer.cgi's (`women=True`)."""
    page = "wplayer.cgi" if women else "player.cgi"
    return _get_cgi(f"/cgi-bin/{page}?p={_q(ref)}", f"player {ref}")


def fetch_player_classic(ref):
    """The classic results page: a man's every match inline, a woman's
    profile and the name of her match file."""
    return _get_cgi(f"/cgi-bin/player-classic.cgi?p={_q(ref)}", f"player {ref}")


def fetch_player_more(ref, table, tour):
    """One full per-match stat table of a player ("207989/CarlosAlcaraz")."""
    page = "wplayer-more.cgi" if tour == "wta" else "player-more.cgi"
    return _get_cgi(f"/cgi-bin/{page}?p={_q(ref)}&table={table}", f"player {ref}")


def fetch_match_file(name_param, career=False):
    """/jsmatches/<Name>.js (a woman's recent rows and profile) or
    <Name>Career.js (her older rows). None when the site has no such file."""
    name = quote(name_param, safe="'") + ("Career" if career else "")
    try:
        return _get(f"/jsmatches/{name}.js", f"match file of {name_param}", SCRIPT_HEADERS)
    except TennisAbstractNotFound:
        return None


def fetch_charting_player(name_param):
    """/charting/<Name>.html: a player's Match Charting Project page (404
    for a player with fewer than two charted matches)."""
    return _get(f"/charting/{quote(name_param, safe=chr(39))}.html", f"charting page of {name_param}")


# ---- reports ---------------------------------------------------------------------------

def fetch_report(slug):
    return _get(f"/reports/{slug}.html", f"report {slug}")


def fetch_home():
    return _get("/", "home page")


def fetch_navbar():
    return _get("/navbar.js", "site menu", SCRIPT_HEADERS)


# ---- tournaments -----------------------------------------------------------------------

def fetch_season(tour, year):
    page = "wseason.cgi" if tour == "wta" else "season.cgi"
    return _get_cgi(f"/cgi-bin/{page}?y={year}", f"{tour.upper()} season {year}")


def fetch_tournament(ref, tour):
    page = "wtourney.cgi" if tour == "wta" else "tourney.cgi"
    return _get_cgi(f"/cgi-bin/{page}?t={_q(ref)}", f"tournament {ref}")


def fetch_forecast(slug):
    return _get(f"/current/{quote(slug, safe='()')}.html", f"tournament forecast {slug}")


# ---- charted matches -------------------------------------------------------------------

def fetch_charting_index():
    return _get("/charting/", "charted match list", timeout=INDEX_TIMEOUT)


def fetch_charted_match(match_id):
    return _get(f"/charting/{quote(match_id, safe='()')}.html", f"charted match {match_id}")
