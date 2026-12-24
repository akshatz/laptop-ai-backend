"""answer_chart.chart_data and the `chart` field on answers."""
import pytest

ANSWER = """Based on the provided sources:
* 2028: ₹350 - ₹665 (base ₹520) [1]
*   **2027:** A site forecasts a range of ₹320 – ₹555 [1].
| 2029 | ₹600 |
* 2029: ₹1 [2]
"""

# As llama3.2 answered on 2026-12-24.
FORECASTS = """* TradingView [1] (2027 forecast): max estimate ₹492.75, min estimate ₹347.00
* TradingView [1] (2027 forecast): 28 analysts' average estimate ₹445
* TradingView [1] (2030 forecast): no specific estimate given
* ChartMyWealth [3] (2030 forecast): ₹425 - ₹960
"""


def _points(data):
    return [(p["label"], p["low"], p["high"], p["base"]) for p in data["points"]]


def test_years_are_sorted_and_the_first_value_wins(client):
    from answer_chart import chart_data

    data = chart_data(ANSWER)
    assert (data["prefix"], data["suffix"]) == ("₹", "")
    assert _points(data) == [("2027", 320, 555, None), ("2028", 350, 665, 520), ("2029", None, None, 600)]


def test_named_labels_with_min_max_average(client):
    from answer_chart import chart_data

    assert _points(chart_data(FORECASTS)) == [
        ("TradingView (2027 forecast)", 347, 492.75, 445),
        ("ChartMyWealth (2030 forecast)", 425, 960, None),
    ]


@pytest.mark.parametrize("content, suffix, labels", [
    ("- Pune: 31 °C\n- Delhi: 18 °C", "°C", ["Pune", "Delhi"]),
    ("| City | Rain |\n|---|---|\n| Pune | 12 mm |\n| Goa | 40 mm |", "mm", ["Pune", "Goa"]),
    ("1. Sales: 20%\n2. Profit: 5%\n3. Staff: 4 people", "%", ["Sales", "Profit"]),
])
def test_any_label_and_unit(client, content, suffix, labels):
    from answer_chart import chart_data

    data = chart_data(content)
    assert data["suffix"] == suffix and [p["label"] for p in data["points"]] == labels


@pytest.mark.parametrize("content", [
    "I couldn't find this in your documents or on the web.",
    "* 2027: ₹320",
    "* 2027: ₹320\n* 2028: $5",
    "In 2027 it was ₹320 and in 2028 ₹350.",
    "Note: 5 kg\nAlso: 6 kg",
    "- Rice: 2 cups\n- Salt: 1 tsp",
    "- Step one: wash the rice\n- Step two: boil for 10 minutes",
])
def test_no_chart_when_unclear(client, content):
    from answer_chart import chart_data

    assert chart_data(content) is None


async def test_answers_carry_the_chart_and_questions_do_not(client, signed_in, chain, vector_store):
    chat_id = (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]
    chain.reply = ANSWER
    sent = (await client.post(f"/chats/{chat_id}/messages", json={"content": ANSWER})).json()
    assert [p["label"] for p in sent["chart"]["points"]] == ["2027", "2028", "2029"]
    question, answer = (await client.get(f"/chats/{chat_id}/messages")).json()
    assert question["chart"] is None and answer["chart"] == sent["chart"]


def test_plain_lines_without_bullets(client):
    from answer_chart import chart_data

    # As the model answered on 2026-12-24.
    data = chart_data("""Here is a pie chart representation:

Chana Masala Paratha: 550 kcal
Idli with Sambar and Chutney: 350 kcal
Poha with Almonds and Coconut: 420 kcal
Rava Idli: 240 kcal
Vada Pav: 520 kcal

Please note that these values are approximate.""")
    assert data["suffix"] == "kcal" and [p["base"] for p in data["points"]] == [550, 350, 420, 240, 520]


@pytest.mark.parametrize("bullet", ["", "* "])
def test_ranges_keep_their_unit(client, bullet):
    from answer_chart import chart_data

    dishes = [("Idli", 150, 200), ("Dosa", 200, 250), ("Poha", 250, 300)]
    data = chart_data("\n".join(f"{bullet}{name}: {low}-{high} kcal" for name, low, high in dishes))
    assert data["suffix"] == "kcal"
    assert _points(data) == [(name, low, high, None) for name, low, high in dishes]


def test_times_a_week(client):
    from answer_chart import chart_data

    # As the model answered on 2026-12-24.
    data = chart_data("""Idli: 1-2 days a week (as a special treat or on weekends)
Poha: 2-3 days a week (as a lighter option, but still with mindful portion control)
Vada Pav: 1 day per week (as an occasional treat)""")
    assert data["suffix"] == "days a week"
    assert _points(data) == [("Idli", 1, 2, None), ("Poha", 2, 3, None), ("Vada Pav", None, None, 1)]


@pytest.mark.parametrize("question, asked", [
    ("Show a graph of calories", True),
    ("Plot rainfall by month", True),
    ("Represent it graphically", True),
    ("Give me a recipe for poha", False),
])
async def test_asking_for_a_graph_tells_the_model_how_to_list_it(client, signed_in, chain, vector_store, question, asked):
    from answer_chart import CHART_HINT

    chat_id = (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]
    await client.post(f"/chats/{chat_id}/messages", json={"content": question})
    assert (CHART_HINT in chain.calls[-1]["input"]) is asked


def test_plain_numbers_and_trailing_words(client):
    from answer_chart import chart_data

    plan = chart_data("Here is a plan:\n\nIdli: 2\nDosa: 1\nPoha: 3\nParatha: 1\nVada Pav: 0")
    assert [p["base"] for p in plan["points"]] == [2, 1, 3, 1, 0]
    dals = chart_data("\n".join(f"{name} dal: {n} grams of protein per 100 grams"
                                for name, n in (("Lentil", 18.2), ("Chickpea", 21.3), ("Toor", 17.1))))
    assert dals["suffix"] == "g" and [p["base"] for p in dals["points"]] == [18.2, 21.3, 17.1]


WEEKS = """| Week | Poha | Idli | Notes |
|---|---:|---:|---|
| **Week 1** | 3 | 2 | easy |
| Week 2 | 2 | 3 | busy |
| Total | 5 | 5 | |
"""


def test_table_with_several_number_columns(client):
    from answer_chart import chart_data

    data = chart_data(WEEKS)
    assert data["series"] == ["Poha", "Idli"]
    assert [(p["label"], p["values"]) for p in data["points"]] == [("Week 1", [3, 2]), ("Week 2", [2, 3])]


def test_only_columns_in_one_unit_are_combined(client):
    from answer_chart import chart_data

    data = chart_data("| Year | Sales | Profit | Growth |\n|---|---|---|---|\n"
                      "| 2025 | ₹10 | ₹2 | 5% |\n| 2026 | ₹12 | ₹3 | 9% |")
    assert (data["prefix"], data["series"]) == ("₹", ["Sales", "Profit"])
