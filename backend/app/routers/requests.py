import hashlib
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth import require_org, require_treasurer
from app.config import get_settings
from app.db import get_db
from app.extraction.schema import ReceiptExtraction
from app.models import AgentRun, AuditEvent, Budget, Decision, Extraction, Request, User
from app.processor import Processor, get_processor
from app.serializers import agent_run_out, decision_out, extraction_out, latest, request_summary
from app.storage import Storage, get_storage, new_receipt_key

router = APIRouter(prefix="/requests", tags=["requests"])

ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf"}


def sniff_mime(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"%PDF":
        return "application/pdf"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"):
        return "image/heic"
    return None


def get_owned_request(db: Session, user: User, request_id: int) -> Request:
    r = db.get(Request, request_id)
    if r is None or r.org_id != user.org_id or (user.role != "treasurer" and r.member_id != user.id):
        raise HTTPException(404, "Request not found")
    return r


@router.post("")
async def submit_request(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    purpose: str = Form(..., min_length=3, max_length=2000),
    amount_claimed: float = Form(..., gt=0, lt=100000),
    event: str | None = Form(None, max_length=300),
    attendees: int | None = Form(None, ge=1, le=10000),
    preapproval_ref: str | None = Form(None, max_length=200),
    user: User = Depends(require_org),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    processor: Processor = Depends(get_processor),
):
    data = await file.read()
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {get_settings().max_upload_mb} MB")
    mime = sniff_mime(data)
    if mime not in ALLOWED_MIME:
        raise HTTPException(415, "Upload a JPEG, PNG, WebP, HEIC photo or a PDF")
    key = new_receipt_key(user.org_id, file.filename or "receipt")
    storage.put(key, data, mime)
    req = Request(org_id=user.org_id, member_id=user.id, purpose=purpose.strip(), event=(event or "").strip() or None,
                  amount_claimed=round(amount_claimed, 2), attendees=attendees,
                  preapproval_ref=(preapproval_ref or "").strip() or None, s3_key=key, file_name=file.filename,
                  file_mime=mime, file_sha256=hashlib.sha256(data).hexdigest(), status="processing")
    db.add(req)
    db.flush()
    db.add(AuditEvent(org_id=user.org_id, actor_id=user.id, action="submitted", entity="request", entity_id=req.id))
    db.commit()
    processor.dispatch(req.id, background)
    db.refresh(req)
    return request_summary(db, req)


@router.get("")
def list_requests(status: str | None = None, mine: bool = False, limit: int = Query(200, le=1000),
                  user: User = Depends(require_org), db: Session = Depends(get_db)):
    q = select(Request).where(Request.org_id == user.org_id)
    if user.role != "treasurer" or mine:
        q = q.where(Request.member_id == user.id)
    if status:
        q = q.where(Request.status.in_(status.split(",")))
    rows = db.scalars(q.order_by(Request.created_at.desc()).limit(limit)).all()
    return [request_summary(db, r) for r in rows]


@router.get("/{request_id}")
def get_request(request_id: int, user: User = Depends(require_org), db: Session = Depends(get_db),
                storage: Storage = Depends(get_storage)):
    r = get_owned_request(db, user, request_id)
    out = request_summary(db, r)
    out["preapproval_ref"] = r.preapproval_ref
    out["file_name"], out["file_mime"] = r.file_name, r.file_mime
    out["receipt_url"] = storage.signed_url(r.s3_key) if r.s3_key else None
    decisions = db.scalars(select(Decision).where(Decision.request_id == r.id).order_by(Decision.id.desc())).all()
    if user.role == "treasurer":
        out["extraction"] = extraction_out(latest(db, Extraction, r.id))
        out["agent_run"] = agent_run_out(latest(db, AgentRun, r.id))
        out["decisions"] = [decision_out(d) for d in decisions]
    else:  # members see the outcome and the reply, not the agent internals
        out["reply"] = decisions[0].reply_text if decisions else None
    return out


@router.get("/{request_id}/receipt")
def get_receipt(request_id: int, user: User = Depends(require_org), db: Session = Depends(get_db),
                storage: Storage = Depends(get_storage)):
    r = get_owned_request(db, user, request_id)
    if not r.s3_key:
        raise HTTPException(404, "No receipt file")
    url = storage.signed_url(r.s3_key)
    if url:
        return RedirectResponse(url)
    return Response(storage.get(r.s3_key), media_type=r.file_mime or "application/octet-stream",
                    headers={"Cache-Control": "private, max-age=300"})


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "needs_info"]
    category: str | None = None
    approved_amount: float | None = Field(None, ge=0)
    reply_text: str | None = Field(None, max_length=5000)
    note: str | None = Field(None, max_length=2000)
    review_seconds: float | None = Field(None, ge=0, le=86400)


