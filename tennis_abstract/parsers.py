"""HTML / script text / JSON -> clean dicts for every /tennis-abstract/* endpoint.

Everything the site serves is one of four things:

  * a server-rendered page whose data are sortable tables (the player page,
    a tournament's results, a season, a forecast, every report): read by
    tables.parse_table, plus the page's header block;
  * script variables: a player's profile (`var fullname = ...`), his or her
    match rows (`var matchmx = [[...], ...]`, one list per match, the
    columns named by MATCH_COLUMNS), and the tables of the charting pages,
    which sit inside script strings (`var serve = '<table ...>'`);
  * the search box's JSON list;
  * the charted match list: 18,000+ links on one page.

Value conventions:
  * dates   ISO ("24-Nov-2026", "20261124", "November 2, 2026" -> "2026-11-24")
  * numbers as numbers; a percent is the number without its sign and its
            key ends in _percent; a match's length is minutes
  * keys    snake_case; `link` not `url`; missing values are null, the key stays
  * players {"name", "country", "seed", "entry", "link"} wherever a table
            cell names one

Carried by the pages but not shown to a visitor, and returned (owner's
decision 2026-12-05): a player's height, the ITF / ATP / WTA / Davis Cup
ids, and on each match row the opponent's birth date and height.

Left out: the tour and player averages a charting page shows when the
cursor is over a cell (owner's decision 2026-12-05).

Fixtures captured 2026-12-05 (tennis_abstract/fixtures/, listed in
test_parsers.py).
"""
import json
import re
from datetime import date, datetime

from lxml import html as LH

from tennis_abstract import refs, tables
from tennis_abstract.tables import iso_date, number, parse_table, text_of

_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december"]
_LONG_DATE_RE = re.compile(r"\b([A-Z][a-z]+) (\d{1,2}), (\d{4})\b")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_HINT = "Mouse over column headers"

# The columns of a match row, in the site's own order and names
# (js/player-classic.js `matchhead`). A man's row has 47 of them and often a
# 48th, the opponent's player number; a woman's row stops after `matchid`.
# Not returned: `oactive`, `whserver` and `wh` (the page's own switches) and
# `pslink` (empty in every row of the pages read here, 2026-12-05: 5,018 rows
# of 6 players).
MATCH_COLUMNS = (
    "date", "tourn", "surf", "level", "wl", "rank", "seed", "entry", "round", "score", "max",
    "opp", "orank", "oseed", "oentry", "ohand", "obday", "oht", "ocountry", "oactive", "time",
    "aces", "dfs", "pts", "firsts", "fwon", "swon", "games", "saved", "chances",
    "oaces", "odfs", "opts", "ofirsts", "ofwon", "oswon", "ogames", "osaved", "ochances",
    "obackhand", "chartlink", "pslink", "whserver", "matchid", "wh", "roundnum", "matchnum", "oid")

# The level names the site's own script gives (js/player-classic.js levdict2).
LEVEL_NAMES = {
    "atp": {"G": "Grand Slams", "M": "Masters", "Q": "Qualifying", "D": "Davis Cup", "J": "Juniors",
            "S": "Futures", "C": "Challengers"},
    "wta": {"G": "Grand Slams", "M": "Masters", "C": "Challengers", "Q": "Qualifying", "D": "Fed Cup",
            "J": "Juniors"},
}
_HANDS = {"R": "Right", "L": "Left", "A": "Ambidextrous"}
_BACKHANDS = {"1": "one-handed", "2": "two-handed"}

# The per-match stat tables of a player (player-more.cgi `table=` values).
STAT_TABLES = ("winners-errors", "serve-speed", "pbp-points", "pbp-games", "pbp-stats",
               "mcp-serve", "mcp-return", "mcp-rally", "mcp-tactics")

# Every table id seen on a player page; a page carries the ones it has data for.
PLAYER_TABLES = (
    "recent-results", "tour-results", "tour-years", "chall-years", "recent-finals", "titles-finals",
    "year-end-rankings", "recent-events", "career-splits", "last52-splits", "career-splits-chall",
    "last52-splits-chall", "doubles", "mixed-doubles", "head-to-heads") + STAT_TABLES + (
    "elo-odds", "injuries")      # added by the site's layout of 2026-12-23

# The script strings of a charting page -> the section they fill.
MATCH_SECTIONS = (("overview", "overview"), ("serve", "serve"), ("serveNeut", "serve_influence"),
                  ("keypoints", "key_points"), ("rallyoutcomes", "rally_outcomes"))
PLAYER_SECTIONS = (("serve", "serve_breakdown"), ("return", "return_breakdown"), ("netpts", "net_points"),
                   ("shots", "shot_types"), ("shotdir", "shot_direction"))


def _doc(html):
    return LH.fromstring(html if html and html.strip() else "<html><body></body></html>")


def _first(nodes):
    return nodes[0] if nodes else None


def _by_id(doc, element_id):
    return _first(doc.xpath(f'//*[@id="{element_id}"]'))


def _int(value):
    value = number(value)
    return int(value) if value is not None else None


def long_date(value):
    """"November 2, 2026" inside a text -> "2026-11-02"; None without one."""
    match = _LONG_DATE_RE.search(value or "")
    if not match or match.group(1).lower() not in _MONTH_NAMES:
        return None
    return f"{match.group(3)}-{_MONTH_NAMES.index(match.group(1).lower()) + 1:02d}-{int(match.group(2)):02d}"


# ---- script values ---------------------------------------------------------------------

def js_string(text, name):
    """The text a script assigns to `name` in quotes or backticks
    (`var serve = '<table>...'`), escapes undone. None when the page has no
    such assignment."""
    match = re.search(r"\bvar\s+%s\s*=\s*(['\"`])" % re.escape(name), text or "")
    if not match:
        return None
    quote, i, out = match.group(1), match.end(), []
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            following = text[i + 1]
            out.append({"n": "\n", "t": "\t", "r": ""}.get(following, following))
            i += 2
            continue
        if char == quote:
            return "".join(out)
        out.append(char)
        i += 1
    return None


_SCALAR_RE = re.compile(r"\bvar\s+(\w+)\s*=\s*('(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|-?\d+(?:\.\d+)?)\s*;")


def js_scalars(text):
    """{name: value} for every `var name = <quoted text or number>;` of a
    script; the first assignment of a name wins. A text that is itself a
    quoted text ('"UNR"') loses the inner quotes; '' is None."""
    found = {}
    for match in _SCALAR_RE.finditer(text or ""):
        name, raw = match.group(1), match.group(2)
        if name in found:
            continue
        if raw[0] in "'\"":
            value = re.sub(r"\\(.)", r"\1", raw[1:-1]).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1].strip()
            found[name] = value or None
        else:
            found[name] = number(raw)
    return found


def js_array(text, name):
    """The list a script assigns to `name` (`var matchmx = [[...], ...];`).
    None when there is no such assignment or it is not JSON."""
    match = re.search(r"\b%s\s*=\s*(?=\[)" % re.escape(name), text or "")
    if not match:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, match.end())
    except ValueError:
        return None
    return value if isinstance(value, list) else None


# ---- search ---------------------------------------------------------------------------

def parse_search(payload):
    """The search box's JSON -> [{"id", "name", "tour", "link"}]. `id` is
    the value every `player` param takes ("207989/CarlosAlcaraz")."""
    results = []
    for item in payload or []:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        link = refs.absolute(item["url"])
        results.append({
            "id": refs.player_ref_of_link(link),
            "name": text_of(item.get("name") or "") or None,
            "tour": refs.TOUR_OF_LETTER.get(item.get("tour")) or refs.tour_of_link(link),
            "link": link,
        })
    return results


# ---- a player's profile from the script variables ---------------------------------------

def parse_player_vars(text):
    """The profile a classic page, a match file or a stat-table page carries
    in its script variables -> a dict; None when the text has no `fullname`.
    Height and the federation ids are here and nowhere on the visible page.
    The doubles ranks are not read: `current_dubs` and `peak_dubs` say "UNR"
    even for a doubles No. 1 (Rajeev Ram, 2026-12-07)."""
    values = js_scalars(text)
    if not values.get("fullname"):
        return None
    tour = (values.get("tour") or "").upper()
    if tour not in ("ATP", "WTA"):
        gender = (values.get("gender") or "").lower()
        tour = "WTA" if gender == "w" or "wta_id" in values else "ATP"
    tour = tour.lower()
    wiki = values.get("wiki_id")
    twitter = values.get("twitter")
    ranks = {key: _rank(values.get(key)) for key in ("currentrank", "peakrank")}
    return {
        "name": values.get("fullname"),
        "last_name": values.get("lastname"),
        "tour": tour,
        "country": values.get("country"),
        "birth_date": iso_date(values.get("dob")),
        "death_date": iso_date(values.get("death_date")),
        "height_cm": values.get("ht") or None,
        "plays": _HANDS.get(str(values.get("hand") or "").upper()),
        "backhand": _BACKHANDS.get(str(values.get("backhand") or "")),
        "is_active": bool(values.get("active")) if "active" in values else None,
        "last_match_date": iso_date(values.get("lastdate")),
        "current_rank": ranks["currentrank"],
        "peak_rank": ranks["peakrank"],
        "peak_rank_first_date": iso_date(values.get("peakfirst")),
        "peak_rank_last_date": iso_date(values.get("peaklast")),
        "live_rank": _rank(values.get("liverank")),
        "elo_rank": _rank(values.get("elo_rank")),
        "elo_rating": _int(values.get("elo_rating")),
        "twitter": twitter,
        "twitter_link": f"https://twitter.com/{twitter}" if twitter else None,
        "wikipedia_link": f"https://en.wikipedia.org/wiki/{wiki}" if wiki else None,
        "photo_credit": values.get("photog_credit") or values.get("photog"),
        "photo_credit_link": values.get("photog_link"),
        "itf_id": _text_id(values.get("itf_id")),
        "atp_id": _text_id(values.get("atp_id")),
        "wta_id": _text_id(values.get("wta_id")),
        "davis_cup_id": _text_id(values.get("dc_id")),
        "billie_jean_king_cup_id": _text_id(values.get("fc_id")),
        "name_param": values.get("nameparam"),
        "has_career_file": bool(values.get("careerjs")),
    }


