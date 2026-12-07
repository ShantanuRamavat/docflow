"""The Next.js server signs a short-lived HS256 JWT (email, name) for every proxied API call.
The backend verifies it, then scopes every query to the caller's org."""

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User


def decode_token(token: str) -> dict:
    s = get_settings()
    try:
        return jwt.decode(token, s.api_jwt_secret, algorithms=["HS256"], audience=s.api_jwt_audience,
                          options={"require": ["exp", "email"]})
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"Invalid token: {exc}") from exc


def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    claims = decode_token(authorization.split(" ", 1)[1])
    email = str(claims["email"]).strip().lower()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None:
        user = User(email=email, name=claims.get("name"), role="member")
        db.add(user)
        db.commit()
    elif claims.get("name") and user.name != claims["name"]:
        user.name = claims["name"]
        db.commit()
    return user


def require_org(user: User = Depends(get_current_user)) -> User:
    if user.org_id is None:
        raise HTTPException(409, "Join or create an organization first")
    return user


def require_treasurer(user: User = Depends(require_org)) -> User:
    if user.role != "treasurer":
        raise HTTPException(403, "Treasurer only")
    return user