@router.post("/{request_id}/decision")
def decide(request_id: int, body: DecisionIn, user: User = Depends(require_treasurer),
           db: Session = Depends(get_db)):
    r = get_owned_request(db, user, request_id)
    if r.status in ("processing", "paid"):
        raise HTTPException(409, f"Cannot decide a request that is {r.status}")
    category = r.category
    if body.category:
        category = db.scalar(select(Budget.category).where(Budget.org_id == r.org_id,
                                                           func.lower(Budget.category) == body.category.lower()))
        if category is None:
            raise HTTPException(422, f"Unknown budget category '{body.category}'")
    if body.decision == "approve" and not category:
        raise HTTPException(422, "Choose a budget category to approve")
    run = latest(db, AgentRun, r.id)
    agent_decision = run.decision if run else None
    draft = (run.reply_draft or "") if run else ""
    reply = body.reply_text if body.reply_text is not None else draft
    approved_amount = None
    if body.decision == "approve":
        approved_amount = round(body.approved_amount if body.approved_amount is not None else r.amount_claimed, 2)
    d = Decision(request_id=r.id, treasurer_id=user.id, final_decision=body.decision, agent_decision=agent_decision,
                 agreed_with_agent=(body.decision == agent_decision) if agent_decision else None, category=category,
                 approved_amount=approved_amount, reply_text=reply,
                 reply_edited=bool(draft) and reply.strip() != draft.strip(), note=body.note,
                 review_seconds=body.review_seconds)
    db.add(d)
    r.status = {"approve": "approved", "reject": "rejected", "needs_info": "needs_info"}[body.decision]
    r.category, r.approved_amount, r.decided_at = category, approved_amount, datetime.now(UTC)
    db.add(AuditEvent(org_id=r.org_id, actor_id=user.id, action="decided", entity="request", entity_id=r.id,
                      details_json={"decision": body.decision, "agreed_with_agent": d.agreed_with_agent}))
    db.commit()
    return decision_out(d)


@router.post("/{request_id}/mark-paid")
def mark_paid(request_id: int, user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    r = get_owned_request(db, user, request_id)
    if r.status != "approved":
        raise HTTPException(409, "Only approved requests can be marked paid")
    r.status = "paid"
    db.add(AuditEvent(org_id=r.org_id, actor_id=user.id, action="marked_paid", entity="request", entity_id=r.id))
    db.commit()
    return request_summary(db, r)


@router.post("/{request_id}/reprocess")
def reprocess(request_id: int, background: BackgroundTasks, user: User = Depends(require_treasurer),
              db: Session = Depends(get_db), processor: Processor = Depends(get_processor)):
    r = get_owned_request(db, user, request_id)
    if r.status in ("approved", "paid"):
        raise HTTPException(409, "Request already decided")
    r.status = "processing"
    db.add(AuditEvent(org_id=r.org_id, actor_id=user.id, action="reprocess", entity="request", entity_id=r.id))
    db.commit()
    processor.dispatch(r.id, background)
    return {"status": "processing"}


@router.put("/{request_id}/extraction")
def correct_extraction(request_id: int, fields: ReceiptExtraction, user: User = Depends(require_treasurer),
                       db: Session = Depends(get_db), processor: Processor = Depends(get_processor)):
    """Treasurer fixes misread receipt fields; the agent re-reviews with the corrected data."""
    r = get_owned_request(db, user, request_id)
    if r.status in ("approved", "paid", "processing"):
        raise HTTPException(409, f"Cannot edit a request that is {r.status}")
    db.add(Extraction(request_id=r.id, model=f"manual:{user.email}", prompt_version="manual",
                      fields_json=fields.model_dump(), valid=True, attempts=0))
    db.add(AuditEvent(org_id=r.org_id, actor_id=user.id, action="extraction_corrected", entity="request",
                      entity_id=r.id))
    db.commit()
    processor.rereview(r.id, fields)
    db.expire_all()
    return get_request(request_id, user, db, get_storage())


def delete_request_rows(db: Session, r: Request, storage: Storage) -> None:
    if r.s3_key:
        try:
            storage.delete(r.s3_key)
        except Exception:  # noqa: BLE001 - the rows are removed even if the file is already gone
            pass
    for model in (Decision, AgentRun, Extraction):
        db.execute(delete(model).where(model.request_id == r.id))
    db.delete(r)


@router.delete("/{request_id}")
def delete_request(request_id: int, user: User = Depends(require_org), db: Session = Depends(get_db),
                   storage: Storage = Depends(get_storage)):
    r = get_owned_request(db, user, request_id)
    if user.role != "treasurer" and r.status in ("approved", "paid"):
        raise HTTPException(409, "Approved requests can only be deleted by the treasurer")
    delete_request_rows(db, r, storage)
    db.add(AuditEvent(org_id=user.org_id, actor_id=user.id, action="deleted", entity="request", entity_id=request_id))
    db.commit()
    return {"deleted": True}
