"""Any Tennis Abstract table -> columns and typed rows.

The site prints every statistic as a sortable HTML table (class
"tablesorter"): on the player page, in a tournament's results, in the
reports, and inside the script strings of the charting pages. They share
one grammar, read here once:

  * header   the label as printed ("1stIn"), the definition the site shows
             on hover (the header's `title`), and a snake_case key. A header
             written "1st: Unret%" opens a group: its key and the keys of
             the repeated labels after it carry the group ("first_...").
             A label repeated outside a group carries the column before it
             ("TB", "W", "L" -> tiebreaks, tiebreaks_wins, tiebreaks_losses).
  * cells    typed per column, so a column never mixes types:
               "1,234" / "1.25"        number
               "8.3%"                  number (the key says percent)
               "0/1", "67% (8/12)"     {"percent", "won", "total"}
               "72  (76%)"             {"count", "percent"}
               "29 (12/10)" under "Winners (FH/BH)"
                                       {"total", "forehand", "backhand"}
               "24-Nov-2026"           "2026-11-24"
               "1:35" under Time       minutes (95)
               "110-23" under "W-L"    {"won", "lost"}
               "", "-"                 null
             anything else stays text.
  * players  a cell that links a player's page becomes {"name", "country",
             "seed", "entry", "link"} ("(2)Carlos Alcaraz [ESP]").
  * links    another link in a cell is kept beside it as "<key>_link". The
             site's filter links (player-classic.cgi?...&f=) answer a
             challenge to every client and are dropped.
  * totals   a row printed all in bold without a link ("Career (300
             matches)", "All Main Draw Players"), or one the page marks as a
             total (<tr class="total">, a <tfoot> row), goes to `totals`, not
             `rows`.
"""
import re

from tennis_abstract import refs

_SPACE_RE = re.compile(r"\s+")
_COUNTED_RE = re.compile(r"(?:-+|\s+)%$")     # "Won---%", and since 2026-12-23 "Won %": a count with its percent
_RALLY_RANGE_RE = re.compile(r"^\d+\s?(?:-\s?\d+|\+|\s+plus\b)")
# Labels whose "2/0" is two counts side by side, not a share of a total.
_TEXT_LABELS = {"FH/BH"}
# Labels that belong to the group opened before them although they repeat nothing.
_GROUPED_LABELS = {"D Wide%", "A Wide%", "BP Wide%", "DTL Wnr%", "IO Wnr%", "Wnr%"}
_NUMBER_RE = re.compile(r"^[+-]?\d[\d,]*(?:\.\d+)?$|^[+-]?\.\d+$")
_PERCENT_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s?%$")
_FRACTION_RE = re.compile(r"^(\d+)\s?/\s?(\d+)$")
_PERCENT_FRACTION_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s*\((\d+)/(\d+)\)$")
_COUNT_PERCENT_RE = re.compile(r"^(\d[\d,]*)\s*\((?:([+-]?\d+(?:\.\d+)?)|-)%\)$")
_COUNT_SPLIT_RE = re.compile(r"^(\d+)\s*\((\d+)/(\d+)\)$")
_DASH_FRACTION_RE = re.compile(r"^-\s*\((\d+)/(\d+)\)$")
_WON_LOST_RE = re.compile(r"^(\d+)-(\d+)$")
_DAY_MONTH_YEAR_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DURATION_RE = re.compile(r"^(\d+):(\d\d)$")
_SEED_RE = re.compile(r"^\(([^)]{1,6})\)\s*")
_COUNTRY_RE = re.compile(r"\[([A-Z]{3})\]")
_RESULT_RE = re.compile(r"^([WL])\s+vs\.?\s+(.*)$")
_ENTRIES = {"WC", "Q", "LL", "PR", "SE", "ALT", "Alt", "SR", "JE", "ITF", "CO", "S", "W", "IP", "JR"}

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

_NULLS = {"", "-", "--", "—", "–", "n/a", "N/A", "NA"}

