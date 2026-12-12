from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.ratelimit import RateLimiter
from app.models import AuditEvent, User, UserSession


def test_register_login_logout_flow(make_client):
    api = make_client("carol@example.com", "a-strong-pass-1")
    me = api.get("/api/v1/users/me")
    assert me.status_code == 200
    assert me.json()["email"] == "carol@example.com"
    assert me.json()["base_currency"] == "KZT"

    assert api.post("/api/v1/auth/logout").status_code == 204
    assert api.get("/api/v1/users/me").status_code == 401

    login = api.post(
        "/api/v1/auth/login", json={"email": "CAROL@example.com", "password": "a-strong-pass-1"}
    )
    assert login.status_code == 200
    assert login.json()["csrf_token"]
    assert api.get("/api/v1/users/me").status_code == 200


def test_register_creates_default_categories(alice):
    cats = alice.categories()
    assert "Food and groceries" in cats and cats["Food and groceries"]["kind"] == "expense"
    assert "Salary" in cats and cats["Salary"]["kind"] == "income"
    assert len(cats) == 15


def test_password_is_hashed_and_not_logged(alice, db):
    user = db.scalar(select(User).where(User.email == "alice@example.com"))
    assert user.password_hash.startswith("$argon2")
    assert "correct-horse-42" not in user.password_hash
    events = db.scalars(select(AuditEvent)).all()
    assert events and all("correct-horse-42" not in str(e.metadata_) for e in events)
    session = db.scalar(select(UserSession).where(UserSession.user_id == user.id))
    cookie = alice.client.cookies.get("pft_session")
    assert cookie and session.token_hash != cookie  # only the hash is stored


def test_wrong_password_and_duplicate_email(make_client, alice):
    anon = make_client(register=False)
    bad = anon.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": "wrong-pass-123"}
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"
    unknown = anon.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-pass-123"}
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["message"] == bad.json()["error"]["message"]
    dup = anon.post(
        "/api/v1/auth/register", json={"email": "Alice@Example.com", "password": "another-pass-9"}
    )
    assert dup.status_code == 409


def test_weak_password_rejected(make_client):
    anon = make_client(register=False)
    r = anon.post("/api/v1/auth/register", json={"email": "d@example.com", "password": "short"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    r = anon.post(
        "/api/v1/auth/register", json={"email": "d@example.com", "password": "onlyletterslong"}
    )
    assert r.status_code == 422


def test_unauthenticated_requests_are_rejected(make_client):
    anon = make_client(register=False)
    for url in ("/api/v1/transactions", "/api/v1/categories", "/api/v1/dashboard",
                "/api/v1/exports/transactions.csv", "/api/v1/recurring", "/api/v1/imports"):
        assert anon.get(url).status_code == 401, url


def test_csrf_token_required_for_writes(alice):
    body = {"name": "Coffee", "kind": "expense"}
    no_header = alice.client.post("/api/v1/categories", json=body)
    assert no_header.status_code == 403
    assert no_header.json()["error"]["code"] == "csrf_failed"
    wrong = alice.client.post("/api/v1/categories", json=body, headers={"X-CSRF-Token": "nope"})
    assert wrong.status_code == 403
    assert alice.post("/api/v1/categories", json=body).status_code == 201


def test_expired_session_is_rejected(alice, db):
    db.execute(
        UserSession.__table__.update().values(
            created_at=datetime.now(UTC) - timedelta(days=2),
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
    )
    db.commit()
    r = alice.get("/api/v1/users/me")
    assert r.status_code == 401


def test_logout_revokes_server_side_session(alice):
    token = alice.client.cookies.get("pft_session")
    alice.post("/api/v1/auth/logout")
    alice.client.cookies.set("pft_session", token)  # replay the old cookie
    assert alice.get("/api/v1/users/me").status_code == 401


def test_login_rate_limit(make_client, monkeypatch):
    from app.api.v1 import auth

    monkeypatch.setattr(auth, "login_limiter", RateLimiter(3, 60))
    anon = make_client(register=False)
    body = {"email": "x@example.com", "password": "whatever-123"}
    codes = [anon.post("/api/v1/auth/login", json=body).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    assert anon.post("/api/v1/auth/login", json=body).headers.get("Retry-After")


def test_preferences_and_currency_lock(alice):
    r = alice.patch("/api/v1/users/me", json={"timezone": "Asia/Tashkent", "locale": "en-US"})
    assert r.status_code == 200 and r.json()["timezone"] == "Asia/Tashkent"
    assert alice.patch("/api/v1/users/me", json={"timezone": "Mars/Base"}).status_code == 422
    assert alice.patch("/api/v1/users/me", json={"base_currency": "UZS"}).status_code == 200
    alice.add_tx(amount="10.00", currency="UZS")
    locked = alice.patch("/api/v1/users/me", json={"base_currency": "KZT"})
    assert locked.status_code == 400
    assert locked.json()["error"]["code"] == "currency_locked"


def test_errors_do_not_leak_internals(alice):
    r = alice.get("/api/v1/transactions/not-a-uuid")
    assert r.status_code == 422
    assert "Traceback" not in r.text
    assert set(r.json()) == {"error"}
