import tracing


def test_question_stays_on_one_line():
    assert tracing.question_for_log("why is\nthe sky blue?", {}) == " question='why is\\nthe sky blue?'"


def test_trace_text_false_keeps_it_out():
    assert tracing.question_for_log("secret", {"TRACE_TEXT": "false"}) == ""
