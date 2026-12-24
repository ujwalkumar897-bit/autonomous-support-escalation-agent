import pytest
from fastapi import HTTPException

from app.auth import (
    RegisterRequest,
    UserPublic,
    auth_store,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification():
    hashed = hash_password("s3cretPass!")
    assert verify_password("s3cretPass!", hashed) is True
    assert verify_password("wrongPass", hashed) is False


def test_jwt_create_and_decode():
    user = UserPublic(username="agent", org_id="org_default", full_name="Jordan Lee", role="agent")
    token = create_access_token(user, expires_in=3600)
    payload = decode_access_token(token)
    assert payload["sub"] == "agent"
    assert payload["role"] == "agent"


def test_jwt_expired_and_tampered_rejected():
    user = UserPublic(username="viewer", org_id="org_default", full_name="Sam", role="viewer")
    expired = create_access_token(user, expires_in=-10)
    with pytest.raises(HTTPException) as exc:
        decode_access_token(expired)
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException):
        decode_access_token("invalid.token.sig")


def test_register_duplicate_raises():
    req = RegisterRequest(username="admin", full_name="Dup", password="password123", role="viewer")
    with pytest.raises(ValueError):
        auth_store.register(req)
