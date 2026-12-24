from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Article:
    title: str
    text: str
    category: str

ARTICLES = [
    Article("Password reset", "Use the password reset page. Reset links expire; request a new link and check spam.", "account"),
    Article("Billing and refunds", "Review invoices in billing settings. Refund requests require a billing specialist.", "billing"),
    Article("Service outage", "Check the service status page. Confirmed outages should be routed to the incident team.", "technical"),
    Article("Account security", "Suspected account compromise requires immediate security review and credential rotation.", "security"),
]

def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))

def retrieve(query: str, limit: int = 2) -> list[Article]:
    q = tokens(query)
    scored = [(len(q & tokens(a.title + " " + a.text)), a) for a in ARTICLES]
    return [a for score, a in sorted(scored, key=lambda x: x[0], reverse=True) if score > 0][:limit]
