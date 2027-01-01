import logging
import os
import time

import logging_setup
import tracing

logging_setup.configure()  # LOG_LEVEL, LOG_FILE, … (before the routers, so their import-time logs count)

tracing.configure()

from fastapi import FastAPI, Request
from fastapi.responses import ORJSONResponse
from routers import admin, auth, chats, sso, collections, market



def _on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


# The interactive API pages (/docs, /redoc, /openapi.json) list every route to anyone who can reach
# the backend, so they are off unless API_DOCS=true.
_docs = _on("API_DOCS")
app = FastAPI(title="Laptop Dev Backend Engine", default_response_class=ORJSONResponse,
              docs_url="/docs" if _docs else None, redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)

# One line per request from laptop-frontend (through its proxy): method, path, status and how long the
# backend took, e.g. "POST /chats/<id>/messages -> 201 in 48213 ms" (answers on CPU take a while).
# Path only, never the query string (the sign-in callback carries a code there). LOG_REQUEST_TIMING=false
# turns it off; /health is left out.
timing_log = logging.getLogger("timing")
LOG_REQUEST_TIMING = os.environ.get("LOG_REQUEST_TIMING", "true").strip().lower() not in ("false", "0", "no")

if LOG_REQUEST_TIMING:
    @app.middleware("http")
    async def log_request_timing(request: Request, call_next):
        started = time.perf_counter()
        status_code = 500  # if the handler raises
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            if request.url.path != "/health":
                question = getattr(request.state, "question", None)
                timing_log.info("%s %s -> %s in %.0f ms%s", request.method, request.url.path, status_code,
                                (time.perf_counter() - started) * 1000,
                                "" if question is None else tracing.question_for_log(question))



def install_routers(target: FastAPI, legacy_password_auth: bool) -> None:
    """The routes. Sign-in is authentik's (routers/sso.py) and every other route asks who is calling
    (sessions.current_user). routers/auth.py is the older password system: it has no check on who
    is calling (anyone could register accounts, list users or trigger emails), nothing in this stack
    uses it, so it is only there with LEGACY_PASSWORD_AUTH=true."""
    if legacy_password_auth:
        target.include_router(auth.router)
    for router in (chats, sso, admin, collections, market):
        target.include_router(router.router)


# API only: the chat UI is the separate laptop-frontend app.
install_routers(app, _on("LEGACY_PASSWORD_AUTH"))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "environment": "laptop-sandbox"}
