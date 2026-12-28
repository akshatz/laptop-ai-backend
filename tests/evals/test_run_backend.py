"""evals/run_backend.py: claim splitting, the scores and date check, and the worker protocol. No
model or Docker needed."""

import sys
from datetime import date

import run_backend

RESULTS = [{"title": "SBI closes higher", "url": "https://www.example.com/a", "published": "2026-12-24",
            "content": "SBI shares closed at Rs 1,112 on 24 December 2026."}]
TODAY = date(2026, 12, 28)


def test_claims_drop_citations_questions_and_dont_knows():
    answer = ("**Price**\n- SBI closed at Rs. 1,112 on 24 December 2026 [1]. I couldn't find the volume.\n"
              "|---|---|\nWould you like anything else today?")
    assert run_backend.claims(answer) == ["SBI closed at Rs. 1,112 on 24 December 2026 ."]


def test_refusal_is_only_an_answer_with_no_claims():
    assert run_backend.is_refusal("I couldn't find this in your documents or on the web.")
    assert not run_backend.is_refusal("SBI closed at Rs 1,112. I couldn't find the volume.")


def test_dates_in():
    text = "2026-12-24, 25th December 2026, Dec 26, 2026, 31 February 2026"
    assert sorted(run_backend.dates_in(text)) == [date(2026, 12, d) for d in (24, 25, 26)]


def test_verdict():
    assert run_backend.verdict("Yes.") is True
    assert run_backend.verdict(" NO") is False
    assert run_backend.verdict("Maybe") is None


def test_grade_scores_an_answer():
    case = {"max_age_days": 4, "expect": {"search": True, "facts": ["1,112", "volume"]}}
    reply = {"answer": "SBI closed at 1,112 on 24 December 2026. It will double next year.",
             "web_searched": True, "web_results": RESULTS}
    graded = run_backend.grade(case, reply, lambda prompt: "NO" if "double" in prompt else "YES", TODAY)
    assert graded["faithfulness"] == 0.5 and graded["retrieval"] == 0.5 and not graded["refused"]
    assert graded["checks"]["dated within 4 days"] and graded["domains"] == ["example.com"]
    old = run_backend.grade(case, reply, lambda prompt: "YES", date(2027, 1, 5))
    assert old["checks"]["dated within 4 days"] is False


def test_grade_does_not_judge_refusals():
    reply = {"answer": "I couldn't find this in your documents or on the web.", "web_searched": True,
             "web_results": RESULTS}
    graded = run_backend.grade({"expect": {"abstain": True}}, reply, lambda prompt: 1 / 0, TODAY)
    assert graded["refused"] and graded["faithfulness"] is None


def test_worker_reads_only_marked_lines():
    script = ("import sys\nprint('a log line')\nprint('@@EVAL {\"code\": {}}', flush=True)\n"
              "for line in sys.stdin: print('noise'); print('@@EVAL ' + line.strip(), flush=True)")
    worker = run_backend.Worker([sys.executable, "-u", "-c", script])
    assert worker.hello == {"code": {}}
    assert worker.call(op="judge") == {"op": "judge"}
    worker.close()
