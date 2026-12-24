# Database & Migrations

TriageOps AI uses SQLite (`TRIAGEOPS_DB_PATH`, default `triageops.db`) with `PRAGMA foreign_keys = ON`.

## Tables
- `organizations`, `users`, `revoked_tokens`
- `tickets`, `ticket_events`
- `knowledge_articles`, `tool_logs`, `audit_logs`
- `schema_migrations`

## Backup
```bash
sqlite3 triageops.db ".backup triageops_backup.db"
```
