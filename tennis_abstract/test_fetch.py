"""Offline tests for the Tennis Abstract transport: the turn-taking of the
rate-limited pages, which exit a call rides, and how the site's refusals
and not-found answers are told apart.

    python -m pytest tennis_abstract/test_fetch.py -q

No network: the sessions are fakes that answer from tennis_abstract/fixtures/.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from tennis_abstract import fetch  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def raw(name):
    with open(os.path.join(FX, name), "rb") as f:
        return f.read()


class Answer:
    def __init__(self, status_code, content=b"", headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}
        self.text = content.decode("utf-8", errors="replace")

    def json(self):
        import json
        return json.loads(self.text)


class FakeSession:
    """Answers each GET with the next of `answers` (the last one repeats)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []
        self.closed = False

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def close(self):
        self.closed = True


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def quiet(monkeypatch):
    """No sleeping, no backoff, a fresh lane, the production knobs."""
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0, raising=False)
    monkeypatch.setattr(config, "TENNIS_ABSTRACT_EXIT", "direct")
    monkeypatch.setattr(config, "TENNIS_ABSTRACT_OVERFLOW_EXIT", "datacenter:isp")
    monkeypatch.setattr(fetch, "_lane", fetch.Lane())
    monkeypatch.setattr(fetch, "_drop_session", lambda: None)
    return monkeypatch


# ---- headers -------------------------------------------------------------------------

@pytest.mark.parametrize("headers", [fetch.PAGE_HEADERS, fetch.SEARCH_HEADERS, fetch.SCRIPT_HEADERS])
def test_header_dicts_leave_the_sessions_own_headers_alone(headers):
    names = {name.lower() for name in headers}
    assert not names & {"accept-language", "user-agent", "accept-encoding", "cookie",
                        "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform"}
    assert headers["accept"]


# ---- the lane -------------------------------------------------------------------------

def test_lane_hands_out_turns_in_order():
    clock = Clock()
    lane = fetch.Lane(clock)
    assert lane.reserve(4.0) == 0.0
    assert lane.reserve(4.0) == 4.0
    assert lane.reserve(4.0) == 8.0
    clock.now += 12.0
    assert lane.reserve(4.0) == 0.0                # the three turns have passed


def test_lane_refuses_a_long_wait_without_booking_it():
    clock = Clock()
    lane = fetch.Lane(clock)
    assert lane.reserve(4.0, max_wait=2.0) == 0.0
    assert lane.reserve(4.0, max_wait=2.0) is None          # 4 s away: the caller takes another exit
    assert lane.reserve(4.0, max_wait=2.0) is None          # and nothing was booked meanwhile
    clock.now += 2.5
    assert lane.reserve(4.0, max_wait=2.0) == 1.5


def test_lane_rest_after_a_refusal():
    clock = Clock()
    lane = fetch.Lane(clock)
    lane.rest(13.0)
    assert lane.reserve(4.0, max_wait=2.0) is None
    assert lane.reserve(4.0) == 13.0
    clock.now += 20.0
    assert lane.reserve(4.0, max_wait=2.0) == 0.0


# ---- which exit a rate-limited page rides ----------------------------------------------

def test_cgi_page_rides_the_own_address_first(quiet):
    own = FakeSession(Answer(200, b"<html><body>ok</body></html>"))
    quiet.setattr(fetch, "_session", lambda: own)
    quiet.setattr(fetch.egress, "exit_session", lambda *a, **k: pytest.fail("no overflow exit expected"))
    assert "ok" in fetch.fetch_player("CarlosAlcaraz")
    url, headers, _ = own.calls[0]
    assert url == "https://www.tennisabstract.com/cgi-bin/player.cgi?p=CarlosAlcaraz"
    assert headers is fetch.PAGE_HEADERS


