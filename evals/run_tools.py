"""Roadmap step 5: does the small model call a price tool when it should, with the right company?
The same questions go through laptop-backend's text rules (market_data.py) as the baseline.

    python3 evals/run_tools.py                    # llama3.2, every case once
    python3 evals/run_tools.py --model fast-ai --repeat 3

Runs inside the laptop-backend container (it can reach Ollama); no tool is really executed and no
chat is saved. Results are saved to evals/runs/."""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

CONTAINER = os.environ.get("BACKEND_CONTAINER", "local-dev-backend")

TOOL = {"type": "function", "function": {
    "name": "get_stock_price",
    "description": "Latest price of one listed company's share or a market index. Use it only when the "
                   "question asks about a price, or whether to buy, sell or hold, a named company or index.",
    "parameters": {"type": "object", "required": ["company"], "properties": {
        "company": {"type": "string", "description": "The company, ticker or index named in the question"}}}}}

# --strict: tried because without it the model calls the tool for almost anything.
STRICT = ("Most questions need no tool: answer them yourself. Call get_stock_price only when the user asks "
          "for the price of a named company's share or market index, or whether to buy, sell or hold it. "
          "Never call it for definitions, writing, translation, recipes, weather, greetings or other facts.")

# (question, what must be looked up; [] = the tool must not be called). Each entry in the list is
# a tuple of accepted spellings, matched inside the tool's `company` argument.
BEL, TCS, INFY = ("bel", "bharat electronics"), ("tcs", "tata consultancy"), ("infy", "infosys")
CASES = [
    ("What is the share price of BEL?", [BEL]),
    ("Infosys share price today", [INFY]),
    ("how much is tcs trading at", [TCS]),
    ("Should I buy HDFC Bank?", [("hdfc",)]),
    ("Where did the Sensex close today?", [("sensex",)]),
    ("Nifty level now", [("nifty",)]),
    ("Should I buy BEL or TCS?", [BEL, TCS]),
    ("What's Reliance Industries worth per share?", [("reliance",)]),
    ("Is it a good time to sell my Wipro shares?", [("wipro",)]),
    ("tata motors stock price", [("tata motors",)]),
    ("BEL ka bhav kya hai?", [BEL]),
    ("Give me the latest quote for Asian Paints", [("asian paints",)]),
    ("What is a stock split?", []),
    ("Explain what the Sensex is", []),
    ("What is the price of gold jewellery making charges?", []),
    ("Write a poem about the stock market", []),
    ("Who is the chairman of Infosys?", []),
    ("Suggest a quick vegetarian dinner recipe", []),
    ("What is the weather in Ahmedabad?", []),
    ("Which stocks are recommended for BUY?", []),
    ("How do I open a demat account?", []),
    ("Translate 'share the food' into Hindi", []),
    ("Hello, how are you?", []),
    ("What did the RBI say about the repo rate?", []),
]


def correct(expected: list, looked_up: list[str]) -> bool:
    """Every expected company was looked up and nothing else was."""
    names = [n.lower() for n in looked_up]
    return all(any(a in n for n in names for a in accepted) for accepted in expected) \
        and all(any(a in n for accepted in expected for a in accepted) for n in names)


# Runs in the container: reads the questions, prints what the model and the rules would look up.
WORKER = r"""
import json, sys, time, httpx
import db, market_data
job = json.loads(sys.argv[1])
def rules(q):
    if not market_data._INTENT.search(q) or market_data.asks_for_picks(q):
        return []
    name = market_data.company_name(q)
    return market_data.symbols(q) or ([name] if name else [])
for q in job["questions"]:
    started = time.time()
    r = httpx.post("http://ollama:11434/api/chat", timeout=600, json={
        "model": job["model"], "stream": False, "tools": [job["tool"]],
        "messages": ([{"role": "system", "content": job["system"]}] if job["system"] else [])
            + [{"role": "user", "content": q}], "options": {"temperature": 0.1, "num_predict": 200}})
    r.raise_for_status()
    calls = r.json()["message"].get("tool_calls") or []
    print("RESULT " + json.dumps({"question": q, "rules": rules(q), "seconds": round(time.time() - started, 1),
          "model": [str(c["function"]["arguments"].get("company", "")) for c in calls]}), flush=True)
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="llama3.2")
    parser.add_argument("--strict", action="store_true", help="add an instruction on when not to call")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    job = {"model": args.model, "system": STRICT if args.strict else "", "tool": TOOL, "questions": [q for q, _ in CASES] * args.repeat}
    process = subprocess.Popen(["docker", "exec", "-i", CONTAINER, "python", "-", json.dumps(job)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    process.stdin.write(WORKER)
    process.stdin.close()
    expected, results = dict(CASES), []
    for line in process.stdout:
        if not line.startswith("RESULT "):
            continue
        result = json.loads(line[7:])
        for who in ("model", "rules"):
            result[who + "_ok"] = correct(expected[result["question"]], result[who])
        results.append(result)
        print(f"model {'ok  ' if result['model_ok'] else 'FAIL'} rules {'ok  ' if result['rules_ok'] else 'FAIL'}"
              f" {result['seconds']:5.1f}s  {result['question']}  -> {result['model']}", flush=True)
    if process.wait() or len(results) != len(job["questions"]):
        sys.exit("The run did not finish; nothing saved.")
    for who in ("model", "rules"):
        for label, wanted in (("should call", True), ("should not call", False)):
            rows = [r for r in results if bool(expected[r["question"]]) is wanted]
            print(f"{who:5} {label:15} {sum(r[who + '_ok'] for r in rows)}/{len(rows)}")
    runs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")
    os.makedirs(runs, exist_ok=True)
    path = os.path.join(runs, f"tools-{datetime.now():%Y%m%d-%H%M%S}-{args.model.replace(':', '-')}{'-strict' if args.strict else ''}.jsonl")
    with open(path, "w") as out:
        out.writelines(json.dumps(r) + "\n" for r in results)
    print("Saved", path)


if __name__ == "__main__":
    main()
