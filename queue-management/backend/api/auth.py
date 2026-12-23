from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel

from backend import config, security

router = APIRouter(prefix="/api/auth", tags=["Sign in"])


class AdminLoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(data: AdminLoginRequest, request: Request):
    client = request.client.host if request.client else "unknown"
    token = security.login(data.username, data.password, client)
    return {"status": "ok", "token": token, "expires_in": config.TOKEN_TTL_SECONDS,
            "default_password": config.USING_DEFAULT_PASSWORD}


@router.post("/logout")
def logout(authorization: Optional[str] = Header(None)):
    security.logout(security.bearer(authorization))
    return {"status": "ok"}


@router.get("/me")
def me(_: str = Depends(security.require_admin)):
    return {"username": config.ADMIN_USERNAME, "default_password": config.USING_DEFAULT_PASSWORD}
