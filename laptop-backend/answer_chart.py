"""Figures listed in an answer, for the chart under it: any label against any one unit.

List items and table rows of the form "label: value" count (also lines that start with a year, and
three or more plain lines that are only "label: amount [unit]"),
such as "* 2027: ₹320 - ₹555 (base ₹445)", "- Pune: 31 °C" or "| Rice | 2 kg |". Nothing is
estimated: a line that can't be read is left out. The unit with the most labels is charted; with
fewer than two labels there is no chart."""

import re

_ITEM = re.compile(r"^\s*(?:[*•+-]\s+|\d{1,2}[.)]\s+|\|)")
_CITATION = re.compile(r"\s*\[\d+\]")
# "2027-01-01" is not a range from 1 to 2027.
_ISO_DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
# The label ends at the first ":" or "|" that isn't part of a time or a URL.
_LINE = re.compile(r"^[\s*•+|>#-]*(?:\d{1,2}[.)]\s+)?(?P<label>[^:|]{1,50}?)\**\s*(?::(?!\d|//)|\|)\**(?P<rest>.*)$")
_PREFIX = r"(?:₹|Rs\.?|INR|US\$|\$|€|£)"
_SUFFIX = (r"(?:%|°[CF]|(?:(?:days?|times?|hours?|servings?)\s+(?:a|per)\s+(?:day|week|month)|times?|servings?|"
           r"grams?|gm|mg|crore|lakh|million|billion|trillion|km/h|mph|kcal|calories|kg|g|km|cm|mm|m|GB|MB|TB|"
           r"hours?|hrs|minutes?|mins|seconds?|days?|weeks?|months?|years?|runs|wickets|points|units|people|"
           r"cups?|tbsp|tsp|ml|litres?|rupees)\b)")
_AMOUNT = rf"(?P<p>{_PREFIX})?\s*(?P<n>-?\d[\d,]*(?:\.\d+)?)(?![\d,.]*\d)(?:\s*(?P<s>{_SUFFIX}))?"
_NUMBER = r"-?\d[\d,]*(?:\.\d+)?"
_RANGE = re.compile(rf"(?:{_PREFIX})?\s*(?P<a>{_NUMBER})\s*(?:{_SUFFIX})?\s*(?:-|–|—|\bto\b)\s*"
                    rf"(?:{_PREFIX})?\s*(?P<b>{_NUMBER})(?:\s*(?P<s>{_SUFFIX}))?", re.IGNORECASE)


def _named(words: str) -> re.Pattern:
    """A value announced by one of `words`: "base ₹445", "min estimate: ₹347"."""
    return re.compile(rf"\b(?:{words})(?:\s+(?:case|estimate|price|target))?(?:\s+(?:of|is|at))?\s*:?\s*"
                      rf"(?:{_PREFIX})?\s*({_NUMBER})", re.IGNORECASE)


_NAMED = {"base": _named("base|average|median"), "low": _named("min(?:imum)?|low"),
          "high": _named("max(?:imum)?|high")}


# A plain line that is nothing but "label: amount with a unit", such as "Idli: 120 kcal" or
# "Rent: ₹9,000 (approx.)". Three or more of them count like list items.
_PLAIN = re.compile(rf"^\s*\**[^:|]{{1,50}}?\**\s*:\**\s*(?:{_PREFIX}\s*{_NUMBER}(?:\s*(?:-|–|—|to)\s*(?:{_PREFIX})?\s*{_NUMBER})?(?:\s*{_SUFFIX})?"
                    rf"|{_NUMBER}(?:\s*(?:-|–|—|to)\s*{_NUMBER})?(?:\s*{_SUFFIX})?)(?:\s+(?:of|per)\s[^:|.]{{1,40}})?"
                    r"\s*(?:\([^)]*\))?[.,;]?\s*$", re.IGNORECASE)


_WANTS_CHART = re.compile(r"\b(graphs?|graphical(ly)?|charts?|plot(ted)?|visuali[sz]e|visuali[sz]ation|diagram|"
                          r"histogram)\b", re.IGNORECASE)
# Added to a question that asks for a graph, so the figures come in a form chart_data can read.
CHART_HINT = ("\n\n(The app draws the graph itself, so don't say you can't and don't draw one in text. List "
              "the figures one per line as \"name: number unit\", all in the same unit. If there are several figures "
              "for each name, use a table with one column for each.)")


def wants_chart(question: str) -> bool:
    return bool(_WANTS_CHART.search(question))


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _unit(found: re.Match, spread: re.Match | None) -> tuple[str, str]:
    """(before the number, after it)."""
    prefix, suffix = found.group("p") or "", found.group("s") or (spread.group("s") if spread else "") or ""
    if prefix.lower().startswith(("rs", "inr")):
        prefix = "₹"
    suffix = {"grams": "g", "gram": "g", "gm": "g", "hrs": "hours", "mins": "minutes"}.get(suffix, suffix)
    # "1 day a week" and "2 days per week" are one unit.
    if per := re.match(r"(day|time|hour|serving)s?\s+(?:a|per)\s+(\w+)", suffix, re.IGNORECASE):
        suffix = f"{per.group(1).lower()}s a {per.group(2).lower()}"
    return prefix, suffix


