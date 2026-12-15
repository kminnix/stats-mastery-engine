"""Student/teacher feedback reporting, FRQ review appeals, and creator admin routes."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
import re
import sys
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field
from supabase import Client, create_client

router = APIRouter()


def _main():
    return sys.modules["main"]



FEEDBACK_PRIORITIES = ("critical", "important", "suggestion", "trivial")
FEEDBACK_PRIORITY_RANK = {name: index for index, name in enumerate(FEEDBACK_PRIORITIES)}
FEEDBACK_ADMIN_STATUSES = ("new", "escalated", "reviewed", "in_progress", "resolved", "dismissed")
FEEDBACK_ACTIVE_STATUSES = ("new", "escalated", "reviewed", "in_progress")
FEEDBACK_SOURCE_ROLES = ("teacher", "escalated_student", "guest", "unassigned")
FEEDBACK_MAX_MESSAGE = 4000
FEEDBACK_MAX_IMAGE_BYTES = 1_500_000
FEEDBACK_IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp")
FEEDBACK_HOURLY_LIMIT_USER = 5
FEEDBACK_HOURLY_LIMIT_GUEST = 3
FEEDBACK_LIST_COLUMNS = (
    "id, created_at, updated_at, source_role, teacher_id, class_id, priority, status, message, "
    "contact_name, contact_email, topic_id, route, context, static_version, teacher_note, "
    "creator_note, escalated_at, resolved_at, has_screenshot"
)
FEEDBACK_DETAIL_COLUMNS = FEEDBACK_LIST_COLUMNS + ", screenshot, user_id"

class FrqReviewSectionPayload(BaseModel):
    score_code: str = Field(max_length=8)
    score_label: str = Field(max_length=40)
    feedback: str = Field(max_length=1000)


class FrqReviewPayload(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    title: str = Field(max_length=300)
    question: str = Field(max_length=6000)
    response: str = Field(min_length=1, max_length=20000)
    score_code: str = Field(max_length=8)
    sections: Dict[str, FrqReviewSectionPayload] = Field(default_factory=dict)


class FeedbackPayload(BaseModel):
    message: str
    priority: str = "important"
    screenshot: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    context: Dict[str, Any] = Field(default_factory=dict)
    frq_review: Optional[FrqReviewPayload] = None
    website: Optional[str] = None  # honeypot; real users never fill this in


class TeacherFeedbackActionPayload(BaseModel):
    note: Optional[str] = None


class TeacherFrqReviewReplyPayload(BaseModel):
    teacher_response: str = Field(min_length=1, max_length=2000)
    score_override: Optional[float] = Field(default=None, ge=0, le=4)


def resolve_frq_review_context(db: Client, row: Dict[str, Any], context: Any) -> Any:
    if not isinstance(context, dict) or context.get("assessment_id"):
        return context
    review = context.get("frq_review")
    index = context.get("question_index")
    prompt = review.get("question") if isinstance(review, dict) else None
    if not isinstance(index, int) or isinstance(index, bool) or index < 1 or not prompt:
        return context
    assessments = (
        db.table("assessments").select("id").eq("class_id", row["class_id"])
        .eq("type", "test").execute().data or []
    )
    ids = [assessment["id"] for assessment in assessments]
    if not ids:
        return context
    submissions = (
        db.table("assessment_submissions").select("assessment_id, responses")
        .eq("student_id", row["user_id"]).in_("assessment_id", ids)
        .in_("status", ["submitted", "completed"]).execute().data or []
    )
    matches = [
        submission["assessment_id"]
        for submission in submissions
        if any(isinstance(response, dict) and response.get("questionIndex") == index
               and response.get("prompt") == prompt for response in (submission.get("responses") or []))
    ]
    return {**context, "assessment_id": matches[0]} if len(matches) == 1 else context


def apply_frq_review_override(breakdown: list, context: Any, assessment_id: str) -> bool:
    """Apply a reviewed 0–4 FRQ score to its uniquely identified assessment question."""
    if not isinstance(context, dict) or str(context.get("assessment_id") or "") != str(assessment_id):
        return False
    review = context.get("frq_review")
    if not isinstance(review, dict):
        return False
    score = review.get("score_override")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 4:
        return False
    index = context.get("question_index")
    entries = [(item, item.get("breakdown") if isinstance(item.get("breakdown"), dict) else item)
               for item in breakdown if isinstance(item, dict)]
    if isinstance(index, int) and not isinstance(index, bool):
        matches = [question for item, question in entries
                   if question.get("q_num", item.get("questionIndex")) == index]
        if not matches and all(question.get("q_num", item.get("questionIndex")) is None
                               for item, question in entries):
            matches = [question for _, question in entries
                       if review.get("topic") and question.get("topic") == review["topic"]]
    else:
        matches = [question for _, question in entries if question.get("topic") == review.get("topic")]
    if len(matches) != 1:
        return False
    question = matches[0]
    maximum = question.get("max_points")
    if isinstance(maximum, bool) or not isinstance(maximum, (int, float)) or maximum <= 0:
        return False
    reviewed_at = review.get("reviewed_at") or ""
    previous_at = question.get("teacher_override_reviewed_at") or ""
    if previous_at and reviewed_at and reviewed_at <= previous_at:
        return False
    full_credit = score >= 4
    was_full_credit = question.get("teacher_override_full_credit") is True
    if full_credit and not was_full_credit:
        question["teacher_override_original_final_correct"] = question.get("final_correct")
    elif not full_credit and was_full_credit:
        original = question.pop("teacher_override_original_final_correct", None)
        if isinstance(original, bool):
            question["final_correct"] = original
        else:
            question.pop("final_correct", None)
    question["teacher_override_score"] = score * maximum / 4
    question["teacher_override_full_credit"] = full_credit
    question["teacher_override_reviewed_at"] = reviewed_at
    if full_credit:
        question["final_correct"] = True
    return True


def _sync_frq_review_submission(db: Client, row: Dict[str, Any], context: Dict[str, Any]) -> None:
    context = resolve_frq_review_context(db, row, context)
    assessment_id = context.get("assessment_id")
    student_id = row.get("user_id")
    if not assessment_id:
        return
    assessments = (
        db.table("assessments").select("id, class_id, type")
        .eq("id", assessment_id).eq("class_id", row.get("class_id")).eq("type", "test").execute().data or []
    )
    if not assessments or not student_id:
        raise HTTPException(status_code=409, detail="FRQ review does not identify a test in this class")
    classes = (
        db.table("classes").select("id").eq("id", row["class_id"])
        .eq("teacher_id", row["teacher_id"]).execute().data or []
    )
    if not classes:
        raise HTTPException(status_code=403, detail="Teacher does not own this class")
    submissions = (
        db.table("assessment_submissions").select("details")
        .eq("assessment_id", assessment_id).eq("student_id", student_id)
        .in_("status", ["submitted", "completed"]).execute().data or []
    )
    if not submissions:
        return
    details = submissions[0].get("details")
    breakdown = details.get("question_breakdown") if isinstance(details, dict) else None
    if not isinstance(breakdown, list) or not apply_frq_review_override(breakdown, context, str(assessment_id)):
        raise HTTPException(status_code=409, detail="Could not match the FRQ review to a parent question")
    saved = (
        db.table("assessment_submissions").update({"details": details})
        .eq("assessment_id", assessment_id).eq("student_id", student_id)
        .in_("status", ["submitted", "completed"]).execute()
    )
    if not saved.data:
        raise HTTPException(status_code=409, detail="Could not sync the parent submission")
    if context["frq_review"]["score_override"] < 4:
        corrections = (
            db.table("assessments").select("id").eq("parent_assessment_id", assessment_id)
            .eq("class_id", row["class_id"]).eq("type", "test_correction").execute().data or []
        )
        correction_ids = [item["id"] for item in corrections]
        if correction_ids:
            (
                db.table("assessment_submissions").delete()
                .in_("assessment_id", correction_ids).eq("student_id", student_id)
                .eq("details->>auto_exempt", "true").execute()
            )


class AdminFeedbackUpdatePayload(BaseModel):
    status: Optional[str] = None
    creator_note: Optional[str] = None
    priority: Optional[str] = None

def get_service_supabase() -> Client:
    """Feedback is stored without client-facing RLS policies; the API enforces access."""
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    if not _main().SUPABASE_URL or not service_key:
        raise HTTPException(status_code=503, detail="Feedback storage is not configured")
    return create_client(_main().SUPABASE_URL, service_key)

def verify_creator_access(authorization: Optional[str]) -> Any:
    """Strict creator check: Bearer JWT verified by Supabase Auth, then UID allowlist (email fallback only if configured)."""
    _, user = _main().verify_student_session(authorization)
    allowed_ids = {v.strip() for v in os.getenv("CREATOR_USER_IDS", "").split(",") if v.strip()}
    allowed_emails = {v.strip().lower() for v in os.getenv("CREATOR_EMAILS", "").split(",") if v.strip()}
    user_id = str(getattr(user, "id", "") or "")
    email = (getattr(user, "email", "") or "").strip().lower()
    if user_id and user_id in allowed_ids:
        return user
    if allowed_emails and email and email in allowed_emails:
        return user
    raise HTTPException(status_code=403, detail="Forbidden: Creator access required")

def _optional_feedback_user(authorization: Optional[str]) -> Any:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        return _main().verify_student_session(authorization)[1]
    except HTTPException:
        return None

def _client_ip_hash(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")
    salt = os.getenv("FEEDBACK_HASH_SALT", "qederam-feedback")
    return hashlib.sha256(f"{salt}:{ip}".encode("utf-8")).hexdigest()[:32]

def _validate_feedback_image(data_url: Optional[str]) -> Optional[str]:
    if not data_url:
        return None
    match = re.match(r"^data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\s]+)$", data_url)
    if not match or match.group(1) not in FEEDBACK_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Screenshot must be a PNG, JPG, or WebP image")
    raw = match.group(2)
    if len(raw) * 3 // 4 > FEEDBACK_MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Screenshot is too large (max 1.5 MB)")
    try:
        base64.b64decode(raw, validate=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Screenshot could not be decoded") from exc
    return data_url

def _clean_feedback_context(context: Dict[str, Any]) -> Dict[str, Any]:
    """Keep the snapshot small: scalar values only, with bounded lengths."""
    cleaned: Dict[str, Any] = {}
    for key, value in list((context or {}).items())[:30]:
        key = str(key)[:60]
        if isinstance(value, (int, float, bool)) or value is None:
            cleaned[key] = value
        else:
            cleaned[key] = str(value)[:600]
    return cleaned

def _resolve_student_teacher(db: Client, student_id: str, preferred_class_id: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    enrollments = db.table("enrollments").select("class_id").eq("student_id", student_id).execute().data or []
    class_ids = [row["class_id"] for row in enrollments if row.get("class_id")]
    if not class_ids:
        return None, None
    classes = db.table("classes").select("id, teacher_id").in_("id", class_ids).execute().data or []
    by_id = {row["id"]: row for row in classes if row.get("teacher_id")}
    chosen = by_id.get(preferred_class_id) if preferred_class_id in by_id else next(iter(by_id.values()), None)
    if not chosen:
        return None, None
    return chosen["teacher_id"], chosen["id"]

@router.post("/api/feedback")
async def submit_feedback(payload: FeedbackPayload, request: Request, authorization: Optional[str] = Header(None)):
    if payload.website:
        return {"ok": True}  # honeypot tripped: pretend success, store nothing

    message = (payload.message or "").strip()
    if len(message) < 3:
        raise HTTPException(status_code=400, detail="Please describe the issue or idea")
    if len(message) > FEEDBACK_MAX_MESSAGE:
        raise HTTPException(status_code=400, detail=f"Message is too long (max {FEEDBACK_MAX_MESSAGE} characters)")
    priority = payload.priority if payload.priority in FEEDBACK_PRIORITIES else "important"
    screenshot = _validate_feedback_image(payload.screenshot)

    db = _main().get_service_supabase()
    user = _optional_feedback_user(authorization)
    if payload.frq_review and not user:
        raise HTTPException(status_code=401, detail="Sign in with your student account to request a teacher review")
    ip_hash = _client_ip_hash(request)

    window_start = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    rate_query = db.table("feedback_reports").select("id", count="exact").gte("created_at", window_start)
    rate_query = rate_query.eq("user_id", user.id) if user else rate_query.eq("ip_hash", ip_hash).is_("user_id", "null")
    recent = rate_query.execute()
    limit = FEEDBACK_HOURLY_LIMIT_USER if user else FEEDBACK_HOURLY_LIMIT_GUEST
    if (recent.count if recent.count is not None else len(recent.data or [])) >= limit:
        raise HTTPException(status_code=429, detail="Too many reports this hour. Please try again later.")

    context = _clean_feedback_context(payload.context)
    teacher_id = class_id = None
    role = "guest"
    status = "new"
    if user:
        profile = db.table("profiles").select("role").eq("id", user.id).execute().data or []
        profile_role = profile[0].get("role") if profile else None
        if profile_role == "teacher":
            role = "teacher"
        else:
            teacher_id, class_id = _resolve_student_teacher(db, user.id, str(context.get("class_id") or "") or None)
            if teacher_id:
                role, status = "student", "pending_teacher"
            else:
                role = "unassigned"
    if payload.frq_review and status != "pending_teacher":
        raise HTTPException(status_code=409, detail="Join a class with a teacher before requesting an FRQ review")

    if payload.frq_review:
        context["frq_review"] = {
            "topic": payload.frq_review.topic,
            "title": payload.frq_review.title,
            "question": payload.frq_review.question,
            "response": payload.frq_review.response,
            "score_code": payload.frq_review.score_code,
            "sections": {
                name: section.dict()
                for name, section in payload.frq_review.sections.items()
            },
        }

    row = {
        "user_id": user.id if user else None,
        "source_role": role,
        "teacher_id": teacher_id,
        "class_id": class_id,
        "priority": priority,
        "status": status,
        "message": message,
        "screenshot": screenshot,
        "has_screenshot": bool(screenshot),
        "contact_name": (payload.contact_name or "").strip()[:120] or None if not user else None,
        "contact_email": (payload.contact_email or "").strip()[:200] or None if not user else None,
        "topic_id": str(context.get("topic_id") or "")[:120] or None,
        "route": str(context.get("route") or "")[:300] or None,
        "context": context,
        "static_version": str(context.get("static_version") or _main().STATIC_VERSION)[:20],
        "ip_hash": ip_hash,
    }
    try:
        inserted = db.table("feedback_reports").insert(row).execute()
    except Exception as exc:
        print(f"Error in submit_feedback: {exc}")
        raise HTTPException(status_code=500, detail="Could not save feedback") from exc
    destination = "your teacher" if status == "pending_teacher" else "the QEDeram creator"
    return {"ok": True, "id": (inserted.data or [{}])[0].get("id"), "routed_to": destination}

def _feedback_summary(row: Dict[str, Any], include_screenshot: bool = False) -> Dict[str, Any]:
    item = {k: v for k, v in row.items() if k != "screenshot"}
    if include_screenshot:
        item["screenshot"] = row.get("screenshot")
    return item

@router.get("/api/teacher/feedback")
async def list_teacher_feedback(status: str = "pending_teacher", authorization: Optional[str] = Header(None)):
    access = _main().verify_teacher_access(authorization)
    db = _main().get_service_supabase()
    query = db.table("feedback_reports").select(FEEDBACK_LIST_COLUMNS).eq("teacher_id", access["user"].id)
    if status != "all":
        query = query.eq("status", status)
    rows = query.order("created_at", desc=True).limit(200).execute().data or []
    rows.sort(key=lambda r: FEEDBACK_PRIORITY_RANK.get(r.get("priority"), 9))
    return {"reports": [_feedback_summary(r) for r in rows]}

def _get_teacher_feedback_row(db: Client, report_id: str, teacher_id: str) -> Dict[str, Any]:
    rows = (
        db.table("feedback_reports").select(FEEDBACK_DETAIL_COLUMNS)
        .eq("id", report_id).eq("teacher_id", teacher_id).execute().data or []
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Report not found")
    return rows[0]

@router.get("/api/teacher/feedback/{report_id}")
async def get_teacher_feedback(report_id: str, authorization: Optional[str] = Header(None)):
    access = _main().verify_teacher_access(authorization)
    row = _get_teacher_feedback_row(_main().get_service_supabase(), report_id, access["user"].id)
    return _feedback_summary(row, include_screenshot=True)

def _teacher_feedback_transition(report_id: str, new_status: str, payload: TeacherFeedbackActionPayload, authorization: Optional[str]) -> Dict[str, Any]:
    access = _main().verify_teacher_access(authorization)
    db = _main().get_service_supabase()
    row = _get_teacher_feedback_row(db, report_id, access["user"].id)
    if row.get("status") != "pending_teacher":
        raise HTTPException(status_code=409, detail="This report has already been handled")
    now = datetime.now(timezone.utc).isoformat()
    update: Dict[str, Any] = {
        "status": new_status,
        "teacher_note": (payload.note or "").strip()[:2000] or None,
        "updated_at": now,
    }
    if new_status == "escalated":
        update.update({"source_role": "escalated_student", "escalated_at": now})
    else:
        update["resolved_at"] = now
    db.table("feedback_reports").update(update).eq("id", report_id).execute()
    return {"ok": True, "status": new_status}

@router.post("/api/teacher/feedback/{report_id}/resolve")
async def resolve_teacher_feedback(report_id: str, payload: TeacherFeedbackActionPayload, authorization: Optional[str] = Header(None)):
    return _teacher_feedback_transition(report_id, "teacher_resolved", payload, authorization)

@router.post("/api/teacher/feedback/{report_id}/escalate")
async def escalate_teacher_feedback(report_id: str, payload: TeacherFeedbackActionPayload, authorization: Optional[str] = Header(None)):
    return _teacher_feedback_transition(report_id, "escalated", payload, authorization)


@router.post("/api/teacher/feedback/{report_id}/reply")
async def reply_to_frq_review(
    report_id: str,
    payload: TeacherFrqReviewReplyPayload,
    authorization: Optional[str] = Header(None),
):
    access = _main().verify_teacher_access(authorization)
    db = _main().get_service_supabase()
    row = _get_teacher_feedback_row(db, report_id, access["user"].id)
    if row.get("status") != "pending_teacher":
        raise HTTPException(status_code=409, detail="This report has already been handled")

    note = payload.teacher_response.strip()
    if not note:
        raise HTTPException(status_code=422, detail="Teacher feedback cannot be blank")
    context = dict(row.get("context") or {})
    frq_review = context.get("frq_review")
    if not isinstance(frq_review, dict):
        raise HTTPException(status_code=400, detail="This report is not an FRQ review request")

    reviewed_at = datetime.now(timezone.utc).isoformat()
    frq_review = dict(frq_review)
    frq_review.update({
        "teacher_response": note,
        "reviewed_at": reviewed_at,
        "reviewed_by": str(access["user"].id),
        "score_override": payload.score_override,
    })
    context["frq_review"] = frq_review
    result = (
        db.table("feedback_reports")
        .update({
            "status": "reviewed",
            "teacher_note": note,
            "updated_at": reviewed_at,
            "resolved_at": reviewed_at,
            "context": context,
        })
        .eq("id", report_id)
        .eq("teacher_id", access["user"].id)
        .eq("status", "pending_teacher")
        .select("id")
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=409, detail="This report has already been handled")
    if payload.score_override is not None:
        _sync_frq_review_submission(db, row, context)
    return {"ok": True, "status": "reviewed", "reviewed_at": reviewed_at}


@router.get("/api/admin/check")
async def admin_check(authorization: Optional[str] = Header(None)):
    _main().verify_creator_access(authorization)
    return {"is_creator": True}

@router.get("/api/admin/overview")
async def admin_overview(authorization: Optional[str] = Header(None)):
    _main().verify_creator_access(authorization)
    overview: Dict[str, Any] = {
        "has_supabase_url": bool(_main().SUPABASE_URL),
        "has_publishable_key": bool(_main().SUPABASE_KEY),
        "has_service_role_key": bool(os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")),
        "has_creator_uid_allowlist": bool(os.getenv("CREATOR_USER_IDS", "").strip()),
        "has_creator_email_allowlist": bool(os.getenv("CREATOR_EMAILS", "").strip()),
        "static_version": _main().STATIC_VERSION,
        "server_time_utc": datetime.now(timezone.utc).isoformat(),
        "feedback": None,
    }
    try:
        rows = (
            _main().get_service_supabase().table("feedback_reports")
            .select("status, priority, topic_id")
            .limit(5000)
            .execute().data or []
        )
        active = [r for r in rows if r.get("status") in FEEDBACK_ACTIVE_STATUSES]
        topics: Dict[str, int] = {}
        for r in active:
            if r.get("topic_id"):
                topics[r["topic_id"]] = topics.get(r["topic_id"], 0) + 1
        top = sorted(topics.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        overview["feedback"] = {
            "total_active": len(active),
            "critical_count": sum(1 for r in active if r.get("priority") == "critical"),
            "important_count": sum(1 for r in active if r.get("priority") == "important"),
            "new_count": sum(1 for r in rows if r.get("status") == "new"),
            "escalated_count": sum(1 for r in rows if r.get("status") == "escalated"),
            "pending_teacher_count": sum(1 for r in rows if r.get("status") == "pending_teacher"),
            "resolved_count": sum(1 for r in rows if r.get("status") == "resolved"),
            "top_topics": [{"topic_id": t, "count": c} for t, c in top],
        }
    except Exception:
        logging.getLogger(__name__).warning("Admin overview feedback summary unavailable")
    return overview

@router.get("/api/admin/feedback")
async def list_admin_feedback(
    status: str = "active",
    priority: Optional[str] = None,
    source_role: Optional[str] = None,
    topic_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
):
    _main().verify_creator_access(authorization)
    db = _main().get_service_supabase()
    query = db.table("feedback_reports").select(FEEDBACK_LIST_COLUMNS)
    if status == "active":
        query = query.in_("status", list(FEEDBACK_ACTIVE_STATUSES))
    elif status == "all":
        query = query.in_("status", list(FEEDBACK_ADMIN_STATUSES))
    elif status in FEEDBACK_ADMIN_STATUSES:
        query = query.eq("status", status)
    else:
        raise HTTPException(status_code=400, detail="Unknown status filter")
    if priority in FEEDBACK_PRIORITIES:
        query = query.eq("priority", priority)
    if source_role in FEEDBACK_SOURCE_ROLES:
        query = query.eq("source_role", source_role)
    if topic_id:
        query = query.eq("topic_id", topic_id)
    rows = query.order("created_at", desc=True).limit(500).execute().data or []
    rows.sort(key=lambda r: FEEDBACK_PRIORITY_RANK.get(r.get("priority"), 9))

    topic_counts: Dict[str, int] = {}
    for row in rows:
        if row.get("topic_id"):
            topic_counts[row["topic_id"]] = topic_counts.get(row["topic_id"], 0) + 1
    reports = []
    for row in rows:
        item = _feedback_summary(row)
        item["topic_report_count"] = topic_counts.get(row.get("topic_id") or "", 1)
        reports.append(item)
    return {"reports": reports, "topics": sorted(topic_counts)}

@router.get("/api/admin/feedback/{report_id}")
async def get_admin_feedback(report_id: str, authorization: Optional[str] = Header(None)):
    _main().verify_creator_access(authorization)
    rows = _main().get_service_supabase().table("feedback_reports").select(FEEDBACK_DETAIL_COLUMNS).eq("id", report_id).execute().data or []
    if not rows:
        raise HTTPException(status_code=404, detail="Report not found")
    return _feedback_summary(rows[0], include_screenshot=True)

@router.patch("/api/admin/feedback/{report_id}")
async def update_admin_feedback(report_id: str, payload: AdminFeedbackUpdatePayload, authorization: Optional[str] = Header(None)):
    _main().verify_creator_access(authorization)
    update: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if payload.status is not None:
        if payload.status not in FEEDBACK_ADMIN_STATUSES:
            raise HTTPException(status_code=400, detail="Unknown status")
        update["status"] = payload.status
        if payload.status in ("resolved", "dismissed"):
            update["resolved_at"] = update["updated_at"]
    if payload.priority is not None:
        if payload.priority not in FEEDBACK_PRIORITIES:
            raise HTTPException(status_code=400, detail="Unknown priority")
        update["priority"] = payload.priority
    if payload.creator_note is not None:
        update["creator_note"] = payload.creator_note.strip()[:4000] or None
    result = _main().get_service_supabase().table("feedback_reports").update(update).eq("id", report_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Report not found")
    return {"ok": True}