def _rank(value):
    """A ranking as a whole number; "UNR", 0 and blanks are None."""
    value = _int(value) if value is not None else None
    return value if value and value > 0 else None


def _text_id(value):
    if value is None or value == "":
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


# ---- match rows --------------------------------------------------------------------------

def parse_match_rows(text, tour="atp"):
    """Every match row of a classic page or a match file (`matchmx`, then
    the older `morematchmx`), newest first -> a list of matches (match_of).
    None when the text carries neither list."""
    recent, older = js_array(text, "matchmx"), js_array(text, "morematchmx")
    if recent is None and older is None:
        return None
    matches = [match_of(row, tour) for row in (recent or []) + (older or []) if isinstance(row, list)]
    matches = [m for m in matches if m]
    matches.sort(key=lambda m: m["date"] or "", reverse=True)
    return matches


def _side_stats(row, prefix):
    """One player's box score of a match, None when the site has no stats."""
    keys = ("aces", "dfs", "pts", "firsts", "fwon", "swon", "games", "saved", "chances")
    values = [_int(row.get(prefix + key)) for key in keys]
    if all(v is None for v in values):
        return None
    names = ("aces", "double_faults", "serve_points", "first_serves_in", "first_serve_points_won",
             "second_serve_points_won", "service_games", "break_points_saved", "break_points_faced")
    return dict(zip(names, values))


_INDOOR_RE = re.compile(r"^I(?=[A-Z][a-z])")


def match_of(values, tour="atp"):
    """One row of `matchmx` -> a match of the player the page is about.
    `date` is the day the tournament began (the site keeps no match day).
    The site writes an indoor court's surface with an "I" before it ("IHard",
    since 2026-12-23); `surface` is the surface's own name either way."""
    row = dict(zip(MATCH_COLUMNS, ("" if v is None else str(v).strip() for v in values)))
    row["surf"] = _INDOOR_RE.sub("", row.get("surf") or "")
    if not row.get("date") and not row.get("tourn"):
        return None
    match_id = row.get("matchid") or None
    tournament_id = re.sub(r"-\d+$", "", match_id) if match_id else None
    seed, entry = row.get("seed") or None, row.get("entry") or None
    charted = row.get("chartlink") or None
    opponent_number = row.get("oid") or None
    level = row.get("level") or None
    return {
        "match_id": match_id,
        "date": iso_date(row.get("date")),
        "tournament": row.get("tourn") or None,
        "tournament_id": tournament_id,
        "surface": row.get("surf") or None,
        "level": level,
        "level_name": LEVEL_NAMES.get(tour, {}).get(level),
        "round": row.get("round") or None,
        "round_number": _int(row.get("roundnum")),
        "match_number": _int(row.get("matchnum")),
        "result": row.get("wl") if row.get("wl") in ("W", "L") else None,
        "score": row.get("score") or None,
        "best_of": _int(row.get("max")),
        "duration_minutes": _int(row.get("time")),
        "rank": _rank(row.get("rank")),
        "seed": _int(seed) if seed and seed.isdigit() else None,
        "entry": entry if entry else (seed if seed and not seed.isdigit() else None),
        "opponent": {
            "id": opponent_number,
            "name": row.get("opp") or None,
            "country": row.get("ocountry") or None,
            "rank": _rank(row.get("orank")),
            "seed": _int(row.get("oseed")) if (row.get("oseed") or "").isdigit() else None,
            "entry": row.get("oentry") or (row.get("oseed") if row.get("oseed") and not row["oseed"].isdigit()
                                           else None) or None,
            "plays": _HANDS.get((row.get("ohand") or "").upper()),
            "backhand": _BACKHANDS.get(row.get("obackhand") or ""),
            "birth_date": iso_date(row.get("obday")),
            "height_cm": _int(row.get("oht")),
        },
        "stats": _side_stats(row, ""),
        "opponent_stats": _side_stats(row, "o"),
        "charted_match_id": charted,
        "charted_match_link": refs.match_link(charted) if charted else None,
    }


# ---- the player page ---------------------------------------------------------------------

def _matchup(cell):
    """A cell that prints a match as "<winner> d. <loser>" (a side of a
    doubles match is "A / B") -> (verb, left players, right players). Each
    player is tables.player_of's dict plus "is_self": the page's own player,
    whom the site prints bold and without a link."""
    marks, parts = [], []

    def walk(node):
        parts.append(node.text or "")
        for child in node:
            if child.tag == "a" and tables.is_player_link(child.get("href")):
                marks.append({"name": text_of(child), "link": refs.absolute(child.get("href")), "is_self": False})
                parts.append(f"\x00{len(marks) - 1}\x00")
            elif child.tag in ("b", "strong") and not child.xpath(".//a"):
                marks.append({"name": text_of(child), "link": None, "is_self": True})
                parts.append(f"\x00{len(marks) - 1}\x00")
            else:
                walk(child)
            parts.append(child.tail or "")
    walk(cell)
    flat = text_of("".join(parts))
    found = re.search(r"\s(d\.|vs\.?)\s", flat)
    if not found:
        return None, _players(flat, marks), []
    return found.group(1), _players(flat[:found.start()], marks), _players(flat[found.end():], marks)


def _players(side, marks):
    players = []
    for piece in re.split(r"\s/\s", side):
        piece = piece.strip()
        if not piece:
            continue
        mark = re.search(r"\x00(\d+)\x00", piece)
        lead = tables._SEED_RE.match(piece)
        seed, entry = tables.seed_entry(lead.group(1)) if lead else (None, None)
        country = tables._COUNTRY_RE.search(piece) or _PAREN_COUNTRY_RE.search(piece)
        base = marks[int(mark.group(1))] if mark else {
            "name": tables._COUNTRY_RE.sub("", tables._SEED_RE.sub("", piece)).strip() or None,
            "link": None, "is_self": False}
        players.append({"name": base["name"], "country": country.group(1) if country else None,
                        "seed": seed, "entry": entry, "link": base["link"], "is_self": base["is_self"]})
    return players


_PAREN_COUNTRY_RE = re.compile(r"\(([A-Z]{3})\)(?!.*\x00)")


def _public(player):
    return {k: v for k, v in player.items() if k != "is_self"} if player else None


def _own_match(cell):
    """The matchup cell of a player's own results table -> the row's
    result, his or her seed and entry, the opponent (singles) or the partner
    and the opponents (doubles)."""
    verb, left, right = _matchup(cell)
    own_left = any(p["is_self"] for p in left)
    own, other = (left, right) if own_left or not any(p["is_self"] for p in right) else (right, left)
    me = next((p for p in own if p["is_self"]), None)
    result = None
    if verb == "d." and me:
        result = "W" if own is left else "L"
    row = {"result": result, "seed": me["seed"] if me else None, "entry": me["entry"] if me else None}
    if len(left) > 1 or len(right) > 1:
        row["partner"] = _public(next((p for p in own if not p["is_self"]), None))
        row["opponents"] = [_public(p) for p in other]
    else:
        row["opponent"] = _public(_first(other))
    return row


_OWN_SINGLES = [{"key": "result", "label": None, "description": "W or L for the page's player"},
                {"key": "seed", "label": None, "description": "The player's seed"},
                {"key": "entry", "label": None, "description": "The player's entry (WC, Q, LL ...)"},
                {"key": "opponent", "label": None, "description": None}]
_OWN_DOUBLES = _OWN_SINGLES[:3] + [{"key": "partner", "label": None, "description": None},
                                   {"key": "opponents", "label": None, "description": None}]


def _heading(doc, table_id):
    """(title, note) of a table: its heading's own words, and the line of
    small print the site sets between heading and table."""
    heading = _by_id(doc, f"{table_id}-h")
    title = text_of(heading.text or "") if heading is not None else None
    return title or None


def _has_class(node, name):
    return name in (node.get("class") or "").split()


def _of_class(root, tag, name):
    """The `tag` elements under root whose class list holds `name`."""
    return root.xpath(f'.//{tag}[contains(concat(" ", normalize-space(@class), " "), " {name} ")]')


def _note(table):
    """The small print set right before a table (not the hover hint): an
    <i> or a <p class="ta-note"> before the table's scroll box."""
    anchor = table
    parent = table.getparent()
    if parent is not None and _has_class(parent, "ta-scroll") and table.getprevious() is None:
        anchor = parent
    previous = anchor.getprevious()
    if previous is None or not (previous.tag == "i" or (previous.tag == "p" and _has_class(previous, "ta-note"))):
        return None
    if previous.tag == "p":
        # the hover hint sits in its own <span class="ta-hide-sm">; the rest is the note
        parts = [previous.text or ""] + [("" if _has_class(c, "ta-hide-sm") else c.text_content()) + (c.tail or "")
                                         for c in previous]
        note = text_of("".join(parts))
    else:
        note = text_of(previous)
    return None if not note or note.startswith(_HINT) else note


def _data_tables(root):
    return [t for t in root.iter("table") if "tablesorter" in (t.get("class") or "").split()]


