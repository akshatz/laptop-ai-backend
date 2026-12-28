import pytest

import tracing


def test_off_without_a_credential():
    assert tracing.configure({"OTEL_TRACES_ENDPOINT": "http://o2/v1/traces"}) is False


async def test_a_traced_function_still_returns_and_raises():
    @tracing.traced("step")
    async def step(value):
        if value is None:
            raise ValueError("no value")
        return value

    assert await step(1) == 1
    with pytest.raises(ValueError):
        await step(None)


@pytest.mark.parametrize("env, expected", [({}, [("question", "BEL?")]), ({"TRACE_QUESTIONS": "false"}, [])])
def test_text_is_traced_unless_turned_off(monkeypatch, env, expected):
    sent = []

    class Span:
        def set_attribute(self, name, value):
            sent.append((name, value))

    monkeypatch.setattr(tracing.trace, "get_current_span", Span)
    tracing.add_text("question", "BEL?", env)
    assert sent == expected
