"""Figures listed in an answer, for the chart under it: any label against any one unit.

Only list items and table rows of the form "label: value" count (or lines that start with a year),
such as "* 2027: ₹320 - ₹555 (base ₹445)", "- Pune: 31 °C" or "| Rice | 2 kg |". Nothing is
estimated: a line that can't be read is left out. The unit with the most labels is charted; with
fewer than two labels there is no chart."""

import re

_ITEM = re.compile(r"^\s*(?:[*•+-]\s+|\d{1,2}[.)]\s+|\|)")
_CITATION = re.compile(r"\s*\[\d+\]")
# The label ends at the first ":" or "|" that isn't part of a time or a URL.
_LINE = re.compile(r"^[\s*•+|>#-]*(?:\d{1,2}[.)]\s+)?(?P<label>[^:|]{1,50}?)\**\s*(?::(?!\d|//)|\|)\**(?P<rest>.*)$")
_PREFIX = r"(?:₹|Rs\.?|INR|US\$|\$|€|£)"
_SUFFIX = (r"(?:%|°[CF]|(?:crore|lakh|million|billion|trillion|km/h|mph|kcal|calories|kg|g|km|cm|mm|m|GB|MB|TB|"
           r"hours?|hrs|minutes?|mins|seconds?|days?|weeks?|months?|years?|runs|wickets|points|units|people|"
           r"cups?|tbsp|tsp|ml|litres?|rupees)\b)")
_AMOUNT = rf"(?P<p>{_PREFIX})?\s*(?P<n>-?\d[\d,]*(?:\.\d+)?)(?![\d,.]*\d)(?:\s*(?P<s>{_SUFFIX}))?"
_NUMBER = r"-?\d[\d,]*(?:\.\d+)?"
_RANGE = re.compile(rf"(?:{_PREFIX})?\s*(?P<a>{_NUMBER})\s*(?:{_SUFFIX})?\s*(?:-|–|—|\bto\b)\s*"
                    rf"(?:{_PREFIX})?\s*(?P<b>{_NUMBER})", re.IGNORECASE)


def _named(words: str) -> re.Pattern:
    """A value announced by one of `words`: "base ₹445", "min estimate: ₹347"."""
    return re.compile(rf"\b(?:{words})(?:\s+(?:case|estimate|price|target))?(?:\s+(?:of|is|at))?\s*:?\s*"
                      rf"(?:{_PREFIX})?\s*({_NUMBER})", re.IGNORECASE)


_NAMED = {"base": _named("base|average|median"), "low": _named("min(?:imum)?|low"),
          "high": _named("max(?:imum)?|high")}


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _unit(found: re.Match) -> tuple[str, str]:
    """(before the number, after it)."""
    prefix, suffix = found.group("p") or "", found.group("s") or ""
    if prefix.lower().startswith(("rs", "inr")):
        prefix = "₹"
    suffix = {"hrs": "hours", "mins": "minutes"}.get(suffix, suffix)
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


def chart_data(content: str) -> dict | None:
    """{"prefix", "suffix", "points": [{"label", "low", "high", "base"}]} or None. Lines with the
    same label fill in what the earlier ones didn't give; labels that are all years are sorted."""
    units: dict[tuple[str, str], dict[str, dict]] = {}
    for line in content.splitlines():
        found = _LINE.match(_CITATION.sub("", line))
        if not found:
            continue
        label, rest = found.group("label").strip(" *"), found.group("rest")
        if not label or not (_ITEM.match(line) or re.match(r"(?:FY\s?)?20\d\d\b", label)):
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
        point = units.setdefault(_unit(amount), {}).setdefault(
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