# Labels the site repeats on many tables -> the key they get everywhere.
# Anything else is keyed from its own text (key_of).
KEYS = {
    "M": "matches", "W": "wins", "L": "losses", "Win%": "win_percent",
    "Set W-L": "sets", "Set%": "set_win_percent",
    "Game W-L": "games", "Game%": "game_win_percent",
    "TB W-L": "tiebreaks", "TB": "tiebreaks", "TB%": "tiebreak_win_percent",
    "MS": "matches_with_stats", "Hld%": "hold_percent", "Brk%": "break_percent",
    "A%": "ace_percent", "Ace%": "ace_percent", "DF%": "double_fault_percent",
    "A": "aces", "DF": "double_faults",
    "1stIn": "first_serve_in_percent", "1st%": "first_serve_won_percent",
    "2nd%": "second_serve_won_percent",
    "SPW": "serve_points_won_percent", "RPW": "return_points_won_percent",
    "TPW": "total_points_won_percent", "DR": "dominance_ratio",
    "BPSvd": "break_points_saved", "BPSvd%": "break_points_saved_percent",
    "BPCnv%": "break_points_converted_percent", "BPConv%": "break_points_converted_percent",
    "BPFaced": "break_points_faced", "BPEarned": "break_points_earned",
    "Rd": "round", "Rk": "rank", "vRk": "opponent_rank", "Cty": "country", "Yrs": "years",
    "Pts": "points", "Time": "duration_minutes", "Mtgs": "meetings", "H2H": "head_to_head",
    "hElo": "hard_elo", "cElo": "clay_elo", "gElo": "grass_elo", "hElo Rank": "hard_elo_rank",
    "cElo Rank": "clay_elo_rank", "gElo Rank": "grass_elo_rank", "Birthdate": "birth_date",
    "Wnr/Pt": "winners_per_point_percent", "UFE/Pt": "unforced_errors_per_point_percent",
    "UFEs": "unforced_errors", "Unret%": "unreturned_percent", "<=3 W%": "won_within_3_shots_percent",
    "RiP W%": "return_in_play_won_percent", "RiP%": "return_in_play_percent",
    "1st": "first", "2nd": "second",
    "D-Lo": "doubles_elo", "D-Lo Rank": "doubles_elo_rank",
    "BPSaved": "break_points_saved", "RPW%": "return_points_won_percent",
    # The Match Charting Project's short labels.
    "Wnrs": "winners", "Wnr": "winners", "FcdE": "forced_errors", "UFE": "unforced_errors",
    "UnfErr": "unforced_errors", "Unret": "unreturned", "Unr": "unreturned", "<=3W": "won_within_3_shots",
    "PtsW": "points_won", "RlyWnr": "rally_winners", "RlyFcd": "rally_forced_errors",
    "SvWnr": "serve_winners", "inPlay": "in_play", "inPlayW": "in_play_won", "RtbleW": "returnable_won",
    "Shlw": "shallow", "V Deep": "very_deep", "IndFcd": "induced_forced_errors",
    "InduceFcd": "induced_forced_errors", "PtEnd": "point_ending", "PtEnding": "point_ending",
    "inPtsW": "in_points_won", "inPtsL": "in_points_lost", "inPtsWon": "in_points_won",
    "inPtsLost": "in_points_lost", "AvgRally": "average_rally_length", "RallyLen": "rally_length",
    "rallyLen": "rally_length", "w&d": "wide_and_deep", "unk": "unknown", "T": "down_the_t",
    # The player page's "Elo Forecasts and Betting Odds" table (since the 2026-12-23 layout).
    "vElo": "opponent_elo", "sElo": "surface_elo", "v-sElo": "opponent_surface_elo",
    "sElo W%": "surface_elo_win_percent", "Odds W%": "odds_win_percent", "vOdds": "opponent_odds",
}

_KEY_WORDS = (
    (re.compile(r"<="), " lte "), (re.compile(r">="), " gte "), (re.compile(r"%"), " percent "),
    (re.compile(r"\+"), " plus "), (re.compile(r"&"), " and "), (re.compile(r"\b1st"), "first "),
    (re.compile(r"\b2nd"), "second "), (re.compile(r"\b3rd"), "third "),
)


def text_of(node):
    """A node's text with every run of whitespace (non-breaking too) as one space."""
    if node is None:
        return ""
    value = node if isinstance(node, str) else node.text_content()
    return _SPACE_RE.sub(" ", value.replace("\xa0", " ").replace("‑", "-")).strip()


def key_of(label):
    """A header label -> its snake_case key ("Rally Wnr/Pt" -> "rally_wnr_pt")."""
    label = text_of(label)
    if label in KEYS:
        return KEYS[label]
    counted = _COUNTED_RE.search(label)
    if counted:                                   # "Won---%": a count with its percent
        label = label[:counted.start()]
        if label in KEYS:
            return re.sub(r"_percent$", "", KEYS[label])
    for pattern, word in _KEY_WORDS:
        label = pattern.sub(word, label)
    ranged = _RALLY_RANGE_RE.match(label)             # "1-3 W%", "10+": a range of rally lengths
    label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return f"rally_{key}" if ranged else key


