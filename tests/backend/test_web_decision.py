"""web_search.about_market: company and market questions searched without asking the model."""
import pytest

BEL = "How do you see BEL over next 5 years in a graph?"


@pytest.mark.parametrize("question, previous, expected", [
    (BEL, None, True),
    ("Is it not in defence?", BEL, True),
    ("What is the share price of Infosys", None, True),
    ("Is it a good buy?", None, True),
    ("Make it shorter", BEL, False),
    ("Thank you!", BEL, False),
    ("Is it healthy?", "Give me a recipe for poha", False),
    ("Explain HTML to me", None, False),
    ("GIVE ME A RECIPE", None, False),
    ("Write a poem about rain", None, False),
])
def test_about_market(client, question, previous, expected):
    import web_search
    assert web_search.about_market(question, previous) is expected
