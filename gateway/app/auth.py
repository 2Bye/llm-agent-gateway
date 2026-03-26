"""
JWT-based authentication and authorization.

Roles:
  - admin: can register/unregister providers and agents, make queries
  - user: can make queries, view providers/agents
"""

from __future__ import annotations

import time
from typing import Optional

from fastapi import HTTPException, Security, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt

from .config import settings
from .models import TokenRequest, TokenResponse

security = HTTPBearer(auto_error=False)

# ── Valid API keys → roles ─────────────────────────────────────────────────

_API_KEYS = {
    settings.admin_api_key: "admin",
    settings.user_api_key: "user",
}


def create_token(request: TokenRequest) -> TokenResponse:
    """Issue a JWT for a valid API key."""
    role = _API_KEYS.get(request.api_key)
    if role is None:
        raise HTTPException(status_code=401, detail="Invalid API key")

    # Override role only if the key actually has that permission
    if request.role == "admin" and role != "admin":
        raise HTTPException(status_code=403, detail="API key does not have admin privileges")

    now = int(time.time())
    payload = {
        "sub": request.api_key[:8],
        "role": role if request.role == "admin" else request.role,
        "iat": now,
        "exp": now + settings.jwt_expire_seconds,
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return TokenResponse(access_token=token, expires_in=settings.jwt_expire_seconds)


def decode_token(token: str) -> dict:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("exp", 0) < time.time():
            raise HTTPException(status_code=401, detail="Token expired")
        return payload
    except JWTError as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security),
) -> dict:
    """Dependency: extract user from JWT Bearer token."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authorization header missing")
    return decode_token(credentials.credentials)


def require_role(role: str):
    """Return a dependency that checks for a specific role."""
    async def checker(
        credentials: Optional[HTTPAuthorizationCredentials] = Security(security),
    ) -> dict:
        user = await get_current_user(credentials)
        if user.get("role") != role and user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' required. Current role: '{user.get('role')}'",
            )
        return user
    return checker
