import re
from dataclasses import dataclass
from datetime import datetime, timezone

from app.database import Database


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    text: str
    category: str
    org_id: str = "system"


ARTICLES = [
    Article(
        "KB-101",
        "Password reset & expired links",
        "Use the password reset page. Reset links expire after 15 minutes; request a new link and check your spam folder.",
        "account",
    ),
    Article(
        "KB-102",
        "Account lockout & MFA recovery",
        "Accounts lock after 5 failed login attempts for 30 minutes. Use backup MFA codes or contact support for identity verification.",
        "account",
    ),
    Article(
        "KB-201",
        "Billing, invoices, and duplicate charges",
        "Review invoices in billing settings. Duplicate charges or refund requests require a billing specialist and order ID.",
        "billing",
    ),
    Article(
        "KB-202",
        "Subscription upgrades and payment failures",
        "Update expired cards in billing settings. Failed renewals retry automatically over 72 hours before downgrade.",
        "billing",
    ),
    Article(
        "KB-301",
        "Service outage & incident response",
        "Check the live service status page. Confirmed production outages or 5xx spikes should be routed to the incident team.",
        "technical",
    ),
    Article(
        "KB-302",
        "API rate limits and timeout errors",
        "Standard tier allows 120 req/min. Implement exponential backoff on 429 responses and check webhook timeout thresholds.",
        "technical",
    ),
    Article(
        "KB-401",
        "Account security & suspected compromise",
        "Suspected account compromise, unauthorized access, or stolen credentials require immediate security review and key rotation.",
        "security",
    ),
    Article(
        "KB-402",
        "Phishing and suspicious login alerts",
        "Revoke active sessions immediately, enable hardware MFA, and forward suspicious emails to the security operations team.",
        "security",
    ),
    Article(
        "KB-501",
        "GDPR, SOC2, and data deletion requests",
        "Data export and right-to-erasure requests under GDPR/CCPA must be logged and verified by the compliance team within 48 hours.",
        "compliance",
    ),
]


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


class KnowledgeService:
    """Tenant-aware knowledge base service with DB persistence and token-overlap retrieval."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            for a in ARTICLES:
                self._db.conn.execute(
                    "INSERT OR IGNORE INTO knowledge_articles (id, org_id, title, text, category, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (a.id, "system", a.title, a.text, a.category, now, now),
                )

    def list_articles(self, org_id: str, category: str | None = None) -> list[Article]:
        query = "SELECT id, org_id, title, text, category FROM knowledge_articles WHERE (org_id = 'system' OR org_id = ?)"
        params: list = [org_id]
        if category:
            query += " AND category = ?"
            params.append(category)
        query += " ORDER BY id ASC"
        with self._db.lock:
            rows = self._db.conn.execute(query, params).fetchall()
        return [Article(id=r["id"], org_id=r["org_id"], title=r["title"], text=r["text"], category=r["category"]) for r in rows]

    def create_article(self, org_id: str, article_id: str, title: str, text: str, category: str) -> Article:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            existing = self._db.conn.execute("SELECT 1 FROM knowledge_articles WHERE id = ?", (article_id,)).fetchone()
            if existing:
                raise ValueError(f"Article '{article_id}' already exists")
            self._db.conn.execute(
                "INSERT INTO knowledge_articles (id, org_id, title, text, category, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (article_id, org_id, title, text, category, now, now),
            )
        return Article(id=article_id, org_id=org_id, title=title, text=text, category=category)

    def update_article(self, org_id: str, article_id: str, title: str | None, text: str | None, category: str | None) -> Article:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            row = self._db.conn.execute(
                "SELECT id, org_id, title, text, category FROM knowledge_articles WHERE id = ? AND org_id = ?",
                (article_id, org_id),
            ).fetchone()
            if not row:
                raise KeyError(f"Article '{article_id}' not found in organization")
            new_title = title if title is not None else row["title"]
            new_text = text if text is not None else row["text"]
            new_cat = category if category is not None else row["category"]
            self._db.conn.execute(
                "UPDATE knowledge_articles SET title = ?, text = ?, category = ?, updated_at = ? WHERE id = ? AND org_id = ?",
                (new_title, new_text, new_cat, now, article_id, org_id),
            )
        return Article(id=article_id, org_id=org_id, title=new_title, text=new_text, category=new_cat)

    def delete_article(self, org_id: str, article_id: str) -> None:
        with self._db.lock, self._db.conn:
            cur = self._db.conn.execute(
                "DELETE FROM knowledge_articles WHERE id = ? AND org_id = ?",
                (article_id, org_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Article '{article_id}' not found in organization")


def retrieve(
    query: str,
    category_hint: str | None = None,
    limit: int = 3,
    articles: list[Article] | None = None,
) -> list[tuple[Article, float]]:
    """Retrieve top KB articles using weighted token overlap and optional category boost."""
    q = tokens(query)
    if not q:
        return []

    corpus = articles if articles is not None else ARTICLES
    scored: list[tuple[float, Article]] = []
    for article in corpus:
        title_tokens = tokens(article.title)
        body_tokens = tokens(article.text)
        overlap = len(q & title_tokens) * 1.5 + len(q & body_tokens)
        if overlap == 0:
            continue
        norm = overlap / max(1.0, (len(q) ** 0.5))
        if category_hint and article.category == category_hint:
            norm += 0.35
        scored.append((round(min(1.0, norm / 3.0), 2), article))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [(article, score) for score, article in scored[:limit]]
