import re

from app.knowledge import Article, retrieve
from app.llm_adapter import LLMAdapter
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

SLA_MINUTES = {
    "critical": 15,
    "high": 60,
    "normal": 240,
    "low": 1440,
}


def triage(
    ticket: Ticket,
    threshold: float = 0.65,
    articles: list[Article] | None = None,
    llm_adapter: LLMAdapter | None = None,
) -> dict:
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
        trace.append("Applied +0.08 heuristic confidence boost for enterprise tier.")

    final_category = category if best else "general"
    priority: str = "critical" if final_category == "security" else str(RULES[category]["priority"]) if best else "normal"
    if urgency_hits and priority == "normal":
        priority = "high"
        trace.append(f"Elevated priority to 'high' due to urgency signals: {', '.join(urgency_hits)}.")

    escalate = (
        confidence < threshold
        or final_category in {"security", "compliance"}
        or ticket.customer_tier == "enterprise"
    )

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

    kb_hits = retrieve(text, category_hint=final_category if best else None, limit=2, articles=articles)
    kb_articles = [
        KnowledgeArticleOut(id=a.id, org_id=a.org_id, title=a.title, text=a.text, category=a.category, score=score).model_dump()
        for a, score in kb_hits
    ]

    context = " ".join(f"[{a.id}] {a.text}" for a, _ in kb_hits)
    reply = (
        f"We have categorized this as {final_category}. {context}"
        if context
        else "Thank you for contacting support. A team member will review your request."
    )

    ai_provider = "deterministic"
    ai_model = "rule-engine-v2"
    ai_latency_ms = 0.0
    if llm_adapter is not None and llm_adapter.is_enabled():
        llm_meta = llm_adapter.suggest(ticket.subject, ticket.message, context)
        ai_provider = llm_meta.provider
        ai_model = llm_meta.model
        ai_latency_ms = llm_meta.latency_ms
        if llm_meta.suggestion and not llm_meta.fallback_used:
            reply = llm_meta.suggestion.suggested_reply
            trace.append(f"AI adapter ({ai_model}) drafted grounded reply in {ai_latency_ms}ms.")
        else:
            trace.append(f"AI adapter fallback to deterministic reply ({llm_meta.error or 'disabled'}).")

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
        "confidence_note": "Heuristic signal score (not calibrated probability)",
        "escalate": escalate,
        "reason": reason,
        "suggested_reply": reply,
        "evidence": evidence,
        "decision_trace": trace,
        "suggested_tools": suggested_tools,
        "kb_articles": kb_articles,
        "ai_provider": ai_provider,
        "ai_model": ai_model,
        "ai_latency_ms": ai_latency_ms,
    }


EVALUATION_DATASET = [
    (Ticket(ticket_id="EV-1", subject="Account hacked", message="Unauthorized login from unknown IP"), "security", True),
    (Ticket(ticket_id="EV-2", subject="Phishing email", message="Suspicious phishing link sent to our team"), "security", True),
    (Ticket(ticket_id="EV-3", subject="GDPR erasure", message="Please delete my data under GDPR"), "compliance", True),
    (Ticket(ticket_id="EV-4", subject="SOC2 audit", message="Need SOC2 compliance report for legal"), "compliance", True),
    (Ticket(ticket_id="EV-5", subject="API 500 error", message="Production outage and timeout"), "technical", False),
    (Ticket(ticket_id="EV-6", subject="Duplicate charge", message="Charged twice on invoice, need refund"), "billing", False),
    (Ticket(ticket_id="EV-7", subject="Password reset", message="My login reset link expired"), "account", False),
    (Ticket(ticket_id="EV-8", subject="General question", message="Just checking on workspace settings"), "general", True),
]


def evaluate_triage_dataset(threshold: float = 0.65) -> dict:
    correct_cat = 0
    tp_esc = fp_esc = fn_esc = tn_esc = 0
    for ticket, expected_cat, expected_esc in EVALUATION_DATASET:
        res = triage(ticket, threshold=threshold)
        if res["category"] == expected_cat:
            correct_cat += 1
        pred_esc = res["escalate"]
        if pred_esc and expected_esc:
            tp_esc += 1
        elif pred_esc and not expected_esc:
            fp_esc += 1
        elif not pred_esc and expected_esc:
            fn_esc += 1
        else:
            tn_esc += 1

    total = len(EVALUATION_DATASET)
    esc_recall = round(tp_esc / max(1, tp_esc + fn_esc), 3)
    fp_rate = round(fp_esc / max(1, fp_esc + tn_esc), 3)
    return {
        "dataset_size": total,
        "category_accuracy": round(correct_cat / total, 3),
        "escalation_recall": esc_recall,
        "false_positive_escalation_rate": fp_rate,
    }
