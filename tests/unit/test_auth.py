from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api import auth


@pytest.fixture(autouse=True)
def reset_secret_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "unit-test-secret")
    auth._secret_key.cache_clear()
    yield
    auth._secret_key.cache_clear()


def test_create_and_decode_access_token_round_trip():
    token = auth.create_access_token(
        user_id="USR-1",
        username="alice",
        role=auth.Roles.SUPER_ADMIN,
    )

    payload = auth.decode_access_token(token)

    assert payload["sub"] == "alice"
    assert payload["user_id"] == "USR-1"
    assert payload["role"] == auth.Roles.SUPER_ADMIN


def test_decode_access_token_rejects_invalid_token():
    with pytest.raises(HTTPException) as exc:
        auth.decode_access_token("not-a-real-token")

    assert exc.value.status_code == 401
    assert exc.value.detail == "Could not validate credentials."


def test_require_role_allows_authorized_user():
    guard = auth.require_role(auth.Roles.SUPER_ADMIN, auth.Roles.ANALYST)
    user = SimpleNamespace(role=auth.Roles.ANALYST)

    assert guard(user) is user


def test_require_role_rejects_unauthorized_user():
    guard = auth.require_role(auth.Roles.SUPER_ADMIN)

    with pytest.raises(HTTPException) as exc:
        guard(SimpleNamespace(role=auth.Roles.ANALYST))

    assert exc.value.status_code == 403
    assert "Access denied" in exc.value.detail
