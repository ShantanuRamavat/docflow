import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.models import AuditEvent, Budget, Organization, PolicyRule, Request, User
from app.routers.requests import delete_request_rows
from app.serializers import user_out
from app.storage import get_storage

router = APIRouter(tags=["account"])

DEFAULT_BUDGETS = [("Events & Food", 1500.0), ("Supplies", 400.0), ("Travel", 800.0), ("Marketing", 250.0)]
DEFAULT_RULES = [
    ("food_cap_per_attendee", {"max_per_person": 15.0}),
    ("banned_item_types", {"types": ["alcohol"]}),
    ("max_receipt_age_days", {"days": 60}),
    ("preapproval_above", {"amount": 250.0}),
]


def new_invite_code() -> str:
    return secrets.token_urlsafe(6).replace("-", "x").replace("_", "y").upper()


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id) if user.org_id else None
    return user_out(user, org)


class CreateOrg(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    with_defaults: bool = True


@router.post("/orgs")
def create_org(body: CreateOrg, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.org_id:
        raise HTTPException(409, "You already belong to an organization")
    org = Organization(name=body.name.strip(), invite_code=new_invite_code())
    db.add(org)
    db.flush()
    user.org_id, user.role = org.id, "treasurer"
    if body.with_defaults:
        db.add_all([Budget(org_id=org.id, category=c, allocated=a) for c, a in DEFAULT_BUDGETS])
        db.add_all([PolicyRule(org_id=org.id, rule_type=t, params_json=p) for t, p in DEFAULT_RULES])
    db.add(AuditEvent(org_id=org.id, actor_id=user.id, action="org_created", entity="organization", entity_id=org.id))
    db.commit()
    return user_out(user, org)


class JoinOrg(BaseModel):
    invite_code: str


@router.post("/orgs/join")
def join_org(body: JoinOrg, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.org_id:
        raise HTTPException(409, "You already belong to an organization")
    org = db.scalars(select(Organization).where(Organization.invite_code == body.invite_code.strip().upper())).first()
    if org is None:
        raise HTTPException(404, "Invite code not found")
    user.org_id, user.role = org.id, "member"
    db.add(AuditEvent(org_id=org.id, actor_id=user.id, action="member_joined", entity="user", entity_id=user.id))
    db.commit()
    return user_out(user, org)


@router.delete("/me")
def delete_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete the account and every request (and receipt file) the user submitted."""
    if user.role == "treasurer" and user.org_id:
        others = db.scalars(select(User).where(User.org_id == user.org_id, User.role == "treasurer",
                                               User.id != user.id)).first()
        if others is None and db.scalars(select(User).where(User.org_id == user.org_id, User.id != user.id)).first():
            raise HTTPException(409, "Make another member treasurer before deleting your account")
    storage = get_storage()
    for r in db.scalars(select(Request).where(Request.member_id == user.id)).all():
        delete_request_rows(db, r, storage)
    db.add(AuditEvent(org_id=user.org_id, actor_id=None, action="account_deleted", entity="user", entity_id=user.id))
    db.delete(user)
    db.commit()
    return {"deleted": True}
