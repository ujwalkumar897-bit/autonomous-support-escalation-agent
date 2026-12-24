from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user, require_roles
from app.deps import store
from app.models import OrganizationUpdate, UserPublic, UserRoleUpdate
from app.triage import evaluate_triage_dataset

router = APIRouter(tags=["Analytics, Audit & Admin"])


@router.get("/analytics")
def get_analytics(user: UserPublic = Depends(get_current_user)):
    return {
        "summary": store.analytics(user.org_id),
        "recent_tool_logs": store.list_tool_logs(user.org_id, limit=15),
        "evaluation": evaluate_triage_dataset(),
    }


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    user: UserPublic = Depends(get_current_user),
):
    return {"audit_logs": store.list_audit_logs(user.org_id, limit=limit)}


@router.get("/organization")
def get_organization(user: UserPublic = Depends(get_current_user)):
    return {"organization": store.get_organization(user.org_id)}


@router.patch("/organization")
def update_organization(
    payload: OrganizationUpdate,
    user: UserPublic = Depends(require_roles("admin")),
):
    org = store.update_organization(user.org_id, user.username, payload)
    return {"organization": org}


@router.get("/users")
def list_org_users(user: UserPublic = Depends(require_roles("admin"))):
    return {"users": store.list_users(user.org_id)}


@router.patch("/users/{username}")
def update_org_user(
    username: str,
    payload: UserRoleUpdate,
    user: UserPublic = Depends(require_roles("admin")),
):
    try:
        updated = store.update_user_role(user.org_id, user.username, username, payload.role, payload.is_active)
        return {"user": updated}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
