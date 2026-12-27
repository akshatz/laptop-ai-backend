"""chart_figures.py: the plotly figures under an answer."""
import chart_figures


def _chart(*points, suffix="hours"):
    return {"prefix": "", "suffix": suffix, "series": [], "points": [{"low": None, "high": None, "base": None, **p} for p in points]}


def test_ranges_are_bars_from_zero_up_to_the_high_figure():
    chart = _chart({"label": "4-5", "low": 10.0, "high": 13.0}, {"label": "65 and older", "low": 7.0, "high": 8.0})
    figure = chart_figures.views(chart, "Plot the hours of sleep")["views"][1]["figure"]
    assert [list(t["y"]) for t in figure["data"]] == [[10.0, 7.0], [3.0, 1.0]]
    assert figure["layout"]["barmode"] == "stack"
    assert figure["layout"]["yaxis"]["rangemode"] == "tozero"
    assert figure["layout"]["title"]["text"] == "Plot the hours of sleep"


def test_the_asked_type_is_selected_or_explained():
    chart = _chart({"label": "Rice", "base": 2.0}, {"label": "Dal", "base": 3.0})
    assert chart_figures.views(chart, "as a pie chart")["selected"] == "pie"
    shown = chart_figures.views(chart, "show the trend")
    assert shown["selected"] == "bar" and "line chart" in shown["note"]
