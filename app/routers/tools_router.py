import time

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import ValidationError

from app.auth import get_current_user, require_roles
from app.deps import store, tools
from app.models import ToolExecutionLog, UserPublic

router = APIRouter(prefix="/tools", tags=["Safe Tool Registry"])


@router.get("")
def list_tools(user: UserPublic = Depends(get_current_user)):
    return {"tools": tools.list_tools()}


@router.post("/{name}")
def run_tool(
    name: str,
    arguments: dict,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    start = time.perf_counter()
    try:
        result = tools.invoke(name, arguments, org_id=user.org_id, idempotency_key=idempotency_key)
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        store.log_tool(
            ToolExecutionLog(
                org_id=user.org_id,
                actor=user.username,
                tool_name=name,
                arguments=arguments,
                result=result,
                duration_ms=elapsed,
            )
        )
        return {"result": result, "duration_ms": elapsed, "executed_by": user.username}
    except (ValueError, ValidationError) as exc:
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        store.log_tool(
            ToolExecutionLog(
                org_id=user.org_id,
                actor=user.username,
                tool_name=name,
                arguments=arguments,
                error=str(exc),
                duration_ms=elapsed,
            )
        )
        raise HTTPException(status_code=400, detail=str(exc))
