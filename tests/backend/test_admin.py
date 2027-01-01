import uuid

from sqlalchemy import update

import models
import sessions
from test_sso import start_login, userinfo  # noqa: F401 (fixture)


async def sign_in_via_authentik(client, userinfo, email, name):
    userinfo["info"] = {"email": email, "name": name}
    query, _ = await start_login(client)
    await client.get("/auth/callback", params={"code": "c", "state": query["state"][0]},
                     headers={"user-agent": "Mozilla/5.0 (Test phone)"})
    return (await client.get("/auth/me")).json()["id"]


async def make_admin(session_maker, user_id):
    async with session_maker() as session:
        await session.execute(update(models.UserModel).where(models.UserModel.id == uuid.UUID(user_id)).values(role="admin"))
        await session.commit()


async def test_sessions_are_admin_only(client, signed_in):
    assert (await client.get("/admin/sessions")).status_code == 403


async def test_admin_sees_who_is_signed_in(client, userinfo, session_maker, make_client):
    admin_id = await sign_in_via_authentik(client, userinfo, "akshat@example.com", "Akshat")
    await make_admin(session_maker, admin_id)
    async with await make_client() as other:
        await sign_in_via_authentik(other, userinfo, "meera@example.com", "Meera")

        listed = (await client.get("/admin/sessions")).json()

        assert sorted(s["email"] for s in listed) == ["akshat@example.com", "meera@example.com"]
        meera = next(s for s in listed if s["email"] == "meera@example.com")
        assert meera["active_now"] and not meera["is_you"] and meera["user_agent"] == "Mozilla/5.0 (Test phone)"
        assert meera["signed_in_at"] and meera["last_seen_at"] and meera["expires_at"] > meera["signed_in_at"]
        assert next(s for s in listed if s["email"] == "akshat@example.com")["is_you"]
        assert [s["email"] for s in listed if s["is_current"]] == ["akshat@example.com"]

        # Signing out ends the session: gone from the list, and the old cookie no longer works.
        cookie = other.cookies.get(sessions.SESSION_COOKIE)
        await other.post("/auth/logout")
        assert [s["email"] for s in (await client.get("/admin/sessions")).json()] == ["akshat@example.com"]
        other.cookies.set(sessions.SESSION_COOKIE, cookie)
        assert (await other.get("/auth/me")).status_code == 401


async def test_old_cookies_without_a_session_id_still_work(client, signed_in):
    # conftest's sign_in_as signs {"uid": ...} like cookies from before user_sessions.
    assert (await client.get("/auth/me")).status_code == 200


async def test_approval_is_off_by_default(client, userinfo):
    await sign_in_via_authentik(client, userinfo, "new@example.com", "New")
    assert (await client.get("/auth/me")).status_code == 200


async def test_with_approval_on_a_new_person_waits_until_an_admin_approves(client, userinfo, make_client, session_maker, monkeypatch):
    from routers import sso
    monkeypatch.setattr(sso, "SIGNUP_APPROVAL", True)
    newcomer = client
    userinfo["info"] = {"email": "new@example.com", "name": "New"}
    query, _ = await start_login(newcomer)
    response = await newcomer.get("/auth/callback", params={"code": "c", "state": query["state"][0]})
    assert response.headers["location"] == "http://test/?signin=pending"
    assert (await newcomer.get("/auth/me")).status_code == 401

    admin = await make_client()
    admin_id = await sign_in_as_admin(session_maker, admin)
    pending = (await admin.get("/admin/users/pending")).json()
    assert [p["email"] for p in pending] == ["new@example.com"]
    approved = await admin.post(f"/admin/users/{pending[0]['id']}/approve")
    assert approved.status_code == 200
    assert (await admin.get("/admin/users/pending")).json() == []

    query, _ = await start_login(newcomer)
    response = await newcomer.get("/auth/callback", params={"code": "d", "state": query["state"][0]})
    assert response.headers["location"] == "http://test/"
    assert admin_id


async def test_approval_routes_are_admin_only_and_know_the_user(client, signed_in, make_client, session_maker):
    assert (await client.get("/admin/users/pending")).status_code == 403
    assert (await client.post(f"/admin/users/{uuid.uuid4()}/approve")).status_code == 403
    admin = await make_client()
    await sign_in_as_admin(session_maker, admin)
    assert (await admin.post(f"/admin/users/{uuid.uuid4()}/approve")).status_code == 404
    anonymous = await make_client()
    assert (await anonymous.get("/admin/users/pending")).status_code == 401


async def sign_in_as_admin(session_maker, client):
    async with session_maker() as session:
        user = models.UserModel(email="boss@example.com", name="Boss", password_hash="!", is_verified=True, role="admin")
        session.add(user)
        await session.commit()
        await session.refresh(user)
    client.cookies.set(sessions.SESSION_COOKIE, sessions.sign({"uid": str(user.id)}, 3600))
    return str(user.id)
