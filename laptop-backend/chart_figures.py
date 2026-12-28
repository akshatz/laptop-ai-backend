"""The charts under an answer, built with Python's plotly from answer_chart.chart_data's figures.

`views(chart, question)` returns every chart type that suits the data (a plotly figure as JSON,
which laptop-frontend's Plot.tsx only draws), the one to show first and, when the type named in the
question doesn't suit, why."""

import re

import plotly.graph_objects as go

# Readable on light and dark backgrounds.
COLOURS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MAIN, LIGHT, OTHER = "#2f5fd0", "rgba(47, 95, 208, 0.4)", "#8a8f98"
NAMES = {"bar": "Bars", "column": "Columns", "line": "Line", "pie": "Pie", "stack": "Stacked", "group": "Columns",
         "combo": "Bar + line"}

# Labels with an order of their own: years, months, weekdays, "Day 2", "Q3".
_ORDERED = re.compile(r"^((FY\s?)?(19|20)\d\d\b|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                      r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*day\b|(day|week|month|year|quarter|q)\s?\d)", re.IGNORECASE)
_ASKED = [("stack", r"\bstacked\b"), ("pie", r"\bpie[\s-]*(chart|graph)\b"),
          ("line", r"\bline[\s-]+(graph|chart|plot)\b|\btrend\b|\bprice (history|movement|performance)\b"),
          ("column", r"\b(column|vertical bar)s?[\s-]*(graph|chart|plot)?\b"),
          ("bar", r"\bbar[\s-]+(graph|chart|plot)\b|\bbars\b")]


def asked_type(question: str) -> str | None:
    """The type named in the question ("pie chart", "line graph", "trend"), if any."""
    return next((name for name, pattern in _ASKED if re.search(pattern, question, re.IGNORECASE)), None)


def _ordered(points: list[dict]) -> bool:
    return all(_ORDERED.match(p["label"]) for p in points)


def _single(points: list[dict]) -> bool:
    """One value of zero or more per label."""
    return all(p.get("low") is None and p.get("high") is None and p.get("base") is not None and p["base"] >= 0
               for p in points)


def unsuitable(kind: str, chart: dict) -> str | None:
    """Why this data can't be drawn that way, or None when it can."""
    points, suffix = chart["points"], chart.get("suffix", "")
    negative = any((p.get(k) or 0) < 0 for p in points for k in ("low", "high", "base"))
    if kind == "column" and len(points) > 8:
        return "there are too many labels for columns"
    if kind == "column" and negative:
        return "columns here start from zero and these are below it"
    if kind == "line":
        if not _ordered(points):
            return "a line needs labels in an order, such as years or months"
        bases = sum(p.get("base") is not None for p in points)
        ranges = sum(p.get("low") is not None and p.get("high") is not None for p in points)
        if bases < 2 and ranges < 2:
            return "there are too few values to join"
    if kind == "pie":
        if _ordered(points):
            return "these are values over time, not parts of a whole"
        if not _single(points):
            return "a pie needs one value of zero or more for each label"
        total = sum(p["base"] for p in points)
        if not total:
            return "every value is zero"
        if suffix == "%" and not 99 <= total <= 101:
            return "these percentages don’t add up to 100"
    if kind == "stack":
        if not _single(points):
            return "a stacked bar needs one value of zero or more for each label"
        if not any(p["base"] > 0 for p in points):
            return "every value is zero"
        if suffix.startswith("°"):
            return "temperatures don’t add up to a total"
    return None


def _amount(chart: dict, value: float) -> str:
    text = f"{int(value):,}" if value == int(value) else f"{value:,}"
    suffix = chart.get("suffix", "")
    return chart.get("prefix", "") + text + ("" if not suffix else suffix if suffix == "%" else " " + suffix)


def _text(chart: dict, p: dict) -> str:
    low, high, base = p.get("low"), p.get("high"), p.get("base")
    ranged = low is not None and high is not None
    parts = [f"{_amount(chart, low)} – {_amount(chart, high)}" if ranged else "",
             f"low {_amount(chart, low)}" if low is not None and not ranged else "",
             f"high {_amount(chart, high)}" if high is not None and not ranged else "",
             (f"base {_amount(chart, base)}" if ranged else _amount(chart, base)) if base is not None else ""]
    return ", ".join(x for x in parts if x)


def _slices(chart: dict) -> list[tuple[str, float, str]]:
    """(label, value, colour): past 8 labels, the 7 largest and the rest as "Other"."""
    parts = [(p["label"], p["base"]) for p in chart["points"]]
    if len(parts) <= 8:
        return [(*part, COLOURS[i]) for i, part in enumerate(parts)]
    kept = sorted(range(len(parts)), key=lambda i: -parts[i][1])[:7]
    top = [parts[i] for i in sorted(kept)]
    rest = sum(value for i, (_, value) in enumerate(parts) if i not in kept)
    return [(*part, COLOURS[i]) for i, part in enumerate(top)] + [("Other", rest, OTHER)]