def test_cgi_page_overflows_when_its_turn_is_far(quiet):
    own = FakeSession(Answer(200, b"<html><body>own</body></html>"))
    spare = FakeSession(Answer(200, b"<html><body>spare</body></html>"))
    opened = []
    quiet.setattr(fetch, "_session", lambda: own)
    quiet.setattr(fetch.egress, "exit_session", lambda name, **k: opened.append(name) or spare)
    assert "own" in fetch.fetch_tournament("2026-0352/x", "atp")
    assert "spare" in fetch.fetch_season("wta", 2026)                 # 4 s away > the 2 s it may wait
    assert opened == ["datacenter:isp"] and spare.closed
    assert own.calls[0][2] == fetch.PAGE_TIMEOUT and spare.calls[0][2] == fetch.OVERFLOW_TIMEOUT
    assert spare.calls[0][0] == "https://www.tennisabstract.com/cgi-bin/wseason.cgi?y=2026"


def test_rate_limit_answer_moves_the_retry_to_the_overflow_exit(quiet):
    refused = Answer(429, raw("refused_rate_limit.html"), {"retry-after": "10"})
    own = FakeSession(refused)
    spare = FakeSession(Answer(200, b"<html><body>page</body></html>"))
    quiet.setattr(fetch, "_session", lambda: own)
    quiet.setattr(fetch.egress, "exit_session", lambda name, **k: spare)
    assert "page" in fetch.fetch_player_classic("CarlosAlcaraz")
    assert len(own.calls) == 1 and len(spare.calls) == 1
    assert fetch._lane.reserve(config.TENNIS_ABSTRACT_CGI_SPACING_S, config.TENNIS_ABSTRACT_CGI_MAX_WAIT_S) is None


def test_an_overflow_exit_that_cannot_be_had_is_retried_on_the_own_address(quiet):
    own = FakeSession(Answer(200, b"<html><body>own</body></html>"))
    quiet.setattr(fetch, "_session", lambda: own)

    def no_exit(name, **kwargs):
        fetch._lane = fetch.Lane()             # by the retry the own address's turn has come
        raise RuntimeError("pool empty")
    quiet.setattr(fetch.egress, "exit_session", no_exit)
    fetch.fetch_player("CarlosAlcaraz")
    assert "own" in fetch.fetch_player("IgaSwiatek")
    assert len(own.calls) == 2


def test_without_an_overflow_exit_every_call_waits_its_turn(quiet):
    quiet.setattr(config, "TENNIS_ABSTRACT_OVERFLOW_EXIT", None)
    slept = []
    quiet.setattr(fetch.time, "sleep", slept.append)
    own = FakeSession(Answer(200, b"<html><body>ok</body></html>"))
    quiet.setattr(fetch, "_session", lambda: own)
    quiet.setattr(fetch.egress, "exit_session", lambda *a, **k: pytest.fail("no overflow exit configured"))
    fetch.fetch_player("CarlosAlcaraz")
    fetch.fetch_player("IgaSwiatek")
    assert len(own.calls) == 2
    assert len(slept) == 1 and 3.0 < slept[0] <= config.TENNIS_ABSTRACT_CGI_SPACING_S


def test_an_overflow_exit_that_is_the_own_address_is_no_overflow(quiet):
    quiet.setattr(config, "TENNIS_ABSTRACT_OVERFLOW_EXIT", "direct")
    slept = []
    quiet.setattr(fetch.time, "sleep", slept.append)
    own = FakeSession(Answer(200, b"<html><body>ok</body></html>"))
    quiet.setattr(fetch, "_session", lambda: own)
    quiet.setattr(fetch.egress, "exit_session", lambda *a, **k: pytest.fail("a second own-address session"))
    fetch.fetch_player("CarlosAlcaraz")
    fetch.fetch_player("IgaSwiatek")                       # 4 s away: it waits, the own address has one allowance
    assert len(own.calls) == 2
    assert len(slept) == 1 and 3.0 < slept[0] <= config.TENNIS_ABSTRACT_CGI_SPACING_S


def test_a_pool_exit_takes_a_fresh_exit_per_call(quiet):
    quiet.setattr(config, "TENNIS_ABSTRACT_EXIT", "datacenter:isp")
    sessions = []

    def fresh(name, **kwargs):
        sessions.append(FakeSession(Answer(200, b"<html><body>ok</body></html>")))
        return sessions[-1]
    quiet.setattr(fetch.egress, "exit_session", fresh)
    fetch.fetch_player("CarlosAlcaraz")
    fetch.fetch_player("IgaSwiatek")
    assert len(sessions) == 2 and all(s.closed for s in sessions)