def _player_table(doc, table):
    """One table of the player page (or of a stat-table page)."""
    table_id = table.get("id")
    hooks = None
    header = [text_of(c) for c in tables._header_cells(table)]
    if "" in header and "Score" in header:
        column = header.index("")
        doubles = table_id in ("doubles", "mixed-doubles")
        hooks = {column: (_own_match, _OWN_DOUBLES if doubles else _OWN_SINGLES)}
    return parse_table(table, title=_heading(doc, table_id), note=_note(table), hooks=hooks)


def _player_box(doc):
    """The header block of a player page or a stat-table page (the site's
    layout since 2026-12-23: <section class="ta-player">) and its <h1>."""
    box = _first(_of_class(doc, "section", "ta-player"))
    heading = _first(box.xpath(".//h1")) if box is not None else None
    return box, heading


def _name_country(heading):
    """"Carlos Alcaraz [ESP]" of a header's <h1> -> ("Carlos Alcaraz", "ESP")."""
    title = text_of(heading)
    country = tables._COUNTRY_RE.search(title)
    return tables._COUNTRY_RE.sub("", title).strip() or None, country.group(1) if country else None


def _bio(doc):
    """The player page's header block -> the profile lines it prints. It
    prints no doubles rank, not even for a doubles No. 1 (Rajeev Ram,
    2026-12-07): only the year-end table has doubles ranks."""
    box, heading = _player_box(doc)
    if heading is None:
        return None
    name, country = _name_country(heading)
    info = {
        "name": name,
        "country": country,
        "birth_date": None, "age": None, "death_date": None, "plays": None, "backhand": None,
        "current_rank": None, "peak_rank": None, "peak_rank_date": None,
        "elo_rank": None, "elo_rating": None,
        "twitter": None, "twitter_link": None, "wikipedia_link": None,
        "photo_link": None, "photo_credit": None, "photo_credit_link": None,
        "other_lines": [],
    }
    for anchor in box.xpath('.//div[contains(@class, "ta-player-links")]//a'):
        href = anchor.get("href") or ""
        if "twitter.com/" in href or "//x.com/" in href:
            info["twitter"] = text_of(anchor).lstrip("@") or None
            info["twitter_link"] = href
        elif "wikipedia.org/wiki/" in href and "User:" not in href and text_of(anchor) == "Wikipedia":
            info["wikipedia_link"] = href
    photo = _first(box.xpath(".//figure//img[@src]"))
    if photo is not None:
        info["photo_link"] = refs.absolute(photo.get("src"))
    caption = _first(box.xpath(".//figure//figcaption"))
    if caption is not None:
        credit = _first(caption.xpath(".//a"))
        info["photo_credit"] = text_of(caption).partition(":")[2].strip() or None
        info["photo_credit_link"] = credit.get("href") if credit is not None else None
    for cell in box.xpath('.//div[contains(@class, "ta-player-facts")]/*'):
        line = text_of(cell)
        if not line:
            continue
        label, _, value = line.partition(":")
        label, value = label.strip().lower(), value.strip()
        dated = re.search(r"\((\d{1,2}-[A-Za-z]{3}-\d{4})\)", value)
        lead = _int(re.match(r"\d+", value).group(0)) if re.match(r"\d+", value) else None
        if label == "age":
            info["age"] = lead
            info["birth_date"] = iso_date(dated.group(1)) if dated else None
        elif label == "date of birth":
            info["birth_date"] = iso_date(value.split(" ")[0])
        elif label in ("died", "date of death"):
            info["death_date"] = iso_date(value.split(" ")[0])
        elif label == "plays":
            hand = re.match(r"([A-Za-z]+)(?:\s*\(([a-z-]+) backhand\))?", value)
            info["plays"] = hand.group(1) if hand else value or None
            info["backhand"] = hand.group(2) if hand else None
        elif label in ("current rank", "peak rank"):
            key = label.replace(" ", "_")
            info[key] = lead
            if label.startswith("peak"):
                info[key + "_date"] = iso_date(dated.group(1)) if dated else None
        elif label == "elo rank":
            rating = re.search(r"rating:\s*(\d+)", value)
            info["elo_rank"] = lead
            info["elo_rating"] = int(rating.group(1)) if rating else None
        else:
            info["other_lines"].append(line)
    return info


_BLOCK_TAGS = {"p", "div", "ul", "ol", "li", "br", "dl", "dt", "dd", "section", "h3", "h4", "blockquote"}


def _text_sections(doc, known):
    """The headed parts of a page that are prose, not a table (a player's
    "Almanac", "News and Analysis") -> [{"id", "title", "text", "links"}]."""
    sections = []
    for heading in doc.xpath("//h1[@id]|//h2[@id]"):
        section_id = (heading.get("id") or "")
        if not section_id.endswith("-h") or section_id[:-2] in known:
            continue
        texts, links = [], []
        node = heading.getnext()
        if heading.tail and heading.tail.strip():
            texts.append(heading.tail)
        while node is not None and node.tag not in ("h1", "h2", "table"):
            for anchor in node.iter("a"):
                href = anchor.get("href")
                if href and not href.startswith("#") and text_of(anchor):
                    links.append({"text": text_of(anchor), "link": refs.absolute(href)})
            # a link inside a sentence keeps the sentence's own spacing; a block stands apart
            content = node.text_content()
            texts.append(f" {content} " if node.tag in _BLOCK_TAGS else content)
            texts.append(node.tail or "")
            node = node.getnext()
        text = text_of("".join(texts))
        if text:
            sections.append({"id": section_id[:-2], "title": text_of(heading.text or "") or None,
                             "text": text, "links": links})
    return sections


def parse_player_page(html):
    """The player page -> the profile lines, every table (keyed by the
    site's table id with "-" as "_"; null when the page has none) and the
    prose sections. None when the page has no player header."""
    doc = _doc(html)
    bio = _bio(doc)
    if bio is None:
        return None
    title = text_of(_first(doc.xpath("//title")))
    canonical = _first(doc.xpath('//link[@rel="canonical"]/@href'))
    name_param = refs.player_ref_of_link(canonical)
    tour = "wta" if (": WTA" in title or "wplayer-classic.cgi" in html or "wplayer-more.cgi" in html) else "atp"
    numbered = re.search(r"player-more\.cgi\?p=(\d+)/", html) or re.search(
        r"player(?:-classic)?\.cgi\?p=(\d+)/" + re.escape(_dashed(bio["name"])), html)
    player_id = name_param
    if numbered and name_param and "/" not in name_param:
        player_id = f"{numbered.group(1)}/{name_param}"
    found = {}
    for table in _data_tables(doc):
        table_id = table.get("id")
        if table_id and table_id not in found:
            found[table_id] = _player_table(doc, table)
    names = list(PLAYER_TABLES) + [t for t in found if t not in PLAYER_TABLES]
    other_lines = bio.pop("other_lines")
    return {
        "id": player_id,
        "name": bio.pop("name"),
        "tour": tour,
        "country": bio.pop("country"),
        "link": refs.absolute(canonical) if canonical else None,
        **bio,
        "other_profile_lines": other_lines,
        "tables": {name.replace("-", "_"): found.get(name) for name in names},
        "sections": _text_sections(doc, set(found)),
    }


def _dashed(name):
    return re.sub(r"\s+", "-", name or "")


def stat_table_ref(html):
    """The "207989/Carlos-Alcaraz" reference the player page's own "All
    matches" links use for the stat-table page; None when it links none."""
    match = re.search(r"player-more\.cgi\?p=(\d+/[^&\"']+)&", html or "")
    return match.group(1) if match else None


def parse_player_more(html):
    """A stat-table page (player-more.cgi) -> {"player": {"name", "country",
    "tour", "name_param"}, "table"}. `table` is None when the page has the
    table's section and no table: the site's "No matches found." (the men's
    page under a woman's number, 2026-12-25). None when the page has no player
    header or no table section at all: the site answers HTTP 404 for an unknown
    table, so that is a page this reader does not know."""
    doc = _doc(html)
    box, heading = _player_box(doc)
    if heading is None:
        return None
    table = _first(_data_tables(doc))
    parsed = _player_table(doc, table) if table is not None else None
    if parsed is None and not doc.xpath('//section//h2[substring(@id, string-length(@id) - 1) = "-h"]'):
        return None
    name, country = _name_country(heading)
    canonical = _first(doc.xpath('//link[@rel="canonical"]/@href')) or ""
    own = _first(box.xpath('.//a[contains(@href, "player.cgi?p=")]/@href'))
    return {"player": {"name": name, "country": country,
                       "tour": "wta" if "wplayer-more.cgi" in canonical else "atp",
                       "name_param": refs.player_name_param(refs.player_ref_of_link(own) or "") if own else None},
            "table": parsed}


# ---- charting pages ----------------------------------------------------------------------

_SIDE_LABEL_RE = re.compile(r"^([A-Z]{2,4}): W(?:-+|\s+)%$")     # "JS: W---%", since 2026-12-23 "JS: W %"


def _named_sides(result, sides):
    """Names the two halves of a rally-outcome table. The site heads each
    half with a player's initials ("JS: W---%", then "AZ: W---%"; on a
    player's own page his initials, then "OPP"), so the keys would change
    with the players. The halves take the names in `sides` instead:
    "player_1_wins", "player_1_winners" ... "player_2_wins" ..."""
    columns = result["columns"]
    starts = [i for i, column in enumerate(columns) if _SIDE_LABEL_RE.match(column["label"] or "")]
    if len(starts) != len(sides):
        return
    renamed = {}
    for half, (start, side) in enumerate(zip(starts, sides)):
        end = starts[half + 1] if half + 1 < len(starts) else len(columns)
        initials = tables.key_of(_SIDE_LABEL_RE.match(columns[start]["label"]).group(1))
        for column in columns[start:end]:
            old = column["key"]
            bare = old[len(initials) + 1:] if old.startswith(f"{initials}_") else old
            renamed[old] = column["key"] = f"{side}_{bare}"
    result["rows"] = [{renamed.get(key, key): value for key, value in row.items()} for row in result["rows"]]


