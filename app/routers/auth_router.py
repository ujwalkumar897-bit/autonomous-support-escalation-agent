from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from app.auth import (
    LoginRequest,
    RegisterRequest,
    auth_store,
    check_auth_rate_limit,
    create_access_token,
    decode_access_token,
    get_current_user,
    security_scheme,
)
from app.deps import store
from app.models import UserPublic

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", dependencies=[Depends(check_auth_rate_limit)])
def login(payload: LoginRequest):
    user = auth_store.authenticate(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    token = create_access_token(user)
    store.log_audit(user.org_id, user.username, "auth.login", "user", user.username)
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/register", status_code=status.HTTP_201_CREATED, dependencies=[Depends(check_auth_rate_limit)])
def register(payload: RegisterRequest):
    try:
        user = auth_store.register(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    token = create_access_token(user)
    store.log_audit(user.org_id, user.username, "auth.register", "user", user.username, {"role": user.role})
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.get("/me", response_model=UserPublic)
def me(user: UserPublic = Depends(get_current_user)):
    return user


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    user: UserPublic = Depends(get_current_user),
):
    if credentials and credentials.credentials:
        payload = decode_access_token(credentials.credentials)
        jti = payload.get("jti")
        if jti:
            auth_store.revoke_token(jti)
    store.log_audit(user.org_id, user.username, "auth.logout", "user", user.username)
    return {"message": f"Logged out {user.username}"}
