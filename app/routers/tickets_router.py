from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user, require_roles
from app.deps import kb_service, llm_adapter, store
from app.models import (
    AssignTicketRequest,
    BatchTriageRequest,
    ResolveTicketRequest,
    StatusTransitionRequest,
    Ticket,
    TriageResult,
    UserPublic,
)
from app.triage import triage

router = APIRouter(prefix="/tickets", tags=["Tickets & Escalations"])


@router.post("/triage", response_model=TriageResult)
def triage_ticket(
    ticket: Ticket,
    threshold: float = Query(default=0.65, ge=0.1, le=0.99),
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    org_articles = kb_service.list_articles(user.org_id)
    raw = triage(ticket, threshold=threshold, articles=org_articles, llm_adapter=llm_adapter)
    result = TriageResult.model_validate(raw)
    try:
        store.save_triage(user.org_id, user.username, ticket, result)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return result


@router.post("/triage/batch")
def triage_batch(
    payload: BatchTriageRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    org_articles = kb_service.list_articles(user.org_id)
    results = []
    for ticket in payload.tickets:
        raw = triage(ticket, threshold=payload.threshold, articles=org_articles, llm_adapter=llm_adapter)
        result = TriageResult.model_validate(raw)
        try:
            store.save_triage(user.org_id, user.username, ticket, result)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        results.append(result)
    return {"count": len(results), "results": results}


@router.get("")
def list_tickets(
    category: str | None = None,
    escalated: bool | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: UserPublic = Depends(get_current_user),
):
    items, total = store.list_tickets(
        org_id=user.org_id,
        category=category,
        escalated=escalated,
        status=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "limit": limit, "offset": offset, "tickets": items}


@router.get("/{ticket_id}")
def get_ticket_detail(ticket_id: str, user: UserPublic = Depends(get_current_user)):
    try:
        record = store.get_ticket(user.org_id, ticket_id)
        events = store.list_ticket_events(user.org_id, ticket_id)
        return {"ticket": record, "events": events}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{ticket_id}/assign")
def assign_ticket(
    ticket_id: str,
    payload: AssignTicketRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        record = store.assign_ticket(
            user.org_id, user.username, ticket_id, payload.assigned_to, payload.team, payload.note
        )
        return {"ticket": record}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{ticket_id}/status")
def transition_ticket_status(
    ticket_id: str,
    payload: StatusTransitionRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        record = store.transition_status(user.org_id, user.username, ticket_id, payload.status, payload.note)
        return {"ticket": record}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{ticket_id}/resolve")
def resolve_ticket(
    ticket_id: str,
    payload: ResolveTicketRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        record = store.resolve_ticket(user.org_id, user.username, ticket_id, f"{payload.resolution_note} (by {user.username})")
        return {"ticket": record}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