def _table_title(title, initials=False):
    """A table's heading in the site's capitals -> title case ("KEY POINTS:
    SERVES" -> "Key Points: Serves"). `initials`: the heading opens with a
    player's initials, which stay ("JS NET POINTS" -> "JS Net Points")."""
    if not title or not title.isupper():
        return title
    words = title.split(" ")
    return " ".join(w if initials and i == 0 else w.capitalize() for i, w in enumerate(words))


def _charting_block(html, doc, name):
    """(the element holding a charting section's tables, its glossary) ->
    from the script string `name` (the layout before 2026-12-23) or the
    page's <section id="v-<name>"> (pages rebuilt since); (None, None) when
    the page has neither."""
    source = js_string(html, name)
    if source and "<table" in source:
        root = LH.fragment_fromstring(source, create_parent="div")
        note = text_of(" ".join(pre.text_content() for pre in root.iter("pre"))) or None
        if note is None:
            loose = text_of(re.sub(r"<table.*?</table>", " ", source, flags=re.S | re.I).replace("<br/>", "; "))
            note = text_of(LH.fromstring(f"<div>{loose}</div>")) if loose else None
            note = note.strip("; ") if note else None
        return root, note
    section = _by_id(doc, f"v-{name}") if doc is not None else None
    if section is None or not section.xpath(".//table"):
        return None, None
    glossary = [text_of(_prose(node)) for node in _of_class(section, "*", "mcp-ex")]
    return section, " ".join(g for g in glossary if g) or None


def _script_tables(html, name, sides=("player", "opponent"), initials=False, doc=None):
    """The tables of a charting page's section `name` -> [{"title",
    "note", "columns", "rows"}]; [] when the page has no such section. A
    table's title is its first header cell; the glossary under the tables is
    each table's note."""
    root, note = _charting_block(html, doc, name)
    if root is None:
        return []
    parsed = []
    for table in root.iter("table"):
        header = tables._header_cells(table)
        result = parse_table(table, first_key="row", totals=False)
        if result is None:
            continue
        title = text_of(header[0]) if header else None
        result["columns"][0]["label"] = None
        _named_sides(result, sides)
        parsed.append({"title": _table_title(title, initials), "note": note,
                       "columns": result["columns"], "rows": result["rows"]})
    return parsed


def _charting_heading(doc):
    """The heading of a charting page: the intro's <h1> since 2026-12-23,
    the page's first <h2> before."""
    return _first(doc.xpath('//div[contains(@class, "mcp-intro")]/h1') or doc.xpath("//h2"))


def parse_charting_player(html):
    """A player's Match Charting Project page -> the counts in its
    introduction, the contributors and every stat section. None when the page
    has no heading. The pages are rebuilt in the site's new layout one by one
    (2026-12-25: Sinner's and Swiatek's were, Alcaraz's was not); both are
    read. The new layout's overview charts (the player against the tour
    average) are not returned: `overview` is a match page's section."""
    doc = _doc(html)
    heading = _charting_heading(doc)
    anchor = _first(heading.xpath(".//a")) if heading is not None else None
    if anchor is None:
        return None
    body = text_of(doc.text_content())
    counted = re.search(r"shot-by-shot records of\s*([\d,]+) matches", body)
    surfaces = {}
    for count, surface in re.findall(r"([\d,]+) on (hard|clay|grass|carpet)", body):
        surfaces.setdefault(surface, _int(count))
    contributors = []
    block = re.search(r"Contributors to this page:(.*?)(?:<br|</td)", html, re.S)
    if block:
        for name, count in re.findall(r"<b>(.*?)</b>(?:\s*\(x(\d+)\))?", block.group(1)):
            contributors.append({"name": text_of(LH.fromstring(f"<i>{name}</i>")), "matches": int(count) if count else 1})
    link = refs.absolute(anchor.get("href"))
    sections = {key: _script_tables(html, name, doc=doc) or None for name, key in MATCH_SECTIONS
                if name not in ("serveNeut", "overview")}
    sections = {"overview": None, **sections}
    sections.update({key: _script_tables(html, f"{name}1", doc=doc) or None for name, key in PLAYER_SECTIONS})
    return {
        "name": text_of(anchor),
        "tour": refs.tour_of_link(link),
        "link": link,
        "charted_matches": _int(counted.group(1)) if counted else None,
        "charted_matches_by_surface": {s: surfaces.get(s) for s in ("hard", "clay", "grass", "carpet")},
        "contributors": contributors,
        **sections,
    }


_INDEX_RE = re.compile(r'<a href="(\d{8}-([MW])-[^"]+?)\.html">(\d{4}-\d{2}-\d{2}) ([^<]*?)</a>')
_INDEX_TEXT_RE = re.compile(r"^(.*) (\S+)\s*: (.+?) vs (.+?)(?: \((ATP|WTA)\))?$")


def parse_charting_index(html):
    """The charted match list -> every match, newest first as the page has
    them: {"id", "date", "tour", "tournament", "round", "player_1",
    "player_2", "link"}."""
    matches = []
    for match_id, letter, day, rest in _INDEX_RE.findall(html or ""):
        rest = text_of(LH.fromstring(f"<i>{rest}</i>")) if "&" in rest else text_of(rest)
        found = _INDEX_TEXT_RE.match(rest)
        matches.append({
            "id": match_id,
            "date": day,
            "tour": refs.TOUR_OF_LETTER[letter],
            "tournament": found.group(1) if found else rest or None,
            "round": found.group(2) if found else None,
            "player_1": found.group(3) if found else None,
            "player_2": found.group(4) if found else None,
            "link": refs.match_link(match_id),
        })
    return matches


def parse_charted_match(html, match_id=None):
    """A charted match page -> the header, the two players each with his or
    her five stat sections, the match-wide sections, and the point-by-point
    log (`points`). None when the page has no match heading."""
    doc = _doc(html)
    heading = _charting_heading(doc)
    if heading is None or " vs " not in text_of(heading):
        return None
    title = text_of(heading)
    found = re.match(r"^(\d{4}) (.*) (\S+): (.+?) vs (.+)$", title)
    anchors = heading.xpath(".//a")
    names = [found.group(4), found.group(5)] if found else [text_of(a) for a in anchors]
    links = {text_of(a): refs.absolute(a.get("href")) for a in anchors}
    result_line = _first(_of_class(doc, "p", "mcp-result"))      # the layout since 2026-12-23
    summary = text_of(result_line if result_line is not None else _first(heading.xpath("following::b[1]")))
    winner = score = None
    decided = re.match(r"^(.+?) d\. (.+)$", summary)
    if decided:
        winner = decided.group(1)
        loser = next((n for n in names if n != winner and decided.group(2).startswith(n)), None)
        score = decided.group(2)[len(loser):].strip() if loser else None
    charted_by = re.search(r"charted by\s*<b>(.*?)</b>", html, re.S)
    id_parts = re.match(r"^(\d{8})-([MW])-", match_id or "")
    players = []
    for index, name in enumerate(names[:2], 1):
        link = links.get(name)
        player = {"name": name, "link": link, "is_winner": (name == winner) if winner else None}
        player.update({key: _script_tables(html, f"{var}{index}", initials=True, doc=doc) or None
                       for var, key in PLAYER_SECTIONS})
        players.append(player)
    tour = refs.TOUR_OF_LETTER.get(id_parts.group(2)) if id_parts else refs.tour_of_link(
        next(iter(links.values()), ""))
    return {
        "id": match_id,
        "title": title,
        "date": iso_date(id_parts.group(1)) if id_parts else None,
        "tour": tour,
        "year": int(found.group(1)) if found else None,
        "tournament": found.group(2) if found else None,
        "round": found.group(3) if found else None,
        "winner": winner,
        "score": score or None,
        "charted_by": text_of(LH.fromstring(f"<i>{charted_by.group(1)}</i>")) if charted_by else None,
        "link": refs.match_link(match_id) if match_id else None,
        "players": players,
        **{key: _script_tables(html, var, sides=("player_1", "player_2"), doc=doc) or None
           for var, key in MATCH_SECTIONS},
        "points": _point_log(html, doc),
    }


def _point_log(html, doc=None):
    """The point-by-point table -> one dict per point, in playing order.
    The scores are as the site prints them, the server's side first."""
    root, _ = _charting_block(html, doc, "pointlog")
    if root is None:
        return []
    points = []
    for row in root.iter("tr"):
        cells = row.xpath("./td")
        if len(cells) < 5:
            continue
        server = text_of(cells[0])
        description = text_of(cells[4])
        if not server and not description:
            continue
        outcome = text_of(" ".join(text_of(b) for b in cells[4].iter("b"))) or None
        points.append({
            "number": len(points) + 1,
            "server": server or None,
            "sets": text_of(cells[1]) or None,
            "games": text_of(cells[2]) or None,
            "points": text_of(cells[3]) or None,
            "description": re.sub(r"\s+([,.;])", r"\1", description) or None,
            "outcome": outcome,
        })
    return points


# ---- reports -----------------------------------------------------------------------------

