"""One trace per answer in OpenObserve (Traces → service laptop-backend): a span for each step with
its time, and token counts on the model call. Off unless OTEL_TRACES_ENDPOINT and
OPENOBSERVE_BASIC_AUTH are set. Spans carry counts, model names and the internal user id only, never
names, email addresses or error messages, and the text of questions and answers unless
TRACE_TEXT=false."""
import functools
import os
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

import guardrails

_tracer = trace.get_tracer("laptop-backend")


def configure(env=os.environ) -> bool:
    """Starts exporting; False (spans then cost nothing) when it isn't set up."""
    endpoint, auth = env.get("OTEL_TRACES_ENDPOINT"), env.get("OPENOBSERVE_BASIC_AUTH")
    if not endpoint or not auth:
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "laptop-backend"}))
    # Sent from a background thread: a stopped OpenObserve never delays or fails an answer.
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(
        endpoint=endpoint, headers={"Authorization": f"Basic {auth}"}, timeout=5)))
    trace.set_tracer_provider(provider)
    return True


def _keep_text(env) -> bool:
    return env.get("TRACE_TEXT", "true").strip().lower() not in ("false", "0", "no")


def question_for_log(question: str, env=os.environ) -> str:
    """The question as it goes on a request's log line, or nothing with TRACE_TEXT=false. repr keeps
    it on one line, so a question can't pass for another log entry."""
    return f" question={question[:500]!r}" if _keep_text(env) else ""


def add_text(name: str, text: str, env=os.environ, limit: int = 500) -> None:
    """Puts a question, answer or search query on the current span, unless TRACE_TEXT=false: it can
    then be read by anyone with OpenObserve, and stays there when the chat is deleted."""
    if _keep_text(env):
        trace.get_current_span().set_attribute(name, guardrails.redact(text)[:limit])


def current():
    """The span the code is running in (a no-op one when tracing is off)."""
    return trace.get_current_span()


@contextmanager
def span(name: str, **attributes):
    with _tracer.start_as_current_span(name, attributes=attributes, record_exception=False,
                                       set_status_on_exception=False) as current:
        try:
            yield current
        except Exception:
            current.set_status(Status(StatusCode.ERROR))
            raise


def traced(name: str):
    """The whole of an async function as a span."""
    def wrap(function):
        @functools.wraps(function)
        async def inner(*args, **kwargs):
            with span(name):
                return await function(*args, **kwargs)
        return inner
    return wrap