def _amount(rest: str) -> re.Match | None:
    """The first amount: a price anywhere in the text, else a number right at its start (in any
    cell of a table row)."""
    priced = re.search(rf"(?={_PREFIX}){_AMOUNT}", rest, re.IGNORECASE)
    if priced:
        return priced
    for cell in rest.split("|"):
        found = re.match(rf"[\s*~≈]*{_AMOUNT}", cell, re.IGNORECASE)
        if found:
            return found
    return None


_CELL = re.compile(rf"(?:{_PREFIX})?\s*(?P<n>{_NUMBER})(?:\s*(?P<s>{_SUFFIX}))?", re.IGNORECASE)
MAX_SERIES, MAX_ROWS = 8, 12


def _cells(line: str) -> list[str]:
    return [cell.strip().strip("*").strip() for cell in line.strip().strip("|").split("|")]


def _table_series(content: str) -> dict | None:
    """A markdown table with two or more number columns in one unit, such as weeks against dishes:
    {"series": column names, "points": [{"label", "values"}]}. None when there is no such table.
    A column's unit is what its cells carry, else what its heading has in brackets; "Total" rows
    are left out."""
    lines = _CITATION.sub("", content).splitlines()
    for start, rule in enumerate(lines[1:], start=0):
        if not (lines[start].lstrip().startswith("|") and re.fullmatch(r"\s*\|?[\s:|-]*-{2,}[\s:|-]*", rule)):
            continue
        head = _cells(lines[start])
        rows = []
        for line in lines[start + 2:]:
            if not line.lstrip().startswith("|"):
                break
            row = _cells(line)
            if len(row) == len(head) and row[0] and not row[0].lower().startswith("total"):
                rows.append(row)
        rows = rows[:MAX_ROWS]
        if len(rows) < 2:
            continue
        columns: dict[tuple[str, str], list[int]] = {}
        for col in range(1, len(head)):
            found = [_CELL.fullmatch(row[col]) for row in rows]
            if not all(found):
                continue
            bracket = re.search(r"\(([^)]*)\)", head[col])
            prefix = next((sign for sign in ("₹", "$", "€", "£") if sign in found[0].group(0)), "")
            suffix = found[0].group("s") or ("" if prefix else (bracket.group(1) if bracket else ""))
            columns.setdefault((prefix, suffix), []).append(col)
        if not columns:
            continue
        (prefix, suffix), chosen = max(columns.items(), key=lambda item: len(item[1]))
        chosen = chosen[:MAX_SERIES]
        points = [{"label": row[0], "low": None, "high": None, "base": None,
                   "values": [_value(_CELL.fullmatch(row[col]).group("n")) for col in chosen]} for row in rows]
        if len(chosen) < 2 or any(v < 0 for p in points for v in p["values"]):
            continue
        return {"prefix": prefix, "suffix": suffix, "series": [head[col] for col in chosen], "points": points}
    return None


def chart_data(content: str) -> dict | None:
    """{"prefix", "suffix", "points": [{"label", "low", "high", "base"}]} or None. Lines with the
    same label fill in what the earlier ones didn't give; labels that are all years are sorted."""
    if table := _table_series(content):
        return table
    units: dict[tuple[str, str], dict[str, dict]] = {}
    lines = content.splitlines()
    plain = sum(bool(_PLAIN.match(_CITATION.sub("", line))) for line in lines) >= 3
    for line in lines:
        found = _LINE.match(_CITATION.sub("", line))
        if not found:
            continue
        label, rest = found.group("label").strip(" *"), _ISO_DATE.sub("", found.group("rest"))
        listed = _ITEM.match(line) or re.match(r"(?:FY\s?)?20\d\d\b", label)
        if not label or not (listed or plain and _PLAIN.match(_CITATION.sub("", line))):
            continue
        amount = _amount(rest)
        if not amount:
            continue
        values = {key: _value(m.group(1)) for key, pattern in _NAMED.items() if (m := pattern.search(rest))}
        spread = _RANGE.search(rest)
        if spread:
            low, high = sorted((_value(spread.group("a")), _value(spread.group("b"))))
            values = {"low": low, "high": high, **{k: v for k, v in values.items() if k == "base"}}
        elif not values:
            values = {"base": _value(amount.group("n"))}
        point = units.setdefault(_unit(amount, spread), {}).setdefault(
            label, {"label": label, "low": None, "high": None, "base": None})
        for key, value in values.items():
            if point[key] is None:
                point[key] = value
    if not units:
        return None
    (prefix, suffix), points = max(units.items(), key=lambda item: len(item[1]))
    if len(points) < 2:
        return None
    ordered = list(points.values())
    if all(re.fullmatch(r"(?:FY\s?)?20\d\d", p["label"]) for p in ordered):
        ordered.sort(key=lambda p: p["label"][-4:])
    return {"prefix": prefix, "suffix": suffix, "points": ordered}
