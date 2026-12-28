"""The half of run_backend.py that runs inside the laptop-backend container, piped in with
`docker exec -i … python -c`. Reads one JSON request per line on stdin and writes one reply per line:

  {"op": "answer", "model", "question", "history", "web_search", "timeout"}
  {"op": "judge", "model", "prompt", "timeout"}

"answer" calls routers.chats._generate, the code behind POST /chats/{id}/messages, with a chat id
that doesn't exist: no sign-in, nothing stored, no documents.
"""

import asyncio
import hashlib
import json
import sys
import time
import uuid
from types import SimpleNamespace

import httpx

import chat_service
import research
import web_search
from routers import chats

# Replies are marked: the backend's own logging may share stdout.
MARK = "@@EVAL "
CODE = ["routers/chats.py", "web_search.py", "chat_service.py", "research.py"]


def reply(data: dict) -> None:
    print(MARK + json.dumps(data), flush=True)


async def answer(request: dict) -> dict:
    web_search.WEB_SEARCH = DEFAULT_WEB_SEARCH if request["web_search"] else "off"
    chat = SimpleNamespace(id=uuid.uuid4(), user_id="eval", model_id=chat_service._with_tag(request["model"]))
    history = chats._history([SimpleNamespace(**m) for m in request["history"]])
    started, first = time.monotonic(), []
    content, searched, results = await chats._generate(
        chat, request["question"], history, on_token=lambda text: first or first.append(time.monotonic()))
    return {"answer": content, "web_searched": searched, "web_results": results,
            "latency_s": round(time.monotonic() - started, 1),
            "first_token_s": round(first[0] - started, 1) if first else None}


async def judge(request: dict) -> dict:
    async with httpx.AsyncClient(base_url=chat_service.OLLAMA_BASE_URL, timeout=request["timeout"]) as client:
        response = await client.post("/api/generate", json={
            "model": request["model"], "prompt": request["prompt"], "stream": False,
            "options": {"temperature": 0, "num_predict": 5, "num_ctx": 4096},
        })
        response.raise_for_status()
    return {"response": response.json().get("response", "")}


async def main() -> None:
    hashes = {}
    for path in CODE:
        with open(path, "rb") as f:
            hashes[path] = hashlib.sha256(f.read()).hexdigest()
    reply({"code": hashes, "default_model": chat_service.DEFAULT_CHAT_MODEL,
           "decision_model": web_search.DECISION_MODEL,
           "sources_only": chats.ANSWER_FROM_SOURCES_ONLY, "research_agent": research.ENABLED})
    for line in sys.stdin:
        request = json.loads(line)
        operation = {"answer": answer, "judge": judge}[request["op"]]
        try:
            reply(await asyncio.wait_for(operation(request), request["timeout"]))
        except Exception as exc:  # one case failing must not end the run
            reply({"error": f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}"[:300]})


DEFAULT_WEB_SEARCH = web_search.WEB_SEARCH
asyncio.run(main())
