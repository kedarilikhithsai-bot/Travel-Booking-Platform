"""Tests for user registration, login, PBKDF2 hashing, and JWT auth."""

from __future__ import annotations


def test_register_login_and_me(client):
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Priya Nair",
            "email": "Priya.Nair@Example.com",
            "password": "MySecurePassword99",
            "phone": "+1-555-0100",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.get_json()
    assert reg_data["user"]["email"] == "priya.nair@example.com"
    assert "password_hash" not in reg_data["user"]
    assert reg_data["access_token"]
    assert reg_data["notification_subscription"]["email"] == "priya.nair@example.com"

    # Duplicate email should fail with 409
    dup_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Priya Two",
            "email": "priya.nair@example.com",
            "password": "AnotherPassword99",
        },
    )
    assert dup_resp.status_code == 409

    # Login should succeed
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "priya.nair@example.com", "password": "MySecurePassword99"},
    )
    assert login_resp.status_code == 200
    token = login_resp.get_json()["access_token"]

    # /me requires valid token
    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.get_json()["user"]["full_name"] == "Priya Nair"


def test_auth_validation_and_rejection(client):
    bad_email = client.post(
        "/api/auth/register",
        json={"full_name": "Test User", "email": "not-an-email", "password": "ValidPassword1"},
    )
    assert bad_email.status_code == 400

    short_pw = client.post(
        "/api/auth/register",
        json={"full_name": "Test User", "email": "user@example.com", "password": "123"},
    )
    assert short_pw.status_code == 400

    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    tampered = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert tampered.status_code == 401
