import sqlite3
from datetime import datetime, timezone
from threading import Lock

from app.config import settings


class Database:
    """Thread-safe SQLite connection manager with safe, non-destructive schema migrations."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or settings.db_path
        self._lock = Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    @property
    def lock(self) -> Lock:
        return self._lock

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _column_exists(self, table: str, column: str) -> bool:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        return any(r["name"] == column for r in rows)

    def _migrate(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS organizations (
                    org_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    plan TEXT NOT NULL DEFAULT 'enterprise',
                    escalation_threshold REAL NOT NULL DEFAULT 0.65,
                    auto_assign_enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    org_id TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin', 'agent', 'viewer')),
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (org_id) REFERENCES organizations(org_id)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti TEXT PRIMARY KEY,
                    revoked_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT NOT NULL,
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    ticket_json TEXT NOT NULL,
                    triage_json TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    escalate INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    assigned_to TEXT,
                    team TEXT,
                    escalation_reason TEXT,
                    escalation_severity TEXT,
                    sla_deadline TEXT,
                    internal_notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    resolved_at TEXT,
                    resolution_note TEXT,
                    PRIMARY KEY (org_id, ticket_id)
                )
                """
            )
            # Safe additive migrations for pre-existing v1/v2 databases
            additive_ticket_cols = [
                ("org_id", "TEXT NOT NULL DEFAULT 'org_default'"),
                ("assigned_to", "TEXT"),
                ("team", "TEXT"),
                ("escalation_reason", "TEXT"),
                ("escalation_severity", "TEXT"),
                ("sla_deadline", "TEXT"),
                ("internal_notes", "TEXT"),
                ("updated_at", "TEXT"),
            ]
            for col_name, col_def in additive_ticket_cols:
                if not self._column_exists("tickets", col_name):
                    self._conn.execute(f"ALTER TABLE tickets ADD COLUMN {col_name} {col_def}")

            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ticket_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id TEXT NOT NULL,
                    ticket_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    from_status TEXT,
                    to_status TEXT,
                    note TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tool_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    actor TEXT NOT NULL DEFAULT 'system',
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    duration_ms REAL NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )
            for col_name, col_def in [("org_id", "TEXT NOT NULL DEFAULT 'org_default'"), ("actor", "TEXT NOT NULL DEFAULT 'system'")]:
                if not self._column_exists("tool_logs", col_name):
                    self._conn.execute(f"ALTER TABLE tool_logs ADD COLUMN {col_name} {col_def}")

            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS knowledge_articles (
                    id TEXT PRIMARY KEY,
                    org_id TEXT NOT NULL DEFAULT 'system',
                    title TEXT NOT NULL,
                    text TEXT NOT NULL,
                    category TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS invitations (
                    token TEXT PRIMARY KEY,
                    org_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('agent', 'viewer')),
                    created_by TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    FOREIGN KEY (org_id) REFERENCES organizations(org_id)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS idempotency_records (
                    org_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (org_id, tool_name, idempotency_key)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

            # Indexes for tenant-scoped queries
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_org_status ON tickets(org_id, status)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_org_cat ON tickets(org_id, category)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_org_time ON audit_logs(org_id, created_at DESC)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_tool_org_time ON tool_logs(org_id, timestamp DESC)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_kb_org_cat ON knowledge_articles(org_id, category)")

            # Seed default organizations if missing
            self._conn.execute(
                "INSERT OR IGNORE INTO organizations (org_id, name, plan, escalation_threshold, auto_assign_enabled, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                ("org_default", "Acme Cloud Corp", "enterprise", 0.65, 1, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO organizations (org_id, name, plan, escalation_threshold, auto_assign_enabled, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                ("org_beta", "Beta FinTech Ltd", "growth", 0.70, 1, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (1, ?)",
                (now,),
            )

            # Migration v2: Ensure tickets uses composite PRIMARY KEY (org_id, ticket_id)
            mig2 = self._conn.execute("SELECT 1 FROM schema_migrations WHERE version = 2").fetchone()
            if not mig2:
                pk_cols = [r["name"] for r in self._conn.execute("PRAGMA table_info(tickets)").fetchall() if r["pk"] > 0]
                if pk_cols == ["ticket_id"]:
                    self._conn.execute(
                        """
                        CREATE TABLE tickets_v2 (
                            ticket_id TEXT NOT NULL,
                            org_id TEXT NOT NULL DEFAULT 'org_default',
                            ticket_json TEXT NOT NULL,
                            triage_json TEXT NOT NULL,
                            category TEXT NOT NULL,
                            priority TEXT NOT NULL,
                            confidence REAL NOT NULL,
                            escalate INTEGER NOT NULL,
                            status TEXT NOT NULL,
                            assigned_to TEXT,
                            team TEXT,
                            escalation_reason TEXT,
                            escalation_severity TEXT,
                            sla_deadline TEXT,
                            internal_notes TEXT,
                            created_at TEXT NOT NULL,
                            updated_at TEXT,
                            resolved_at TEXT,
                            resolution_note TEXT,
                            PRIMARY KEY (org_id, ticket_id)
                        )
                        """
                    )
                    self._conn.execute(
                        """
                        INSERT INTO tickets_v2 (
                            ticket_id, org_id, ticket_json, triage_json, category, priority,
                            confidence, escalate, status, assigned_to, team, escalation_reason,
                            escalation_severity, sla_deadline, internal_notes, created_at,
                            updated_at, resolved_at, resolution_note
                        )
                        SELECT ticket_id, org_id, ticket_json, triage_json, category, priority,
                               confidence, escalate, status, assigned_to, team, escalation_reason,
                               escalation_severity, sla_deadline, internal_notes, created_at,
                               updated_at, resolved_at, resolution_note
                        FROM tickets
                        """
                    )
                    self._conn.execute("DROP TABLE tickets")
                    self._conn.execute("ALTER TABLE tickets_v2 RENAME TO tickets")
                self._conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (2, ?)",
                    (now,),
                )