def iso_date(value):
    """"24-Nov-2026" / "20261124" / "2026-11-24" -> "2026-11-24"; None for
    anything else and for a day or month of 00."""
    value = text_of(str(value)) if value is not None else ""
    match = _DAY_MONTH_YEAR_RE.match(value)
    if match:
        month = _MONTHS.get(match.group(2).lower())
        return f"{match.group(3)}-{month:02d}-{int(match.group(1)):02d}" if month else None
    if _ISO_DATE_RE.match(value):
        return value
    if re.match(r"^\d{8}$", value):
        year, month, day = value[:4], value[4:6], value[6:]
        if "01" <= month <= "12" and "01" <= day <= "31" and year > "1800":
            return f"{year}-{month}-{day}"
    return None


def number(value):
    """"1,234" -> 1234, "1.25" -> 1.25; None when the text is not a number."""
    value = text_of(str(value)) if value is not None else ""
    if not _NUMBER_RE.match(value):
        return None
    value = value.replace(",", "")
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return None


def minutes(value):
    """"1:35" -> 95; None when the text is not hours:minutes."""
    match = _DURATION_RE.match(text_of(value or ""))
    return int(match.group(1)) * 60 + int(match.group(2)) if match else None


def ratio(value):
    """"0/1" / "67% (8/12)" / "66.6%" -> {"percent", "won", "total"}; the
    percent is worked out when the site prints the two counts alone."""
    value = text_of(value or "")
    match = _PERCENT_FRACTION_RE.match(value)
    if match:
        return {"percent": number(match.group(1)), "won": int(match.group(2)), "total": int(match.group(3))}
    match = _DASH_FRACTION_RE.match(value)
    if match:
        return {"percent": None, "won": int(match.group(1)), "total": int(match.group(2))}
    match = _FRACTION_RE.match(value)
    if match:
        won, total = int(match.group(1)), int(match.group(2))
        return {"percent": round(100.0 * won / total, 1) if total else None, "won": won, "total": total}
    match = _PERCENT_RE.match(value)
    if match:
        return {"percent": number(match.group(1)), "won": None, "total": None}
    return None


def is_player_link(href):
    return (bool(href) and "player.cgi?" in href and "-classic" not in href and "-more" not in href
            and "&f=" not in href and "&q=" not in href)


def _is_noise_link(href):
    return (not href or href.startswith("#") or href.startswith("javascript")
            or ("player" in href and ".cgi" in href and ("&f=" in href or "&q=" in href)))


def player_of(cell):
    """A cell naming one player -> {"name", "country", "seed", "entry",
    "link"}: "(2)Carlos Alcaraz [ESP]" with its link. The seed is a number,
    the entry a code (WC, Q, LL ...). `cell` is an element; None when it
    holds no text."""
    link = None
    name = None
    before = ""
    for anchor in cell.iter("a"):
        if is_player_link(anchor.get("href")):
            link = refs.absolute(anchor.get("href"))
            name = text_of(anchor)
            before = _text_before(cell, anchor)
            break
    full = text_of(cell)
    full = re.sub(r"\[\s*yr\s*\|\s*ev\s*\]", "", full).strip()
    if not full:
        return None
    country = _COUNTRY_RE.search(full)
    seed = entry = None
    lead = _SEED_RE.match(before if name else full)
    if lead:
        seed, entry = seed_entry(lead.group(1))
    if name is None:
        name = _COUNTRY_RE.sub("", _SEED_RE.sub("", full)).strip()
    return {"name": name or None, "country": country.group(1) if country else None,
            "seed": seed, "entry": entry, "link": link}


def seed_entry(value):
    """"2" -> (2, None); "WC" -> (None, "WC"); "5/WC" -> (5, "WC"). A
    number is read like its text: an Entry column that holds seeds alone (a
    Tour Finals' stat summary) is a column of numbers."""
    seed = entry = None
    for part in re.split(r"[/,\s]+", text_of(str(value)) if value is not None else ""):
        if part.isdigit():
            seed = int(part)
        elif part:
            entry = part
    return seed, entry


def _text_before(cell, anchor):
    """The cell's text that stands before `anchor`."""
    parts = [cell.text or ""]
    for node in cell.iter():
        if node is cell:
            continue
        if node is anchor:
            break
        parts.append(node.text or "")
        parts.append(node.tail or "")
    return text_of("".join(parts))


def _is_bold(cell):
    """True when the whole text of the cell is printed bold."""
    bold = "".join(text_of(b) for b in cell.iter("b", "strong"))
    return bool(bold) and len(bold) >= len(text_of(cell).replace(" ", "")) - 1


