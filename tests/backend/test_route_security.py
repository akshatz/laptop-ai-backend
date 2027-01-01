"""Every route asks who is calling, except the few that are public on purpose."""

import re

from fastapi import FastAPI

import main

# Public on purpose: the health check and the steps of signing in with authentik.
PUBLIC = {("GET", "/health"), ("GET", "/auth/login"), ("GET", "/auth/callback"), ("GET", "/auth/me"),
          ("POST", "/auth/logout")}
# The older password system: no check on who is calling, so off unless LEGACY_PASSWORD_AUTH=true.
LEGACY = {"/users", "/users/verify", "/users/deactivate", "/users/reactivate", "/login", "/mfa/enable",
          "/mfa/disable", "/mfa/verify-otp", "/password/change", "/password/forgot", "/password/reset"}
SOME_ID = "00000000-0000-0000-0000-000000000000"


def _routes(app: FastAPI):
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


async def test_every_route_refuses_someone_who_is_not_signed_in(client):
    asked = 0
    for method, path in _routes(main.app):
        if (method, path) in PUBLIC or path in LEGACY:
            continue
        response = await client.request(method, re.sub(r"\{[^}]+\}", SOME_ID, path), json={})
        assert response.status_code == 401, f"{method} {path} answered {response.status_code} without a sign-in"
        asked += 1
    assert asked > 30  # the routes were found


def test_the_older_password_routes_are_only_there_when_asked_for():
    off, on = FastAPI(), FastAPI()
    main.install_routers(off, legacy_password_auth=False)
    main.install_routers(on, legacy_password_auth=True)

    assert not {p for _, p in _routes(off)} & LEGACY
    assert LEGACY <= {p for _, p in _routes(on)}
    assert main.app.openapi_url == "/openapi.json"  # the test setting API_DOCS=true; off otherwise


def test_the_api_pages_are_off_by_default(monkeypatch):
    monkeypatch.delenv("API_DOCS", raising=False)
    assert main._on("API_DOCS") is False
    monkeypatch.setenv("API_DOCS", "true")
    assert main._on("API_DOCS") is True
