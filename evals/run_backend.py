#!/usr/bin/env python3
"""Answer-quality evals for laptop-backend, with model-graded scores.

The cases and regex checks are run.py's (cases.yaml + cases.local.yaml). Each question goes through
laptop-backend's own answering code inside its container (backend_worker.py), then gets:

  retrieval     share of the case's facts found in the web sources the model was given
  faithfulness  share of the answer's claims that the local judge model says those sources support,
                asked one claim at a time
  date check    cases with max_age_days: the newest date in the answer is at most that old

A refusal ("I couldn't find…") is counted on its own and gets no faithfulness score. The two scores
don't change PASS/FAIL: the judge is weak, so read its verdicts (saved per claim) before trusting them.

  python3 evals/run_backend.py --label baseline
  python3 evals/run_backend.py --only sbi-close,tata-trusts-role
  python3 evals/run_backend.py --compare evals/runs/A.jsonl evals/runs/B.jsonl

Needs the laptop-backend and ollama containers running; no API key. It tests the code in the
container, so rebuild laptop-backend first. Run it when nobody is chatting.
"""

import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import run

WORKER = run.HERE / "backend_worker.py"
CONTAINER = "local-dev-backend"
MARK = "@@EVAL "
MAX_CLAIMS = 6
PASSAGES, PASSAGE_CHARS = 3, 1000

JUDGE_PROMPT = """Sources:
{sources}

Claim: {claim}

Do the sources above state this claim? Numbers, names and dates must match. Do not use your own knowledge.
Answer with one word, YES or NO:"""

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
_MONTH = "(" + "|".join(f"{m[:3]}(?:{m[3:]})?" for m in MONTHS) + r")\.?"
_DATES = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), lambda g: (g[0], g[1], g[2])),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH},?\s+(\d{{4}})\b", re.I),
     lambda g: (g[2], _month(g[1]), g[0])),
    (re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I),
     lambda g: (g[2], _month(g[0]), g[1])),
]


def _month(name: str) -> int:
    return next(i for i, m in enumerate(MONTHS, 1) if m.startswith(name.lower()[:3]))


def dates_in(text: str) -> list[date]:
    """Dates written with a year: 2026-12-27, 27 December 2026, Dec 27, 2026."""
    found = []
    for pattern, parts in _DATES:
        for match in pattern.finditer(text):
            try:
                found.append(date(*(int(p) for p in parts(match.groups()))))
            except ValueError:
                pass
    return found


def is_refusal(answer: str) -> bool:
    """The whole answer is a "don't know", not one missing detail after some facts."""
    return run.ABSTAIN.search(answer) is not None and len(claims(answer)) == 0


def claims(answer: str) -> list[str]:
    """The answer's factual sentences, one per claim: citations, headings, table rules, questions
    and "I don't know" sentences left out."""
    text = re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", "", answer)
    found = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]\s|[-*•#>]+)\s*", "", line.strip()).replace("**", "").strip()
        if re.fullmatch(r"[|\s:-]*", line):
            continue
        for sentence in re.split(r"(?<=[.!?।])\s+(?=[^a-z\d])", line):
            sentence = sentence.strip()
            if len(sentence) < 15 or sentence.endswith(("?", ":")) or run.ABSTAIN.search(sentence):
                continue
            found.append(sentence)
    return found


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower().replace(",", "")))


def passages(claim: str, results: list[dict]) -> str:
    """The parts of the sources that share the most words with the claim: whole pages would be slow
    on CPU and too much for a small judge."""
    chunks = []
    for r in results:
        head = f"{r.get('title', '')} (published {r.get('published') or 'unknown'})"
        content = r.get("content", "")
        for start in range(0, max(len(content), 1), PASSAGE_CHARS // 2):
            chunks.append(f"{head}\n{content[start:start + PASSAGE_CHARS]}")
    wanted = _words(claim)
    return "\n\n".join(sorted(chunks, key=lambda c: -len(wanted & _words(c)))[:PASSAGES])


def verdict(response: str) -> bool | None:
    word = re.sub(r"[^A-Z]", " ", response.upper()).split()
    return {"YES": True, "NO": False}.get(word[0]) if word else None


def faithfulness(answer: str, results: list[dict], ask) -> tuple[float | None, list[dict]]:
    """(supported share of the judged claims or None, the verdict per claim). `ask(prompt)` returns
    the judge's reply."""
    if not results:
        return None, []
    judged = [{"claim": c, "supported": verdict(ask(JUDGE_PROMPT.format(sources=passages(c, results), claim=c)))}
              for c in claims(answer)[:MAX_CLAIMS]]
    known = [j["supported"] for j in judged if j["supported"] is not None]
    return (round(sum(known) / len(known), 2) if known else None), judged


def retrieval(case: dict, results: list[dict]) -> float | None:
    """Share of the case's facts that the sources hold; None without facts or a searched case."""
    expect = case.get("expect") or {}
    facts = expect.get("facts") or []
    if not facts or not (results or expect.get("search")):
        return None
    text = "\n".join(f"{r.get('title', '')}\n{r.get('content', '')}" for r in results)
    hits = sum(any(re.search(o, text, re.I) for o in (f if isinstance(f, list) else [f])) for f in facts)
    return round(hits / len(facts), 2)


def source_info(searched: bool, results: list[dict]) -> dict:
    domains = []
    for r in results:
        host = (urlparse(r.get("url", "")).hostname or "").removeprefix("www.")
        if host and host not in domains:
            domains.append(host)
    return {"searched": searched, "domains": domains, "chunks": len(results)}


def grade(case: dict, reply: dict, ask, today: date) -> dict:
    """Checks and scores for one answered case."""
    answer, results = reply.get("answer", ""), reply.get("web_results") or []
    info = source_info(reply.get("web_searched", False), results)
    checks = run.score(case, answer, info)
    max_age = case.get("max_age_days")
    if max_age is not None:
        past = [d for d in dates_in(answer) if d <= today]
        checks[f"dated within {max_age} days"] = bool(past) and (today - max(past)).days <= max_age
    refused = is_refusal(answer)
    share, judged = (None, []) if refused else faithfulness(answer, results, ask)
    return {"checks": checks, "refused": refused, "retrieval": retrieval(case, results),
            "faithfulness": share, "claims": judged, **info}


class Worker:
    """backend_worker.py running in the backend container."""

    def __init__(self, command: list[str]):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.hello = self._read()

    def _read(self) -> dict:
        for line in self.process.stdout:
            if line.startswith(MARK):
                return json.loads(line[len(MARK):])
        sys.exit(f"\nthe worker in laptop-backend stopped (exit {self.process.wait()}); see the error above")

    def call(self, **request) -> dict:
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        return self._read()

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=30)