# ---- column kinds -----------------------------------------------------------------------

def _kind(texts, key, label):
    """The one type a column's cells are read as."""
    values = [t for t in texts if t not in _NULLS]
    if not values:
        return "text"
    if key == "duration_minutes" or label == "Time":
        if all(_DURATION_RE.match(v) for v in values):
            return "minutes"
    if label in _TEXT_LABELS:
        return "text"
    if all(_NUMBER_RE.match(v) for v in values):
        return "number"
    if all(_PERCENT_RE.match(v) for v in values):
        return "percent"
    if "(FH/BH)" in label and all(_COUNT_SPLIT_RE.match(v) or _NUMBER_RE.match(v) for v in values):
        return "count_split"
    # "- (0/0)" counts too: a player without a tiebreak in any listed match has nothing else under "TB SPW".
    if any(_FRACTION_RE.match(v) or _PERCENT_FRACTION_RE.match(v) or _DASH_FRACTION_RE.match(v)
           for v in values) and all(
            _FRACTION_RE.match(v) or _PERCENT_FRACTION_RE.match(v) or _PERCENT_RE.match(v)
            or _DASH_FRACTION_RE.match(v) for v in values):
        return "ratio"
    if any(_COUNT_PERCENT_RE.match(v) for v in values) and all(
            _COUNT_PERCENT_RE.match(v) or _NUMBER_RE.match(v) for v in values):
        return "count_percent"
    if all(_DAY_MONTH_YEAR_RE.match(v) or _ISO_DATE_RE.match(v) for v in values):
        return "date"
    if label.endswith("W-L") and all(_WON_LOST_RE.match(v) for v in values):
        return "won_lost"
    return "text"


def _typed(text, kind):
    if text in _NULLS:
        return None
    if kind == "number":
        return number(text)
    if kind == "percent":
        match = _PERCENT_RE.match(text)
        return number(match.group(1)) if match else None
    if kind == "ratio":
        return ratio(text)
    if kind == "count_percent":
        match = _COUNT_PERCENT_RE.match(text)
        if match:
            return {"count": number(match.group(1)),
                    "percent": number(match.group(2)) if match.group(2) else None}
        return {"count": number(text), "percent": None}
    if kind == "count_split":
        match = _COUNT_SPLIT_RE.match(text)
        if match:
            return {"total": int(match.group(1)), "forehand": int(match.group(2)), "backhand": int(match.group(3))}
        return {"total": number(text), "forehand": None, "backhand": None}
    if kind == "date":
        return iso_date(text)
    if kind == "minutes":
        return minutes(text)
    if kind == "won_lost":
        match = _WON_LOST_RE.match(text)
        return {"won": int(match.group(1)), "lost": int(match.group(2))} if match else None
    return text


# ---- headers ----------------------------------------------------------------------------

def _header_cells(table):
    rows = table.xpath("./thead/tr") or table.xpath("./tr[th]") or table.xpath("./tbody/tr[th]")
    if not rows:
        return []
    return rows[-1].xpath("./th|./td")


def _columns(header_cells):
    """[{key, label, description}] with unique keys (the grouping rule of
    the module docstring)."""
    columns, used, group, previous = [], set(), None, None
    for index, cell in enumerate(header_cells):
        label = text_of(cell)
        titled = cell.xpath(".//*[@title]")
        description = (text_of(titled[0].get("title")) or None) if titled else None
        base = label
        opened = None
        if ": " in label and not label.endswith(":"):
            head, base = label.split(": ", 1)
            opened = key_of(head)
        key = key_of(base) or f"column_{index + 1}"
        if opened:
            group = opened
            key = f"{group}_{key}"
        elif group and label in _GROUPED_LABELS and f"{group}_{key}" not in used:
            key = f"{group}_{key}"
        elif key in used:
            for prefix in (group, previous):
                if prefix and f"{prefix}_{key}" not in used:
                    key = f"{prefix}_{key}"
                    break
            else:
                serial = 2
                while f"{key}_{serial}" in used:
                    serial += 1
                key = f"{key}_{serial}"
        else:
            previous = key
        used.add(key)
        columns.append({"key": key, "label": label or None, "description": description})
    return columns


# ---- the table --------------------------------------------------------------------------

def body_rows(table):
    """The table's data rows (those with <td> cells), header rows left out."""
    return [tr for tr in table.iter("tr") if tr.xpath("./td") and not tr.xpath("ancestor::thead")
            and _owner(tr) is table]


