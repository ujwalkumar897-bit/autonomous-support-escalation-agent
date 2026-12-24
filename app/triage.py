from app.knowledge import retrieve

RULES = {
    "security": {"terms": {"hacked", "compromised", "fraud", "stolen", "unauthorized"}, "priority": "critical"},
    "billing": {"terms": {"invoice", "charged", "refund", "payment", "billing"}, "priority": "normal"},
    "account": {"terms": {"password", "login", "sign in", "locked", "reset"}, "priority": "normal"},
    "technical": {"terms": {"outage", "error", "crash", "bug", "not working"}, "priority": "high"},
}

def triage(ticket, threshold: float = 0.65):
    text = f"{ticket.subject} {ticket.message}".lower()
    scores = {name: sum(term in text for term in rule["terms"]) for name, rule in RULES.items()}
    category, best = max(scores.items(), key=lambda item: item[1])
    total = sum(scores.values())
    confidence = min(0.95, 0.45 + (best / max(1, total)) * 0.5) if best else 0.35
    evidence = [term for term in RULES[category]["terms"] if term in text]
    articles = retrieve(text)
    if ticket.customer_tier == "enterprise": confidence = min(0.99, confidence + 0.08)
    escalate = confidence < threshold or category == "security" or ticket.customer_tier == "enterprise"
    priority = "critical" if category == "security" else RULES[category]["priority"] if best else "normal"
    context = " ".join(a.text for a in articles)
    reply = f"We have categorized this as {category}. {context}" if context else "Thank you for contacting support. A team member will review your request."
    reason = "Low classification confidence" if confidence < threshold else "Security-sensitive request" if category == "security" else "Enterprise-tier review" if ticket.customer_tier == "enterprise" else "Routine routing"
    return {"ticket_id": ticket.ticket_id, "category": category if best else "general", "priority": priority, "confidence": round(confidence, 2), "escalate": escalate, "reason": reason, "suggested_reply": reply, "evidence": sorted(evidence)}
