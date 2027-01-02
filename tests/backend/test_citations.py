import citations

AIRLINES = [
    {"title": "Airline disruption management - Amadeus", "content": "A whitepaper on managing airline disruptions."},
    {"title": "Flight disruption help", "content": "Insurance FAQ about air traffic control issues."},
    {"title": "IndiGo cancels", "content": "India's largest airline IndiGo has canceled more than 250 flights"},
    {"title": "Saudi Arabia flight cancellations",
     "content": "Air France-KLM keeps Riyadh flights suspended until the end of October. Lufthansa Group is "
                "cancelling Riyadh flights through October 16. Cathay Pacific postponed its Hong Kong-Riyadh "
                "route through January 31, 2027."},
]


def test_a_number_on_a_source_that_does_not_say_it_moves_to_the_one_that_does():
    answer = ("Air France-KLM keeps its Riyadh flights suspended until the end of October [3]. "
              "Lufthansa Group cancelled Riyadh flights through October 16 [3].")

    assert citations.repair(answer, AIRLINES) == answer.replace("[3]", "[4]")


def test_a_number_on_the_source_that_says_it_stays():
    answer = "IndiGo canceled more than 250 flights [3]."

    assert citations.repair(answer, AIRLINES) == answer


def test_figures_match_across_thousands_commas_and_the_right_source_is_found():
    sources = [{"title": "B-52 upgrade", "content": "Boeing's $21 billion B-52 upgrade faces cost overruns."},
               {"title": "Spirit", "content": "Boeing's Spirit AeroSystems takeover: an estimated $455 million increase in costs."}]

    fixed = citations.repair("The Spirit AeroSystems takeover adds an estimated $455 million in costs [1].", sources)

    assert fixed.endswith("costs [2].")


def test_a_sentence_nobody_supports_keeps_its_number_and_wording():
    answer = "The moon is made of cheese and nobody disputes it [2]."

    assert citations.repair(answer, AIRLINES) == answer


def test_several_numbers_in_one_marker_are_fixed_and_not_repeated():
    answer = "Cathay Pacific postponed its Hong Kong-Riyadh route through January 31, 2027 [3, 4]."

    assert citations.repair(answer, AIRLINES).endswith("2027 [4].")


def test_text_without_markers_or_sources_is_untouched():
    assert citations.repair("No sources here.", AIRLINES) == "No sources here."
    assert citations.repair("A claim [1].", []) == "A claim [1]."
    assert citations.repair("Out of range [9] claim about Riyadh flights suspended October.", AIRLINES).count("[9]") == 1
