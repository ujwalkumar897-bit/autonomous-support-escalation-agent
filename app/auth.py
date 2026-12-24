import base64
import hashlib
import hmac
import json
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from threading import Lock
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.config import settings
from app.database import Database
from app.models import RoleType, UserPublic

ph = PasswordHasher()
security_scheme = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=60)
    password: str = Field(min_length=4, max_length=120)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=6, max_length=120)
    organization_name: str | None = Field(default=None, min_length=2, max_length=100)
    invitation_token: str | None = Field(default=None, min_length=8, max_length=120)


class InvitationCreateRequest(BaseModel):
    role: Literal["agent", "viewer"] = "agent"
    expires_hours: int = Field(default=48, ge=1, le=168)


class RateLimiter:
    """In-memory sliding-window rate limiter for auth endpoints."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            timestamps = [t for t in self._hits[key] if t > cutoff]
            if len(timestamps) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many authentication attempts. Please try again later.",
                )
            timestamps.append(now)
            self._hits[key] = timestamps


auth_rate_limiter = RateLimiter(max_requests=settings.rate_limit_auth_per_min, window_seconds=60)


def check_auth_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(client_ip)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, stored: str) -> bool:
    try:
        return ph.verify(stored, password)
    except (VerifyMismatchError, Exception):
        return False


def create_access_token(user: UserPublic, expires_in: int | None = None) -> str:
    ttl = expires_in if expires_in is not None else settings.jwt_expire_seconds
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    now = int(time.time())
    payload = _b64url_encode(
        json.dumps(
            {
                "jti": uuid.uuid4().hex,
                "sub": user.username,
                "org_id": user.org_id,
                "name": user.full_name,
                "role": user.role,
                "iat": now,
                "exp": now + ttl,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(settings.jwt_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_access_token(token: str) -> dict:
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed JWT token")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(settings.jwt_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")

    payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has expired")
    return payload


class AuthStore:
    def __init__(self, db: Database) -> None:
        self._db = db
        if settings.env != "production":
            self._seed_demo_users()

    def _seed_demo_users(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        defaults = [
            ("admin", "org_default", "Alex Rivera (Admin)", "admin", "admin123"),
            ("agent", "org_default", "Jordan Lee (Specialist)", "agent", "agent123"),
            ("viewer", "org_default", "Sam Patel (Auditor)", "viewer", "viewer123"),
            ("beta_admin", "org_beta", "Maya Chen (Beta Admin)", "admin", "beta123"),
        ]
        with self._db.lock, self._db.conn:
            for username, org_id, full_name, role, pw in defaults:
                existing = self._db.conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
                if not existing:
                    self._db.conn.execute(
                        "INSERT INTO users (username, org_id, full_name, role, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                        (username, org_id, full_name, role, hash_password(pw), now),
                    )

    def authenticate(self, username: str, password: str) -> UserPublic | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT username, org_id, full_name, role, password_hash, is_active FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        if not row or not row["is_active"] or not verify_password(password, row["password_hash"]):
            return None
        return UserPublic(
            username=row["username"],
            org_id=row["org_id"],
            full_name=row["full_name"],
            role=row["role"],
            is_active=bool(row["is_active"]),
        )

    def register(self, req: RegisterRequest) -> UserPublic:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            existing = self._db.conn.execute("SELECT 1 FROM users WHERE username = ?", (req.username,)).fetchone()
            if existing:
                raise ValueError(f"Username '{req.username}' is already taken")

            if req.invitation_token:
                inv = self._db.conn.execute(
                    "SELECT token, org_id, role, expires_at, used_at FROM invitations WHERE token = ?",
                    (req.invitation_token,),
                ).fetchone()
                if not inv:
                    raise ValueError("Invalid invitation token")
                if inv["used_at"] is not None:
                    raise ValueError("Invitation token has already been used")
                if inv["expires_at"] < now:
                    raise ValueError("Invitation token has expired")
                org_id = inv["org_id"]
                role: RoleType = inv["role"]
                self._db.conn.execute("UPDATE invitations SET used_at = ? WHERE token = ?", (now, req.invitation_token))
            else:
                org_id = f"org_{uuid.uuid4().hex[:8]}"
                org_name = req.organization_name or f"{req.full_name}'s Workspace"
                self._db.conn.execute(
                    "INSERT INTO organizations (org_id, name, plan, escalation_threshold, auto_assign_enabled, created_at) VALUES (?, ?, 'starter', 0.65, 1, ?)",
                    (org_id, org_name, now),
                )
                role = "admin"

            self._db.conn.execute(
                "INSERT INTO users (username, org_id, full_name, role, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (req.username, org_id, req.full_name, role, hash_password(req.password), now),
            )
        return UserPublic(username=req.username, org_id=org_id, full_name=req.full_name, role=role, is_active=True)

    def create_invitation(self, org_id: str, created_by: str, role: Literal["agent", "viewer"], expires_hours: int) -> dict:
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        expires_at = (now_dt + timedelta(hours=expires_hours)).isoformat()
        token = f"inv_{uuid.uuid4().hex}"
        with self._db.lock, self._db.conn:
            self._db.conn.execute(
                "INSERT INTO invitations (token, org_id, role, created_by, expires_at, used_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (token, org_id, role, created_by, expires_at),
            )
        return {"token": token, "org_id": org_id, "role": role, "created_by": created_by, "expires_at": expires_at}

    def list_invitations(self, org_id: str) -> list[dict]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT token, org_id, role, created_by, expires_at, used_at FROM invitations WHERE org_id = ? ORDER BY expires_at DESC",
                (org_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke_token(self, jti: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            self._db.conn.execute("INSERT OR IGNORE INTO revoked_tokens (jti, revoked_at) VALUES (?, ?)", (jti, now))

    def is_revoked(self, jti: str) -> bool:
        with self._db.lock:
            row = self._db.conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
        return row is not None


db = Database()
auth_store = AuthStore(db)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
) -> UserPublic:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    jti = payload.get("jti", "")
    if jti and auth_store.is_revoked(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")

    username = payload["sub"]
    with db.lock:
        row = db.conn.execute(
            "SELECT username, org_id, full_name, role, is_active FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if not row or not row["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account is inactive or not found")

    return UserPublic(
        username=row["username"],
        org_id=row["org_id"],
        full_name=row["full_name"],
        role=row["role"],
        is_active=bool(row["is_active"]),
    )


def require_roles(*allowed_roles: RoleType):
    def _dependency(user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission. Required: {', '.join(allowed_roles)}",
            )
        return user

    return _dependency
