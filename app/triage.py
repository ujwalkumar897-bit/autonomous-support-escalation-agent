import re
from app.knowledge import retrieve
from app.models import KnowledgeArticleOut, Ticket

RULES = {
    "security": {
        "terms": {"hacked", "compromised", "fraud", "stolen", "unauthorized", "breach", "phishing", "suspicious"},
        "priority": "critical",
    },
    "compliance": {
        "terms": {"gdpr", "ccpa", "soc2", "legal", "subpoena", "privacy", "erasure", "audit"},
        "priority": "high",
    },
    "technical": {
        "terms": {"outage", "error", "crash", "bug", "not working", "500", "timeout", "down", "latency"},
        "priority": "high",
    },
    "billing": {
        "terms": {"invoice", "charged", "refund", "payment", "billing", "duplicate", "subscription"},
        "priority": "normal",
    },
    "account": {
        "terms": {"password", "login", "sign in", "locked", "reset", "mfa", "2fa", "expired"},
        "priority": "normal",
    },
}

URGENCY_TERMS = {"urgent", "immediately", "asap", "production", "critical", "blocked", "emergency"}

SLA_MAP = {
    "critical": "P1 - 15m",
    "high": "P2 - 1h",
    "normal": "P3 - 4h",
    "low": "P4 - 24h",
}


def triage(ticket: Ticket, threshold: float = 0.65) -> dict:
    text = f"{ticket.subject} {ticket.message}".lower()
    trace: list[str] = []

    scores = {name: sum(term in text for term in rule["terms"]) for name, rule in RULES.items()}
    category, best = max(scores.items(), key=lambda item: item[1])
    total = sum(scores.values())

    confidence = min(0.95, 0.45 + (best / max(1, total)) * 0.5) if best else 0.35
    evidence = sorted([term for term in RULES[category]["terms"] if term in text]) if best else []
    urgency_hits = sorted([term for term in URGENCY_TERMS if term in text])

    trace.append(f"Matched {best} signal(s) for '{category if best else 'general'}' (total signals: {total}).")

    if ticket.customer_tier == "enterprise":
        confidence = min(0.99, confidence + 0.08)
        trace.append("Applied +0.08 confidence calibration for enterprise tier.")

    final_category = category if best else "general"
    priority = "critical" if final_category == "security" else RULES[category]["priority"] if best else "normal"
    if urgency_hits and priority == "normal":
        priority = "high"
        trace.append(f"Elevated priority to 'high' due to urgency signals: {', '.join(urgency_hits)}.")

    escalate = confidence < threshold or final_category in {"security", "compliance"} or ticket.customer_tier == "enterprise"

    if confidence < threshold:
        reason = "Low classification confidence"
    elif final_category == "security":
        reason = "Security-sensitive request"
    elif final_category == "compliance":
        reason = "Compliance/legal review required"
    elif ticket.customer_tier == "enterprise":
        reason = "Enterprise-tier review"
    else:
        reason = "Routine routing"

    trace.append(f"Escalation decision: {escalate} ({reason}).")

    kb_hits = retrieve(text, category_hint=final_category if best else None, limit=2)
    kb_articles = [
        KnowledgeArticleOut(id=a.id, title=a.title, text=a.text, category=a.category, score=score).model_dump()
        for a, score in kb_hits
    ]

    context = " ".join(a.text for a, _ in kb_hits)
    reply = (
        f"We have categorized this as {final_category}. {context}"
        if context
        else "Thank you for contacting support. A team member will review your request."
    )

    suggested_tools: list[dict] = []
    order_match = re.search(r"\b(ORD-[A-Za-z0-9-]+)\b", f"{ticket.subject} {ticket.message}", re.IGNORECASE)
    if order_match:
        suggested_tools.append({"name": "lookup_order", "arguments": {"order_id": order_match.group(1).upper()}})
    if final_category == "technical":
        suggested_tools.append({"name": "check_service_status", "arguments": {"service_name": "api"}})
    if escalate:
        team = "security" if final_category == "security" else "compliance" if final_category == "compliance" else "tier2"
        sev = "P1" if priority == "critical" else "P2" if priority == "high" else "P3"
        suggested_tools.append(
            {
                "name": "create_escalation_ticket",
                "arguments": {
                    "ticket_id": ticket.ticket_id,
                    "team": team,
                    "severity": sev,
                    "summary": ticket.subject[:200],
                },
            }
        )

    return {
        "ticket_id": ticket.ticket_id,
        "category": final_category,
        "priority": priority,
        "sla_target": SLA_MAP[priority],
        "confidence": round(confidence, 2),
        "escalate": escalate,
        "reason": reason,
        "suggested_reply": reply,
        "evidence": evidence,
        "decision_trace": trace,
        "suggested_tools": suggested_tools,
        "kb_articles": kb_articles,
    }