def _flat_player(row, key="player"):
    """A row whose `key` holds a player dict -> the row with the player's
    name, country and link as its own fields (a ranking row)."""
    player = row.pop(key, None) or {}
    flat = {"name": player.get("name"), "link": player.get("link")}
    country = row.pop("country", None) or player.get("country")
    return flat, country


def parse_rankings(html):
    """An official rankings report -> (rows, last update): [{"rank",
    "name", "country", "birth_date", "link"}]."""
    doc = _doc(html)
    table = _by_id(doc, "reportable")
    parsed = parse_table(table) if table is not None else None
    rows = []
    for row in (parsed or {}).get("rows", []):
        flat, country = _flat_player(row)
        rows.append({"rank": row.get("rank"), "name": flat["name"], "country": country,
                     "birth_date": row.get("birth_date"), "link": flat["link"]})
    return rows, _last_update(html)


_MONTH_YEAR_RE = re.compile(r"^([A-Z][a-z]{2}) (\d{4})$")


def _year_month(value):
    """"Apr 2026" -> "2026-04"; anything else as it is."""
    match = _MONTH_YEAR_RE.match(value) if isinstance(value, str) else None
    month = tables._MONTHS.get(match.group(1).lower()) if match else None
    return f"{match.group(2)}-{month:02d}" if month else value


def parse_elo(html):
    """One page of the Elo ratings (/cgi-bin/elo-ratings.cgi since
    2026-12-23: 100 players a page) -> (rows, last update). A row: the Elo
    rank, the player, age, the overall and per-surface ratings with their
    ranks, the peak and its month, the official rank and the log difference,
    as the page has them."""
    doc = _doc(html)
    table = _by_id(doc, "reportable")
    if table is None:
        table = _first(_of_class(doc, "table", "rt-table"))
    parsed = parse_table(table) if table is not None else None
    rows = []
    for row in (parsed or {}).get("rows", []):
        flat, _ = _flat_player(row)
        official = None
        for key in ("atp_rank", "wta_rank"):
            if key in row:
                official = row.pop(key)
        if "peak_month" in row:
            row["peak_month"] = _year_month(row["peak_month"])
        rest = {k: v for k, v in row.items() if k != "elo_rank" and not k.startswith("column_")}
        rows.append({"elo_rank": row.get("elo_rank"), "name": flat["name"], "link": flat["link"],
                     **rest, "official_rank": official})
    return rows, _last_update(html)


_SPAN_RE = re.compile(r"(\d[\d,]*)\s*(?:&ndash;|–|-)\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)")


def page_span(html):
    """The pager line of a paged list ("1–100 of 1599") -> (first row
    number, last row number, total); None when the page prints none."""
    doc = _doc(html)
    for line in _of_class(doc, "span", "ta-muted"):
        match = _SPAN_RE.search(text_of(line))
        if match:
            return tuple(int(group.replace(",", "")) for group in match.groups())
    return None


def _page_title(title):
    """A page's <title> without the site's name before or after it."""
    title = re.sub(r"\s*\|\s*Tennis Abstract\s*$", "", title or "")
    return re.sub(r"^(?:Tennis Abstract:\s*)+", "", title).strip() or None


_UPDATED_DAY_RE = re.compile(r"Updated ([A-Z][a-z]{2}) (\d{1,2}), (\d{4})")


def _last_update(html):
    """"Last update: 2026-12-14" (the reports) or "Updated Dec 14, 2026."
    (the Elo pages) -> "2026-12-14"."""
    match = re.search(r"Last update:\s*(\d{4}-\d{2}-\d{2})", html or "")
    if match:
        return match.group(1)
    match = _UPDATED_DAY_RE.search(html or "")
    month = tables._MONTHS.get(match.group(1).lower()) if match else None
    return f"{match.group(3)}-{month:02d}-{int(match.group(2)):02d}" if month else None


def _plain_rows(table):
    """A table without a header row -> its rows as lists of cell texts."""
    rows = []
    for row in tables.body_rows(table):
        cells = [text_of(c) or None for c in row.xpath("./td|./th")]
        if any(cells):
            rows.append(cells)
    return rows