def _bars(chart: dict, flat: bool) -> list:
    """Every bar starts at zero. A range is solid up to its low figure and lighter from there to its
    high one, with a dot at the base."""
    points = chart["points"]
    labels = [p["label"] for p in points]
    ranged = [p.get("low") is not None and p.get("high") is not None for p in points]
    solid = [p["low"] if r else next((p[k] for k in ("base", "low", "high") if p.get(k) is not None), None)
             for p, r in zip(points, ranged)]
    extra = [p["high"] - p["low"] if r else None for p, r in zip(points, ranged)]
    dots = [p.get("base") if r else None for p, r in zip(points, ranged)]
    hover = [_text(chart, p) for p in points]

    def along(values):
        return {"x": values, "y": labels, "orientation": "h"} if flat else {"x": labels, "y": values}

    traces = [go.Bar(**along(solid), marker_color=MAIN, hovertext=hover, hoverinfo="text", textposition="outside",
                     text=None if any(ranged) else hover, cliponaxis=False)]
    if any(ranged):
        traces.append(go.Bar(**along(extra), marker_color=LIGHT, hovertext=hover, hoverinfo="text", text=hover,
                             textposition="outside", cliponaxis=False))
    if any(d is not None for d in dots):
        traces.append(go.Scatter(x=dots if flat else labels, y=labels if flat else dots, mode="markers",
                                 marker={"color": "#111", "size": 9}, hoverinfo="skip"))
    return traces


def _line(chart: dict) -> list:
    points = chart["points"]
    ranges = [p for p in points if p.get("low") is not None and p.get("high") is not None]
    band = [go.Scatter(x=[p["label"] for p in ranges], y=[p[key] for p in ranges], mode="lines", line={"width": 0},
                       fill="tonexty" if key == "high" else "none", fillcolor="rgba(47, 95, 208, 0.2)",
                       hoverinfo="skip") for key in ("low", "high")]
    return band + [go.Scatter(x=[p["label"] for p in points], y=[p.get("base") for p in points], mode="lines+markers",
                              connectgaps=True, line={"color": MAIN}, marker={"size": 9},
                              hovertext=[_text(chart, p) for p in points], hoverinfo="x+text")]


def _series(chart: dict, kind: str) -> list:
    """A table with several number columns: side by side, stacked, or the first as columns and the
    others as lines."""
    labels = [p["label"] for p in chart["points"]]
    traces = []
    for i, name in enumerate(chart["series"]):
        values = [p["values"][i] for p in chart["points"]]
        hover = [f"{label}, {name}: {_amount(chart, v)}" for label, v in zip(labels, values)]
        colour = COLOURS[i % len(COLOURS)]
        if kind == "combo" and i:
            traces.append(go.Scatter(name=name, x=labels, y=values, mode="lines+markers", marker={"size": 9},
                                     line={"color": colour}, hovertext=hover, hoverinfo="text"))
        else:
            traces.append(go.Bar(name=name, x=labels, y=values, marker_color=colour, hovertext=hover,
                                 hoverinfo="text"))
    return traces


def _figure(chart: dict, kind: str, title: str) -> dict:
    height, layout = 340, {}
    if chart.get("series"):
        traces = _series(chart, kind)
        layout = {"barmode": "stack" if kind == "stack" else "group", "showlegend": True}
    elif kind == "pie":
        labels, values, colours = zip(*_slices(chart))
        traces = [go.Pie(labels=labels, values=values, sort=False, marker={"colors": colours},
                         textinfo="label+percent")]
    elif kind == "stack":
        traces = [go.Bar(name=label, x=["Total"], y=[value], width=0.4, marker_color=colour,
                         hovertext=[f"{label}: {_amount(chart, value)}"], hoverinfo="text")
                  for label, value, colour in _slices(chart)]
        height, layout = 420, {"barmode": "stack", "showlegend": True}
    elif kind == "line":
        traces, layout = _line(chart), {"showlegend": False}
    else:
        flat = kind == "bar"
        traces = _bars(chart, flat)
        layout = {"barmode": "stack", "showlegend": False}
        if flat:
            height = max(240, 36 * len(chart["points"]) + 110)
    unit = chart.get("suffix") or chart.get("prefix") or ""
    value_axis, label_axis = {"rangemode": "tozero", "title": {"text": unit}}, {"type": "category"}
    if kind == "line":
        value_axis.pop("rangemode")
    xaxis, yaxis = (value_axis, {**label_axis, "autorange": "reversed"}) if kind == "bar" else (label_axis, value_axis)
    figure = go.Figure(traces, go.Layout(
        template="none", title={"text": title}, height=height, legend={"orientation": "h"},
        xaxis={**xaxis, "automargin": True}, yaxis={**yaxis, "automargin": True}, **layout))
    data = figure.to_plotly_json()
    data["layout"].pop("template", None)
    return data


def views(chart: dict, question: str) -> dict:
    asked = asked_type(question)
    if chart.get("series"):
        kinds = ["group", "stack", "combo"]
        selected = "stack" if asked == "stack" else "combo" if re.search(
            r"\b(bar\s*(\+|and|&)\s*line|combo|combined|line)\b", question, re.IGNORECASE) else "group"
        note = None
    else:
        kinds = [k for k in ("bar", "column", "line", "pie", "stack") if not unsuitable(k, chart)]
        why = unsuitable(asked, chart) if asked else None
        selected = asked if asked and not why else "bar"
        note = f"Showing bars instead of a {asked} chart: {why}." if why else None
    title = " ".join(question.split())
    title = title if len(title) <= 70 else title[:67].rstrip() + "…"
    return {"selected": selected, "note": note,
            "views": [{"type": k, "name": NAMES[k], "figure": _figure(chart, k, title)} for k in kinds]}