# ---- refusals and not-found answers -----------------------------------------------------

def test_challenge_page_is_a_block(quiet):
    challenged = FakeSession(Answer(403, raw("refused_challenge.html"), {"cf-mitigated": "challenge"}))
    quiet.setattr(fetch, "_session", lambda: challenged)
    quiet.setattr(config, "MAX_RETRIES", 1, raising=False)
    with pytest.raises(fetch.TennisAbstractBlocked):
        fetch.fetch_report("atpRankings")


def test_rate_limit_page_is_a_block(quiet):
    quiet.setattr(config, "MAX_RETRIES", 1, raising=False)
    refused = FakeSession(Answer(429, raw("refused_rate_limit.html"), {"retry-after": "10"}))
    quiet.setattr(fetch, "_session", lambda: refused)
    quiet.setattr(fetch.egress, "exit_session", lambda *a, **k: refused)
    with pytest.raises(fetch.TennisAbstractBlocked):
        fetch.fetch_player("CarlosAlcaraz")


@pytest.mark.parametrize("call,body", [
    (lambda: fetch.fetch_player("NoSuchPlayer"), "player_not_found.txt"),
    (lambda: fetch.fetch_tournament("2026-9999/x", "atp"), "tournament_not_found.txt"),
    (lambda: fetch.fetch_season("atp", 1877), "season_not_found.txt"),
    (lambda: fetch.fetch_report("nope"), "static_not_found.html"),
    (lambda: fetch.fetch_charted_match("20250126-M-Nowhere-F-A-B"), "static_not_found.html"),
])
def test_not_found_answers(quiet, call, body):
    missing = FakeSession(Answer(404, raw(body)))
    quiet.setattr(fetch, "_session", lambda: missing)
    with pytest.raises(fetch.TennisAbstractNotFound):
        call()
    assert len(missing.calls) == 1                         # never retried


def test_missing_match_file_is_none(quiet):
    missing = FakeSession(Answer(404, raw("static_not_found.html")))
    quiet.setattr(fetch, "_session", lambda: missing)
    assert fetch.fetch_match_file("CarlosAlcaraz") is None
    assert missing.calls[0][0] == "https://www.tennisabstract.com/jsmatches/CarlosAlcaraz.js"
    assert missing.calls[0][1] is fetch.SCRIPT_HEADERS
    fetch.fetch_match_file("IgaSwiatek", career=True)
    assert missing.calls[1][0].endswith("/jsmatches/IgaSwiatekCareer.js")


def test_server_error_is_retried(quiet):
    flaky = FakeSession(Answer(503, b"busy"), Answer(200, b"<html><body>fine</body></html>"))
    quiet.setattr(fetch, "_session", lambda: flaky)
    assert "fine" in fetch.fetch_home()
    assert len(flaky.calls) == 2


def test_search_call(quiet):
    answer = FakeSession(Answer(200, raw("search_alcaraz.json")))
    quiet.setattr(fetch, "_session", lambda: answer)
    payload = fetch.fetch_search("carlos alcaraz", "M")
    assert isinstance(payload, list) and len(payload) == 7
    url, headers, _ = answer.calls[0]
    assert url == "https://www.tennisabstract.com/cgi-bin/search.cgi?q=carlos%20alcaraz&t=M"
    assert headers is fetch.SEARCH_HEADERS


def test_a_stray_latin1_byte_does_not_lose_the_page(quiet):
    page = FakeSession(Answer(200, "<html><body>'s\xa0Hertogenbosch café</body></html>".encode("utf-8")
                              .replace(" ".encode("utf-8"), b"\xa0")))
    quiet.setattr(fetch, "_session", lambda: page)
    text = fetch.fetch_charting_index()
    assert "Hertogenbosch" in text and "café" in text and "\xa0" in text


def test_player_ref_keeps_its_slash():
    assert fetch._q("207989/Carlos-Alcaraz") == "207989/Carlos-Alcaraz"
    assert fetch._q("Juan Martin del Potro") == "Juan%20Martin%20del%20Potro"
