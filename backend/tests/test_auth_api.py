"""HTTP-level authentication regression tests against the CI PostgreSQL database.

These tests create and remove only uniquely named test users. They never use a
production database; CI supplies its isolated PostGIS service database.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import User, app, password_hash, SessionLocal


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_user():
    created_ids = []

    def factory(*, active=True, role="admin"):
        email = f"auth-test-{uuid4().hex}@example.test"
        db = SessionLocal()
        try:
            user = User(
                email=email,
                full_name="Automated Test User",
                password_hash=password_hash.hash("Test-password-Only-123!"),
                role=role,
                is_active=active,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            created_ids.append(user.id)
            return email, user.id
        finally:
            db.close()

    yield factory

    if created_ids:
        db = SessionLocal()
        try:
            for user_id in created_ids:
                user = db.get(User, user_id)
                if user is not None:
                    db.delete(user)
            db.commit()
        finally:
            db.close()


def test_login_returns_access_token_and_user(client, make_user):
    email, _ = make_user()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Test-password-Only-123!"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == email
    assert body["user"]["role"] == "admin"


def test_login_rejects_incorrect_password(client, make_user):
    email, _ = make_user()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "incorrect-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_login_rejects_inactive_account(client, make_user):
    email, _ = make_user(active=False)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Test-password-Only-123!"},
    )

    assert response.status_code == 401


def test_authenticated_user_endpoint_returns_signed_in_identity(client, make_user):
    email, _ = make_user()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Test-password-Only-123!"},
    )
    assert login.status_code == 200

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == email


def test_authenticated_user_endpoint_rejects_missing_token(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