def _prose(node):
    """A block's words, without those of a form inside it (a year picker) or
    of a fold's switch (the "Show more" / "Show less" of a <details>)."""
    parts = [node.text or ""]
    for child in node:
        # an HTML comment is no element (its tag is no text) and its words are not the page's
        if isinstance(child.tag, str) and child.tag not in (
                "select", "label", "input", "button", "script", "style", "summary"):
            parts.append(_prose(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _report_table(table, title, note):
    """One table of a report: read like all others when it has a header row
    of more than one column, else as `cells` (a grid of texts); None for a
    table with neither."""
    parsed = parse_table(table, title=title, note=note) if tables._header_cells(table) else None
    if parsed is not None and len(parsed["columns"]) > 1:
        parsed["cells"] = None
        return parsed
    cells = _plain_rows(table)
    if len(cells) > 1 and max(len(r) for r in cells) > 1:
        return {"id": table.get("id"), "title": title, "note": None,
                "columns": None, "rows": None, "totals": None, "cells": cells}
    return None


def _sectioned_report(intro, slug, title):
    """A report in the site's layout since 2026-12-23: an intro block (<h1>
    or <b> title, paragraphs, "Last update:" note), then either one table
    (id "reportable") or tiles, each a <section> with its own <h2> under a
    grid heading ("Top 10" + "Next Up" -> "Top 10: Next Up")."""
    main = intro.getparent()
    report_tables = []
    for table in main.iter("table"):
        if table.xpath(".//table"):
            continue
        section = _first(table.xpath("ancestor::section[1]"))
        heading = _first(section.xpath("./h2")) if section is not None else None
        table_title = text_of(heading.text or "") or None if heading is not None else None
        grid = _first(table.xpath('ancestor::div[contains(concat(" ", normalize-space(@class), " "), " ta-grid ")][1]'))
        group = _first(grid.xpath('preceding-sibling::*[1][self::h2]')) if grid is not None else None
        if group is not None and table_title:
            table_title = f"{text_of(group)}: {table_title}"
        notes = [text_of(p) for p in section.xpath('./p[contains(@class, "ta-note")]')] if section is not None else []
        parsed = _report_table(table, table_title, " ".join(n for n in notes if n) or None)
        if parsed is None:
            continue
        if not parsed["id"] and section is not None and section.get("id"):
            parsed["id"] = re.sub(r"-h$", "", section.get("id"))
        report_tables.append(parsed)
    paragraphs = [text_of(_prose(p)) for p in intro.xpath("./p") if not _has_class(p, "ta-note")]
    heading = _first(intro.xpath("./h1|./b"))
    return {
        "id": slug,
        "title": _page_title(title) or (text_of(heading) if heading is not None else None),
        "link": refs.report_link(slug) if slug else None,
        "last_update": _last_update(text_of(intro)),
        "description": " ".join(p for p in paragraphs if p) or None,
        "tables": report_tables,
    }


def parse_report(html, slug=None):
    """Any report page -> its title, introduction, last update and every
    table. A table with a header row is read like all others
    (tables.parse_table); a grid without one comes back as `cells`, a list
    of rows of texts. None when the page is the site's not-found page."""
    doc = _doc(html)
    title = text_of(_first(doc.xpath("//title")))
    if "404" in title and "Not Found" in title:
        return None
    intro = _first(_of_class(doc, "div", "ta-report-intro") + _of_class(doc, "section", "rt-intro"))
    if intro is not None:
        return _sectioned_report(intro, slug, title)
    report_tables = []
    for table in doc.iter("table"):
        if table.get("id") in ("footer", "top") or table.xpath(".//table"):
            continue
        if table.xpath("ancestor::*[@id='navbar' or @id='footer']"):
            continue
        heading = _first(table.xpath("preceding-sibling::*[self::h1 or self::h2 or self::h3 or self::b][1]"))
        table_title = text_of(heading) if heading is not None and len(text_of(heading)) < 120 else None
        small_print = None
        top_link = _first(heading.xpath(".//a[@href='#top']")) if heading is not None else None
        if top_link is not None:
            # The heading ends in a "Top" link back up; the site leaves the
            # heading open, so a line of small print can sit inside it too.
            table_title = tables._text_before(heading, top_link) or None
            small_print = text_of(_first(heading.xpath(".//i"))) or None
        parsed = parse_table(table, title=table_title) if tables._header_cells(table) else None
        if parsed is not None and len(parsed["columns"]) > 1:
            parsed["cells"] = None
            parsed["note"] = parsed["note"] or small_print
            report_tables.append(parsed)
            continue
        cells = _plain_rows(table)
        if len(cells) > 1 and max(len(r) for r in cells) > 1:
            report_tables.append({"id": table.get("id"), "title": table_title, "note": None,
                                  "columns": None, "rows": None, "totals": None, "cells": cells})
    intro = None
    for table in doc.iter("table"):
        if table.xpath(".//table") or table.get("id") in ("footer", "top"):
            continue
        if len(table.xpath(".//tr")) == 1 and len(text_of(table)) > 40:
            intro = text_of(table)
            break
    heading = _first(doc.xpath("//body//b"))
    return {
        "id": slug,
        "title": _page_title(title) or (text_of(heading) if heading is not None else None),
        "link": refs.report_link(slug) if slug else None,
        "last_update": _last_update(html),
        "description": intro,
        "tables": report_tables,
    }


_REPORT_LINK_RE = re.compile(r'<a[^>]+href="([^"]*?/reports/([A-Za-z0-9_\-]+)\.html)"[^>]*>(.*?)</a>', re.S)


_REPORT_WOMEN_RE = re.compile(r"wta|women", re.I)
_REPORT_MEN_RE = re.compile(r"atp|(?<![a-z])men|challenger", re.I)
_TOUR_WORD_RE = re.compile(r"\b(?:wta|atp|women|men|challengers?)\b", re.I)

# The home page lists some reports under a heading of its own, as one-word
# links ("Winners and Unforced Errors: Last 52 | Career"; "Match Charting
# Project Leaderboards: Career: Serve | Return ..."; "...and equally
# befuddling results from the Challenger tour"). Those take the title the
# report page gives itself, built from the report's id.
_REPORT_TITLES = (
    (re.compile(r"^mcp_leaders_(?P<stat>serve|return|rally|tactics)_(?P<who>women|men)_(?P<span>last52|career)$"),
     "Match Charting Project: {who} {stat} Leaders: {span}"),
    (re.compile(r"^winners_errors_leaders_(?P<who>women|men)_(?P<span>last52|career)$"),
     "{who} Winners and Errors Leaders: {span}"),
    (re.compile(r"^challenger_lottery_matches$"), "Challenger Lottery Matches"),
)
_REPORT_WHO = {"women": "Women's", "men": "Men's"}
_REPORT_SPAN = {"last52": "Last 52", "career": "Career"}


def _report_tour(slug, label, slugs):
    """wta / atp from the report's id; the men's report of a pair has the
    bare id and the women's adds "Wta" (countryRankings, countryRankingsWta);
    else what its label says; else null (a report of both tours)."""
    if _REPORT_WOMEN_RE.search(slug):
        return "wta"
    if _REPORT_MEN_RE.search(slug) or f"{slug}Wta" in slugs or f"{slug}_wta" in slugs:
        return "atp"
    if label and _REPORT_WOMEN_RE.search(label):
        return "wta"
    if label and _REPORT_MEN_RE.search(label):
        return "atp"
    return None


def _report_title(slug, label, tour):
    for pattern, template in _REPORT_TITLES:
        found = pattern.match(slug)
        if found:
            parts = found.groupdict()
            return template.format(who=_REPORT_WHO.get(parts.get("who"), ""), stat=(parts.get("stat") or "").title(),
                                   span=_REPORT_SPAN.get(parts.get("span"), ""))
    if label and tour and not _TOUR_WORD_RE.search(label):
        return f"{tour.upper()} {label}"                          # "Left-handers" -> "WTA Left-handers"
    return label


def parse_report_links(home, menu=None):
    """The report links of the home page and of the site menu
    (/navbar.js) -> [{"id", "title", "tour", "link"}], each report once, in
    the order they first appear. `title` is the menu's label where the menu
    has the report (it names the tour: "WTA Ranking Milestones"), else the
    home page's, with the tour put in front where the label leaves it out
    ("WTA Left-handers"); the leaderboards the home page lists as one-word
    links are titled the way their pages title themselves. `tour` comes from
    the report's id (wta / women, atp / men / challenger, or a women's twin
    of the same name), else its label; null for a report of both tours.
    Links inside HTML comments are stale and skipped."""
    order, labels = [], {}
    for which, source in (("home", home), ("menu", menu)):
        source = _COMMENT_RE.sub("", source or "")
        for link, slug, label in _REPORT_LINK_RE.findall(source):
            title = text_of(LH.fromstring(f"<i>{label}</i>")) if label.strip() else None
            title = re.sub(r"^[.\u2026\s]+", "", title or "") or None
            if slug not in labels:
                order.append(slug)
            labels.setdefault(slug, {}).setdefault(which, title)
    slugs = set(order)
    reports = []
    for slug in order:
        label = labels[slug].get("menu") or labels[slug].get("home")
        tour = _report_tour(slug, label, slugs)
        reports.append({"id": slug, "title": _report_title(slug, label, tour), "tour": tour,
                        "link": refs.report_link(slug)})
    return reports


# ---- tournaments -------------------------------------------------------------------------

_UPDATED_RE = re.compile(r"Updated:\s*([A-Z][a-z]{2}) (\d{1,2}), (\d{1,2}):(\d{2}) UTC")


def _page_header(doc):
    """The header block of a tournament or forecast page -> name, start
    date, surface, draw size, the "Updated:" stamp and the season link.
    Two layouts: <div class="ta-pagehead"> (every tournament page and the
    forecasts of events in progress since 2026-12-23: the <h1> holds the name
    and, in a <span class="ta-sub">, the page's kind; the stamp is a note
    under the upcoming matches) and the earlier <div id="bio"> one (forecast
    pages of events finished before then)."""
    box = _first(_of_class(doc, "div", "ta-pagehead"))
    if box is not None:
        heading = _first(box.xpath("./h1"))
        if heading is None:
            return None
        name = text_of(heading.text or "")
        meta = _first(_of_class(box, "div", "ta-meta"))
        text = " | ".join(text_of(node) for node in meta) if meta is not None else ""
        updated = _UPDATED_RE.search(" | ".join(text_of(n) for n in _of_class(doc, "p", "ta-note")))
    else:
        box = _by_id(doc, "bio")
        heading = _first(box.xpath(".//h1")) if box is not None else None
        if heading is None:
            return None
        name = text_of(heading)
        lines_node = _by_id(doc, "biog")
        text = ""
        if lines_node is not None:
            text = " | ".join(t.strip() for t in lines_node.itertext() if t.strip())
        updated = _UPDATED_RE.search(text)
    surface = re.search(r"Surface:\s*([A-Za-z ]+?)(?:\s*\||$)", text)
    draw = re.search(r"Draw:\s*(\d+)", text)
    start = long_date(text)
    season = _first(box.xpath('.//a[contains(@href, "season.cgi")]/@href'))
    return {
        "name": name,
        "start_date": start,
        "surface": surface.group(1).strip() if surface else None,
        "draw_size": int(draw.group(1)) if draw else None,
        "updated_at": _stamp(updated, start) if updated else None,
        "season_link": refs.absolute(season) if season else None,
    }


def _stamp(found, start):
    """"Dec 5, 09:30 UTC" beside a start date -> "2026-12-05T09:30:00Z": the
    page prints no year, so it is the first one that does not put the stamp
    before the tournament began."""
    month = tables._MONTHS.get(found.group(1).lower())
    if not month:
        return None
    year = int(start[:4]) if start else date.today().year
    try:
        stamp = datetime(year, month, int(found.group(2)), int(found.group(3)), int(found.group(4)))
        if start and stamp.date() < date.fromisoformat(start):
            stamp = stamp.replace(year=year + 1)
    except ValueError:
        return None
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def _ranked(cell, rank=None):
    player = tables.player_of(cell) if cell is not None else None
    if player is None:
        return None
    return {"name": player["name"], "country": player["country"], "seed": player["seed"],
            "entry": player["entry"], "rank": rank, "link": player["link"]}


_SIDE_KEYS = (("A%", "ace_percent"), ("1stIn", "first_serve_in_percent"), ("1st%", "first_serve_won_percent"),
              ("2nd%", "second_serve_won_percent"), ("BPSvd", "break_points_saved"))


def _percent(text):
    match = tables._PERCENT_RE.match(text or "")
    return number(match.group(1)) if match else None


def _results(table):
    """A results table ("<winner> d. <loser>" one match a row) -> [{"round",
    "date", "tie", "winner", "loser", "score", "dominance_ratio",
    "winner_stats", "loser_stats", "duration_minutes"}]. `date` and `tie`
    are printed for team events (Davis Cup) only."""
    labels = [text_of(c) for c in tables._header_cells(table)]

    def at(name):
        return labels.index(name) if name in labels else None

    stat_starts = [i for i, label in enumerate(labels) if label.endswith(": A%")]
    matches = []
    for row in tables.body_rows(table):
        cells = row.xpath("./td")
        texts = [text_of(c) for c in cells]
        verb = next((i for i, t in enumerate(texts) if t in ("d.", "vs", "vs.")), None)
        if verb is None or verb == 0 or verb + 1 >= len(cells):
            continue
        # The loser stands after the verb, behind his rank where the table prints one.
        loser = next((i for i in range(verb + 1, min(verb + 3, len(cells)))
                      if (labels[i] if i < len(labels) else "") == "" and texts[i]), verb + 1)

        def value(name):
            index = at(name)
            return texts[index] if index is not None and index < len(texts) else ""

        sides = []
        for start in stat_starts[:2]:
            side = {}
            for offset, (label, key) in enumerate(_SIDE_KEYS):
                text = texts[start + offset] if start + offset < len(texts) else ""
                side[key] = tables.ratio(text) if key == "break_points_saved" else _percent(text)
            sides.append(side if any(v is not None for v in side.values()) else None)
        sides += [None] * (2 - len(sides))
        matches.append({
            "round": value("Rd") or value("Round") or None,
            "date": iso_date(value("Date")),
            "tie": value("Tie") or None,
            "winner": _ranked(cells[verb - 1], _int(value("wRk"))),
            "loser": _ranked(cells[loser], _int(value("lRk"))),
            "is_played": texts[verb] == "d.",
            "score": value("Score") or None,
            "dominance_ratio": number(value("DR")),
            "winner_stats": sides[0],
            "loser_stats": sides[1],
            "duration_minutes": tables.minutes(value("Time")),
        })
    return matches


def _versus(table):
    """A table that sets two players side by side around "vs" (upcoming
    matches, probable matchups) -> [{"round", "player_1", "player_2",
    "head_to_head"}]; each player carries the rank and the chance printed on
    his or her side (`win_percent` or `reach_percent`)."""
    labels = [text_of(c) for c in tables._header_cells(table)]
    rows = []
    for row in tables.body_rows(table):
        cells = row.xpath("./td")
        texts = [text_of(c) for c in cells]
        # the middle cell says "vs", or (upcoming matches since 2026-12-23) is a <td class="vs"> with a bar
        middle = next((i for i, (t, c) in enumerate(zip(texts, cells)) if t in ("vs", "vs.") or _has_class(c, "vs")),
                      None)
        if middle is None:
            continue
        players = []
        for span in (range(0, middle), range(middle + 1, len(cells))):
            player, rank, chances = None, None, {}
            for i in span:
                label = labels[i] if i < len(labels) else ""
                if label == "Rk":
                    rank = _int(texts[i])
                elif label.endswith("%"):
                    # "Win%" before 2026-12-23, "Elo Win%" since: the same chance
                    chances["win_percent" if label.endswith("Win%") else tables.key_of(label)] = _percent(texts[i])
                elif label == "" and texts[i] and player is None:
                    player = _ranked(cells[i])
            if player is not None:
                player["rank"] = rank
                # A match with betting odds prints the market's chance ("Mkt%") beside the Elo one, after it
                # on the right side: the Elo chance is the one returned, on both sides.
                chance_key = "win_percent" if "win_percent" in chances or not chances else list(chances)[-1]
                player[chance_key] = chances.get(chance_key)
            players.append(player)

        def value(name):
            return texts[labels.index(name)] if name in labels and labels.index(name) < len(texts) else None

        rows.append({"round": value("Rd") or None, "player_1": players[0], "player_2": players[1],
                     "head_to_head": value("H2H") or None})
    return rows


def _forecast(table):
    """A forecast table -> [{"player", "rank", "chances"}]: `chances` is
    one {"round", "percent"} per round still to play, as the site labels it
    (R16, QF, SF, F, and W for the title): the percent chance of reaching it."""
    labels = [text_of(c) for c in tables._header_cells(table)]
    rows = []
    for row in tables.body_rows(table):
        cells = row.xpath("./td")
        if len(cells) < 3:
            continue
        chances = []
        rank = None
        player = None
        for i, cell in enumerate(cells):
            label = labels[i] if i < len(labels) else ""
            if label == "Player":
                player = tables.player_of(cell)
            elif label == "Rk":
                rank = _int(text_of(cell))
            elif label:
                chances.append({"round": label, "percent": _percent(text_of(cell))})
        if player:
            rows.append({"player": player, "rank": rank, "chances": chances})
    return rows


def _seed_outcomes(table):
    """The seed table (two blocks of Seed / Rank / Player / Outcome side by
    side) -> one row per seed, in seed order."""
    seeds = []
    for row in tables.body_rows(table):
        cells = row.xpath("./td")
        for start in range(0, len(cells), 5):
            block = cells[start:start + 4]
            if len(block) < 4 or not text_of(block[2]):
                continue
            player = tables.player_of(block[2]) or {}
            seeds.append({"seed": _int(text_of(block[0])), "rank": _int(text_of(block[1])),
                          "name": player.get("name"), "link": player.get("link"),
                          "outcome": text_of(block[3]) or None,
                          "is_champion": text_of(block[3]) == "Champion"})
    seeds.sort(key=lambda s: (s["seed"] is None, s["seed"] or 0))
    return seeds


def _extremes(doc):
    """The "Extreme Performances" lines -> [{"label", "value", "players"}].
    Each line is a <div> of <span class="ta-xp-l"> (the label), <b> (the
    figure) and <span class="ta-xp-m"> (the match it came from)."""
    heading = _by_id(doc, "extreme-perfs-h")
    section = heading.getparent() if heading is not None else None
    if section is None:
        return []
    extremes = []
    for label in _of_class(section, "span", "ta-xp-l"):
        line = label.getparent()
        value = text_of("".join((node.text_content() + " ") for node in line if node is not label))
        players = [{"name": text_of(a), "link": refs.absolute(a.get("href"))}
                   for a in line.iter("a") if tables.is_player_link(a.get("href"))]
        if text_of(label) and value:
            extremes.append({"label": text_of(label), "value": value, "players": players})
    return extremes


def _stat_summary_columns(columns):
    """The stat summary's columns as its rows carry them: the player as
    `name` (with `link`), the Entry column as `seed` and `entry`."""
    if not columns:
        return None
    described = []
    for column in columns:
        if column["key"] == "player":
            described.append({**column, "key": "name"})
        elif column["key"] == "entry":
            described.append({"key": "seed", "label": column["label"], "description": "Seed"})
            described.append({"key": "entry", "label": column["label"],
                              "description": "Method of entry (Q, LL, WC ...)"})
        else:
            described.append(column)
    return described


def parse_tournament(html, tour="atp"):
    """A tournament's results page -> its header, the one-paragraph summary,
    main-draw and qualifying results, seed outcomes, every player's stat
    summary and the extreme performances. A team event (Davis Cup) prints its
    top-group ties as `results` and the rest as `other_results`. None when
    the page has no tournament header or no table."""
    doc = _doc(html)
    header = _page_header(doc)
    found = {t.get("id"): t for t in _data_tables(doc) if t.get("id")}
    if header is None or not found:
        return None         # the site's not-found page has the header and no table
    summary = _first(doc.xpath('//p[contains(@class, "ta-summary")]'))
    stats = parse_table(found["stat-summaries"]) if "stat-summaries" in found else None
    stat_rows, stat_totals = [], []
    for source, target in (((stats or {}).get("rows", []), stat_rows), ((stats or {}).get("totals", []), stat_totals)):
        for row in source:
            player = row.pop("player", None) or {}
            seed, entry = tables.seed_entry(row.pop("entry", None))     # the Entry column: a seed number or Q / LL / WC
            target.append({"name": player.get("name"), "link": player.get("link"), "seed": seed, "entry": entry,
                           **row})
    main = found.get("singles-results") if "singles-results" in found else found.get("wg-results")
    # the seeds stand in two tables side by side: "seed-outcomes" and "seed-outcomes-2"
    seed_tables = [t for i, t in found.items() if i == "seed-outcomes" or i.startswith("seed-outcomes-")]
    seeds = sorted((s for t in seed_tables for s in _seed_outcomes(t)),
                   key=lambda s: (s["seed"] is None, s["seed"] or 0))
    known = {"singles-results", "wg-results", "qual-results", "other-results", "stat-summaries",
             *(t.get("id") for t in seed_tables)}
    canonical = _first(doc.xpath('//link[@rel="canonical"]/@href'))
    return {
        "id": refs.tournament_id_of_link(canonical) if canonical else None,
        "name": header["name"],
        "tour": tour,
        "link": refs.absolute(canonical) if canonical else None,
        "start_date": header["start_date"],
        "surface": header["surface"],
        "draw_size": header["draw_size"],
        "season_link": header["season_link"],
        "summary": text_of(summary) or None if summary is not None else None,
        "results": _results(main) if main is not None else [],
        "qualifying_results": _results(found["qual-results"]) if "qual-results" in found else [],
        "other_results": _results(found["other-results"]) if "other-results" in found else [],
        "seed_outcomes": seeds,
        "stat_summaries": stat_rows,
        "stat_summary_totals": stat_totals,
        "stat_summary_columns": _stat_summary_columns((stats or {}).get("columns")),
        "extreme_performances": _extremes(doc),
        "other_tables": [parse_table(t, title=_heading(doc, i)) for i, t in found.items() if i not in known],
    }


def parse_season(html, tour="atp"):
    """A season page -> every tournament of the year once, in the page's
    order: {"id", "name", "category", "start_date", "surface", "winner",
    "runner_up", "score", "link"}. `category` is the page's own grouping
    (majors, tour, challengers, futures). The page lists each major again
    among the tour events; it is returned once, as `majors`, the first group
    it stands in. None when the page has no tournament table."""
    doc = _doc(html)
    tournaments, seen = [], set()
    seen_tables = 0
    for table in _data_tables(doc):
        parsed = parse_table(table)
        if parsed is None:
            continue
        seen_tables += 1
        for row in parsed["rows"]:
            link = row.get("tournament_link")
            event_id = refs.tournament_id_of_link(link)
            key = event_id or link or (row.get("tournament"), row.get("date"))
            if key in seen:
                continue
            seen.add(key)
            tournaments.append({
                "id": event_id,
                "name": row.get("tournament"),
                "category": table.get("id"),
                "start_date": row.get("date"),
                "surface": row.get("surface"),
                "winner": _slim(row.get("winner")),
                "runner_up": _slim(row.get("runner_up")),
                "score": row.get("score"),
                "link": link,
            })
    return tournaments if seen_tables else None


def _slim(player):
    """A player dict without the seed and entry a table does not print."""
    if not isinstance(player, dict):
        return {"name": player, "country": None, "link": None} if player else None
    return {"name": player.get("name"), "country": player.get("country"), "link": player.get("link")}


_EVENT_SECTIONS = (("women-events", "wta"), ("men-events", "atp"))
_FAVORITE_RE = re.compile(r",\s*([\d.]+)%")


def _event_level(group):
    """A group heading of the home page's tournament lists -> the level:
    "challenger", "itf" or "tour" (WTA, WTA 125, ATP ...)."""
    group = (group or "").lower()
    if "challenger" in group:
        return "challenger"
    if "itf" in group:
        return "itf"
    return "tour" if group else None


def parse_current(html):
    """The home page's tournament lists -> the tournaments in progress:
    {"id", "name", "tour", "level", "favorite", "link"}. `id` is what
    /tennis-abstract/tournaments/forecast takes. Since 2026-12-23 the page
    has a "Women's Tournaments" and a "Men's Tournaments" panel, each a run
    of <div class="ta-group"> headings ("ITF", "Challengers" ...) and <div
    class="ta-event"> lines. None when the page has neither panel."""
    doc = _doc(html)
    panels = [(section, tour) for section_id, tour in _EVENT_SECTIONS
              for section in doc.xpath(f'//section[@id="{section_id}"]')]
    if not panels:
        return None
    current = []
    for section, tour in panels:
        level = None
        for node in section.xpath('.//div[contains(@class, "ta-group") or contains(@class, "ta-event")]'):
            if _has_class(node, "ta-group"):
                level = _event_level(text_of(node))
                continue
            if not _has_class(node, "ta-event"):
                continue
            anchor = _first(node.xpath('.//a[contains(@href, "/current/")]'))
            slug = re.search(r"/current/([^/?#]+?)\.html", anchor.get("href") or "") if anchor is not None else None
            if not slug:
                continue
            favorite = None
            box = _first(_of_class(node, "div", "ta-event-fav"))
            picked = _first(box.xpath(".//a[@href]")) if box is not None else None
            if picked is not None:
                chance = _FAVORITE_RE.search(text_of(box))
                favorite = {"name": text_of(picked) or None,
                            "win_percent": number(chance.group(1)) if chance else None,
                            "link": refs.absolute(picked.get("href"))}
            current.append({"id": slug.group(1), "name": text_of(anchor) or None, "tour": tour,
                            "level": level, "favorite": favorite, "link": refs.absolute(anchor.get("href"))})
    return current


def parse_forecast(html, slug=None):
    """A tournament's forecast page -> its header, the upcoming matches with
    each player's chance, the current forecast (every player's chance of
    reaching each round), the forecasts archived before each earlier round,
    the probable later matchups and the results so far. None when the page
    has no tournament header (the site's not-found page)."""
    doc = _doc(html)
    header = _page_header(doc)
    if header is None:
        return _old_forecast(doc, html, slug)
    found = {t.get("id"): t for t in _data_tables(doc) if t.get("id")}
    title = text_of(_first(doc.xpath("//title")))
    name = re.sub(r"\s*Forecast (?:&|and) Results\s*$", "", header["name"]) or None
    archived = [{"before_round": table_id.split("-", 1)[1], "rows": _forecast(table)}
                for table_id, table in found.items()
                if table_id.startswith("forecast-") and table_id != "forecast-current"]
    probable = [{"round": table_id.split("-", 1)[1], "matchups": _versus(table)}
                for table_id, table in found.items() if table_id.startswith("probable-")]
    known = {"upcoming", "main-results", "qual-results", "forecast-current"}
    others = [parse_table(t, title=_heading(doc, i)) for i, t in found.items()
              if i not in known and not i.startswith(("forecast-", "probable-"))]
    current = _forecast(found["forecast-current"]) if "forecast-current" in found else []
    results = _results(found["main-results"]) if "main-results" in found else []
    return {
        "id": slug,
        "name": name,
        "tour": _forecast_tour(slug, name, [header["season_link"]], current, results),
        "link": refs.forecast_link(slug) if slug else None,
        "start_date": header["start_date"],
        "surface": header["surface"],
        "draw_size": header["draw_size"],
        "updated_at": header["updated_at"],
        "season_link": header["season_link"],
        "title": _page_title(title),
        "upcoming_matches": _versus(found["upcoming"]) if "upcoming" in found else [],
        "forecast": current,
        "archived_forecasts": archived,
        "probable_matchups": probable,
        "results": results,
        "qualifying_results": _results(found["qual-results"]) if "qual-results" in found else [],
        "other_tables": [t for t in others if t],
    }


_FORECAST_WOMEN_RE = re.compile(r"WTA|[Ww]omen")
# "Men" as a word of its own: a capital inside an id (2026WimbledonMenForecast) or the start of a word,
# never the end of a town's name (2026W50Jiangmen, a women's ITF event, is not a men's one).
_FORECAST_MEN_RE = re.compile(r"ATP|Challenger|(?:Men|(?<![A-Za-z])men)(?=Forecast|'s\b|s'|\b)")


def _forecast_tour(slug, name, links, forecast, results):
    """A forecast page's tour: what its id or its heading says (2026WTAAngers125,
    "2026 Wimbledon Men's Draw Forecast", 2026TemucoChallenger), else whose
    pages its season and player links open. Never the page's other text: its
    search script names the women's player page on men's pages too.
    Women are asked first ("Women" holds "men")."""
    for text in (slug or "", name or ""):
        if _FORECAST_WOMEN_RE.search(text):
            return "wta"
        if _FORECAST_MEN_RE.search(text):
            return "atp"
    players = [row.get("player") for row in forecast or []]
    players += [match.get(side) for match in results or [] for side in ("winner", "loser")]
    hrefs = [link or "" for link in links] + [(p or {}).get("link") or "" for p in players]
    if any("wplayer.cgi" in h or "wseason.cgi" in h for h in hrefs):
        return "wta"
    if any("player.cgi" in h or "season.cgi" in h for h in hrefs):
        return "atp"
    return None


# ---- forecast pages in the site's earlier layout -----------------------------------------

_OLD_ROUNDS = (("proj128", "R128"), ("proj64", "R64"), ("proj32", "R32"), ("proj16", "R16"),
               ("proj8", "QF"), ("proj4", "SF"), ("proj2", "F"))


def _old_forecast_rows(table):
    """A forecast table of the earlier layout (labels in the first row, the
    country in round brackets) -> the rows _forecast gives."""
    rows = table.xpath(".//tr")
    if len(rows) < 2:
        return []
    labels = [text_of(c) for c in rows[0].xpath("./td|./th")]
    forecast = []
    for row in rows[1:]:
        cells = row.xpath("./td")
        if [text_of(c) for c in cells] == labels:
            continue                                # the page repeats the label row before every eighth of the draw
        player = tables.player_of(cells[0]) if cells else None
        if not player:
            continue
        country = re.search(r"\(([A-Z]{3})\)\s*$", text_of(cells[0]))
        if country:
            player["country"] = country.group(1)
            player["name"] = re.sub(r"\s*\([A-Z]{3}\)\s*$", "", player["name"] or "") or player["name"]
        chances = [{"round": labels[i], "percent": _percent(text_of(cell))} for i, cell in enumerate(cells)
                   if 0 < i < len(labels) and labels[i]]
        forecast.append({"player": player, "rank": None, "chances": chances})
    return forecast


def _old_results(source):
    """The "Completed Matches" lines of the earlier layout ("F: (2)A (ESP)
    d. (3)B (USA) 7-6(5) 7-5") -> the rows _results gives, without stats."""
    matches = []
    for line in re.split(r"<br\s*/?>", source or ""):
        if " d. " not in text_of(LH.fromstring(f"<i>{line}</i>")) if line.strip() else True:
            continue
        round_name = re.match(r"^\s*(\w+):\s*", line)
        if round_name:
            line = line[round_name.end():]
        cell = LH.fragment_fromstring(line, create_parent="div")
        verb, left, right = _matchup(cell)
        if verb != "d." or not left or not right:
            continue
        score = re.search(r"\([A-Z]{3}\)\s+([^()]*\d.*|W/?O.*|RET.*)$", text_of(cell).split(" d. ", 1)[1])
        matches.append({
            "round": round_name.group(1) if round_name else None, "date": None, "tie": None,
            "winner": {**_public(left[0]), "rank": None}, "loser": {**_public(right[0]), "rank": None},
            "is_played": True, "score": score.group(1).strip() if score else None, "dominance_ratio": None,
            "winner_stats": None, "loser_stats": None, "duration_minutes": None,
        })
    return matches


def _old_forecast(doc, html, slug):
    """A forecast page in the layout the site used before its redesign
    (pages of finished tournaments are still served this way): the forecast
    tables are script strings (`projCurrent`, `proj16` ...) or one plain
    table, the results are lines of text. Same shape as parse_forecast, with
    null where the old page prints nothing. None for the not-found page."""
    heading = _first(doc.xpath("//body//h2"))
    title = text_of(_first(doc.xpath("//title")))
    if heading is None or ("404" in title and "Not Found" in title):
        return None

    def table_of(name):
        source = js_string(html, name)
        if not source or "<table" not in source:
            return []
        return _old_forecast_rows(_first(LH.fragment_fromstring(source, create_parent="div").xpath(".//table")))

    current = table_of("projCurrent")
    if not current:
        plain = _first(heading.xpath("following::table[1]"))
        current = _old_forecast_rows(plain) if plain is not None else []
    archived = [{"before_round": label, "rows": table_of(name)} for name, label in _OLD_ROUNDS]
    results = _old_results(js_string(html, "completedSingles"))
    if not current and not results:
        return None
    # The old page lists the qualifying rounds (Q1, Q2 ...) under the main draw in the same block.
    qualifying = [m for m in results if re.match(r"^Q\d", m["round"] or "")]
    results = [m for m in results if not re.match(r"^Q\d", m["round"] or "")]
    name = text_of(heading) or None
    return {
        "id": slug,
        "name": name,
        "tour": _forecast_tour(slug, name, [], current, results + qualifying),
        "link": refs.forecast_link(slug) if slug else None,
        "start_date": None, "surface": None, "draw_size": None, "updated_at": None, "season_link": None,
        # A Grand Slam draw page titles itself "... Draw Forecast Forecast".
        "title": re.sub(r"\b(Forecast)(?:\s+\1\b)+", r"\1", _page_title(title) or "") or None,
        "upcoming_matches": [],
        "forecast": current,
        "archived_forecasts": [a for a in archived if a["rows"]],
        "probable_matchups": [],
        "results": results,
        "qualifying_results": qualifying,
        "other_tables": [],
    }
