import base64
import hashlib
import hmac
import json
import os
import time
from threading import Lock
from typing import Literal

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

RoleType = Literal["admin", "agent", "viewer"]

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "triageops-dev-secret-change-in-prod-2026")
TOKEN_EXPIRE_SECONDS = 60 * 60 * 8  # 8 hours

security_scheme = HTTPBearer(auto_error=False)


class UserPublic(BaseModel):
    username: str
    full_name: str
    role: RoleType


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=60)
    password: str = Field(min_length=4, max_length=120)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=6, max_length=120)
    role: Literal["agent", "viewer"] = "viewer"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str, salt: str | None = None) -> str:
    salt_val = salt or os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 100_000)
    return f"{salt_val}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_val, expected_hex = stored.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_access_token(user: UserPublic, expires_in: int = TOKEN_EXPIRE_SECONDS) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    now = int(time.time())
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": user.username,
                "name": user.full_name,
                "role": user.role,
                "iat": now,
                "exp": now + expires_in,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_access_token(token: str) -> dict:
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed JWT token")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")

    payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has expired")
    return payload


class AuthStore:
    def __init__(self) -> None:
        self._lock = Lock()
        self._users: dict[str, dict] = {}
        self._revoked_tokens: set[str] = set()
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        defaults = [
            ("admin", "Alex Rivera (Admin)", "admin", "admin123"),
            ("agent", "Jordan Lee (Specialist)", "agent", "agent123"),
            ("viewer", "Sam Patel (Auditor)", "viewer", "viewer123"),
        ]
        for username, full_name, role, pw in defaults:
            self._users[username] = {
                "username": username,
                "full_name": full_name,
                "role": role,
                "password_hash": hash_password(pw),
            }

    def authenticate(self, username: str, password: str) -> UserPublic | None:
        with self._lock:
            record = self._users.get(username)
        if not record or not verify_password(password, record["password_hash"]):
            return None
        return UserPublic(username=record["username"], full_name=record["full_name"], role=record["role"])

    def register(self, req: RegisterRequest) -> UserPublic:
        with self._lock:
            if req.username in self._users:
                raise ValueError(f"Username '{req.username}' is already taken")
            self._users[req.username] = {
                "username": req.username,
                "full_name": req.full_name,
                "role": req.role,
                "password_hash": hash_password(req.password),
            }
        return UserPublic(username=req.username, full_name=req.full_name, role=req.role)

    def revoke_token(self, token: str) -> None:
        with self._lock:
            self._revoked_tokens.add(token)

    def is_revoked(self, token: str) -> bool:
        with self._lock:
            return token in self._revoked_tokens


auth_store = AuthStore()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
) -> UserPublic:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    token = credentials.credentials
    if auth_store.is_revoked(token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")
    payload = decode_access_token(token)
    return UserPublic(username=payload["sub"], full_name=payload["name"], role=payload["role"])


def require_roles(*allowed_roles: RoleType):
    def _dependency(user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission. Required: {', '.join(allowed_roles)}",
            )
        return user

    return _dependency
