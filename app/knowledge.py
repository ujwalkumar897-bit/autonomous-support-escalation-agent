from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    text: str
    category: str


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


def retrieve(query: str, category_hint: str | None = None, limit: int = 3) -> list[tuple[Article, float]]:
    """Retrieve top KB articles using weighted token overlap and optional category boost."""
    q = tokens(query)
    if not q:
        return []

    scored: list[tuple[float, Article]] = []
    for article in ARTICLES:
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
