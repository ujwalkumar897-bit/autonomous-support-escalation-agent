# Security Model

- **Password Hashing**: Argon2id via `argon2-cffi`.
- **JWT & Sessions**: HS256-signed tokens with `jti` revocation persisted in SQLite (`revoked_tokens`).
- **Production Guardrail**: `ENV=production` refuses startup if `JWT_SECRET_KEY` is left at the development default or is shorter than 32 characters.
- **RBAC & Multi-Tenancy**: Every tenant query filters by `user.org_id` from the verified JWT. Registration cannot assign `admin` role.
- **Rate Limiting**: Sliding-window rate limiter on `/auth/login` and `/auth/register`.
- **Security Headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
