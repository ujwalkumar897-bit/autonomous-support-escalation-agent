import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.database import Database


class LookupOrderArgs(BaseModel):
    order_id: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")


class CheckServiceStatusArgs(BaseModel):
    service_name: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9_-]+$")


class VerifyAccountStatusArgs(BaseModel):
    account_email: str = Field(min_length=5, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CreateEscalationTicketArgs(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=80)
    team: str = Field(min_length=2, max_length=40, pattern=r"^(security|billing|incident|compliance|tier2)$")
    severity: str = Field(pattern=r"^(P1|P2|P3|P4)$")
    summary: str = Field(min_length=5, max_length=500)


class DraftRefundRequestArgs(BaseModel):
    order_id: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")
    amount_usd: float = Field(gt=0, le=10000)
    reason: str = Field(min_length=5, max_length=300)


class ToolRegistry:
    """Explicit allow-list; validates all arguments with Pydantic and never evaluates arbitrary code."""

    def __init__(self, db: Database | None = None) -> None:
        self._db = db
        self._idempotency_cache: dict[str, tuple[str, dict[str, Any]]] = {}
        self._tools: dict[str, tuple[type[BaseModel], Any, str, bool]] = {
            "lookup_order": (
                LookupOrderArgs,
                self._lookup_order,
                "Look up order status and payment state by order ID (demo mock).",
                False,
            ),
            "check_service_status": (
                CheckServiceStatusArgs,
                self._check_service_status,
                "Check live health and incident status for a platform service (demo mock).",
                False,
            ),
            "verify_account_status": (
                VerifyAccountStatusArgs,
                self._verify_account_status,
                "Verify account lock state and MFA status by email (demo mock).",
                False,
            ),
            "create_escalation_ticket": (
                CreateEscalationTicketArgs,
                self._create_escalation_ticket,
                "Create a structured escalation handoff for a specialist team.",
                True,
            ),
            "draft_refund_request": (
                DraftRefundRequestArgs,
                self._draft_refund_request,
                "Draft a refund request pending human billing approval.",
                True,
            ),
        }

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": desc,
                "requires_human_approval": sensitive,
                "parameters": schema.model_json_schema(),
            }
            for name, (schema, _, desc, sensitive) in self._tools.items()
        ]

    def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        org_id: str = "org_default",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if name not in self._tools:
            raise ValueError(f"Tool '{name}' is not allow-listed")
        schema, handler, _, sensitive = self._tools[name]
        parsed = schema.model_validate(arguments)

        if idempotency_key:
            payload_hash = hashlib.sha256(json.dumps(arguments, sort_keys=True).encode("utf-8")).hexdigest()
            if self._db is not None:
                with self._db.lock:
                    row = self._db.conn.execute(
                        "SELECT payload_hash, result_json FROM idempotency_records WHERE org_id = ? AND tool_name = ? AND idempotency_key = ?",
                        (org_id, name, idempotency_key),
                    ).fetchone()
                if row:
                    if row["payload_hash"] != payload_hash:
                        raise ValueError("Idempotency-Key already used with a different payload")
                    cached = json.loads(row["result_json"])
                    cached["idempotent_replay"] = True
                    return cached
            else:
                cache_key = f"{org_id}:{name}:{idempotency_key}"
                if cache_key in self._idempotency_cache:
                    prev_hash, prev_res = self._idempotency_cache[cache_key]
                    if prev_hash != payload_hash:
                        raise ValueError("Idempotency-Key already used with a different payload")
                    cached = dict(prev_res)
                    cached["idempotent_replay"] = True
                    return cached

            result = handler(parsed)
            result["org_id"] = org_id
            result["requires_human_approval"] = sensitive
            if self._db is not None:
                now = datetime.now(timezone.utc).isoformat()
                with self._db.lock, self._db.conn:
                    self._db.conn.execute(
                        "INSERT INTO idempotency_records (org_id, tool_name, idempotency_key, payload_hash, result_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (org_id, name, idempotency_key, payload_hash, json.dumps(result), now),
                    )
            else:
                self._idempotency_cache[f"{org_id}:{name}:{idempotency_key}"] = (payload_hash, result)
            return result

        result = handler(parsed)
        result["org_id"] = org_id
        result["requires_human_approval"] = sensitive
        return result

    @staticmethod
    def _lookup_order(args: LookupOrderArgs) -> dict[str, Any]:
        return {
            "order_id": args.order_id,
            "status": "demo_only",
            "payment_state": "captured",
            "source": "mock",
        }

    @staticmethod
    def _check_service_status(args: CheckServiceStatusArgs) -> dict[str, Any]:
        degraded = args.service_name.lower() in {"api", "auth", "checkout"}
        return {
            "service": args.service_name,
            "status": "degraded_performance" if degraded else "operational",
            "active_incident": "INC-2048" if degraded else None,
            "source": "mock",
        }

    @staticmethod
    def _verify_account_status(args: VerifyAccountStatusArgs) -> dict[str, Any]:
        return {
            "account_email": args.account_email,
            "locked": False,
            "mfa_enabled": True,
            "source": "mock",
        }

    @staticmethod
    def _create_escalation_ticket(args: CreateEscalationTicketArgs) -> dict[str, Any]:
        return {
            "escalation_id": f"ESC-{args.ticket_id}",
            "assigned_team": args.team,
            "severity": args.severity,
            "summary": args.summary,
            "status": "queued_for_specialist",
            "source": "mock",
        }

    @staticmethod
    def _draft_refund_request(args: DraftRefundRequestArgs) -> dict[str, Any]:
        return {
            "refund_draft_id": f"RFD-{args.order_id}",
            "order_id": args.order_id,
            "amount_usd": args.amount_usd,
            "reason": args.reason,
            "status": "pending_human_approval",
            "source": "mock",
        }