def stale_code(hashes: dict) -> list[str]:
    """Files whose copy in the container differs from the repo's."""
    return [path for path, digest in hashes.items()
            if hashlib.sha256((run.REPO / "laptop-backend" / path).read_bytes()).hexdigest() != digest]


def means(results: list[dict]) -> str:
    parts = []
    for key in ("retrieval", "faithfulness"):
        values = [r[key] for r in results if r.get(key) is not None]
        if values:
            parts.append(f"{key} {statistics.mean(values):.2f} ({len(values)} cases)")
    parts.append(f"refusals {sum(bool(r.get('refused')) for r in results)}")
    return ", ".join(parts)


def evaluate(args, worker: Worker, env: dict) -> None:
    cases = run.load_cases(args.only, args.category, args.include_drafts)
    if not cases:
        sys.exit("no cases selected")
    model = args.model or env.get("EVAL_BACKEND_MODEL") or worker.hello["default_model"]
    judge_model = args.judge or env.get("EVAL_JUDGE_MODEL", "gemma3:4b")
    stale = stale_code(worker.hello["code"])
    if stale:
        print(f"WARNING: the container's {', '.join(stale)} differ(s) from the repo: rebuild laptop-backend to test this code")

    def ask_judge(prompt: str) -> str:
        return worker.call(op="judge", model=judge_model, prompt=prompt, timeout=args.timeout).get("response", "")

    started = datetime.now()
    label = re.sub(r"[^\w.-]+", "-", args.label).strip("-") if args.label else ""
    run.RUNS.mkdir(exist_ok=True)
    out_path = run.RUNS / (started.strftime("%Y%m%d-%H%M%S") + "-backend" + (f"-{label}" if label else "") + ".jsonl")
    header = {"run": {"label": args.label, "started": started.isoformat(timespec="seconds"), "app": "laptop-backend",
                      "model": model, "judge": judge_model, "cases": len(cases), "stale_code": stale,
                      "settings": {k: worker.hello[k] for k in ("decision_model", "sources_only", "research_agent")} | {"code": worker.hello["code"]}}}
    print(f"{len(cases)} case(s), model {model}, judge {judge_model} → {os.path.relpath(out_path, run.REPO)}")
    results = []
    with out_path.open("w") as out:
        out.write(json.dumps(header, ensure_ascii=False) + "\n")
        try:
            for n, case in enumerate(cases, 1):
                print(f"[{n}/{len(cases)}] {case['id']} ...", end=" ", flush=True)
                reply = worker.call(op="answer", model=model, question=case["question"],
                                    history=list(case.get("history") or []),
                                    web_search=case.get("web_search", True), timeout=args.timeout)
                graded = grade(case, reply, ask_judge, started.date())
                passed = not reply.get("error") and all(graded["checks"].values())
                result = {"id": case["id"], "category": case.get("category", ""), "question": case["question"],
                          "passed": passed, "answer": reply.get("answer", ""), "error": reply.get("error"),
                          "latency_s": reply.get("latency_s"), "first_token_s": reply.get("first_token_s"),
                          "sources": reply.get("web_results") or [], **graded}
                results.append(result)
                out.write(json.dumps(result, ensure_ascii=False) + "\n")
                out.flush()
                why = reply.get("error") or ", ".join(k for k, ok in graded["checks"].items() if not ok)
                print("PASS" if passed else "FAIL", f"{reply.get('latency_s') or '-'} s,",
                      f"retrieval {graded['retrieval']}, faithfulness {graded['faithfulness']}",
                      "" if passed else f"— {why}")
        except KeyboardInterrupt:
            print("\ninterrupted; results so far are saved")
    run.summarize(results)
    print(f"  {means(results)}")
    print(f"\nsaved {os.path.relpath(out_path, run.REPO)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--label", help="name for this run")
    parser.add_argument("--only", help="comma-separated case ids")
    parser.add_argument("--category", help="run one category")
    parser.add_argument("--include-drafts", action="store_true", help="also run status: draft cases")
    parser.add_argument("--model", help="answering model (default EVAL_BACKEND_MODEL or the backend's default)")
    parser.add_argument("--judge", help="judge model (default EVAL_JUDGE_MODEL or gemma3:4b)")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per answer or verdict (default 600)")
    parser.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"), help="compare two saved runs")
    args = parser.parse_args()
    if args.compare:
        run.compare(*args.compare)
        for name, path in zip("AB", args.compare):
            print(f"{name}: {means(list(run.load_run(path)[1].values()))}")
        return
    env = run.load_env()
    worker = Worker(["docker", "exec", "-i", env.get("EVAL_BACKEND_CONTAINER", CONTAINER),
                     "python", "-u", "-c", WORKER.read_text()])
    try:
        evaluate(args, worker, env)
    finally:
        worker.close()


if __name__ == "__main__":
    main()