def _owner(row):
    node = row.getparent()
    while node is not None and node.tag != "table":
        node = node.getparent()
    return node


def parse_table(table, title=None, note=None, first_key=None, totals=True, hooks=None):
    """One <table> element -> {"id", "title", "note", "columns", "rows",
    "totals"} (the module docstring says how cells are read). `first_key`
    renames the first column (the charting tables print their title there);
    `totals=False` keeps every row in `rows`. `hooks` reads chosen columns
    another way: {column index: (fn(cell element) -> dict merged into the
    row, [the columns that dict adds])}.
    None for a table without a header row or without data rows."""
    header = _header_cells(table)
    if not header:
        return None
    columns = _columns(header)
    if first_key:
        columns[0]["key"] = first_key
    rows, marked = [], []
    for tr in body_rows(table):
        cells = tr.xpath("./td|./th")
        if not any(text_of(c) for c in cells):
            continue
        rows.append(cells)
        marked.append(_is_marked_total(tr))
    if not rows:
        return None
    width = len(columns)
    texts = [[text_of(cells[i]) if i < len(cells) else "" for i in range(width)] for cells in rows]
    is_total = [totals and (marked[n] or _is_total(cells)) for n, cells in enumerate(rows)]
    if sum(is_total) * 2 > len(rows) > 1:
        is_total = [False] * len(rows)

    out_rows = [dict() for _ in rows]
    for i, column in enumerate(columns):
        key, label = column["key"], column["label"] or ""
        cells = [r[i] if i < len(r) else None for r in rows]
        if hooks and i in hooks:
            read, column["public"] = hooks[i]
            for n, cell in enumerate(cells):
                out_rows[n].update(read(cell) if cell is not None else {})
            continue
        links = [_links(c) for c in cells]
        has_player = any(is_player_link(href) for found in links for href in found)
        has_link = any(not is_player_link(href) for found in links for href in found)
        sample = [t for n, t in enumerate(texts) if not (i == 0 and is_total[n])]
        kind = _kind([t[i] for t in sample], key, label)
        result_column = has_player and label == "Result"
        for n, cell in enumerate(cells):
            text = texts[n][i]
            row = out_rows[n]
            if result_column:
                found = _RESULT_RE.match(text)
                row["result"] = found.group(1) if found else (text or None)
                row["opponent"] = {"name": (found.group(2) if found else None) or None,
                                   "link": next((refs.absolute(h) for h in links[n] if is_player_link(h)), None)}
                continue
            if has_player:
                row[key] = player_of(cell) if cell is not None and text else None
                continue
            if i == 0 and is_total[n]:
                row[key] = text or None
            else:
                row[key] = _typed(text, kind)
            if has_link:
                row[f"{key}_link"] = refs.absolute(links[n][0]) if links[n] else None
        if result_column:
            column["extra"] = {"key": "opponent", "label": column["label"], "description": column["description"]}
    public = []
    for column in columns:
        if "public" in column:
            public.extend(column["public"])
            continue
        if not column["label"] and all(row.get(column["key"]) in (None, "vs", "d.") for row in out_rows):
            for row in out_rows:
                row.pop(column["key"], None)
                row.pop(column["key"] + "_link", None)
            continue
        public.append({"key": column["key"], "label": column["label"], "description": column["description"]})
        if column.get("extra"):
            public.append(column["extra"])
    return {
        "id": table.get("id"),
        "title": title,
        "note": note,
        "columns": public,
        "rows": [row for n, row in enumerate(out_rows) if not is_total[n]],
        "totals": [row for n, row in enumerate(out_rows) if is_total[n]],
    }


def _is_marked_total(tr):
    """A summary row as the site's layout since 2026-12-23 marks it: <tr
    class="total"> or a row of the table's <tfoot>, linking no player,
    tournament or match ("All main-draw players")."""
    if not ("total" in (tr.get("class") or "").split() or tr.xpath("ancestor::tfoot")):
        return False
    return not any(not _is_noise_link(a.get("href")) for a in tr.iter("a"))


def _is_total(cells):
    """A summary row: its first printed cell is bold text (no link) and the
    row links no player, tournament or match."""
    printed = [c for c in cells if text_of(c)]
    if not printed or not _is_bold(printed[0]) or printed[0].xpath(".//a"):
        return False
    return not any(not _is_noise_link(a.get("href")) for c in cells for a in c.iter("a"))


def _links(cell):
    if cell is None:
        return []
    return [a.get("href") for a in cell.iter("a") if not _is_noise_link(a.get("href"))]
