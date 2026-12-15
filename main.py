import os
import random
import string
import traceback
import csv
import io
import re
import math
import html
import json
import logging
import hashlib
import base64
from datetime import datetime, timedelta, timezone
from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import List, Optional, Dict, Any, Literal, Union
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import httpx
from supabase import create_client, Client
from dotenv import load_dotenv

from app.engine.normal_dist import generate_normal_problem, verify_normal_answer
from app.engine.confidence_intervals import generate_ci_problem
from app.engine.hypothesis_testing import generate_ht_problem
from app.engine.chi_square import generate_chi_problem
from app.engine.linear_regression import generate_regression_problem
from app.engine.probability_sampling import generate_prob_sampling_problem
from app.engine.foundations import generate_foundations_problem
from app.engine.study_design import generate_study_design_problem
from app.engine.input_types import tag_problem_input_types
from app.engine.reading_difficulty import apply_reading_difficulty
from app.engine.inference_drills import (
    generate_condition_check_mean,
    generate_condition_check_proportion,
    generate_conclusion_drill_mean,
    generate_conclusion_drill_proportion,
    generate_hypothesis_drill_mean,
    generate_hypothesis_drill_proportion,
    generate_procedure_name_drill,
    generate_standard_error_drill_mean,
    generate_standard_error_drill_proportion,
    generate_test_stat_drill_mean,
    generate_test_stat_drill_proportion,
)
from pathlib import Path
from app.engine.catalog import (
    ADVANCED_SUPPORTED_TOPICS,
    FRQ_TOPIC_MAP,
    TARGETED_STEP_LABELS,
    TOPIC_CATALOG,
)
from app.engine.frq_inference import FRQ_TOPICS, evaluate_full_frq, generate_frq_problem
from app.engine.assessment_grading import (
    compute_assessment_timer,
    compute_server_assessment_score,
    evaluate_student_numeric_input,
    get_allowed_step_attempts,
    grade_step_answers,
    sanitize_draft_for_student_test,
    sanitize_problem_for_student_test,
)
from app.engine.assignment_progress import compute_draft_live_progress
from app.engine.step_slicer import (
    SINGLE_STEP_TOPICS,
    generate_single_step,
    slice_problem_to_step,
)
from app.routes.coach import (
    CoachRequest,
    _build_coach_context,
    _coach_formula,
    _coach_reply_reveals_answer,
    _generate_socratic_reply,
    _local_coach_reply,
    _safe_coach_fallback,
    _topic_socratic_reply,
    ask_coach,
    router as coach_router,
)
from app.routes.feedback import (
    apply_frq_review_override,
    get_service_supabase,
    resolve_frq_review_context,
    router as feedback_router,
    verify_creator_access,
)
from app.routes.gradebook import (
    CanvasGradebookRequest,
    _canvas_match_suggestions,
    _gradebook_data,
    _parse_canvas_template,
    router as gradebook_router,
)
from app.routes.problems import (
    ConclusionEvaluationRequest,
    VerifyPayload,
    evaluate_conclusion,
    router as problems_router,
)

load_dotenv()

app = FastAPI(
    title="Qederam Engine",
    telemetry={"tracing": False, "metrics": False, "logs": False},
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(coach_router)
app.include_router(problems_router)
app.include_router(feedback_router)
app.include_router(gradebook_router)
templates = Jinja2Templates(directory="app/templates")

STATIC_VERSION_BASE = "258"


def compute_static_version(static_dir: str = "app/static", base: str = STATIC_VERSION_BASE) -> str:
    """Computes a deterministic cache-busting version token from app/static contents (<= 20 chars)."""
    root = Path(static_dir)
    if not root.exists():
        return base
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return f"{base}-{digest.hexdigest()[:8]}"


STATIC_VERSION = compute_static_version()
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", os.getenv("SUPABASE_PUBLISHABLE_KEY", ""))
SUPABASE_ANON_KEY = SUPABASE_KEY
logger = logging.getLogger(__name__)

# Base unauthenticated client
supabase_client: Optional[Client] = None
if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        print(f"Supabase init error: {e}")

def get_scoped_supabase(auth_header: Optional[str] = None) -> Client:
    """Returns a client scoped with the user's JWT if present to satisfy RLS."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise HTTPException(status_code=500, detail="Database not configured")
    
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer "):].strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required")
        scoped = create_client(SUPABASE_URL, SUPABASE_KEY)
        scoped.postgrest.auth(token)
        return scoped
    return supabase_client

def verify_teacher_access(authorization: Optional[str] = None) -> Dict[str, Any]:
    """Require a valid Supabase user session with an approved teacher profile."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")

    token = authorization[len("Bearer "):].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")

    db = get_scoped_supabase(authorization)
    try:
        user_res = db.auth.get_user(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid user session") from exc

    user = user_res.user
    if not user:
        raise HTTPException(status_code=401, detail="Invalid user session")

    try:
        profile_res = (
            db.table("profiles")
            .select("role")
            .eq("id", user.id)
            .single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher approval required") from exc

    profile = profile_res.data
    if not profile or profile.get("role") != "teacher":
        raise HTTPException(status_code=403, detail="Forbidden: Teacher approval required")

    return {"user": user, "profile": profile}

def verify_teacher_class_access(db: Client, class_id: str, teacher_id: str) -> None:
    """Ensure a class belongs to the authenticated teacher."""
    result = (
        db.table("classes")
        .select("id")
        .eq("id", class_id)
        .eq("teacher_id", teacher_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=403, detail="Forbidden: Class access denied")


def _verify_test_submission_lock(db: Client, user: Any, task: Dict[str, Any], assessment_id: str) -> None:
    if task.get("type") != "test":
        return
    existing = (
        db.table("assessment_submissions")
        .select("status")
        .eq("assessment_id", assessment_id)
        .eq("student_id", user.id)
        .execute()
    )
    if any(row.get("status") == "submitted" for row in (existing.data or [])):
        raise HTTPException(status_code=403, detail="This test has already been submitted and is locked.")


def _verify_test_launch_token(
    db: Client,
    user: Any,
    task: Dict[str, Any],
    assessment_id: str,
    launch_token: Optional[str],
) -> None:
    config = task.get("config") or {}
    if task.get("type") != "test" or not str(config.get("access_code") or "").strip():
        return
    if not launch_token:
        raise HTTPException(
            status_code=409,
            detail="This test is active in another tab or window. Re-enter the test password to resume here.",
        )
    try:
        unlock = (
            db.table("test_access_unlocks")
            .select("active_launch_token")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=409,
            detail="This test is active in another tab or window. Re-enter the test password to resume here.",
        )
    active_tokens = {
        str(row.get("active_launch_token"))
        for row in (unlock.data or [])
        if row.get("active_launch_token")
    }
    if launch_token not in active_tokens:
        raise HTTPException(
            status_code=409,
            detail="This test is active in another tab or window. Re-enter the test password to resume here.",
        )


def verify_student_session(authorization: Optional[str]) -> tuple[Client, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization[len("Bearer "):].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    db = get_scoped_supabase(authorization)
    try:
        user = db.auth.get_user(token).user
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid user session") from exc
    if not user:
        raise HTTPException(status_code=401, detail="Invalid user session")
    return db, user

class CreateClassPayload(BaseModel):
    teacher_id: str
    name: str

class RenameClassPayload(BaseModel):
    name: str

class ToolPolicy(BaseModel):
    allow_calc: bool = True
    allow_stats_tool: bool = True
    allow_tables: bool = True
    allow_popouts: bool = True
    allow_tutor: bool = True
    mastery_required_passes: Literal[1, 2, 3, 4] = 2
    corrections_scope: Literal["missed_steps", "full_questions"] = "missed_steps"
    default_test_guidance_mode: Literal["independent", "fading", "walkthrough"] = "independent"
    default_test_submission_mode: Literal["whole_question", "step_by_step"] = "whole_question"
    default_test_reveal_after_exhausted: bool = False
    default_assignment_mode: Literal["all_hints", "scaffold", "no_hints", "mastery"] = "scaffold"
    default_assignment_preset: Literal["guided_practice", "mastery", "practice", "practice_no_hints"] = "guided_practice"
    default_guided_required_solo: int = Field(default=1, ge=1, le=50)
    default_guided_credit_mode: Literal["percent", "equal_share", "none"] = "percent"
    default_guided_credit_pct: int = Field(default=50, ge=0, le=100)
    default_guided_on_solo_miss: Literal["auto_hints", "student_choice"] = "auto_hints"
    default_guided_safety_net: Optional[int] = Field(default=2, ge=1, le=50)
    default_guided_max_attempts: Optional[int] = Field(default=None, ge=1, le=100)
    default_assignment_guidance_mode: Literal["walkthrough", "fading", "independent", "error_blueprint"] = "walkthrough"
    default_setup_help_mode: Literal["off", "after_miss", "always"] = "off"
    assignment_presets: Optional[Dict[str, Dict[str, Any]]] = None
    student_setup_overrides: Optional[Dict[str, Literal["off", "after_miss", "always"]]] = None

class ClassSettingsPayload(BaseModel):
    default_notation: Optional[Literal["ab", "b0b1"]] = None
    tool_policy: Optional[ToolPolicy] = None

class JoinClassPayload(BaseModel):
    student_id: str
    join_code: str

class AssessmentCreateRequest(BaseModel):
    class_id: str
    title: str
    type: str  # 'assignment', 'test', or 'test_correction'
    parent_assessment_id: Optional[str] = None
    config: Dict[str, Any]
    allow_hints: bool = True
    due_date: Optional[str] = None

class AssessmentUpdateRequest(BaseModel):
    class_id: Optional[str] = None
    section_id: Optional[str] = None
    title: str
    type: str
    parent_assessment_id: Optional[str] = None
    config: Dict[str, Any]
    due_date: Optional[str] = None
    submission_action: Optional[Literal["keep", "reset"]] = None

class StudentSubmissionRequest(BaseModel):
    assessment_id: str
    score: float
    responses: List[Dict[str, Any]]
    details: Dict[str, Any]
    reset_version: Optional[str] = None

class AssessmentDraftRequest(BaseModel):
    state: Dict[str, Any]
    reset_version: Optional[str] = None

class AssessmentLockQuestionsRequest(BaseModel):
    reset_version: Optional[str] = None
    initial_state: Optional[Dict[str, Any]] = None

class AssessmentGradeRequest(BaseModel):
    question_index: int = Field(ge=1, le=200)
    mode: Literal["single", "step", "whole_question", "frq_conclusion", "full_frq"]
    step_index: Optional[int] = Field(default=None, ge=0, le=50)
    user_answer: Optional[Any] = None
    answers: Optional[List[str]] = None
    step_answers: Optional[Dict[str, List[str]]] = None
    student_text: Optional[str] = None
    student_p_val: Optional[float] = None
    regrade: bool = False
    attempt: Optional[int] = None
    retry_mode: Optional[str] = None
    reading_difficulty: Optional[str] = None
    reset_version: Optional[str] = None

class TeacherQuestionResetRequest(BaseModel):
    question_index: int = Field(ge=1, le=200)

class TeacherExtraAttemptRequest(BaseModel):
    question_index: int = Field(ge=1, le=200)
    extra_attempts: int = Field(default=1, ge=1, le=5)

class TeacherExtraTimeRequest(BaseModel):
    minutes: int = Field(default=15, ge=1, le=240)

class TestUnlockRequest(BaseModel):
    access_code: str = Field(max_length=200)
    student_id: Optional[str] = None

def generate_join_code(length=6) -> str:
    chars = string.ascii_uppercase + string.digits
    chars = chars.replace('O', '').replace('0', '').replace('I', '').replace('1', '')
    return ''.join(random.choices(chars, k=length))

# --- PAGE ROUTING ---

@app.get("/", response_class=HTMLResponse)
async def serve_landing(request: Request):
    """Initial landing gateway: logs in and branches to student or teacher."""
    return templates.TemplateResponse(
        request=request,
        name="landing.html",
        context={
            "supabase_url": SUPABASE_URL, 
            "supabase_key": SUPABASE_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION
        }
    )

@app.get("/practice", response_class=HTMLResponse)
async def serve_student_practice(request: Request):
    """Student problem generator and procedural practice arena."""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION,
            "topic_catalog": TOPIC_CATALOG,
            "frq_topic_map": FRQ_TOPIC_MAP,
            "advanced_supported_topics": ADVANCED_SUPPORTED_TOPICS,
            "targeted_step_labels": TARGETED_STEP_LABELS,
        }
    )

@app.get("/stats-tool", response_class=HTMLResponse)
async def serve_stats_tool(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="stats_tool.html",
        context={"v": STATIC_VERSION}
    )

@app.get("/tables-tool", response_class=HTMLResponse)
async def serve_tables_tool(request: Request):
    return templates.TemplateResponse(request=request, name="tables_tool.html", context={"v": STATIC_VERSION})

@app.get("/calculator-tool", response_class=HTMLResponse)
async def serve_calculator_tool(request: Request):
    return templates.TemplateResponse(request=request, name="calculator_tool.html", context={"v": STATIC_VERSION})

@app.get("/teacher", response_class=HTMLResponse)
async def serve_teacher_dashboard(request: Request):
    """Teacher dashboard for roster and section management."""
    return templates.TemplateResponse(
        request=request,
        name="teacher.html",
        context={
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION,
            "topic_catalog": TOPIC_CATALOG,
            "targeted_step_labels": TARGETED_STEP_LABELS,
        }
    )

@app.get("/admin", response_class=HTMLResponse)
async def serve_admin_hub(request: Request):
    """Creator hub shell; the page and its APIs enforce creator access."""
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION
        }
    )

@app.get("/admin/feedback", response_class=HTMLResponse)
async def serve_admin_feedback(request: Request):
    """Creator feedback triage page; the API enforces creator access."""
    return templates.TemplateResponse(
        request=request,
        name="admin_feedback.html",
        context={
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION
        }
    )

@app.get("/teacher/assignments/new", response_class=HTMLResponse)
async def get_teacher_assessment_builder(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="create_assessment.html",
        context={
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_ANON_KEY,
            "static_version": STATIC_VERSION,
            "topic_catalog": TOPIC_CATALOG,
            "frq_topic_map": FRQ_TOPIC_MAP,
            "advanced_supported_topics": ADVANCED_SUPPORTED_TOPICS,
            "targeted_step_labels": TARGETED_STEP_LABELS,
        }
    )


@app.get("/teacher/assessments/{assessment_id}/live", response_class=HTMLResponse)
async def serve_teacher_assessment_live(request: Request, assessment_id: str):
    """Dedicated full-page Live & Results console for monitoring and helping large classes."""
    return templates.TemplateResponse(
        request=request,
        name="teacher_live.html",
        context={
            "assessment_id": assessment_id,
            "supabase_url": SUPABASE_URL,
            "supabase_key": SUPABASE_ANON_KEY,
            "v": STATIC_VERSION,
            "static_version": STATIC_VERSION,
        },
    )

# --- PROBLEM & VERIFICATION APIS ---


@app.get("/api/health")
async def health_check():
    return {
        "status": "ok",
        "supabase_connected": supabase_client is not None,
        "has_url": bool(SUPABASE_URL),
        "has_key": bool(SUPABASE_KEY)
    }

# --- ROSTER & CLASSROOM ENDPOINTS ---

@app.post("/api/classes/create")
async def create_class(payload: CreateClassPayload, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    if payload.teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = get_scoped_supabase(authorization)
    code = generate_join_code()

    res = db.table("classes").insert({
        "teacher_id": payload.teacher_id,
        "name": payload.name,
        "join_code": code
    }).execute()

    if not res.data:
        raise HTTPException(status_code=400, detail="Could not create class")
    return res.data[0]

def _is_missing_class_archive_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return ("is_archived" in msg or "archived_at" in msg) and (
        "does not exist" in msg or "schema cache" in msg or "42703" in msg or "pgrst204" in msg
    )


def _is_class_archived(row: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(row, dict):
        return False
    if "is_archived" in row and row["is_archived"] is not None:
        return bool(row["is_archived"])
    tp = row.get("tool_policy")
    return bool(isinstance(tp, dict) and tp.get("_class_archived"))


def _class_archived_at(row: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(row, dict):
        return None
    if row.get("archived_at"):
        return row["archived_at"]
    tp = row.get("tool_policy")
    if isinstance(tp, dict) and tp.get("_class_archived_at"):
        return tp["_class_archived_at"]
    return None


def _normalize_class_row(row: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(row)
    out["is_archived"] = _is_class_archived(row)
    out["archived_at"] = _class_archived_at(row)
    return out


def _set_class_archive_state(db: Client, class_id: str, teacher_id: str, archived: bool) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat() if archived else None
    try:
        res = (
            db.table("classes")
            .update({"is_archived": archived, "archived_at": now_iso})
            .eq("id", class_id)
            .eq("teacher_id", teacher_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Class section not found")
        return _normalize_class_row(res.data[0])
    except HTTPException:
        raise
    except Exception as exc:
        if not _is_missing_class_archive_column_error(exc):
            raise HTTPException(status_code=400, detail=f"Could not update archive status: {exc}") from exc
        # Fallback if the is_archived column migration has not been applied yet:
        existing = db.table("classes").select("*").eq("id", class_id).eq("teacher_id", teacher_id).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Class section not found")
        tp = dict(existing.data[0].get("tool_policy") or {})
        tp["_class_archived"] = archived
        if archived:
            tp["_class_archived_at"] = now_iso
        else:
            tp.pop("_class_archived_at", None)
        res = (
            db.table("classes")
            .update({"tool_policy": tp})
            .eq("id", class_id)
            .eq("teacher_id", teacher_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=400, detail="Could not update archive status")
        return _normalize_class_row(res.data[0])


@app.post("/api/classes/join")
async def join_class(payload: JoinClassPayload, authorization: Optional[str] = Header(None)):
    db = get_scoped_supabase(authorization)
    clean_code = payload.join_code.strip().upper()

    cls_query = db.table("classes").select("*").eq("join_code", clean_code).execute()
    if not cls_query.data:
        raise HTTPException(status_code=404, detail="Class code not found. Check code and retry.")

    class_data = cls_query.data[0]
    if _is_class_archived(class_data):
        raise HTTPException(status_code=400, detail="This class has been archived and is no longer accepting new students.")
    class_id = class_data["id"]

    db.table("enrollments").upsert({
        "class_id": class_id,
        "student_id": payload.student_id
    }, on_conflict="class_id,student_id").execute()

    return {"message": f"Successfully enrolled in {class_data['name']}", "class_name": class_data["name"]}

@app.get("/api/teacher/classes/{teacher_id}")
async def list_teacher_classes(
    teacher_id: str,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None),
):
    access = verify_teacher_access(authorization)
    if teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = get_scoped_supabase(authorization)
    classes_res = db.table("classes").select("*").eq("teacher_id", teacher_id).order("created_at").execute()
    rows = [_normalize_class_row(row) for row in (classes_res.data or [])]
    if not include_archived:
        rows = [row for row in rows if not row["is_archived"]]
    return rows

@app.patch("/api/teacher/classes/{class_id}")
async def rename_teacher_class(
    class_id: str,
    payload: RenameClassPayload,
    authorization: Optional[str] = Header(None)
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Section name cannot be empty")

    result = (
        db.table("classes")
        .update({"name": name})
        .eq("id", class_id)
        .eq("teacher_id", access["user"].id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=400, detail="Could not update section name")
    return _normalize_class_row(result.data[0])

@app.patch("/api/teacher/classes/{class_id}/settings")
async def update_teacher_class_settings(
    class_id: str,
    payload: ClassSettingsPayload,
    authorization: Optional[str] = Header(None)
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    updates = {}
    if payload.default_notation is not None:
        updates["default_notation"] = payload.default_notation
    if payload.tool_policy is not None:
        dumped = payload.tool_policy.model_dump()
        # Preserve fallback archive markers if stored inside tool_policy before SQL migration
        try:
            existing_tp_res = db.table("classes").select("tool_policy").eq("id", class_id).execute()
            existing_tp = (existing_tp_res.data[0].get("tool_policy") or {}) if existing_tp_res.data else {}
            if isinstance(existing_tp, dict) and "_class_archived" in existing_tp:
                dumped["_class_archived"] = existing_tp["_class_archived"]
                if "_class_archived_at" in existing_tp:
                    dumped["_class_archived_at"] = existing_tp["_class_archived_at"]
        except Exception:
            pass
        updates["tool_policy"] = dumped
    if not updates:
        raise HTTPException(status_code=400, detail="No class settings provided")
    result = (
        db.table("classes")
        .update(updates)
        .eq("id", class_id)
        .eq("teacher_id", access["user"].id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=400, detail="Could not update class settings")
    return _normalize_class_row(result.data[0])

@app.post("/api/teacher/classes/{class_id}/join-code")
async def regenerate_teacher_class_join_code(
    class_id: str,
    authorization: Optional[str] = Header(None)
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    join_code = generate_join_code()
    result = (
        db.table("classes")
        .update({"join_code": join_code})
        .eq("id", class_id)
        .eq("teacher_id", access["user"].id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=400, detail="Could not regenerate student join code")
    return {"join_code": result.data[0]["join_code"]}

@app.patch("/api/teacher/classes/{class_id}/archive")
async def archive_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None),
):
    """Archives a class section so it leaves the active working list while remaining accessible later."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    updated = _set_class_archive_state(db, class_id, access["user"].id, archived=True)
    return {"status": "archived", "is_archived": True, "archived_at": updated.get("archived_at"), "class": updated}


@app.patch("/api/teacher/classes/{class_id}/restore")
async def restore_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None),
):
    """Unarchives a class section back into the teacher's active working classes."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    updated = _set_class_archive_state(db, class_id, access["user"].id, archived=False)
    return {"status": "restored", "is_archived": False, "archived_at": None, "class": updated}


@app.delete("/api/teacher/classes/{class_id}")
async def delete_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None)
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    db.table("classes").delete().eq("id", class_id).eq("teacher_id", access["user"].id).execute()
    return {"status": "deleted"}

@app.get("/api/teacher/classes/{teacher_id}/tasks")
async def get_teacher_class_tasks(
    teacher_id: str,
    class_id: Optional[str] = None,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None)
):
    """Fetches active assessments for one or all active classes owned by a teacher."""
    access = verify_teacher_access(authorization)
    if teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = get_scoped_supabase(authorization)
    classes_res = (
        db.table("classes")
        .select("*")
        .eq("teacher_id", teacher_id)
        .execute()
    )
    all_classes = [_normalize_class_row(item) for item in (classes_res.data or [])]
    all_ids = {item["id"] for item in all_classes}
    if class_id and class_id not in all_ids:
        raise HTTPException(status_code=403, detail="Forbidden: Class access denied")
    teacher_classes = all_classes if (include_archived or class_id) else [c for c in all_classes if not c["is_archived"]]
    class_ids = [item["id"] for item in teacher_classes]
    if not teacher_classes:
        return {"classes": [], "tasks": []}

    class_map = {item["id"]: item for item in teacher_classes}
    target_ids = [class_id] if class_id else class_ids
    assessments_res = (
        db.table("assessments")
        .select("*")
        .in_("class_id", target_ids)
        .eq("is_active", True)
        .order("created_at", desc=True)
        .execute()
    )

    tasks = [
        {
            "assessment_id": assessment["id"],
            "title": assessment["title"],
            "type": assessment["type"],
            "class_id": assessment["class_id"],
            "class_name": class_map[assessment["class_id"]]["name"],
            "default_notation": class_map[assessment["class_id"]].get("default_notation"),
            "tool_policy": class_map[assessment["class_id"]].get("tool_policy"),
            "due_date": assessment["due_date"],
            "config": assessment["config"],
            "parent_assessment_id": assessment.get("parent_assessment_id"),
            "status": "preview",
            "score": None
        }
        for assessment in (assessments_res.data or [])
    ]
    return {"classes": teacher_classes, "tasks": tasks}

@app.get("/api/teacher/roster/{class_id}")
async def get_class_roster(class_id: str, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)

    res = (
        db.table("enrollments")
        .select("student_id, profiles(id, full_name, email)")
        .eq("class_id", class_id)
        .execute()
    )
    roster = []
    for row in (res.data or []):
        prof = row.get("profiles") or {}
        roster.append({
            "id": row.get("student_id"),
            "name": prof.get("full_name") or "Unknown Student",
            "email": prof.get("email") or "",
            "joined_at": "Enrolled"
        })
    return roster

@app.delete("/api/teacher/classes/{class_id}/students/{student_id}")
async def remove_student_from_class(
    class_id: str,
    student_id: str,
    authorization: Optional[str] = Header(None)
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    db.table("enrollments").delete().eq("class_id", class_id).eq("student_id", student_id).execute()
    return {"status": "removed"}

# --- ASSIGNMENT & ASSESSMENT ENDPOINTS ---

def _correction_policy(config: Dict[str, Any]) -> tuple[str, float]:
    policy = config.get("correction_policy", "separate")
    recovery = config.get("recovery_pct", 50)
    if policy not in ("separate", "overwrite", "partial_recovery"):
        raise HTTPException(status_code=422, detail="Invalid corrections credit policy.")
    if isinstance(recovery, bool) or not isinstance(recovery, (int, float)):
        raise HTTPException(status_code=422, detail="Recovery percentage must be a number from 0 to 100.")
    if not math.isfinite(recovery) or not 0 <= recovery <= 100:
        raise HTTPException(status_code=422, detail="Recovery percentage must be a number from 0 to 100.")
    return policy, float(recovery)


def _prepare_correction_config(
    db: Client, class_id: str, assessment_type: str, parent_id: Optional[str], config: Dict[str, Any]
) -> Dict[str, Any]:
    if assessment_type != "test_correction":
        return config
    if not parent_id:
        raise HTTPException(status_code=422, detail="Select a parent test for corrections.")
    parents = (
        db.table("assessments").select("id, class_id, type")
        .eq("id", parent_id).eq("class_id", class_id).eq("type", "test").execute()
    )
    if not parents.data:
        raise HTTPException(status_code=422, detail="The parent test must belong to this class.")
    policy, recovery = _correction_policy(config)
    return {**config, "correction_policy": policy, "recovery_pct": recovery}

def _prepare_access_code(config: Dict[str, Any], assessment_type: str) -> Dict[str, Any]:
    result = dict(config)
    if assessment_type != "test":
        result.pop("access_code", None)
        result.pop("time_limit_minutes", None)
        return result
    code = result.get("access_code")
    if code is not None and (not isinstance(code, str) or len(code) > 200):
        raise HTTPException(status_code=422, detail="Test access code must be a string of at most 200 characters.")
    result["access_code"] = (code.strip() or None) if code is not None else None
    raw_limit = result.get("time_limit_minutes")
    if raw_limit is None or raw_limit == "":
        result["time_limit_minutes"] = None
    else:
        if isinstance(raw_limit, bool):
            raise HTTPException(status_code=422, detail="Time limit must be a whole number of minutes between 1 and 480.")
        try:
            limit_num = float(raw_limit)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Time limit must be a whole number of minutes between 1 and 480.") from exc
        if not math.isfinite(limit_num) or limit_num != int(limit_num) or not (1 <= int(limit_num) <= 480):
            raise HTTPException(status_code=422, detail="Time limit must be a whole number of minutes between 1 and 480.")
        result["time_limit_minutes"] = int(limit_num)
    return result


@app.post("/api/teacher/assessments/create")
async def create_assessment(req: AssessmentCreateRequest, authorization: Optional[str] = Header(None)):
    """Creates a new assignment, test, or correction block for a section."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, req.class_id, access["user"].id)
    assessment_config = _prepare_correction_config(
        db, req.class_id, req.type, req.parent_assessment_id,
        _prepare_access_code({**req.config, "allow_hints": req.allow_hints}, req.type),
    )
    
    payload = {
        "class_id": req.class_id,
        "title": req.title,
        "type": req.type,
        "parent_assessment_id": req.parent_assessment_id,
        "config": assessment_config,
        "due_date": req.due_date,
        "is_active": True
    }
    
    try:
        res = db.table("assessments").insert(payload).execute()
        if res.data:
            return {"status": "success", "assessment": res.data[0]}
    except Exception as e:
        print(f"Error creating assessment: {e}")
        raise HTTPException(status_code=400, detail=str(e))

    raise HTTPException(status_code=400, detail="Could not create assessment")

@app.post("/api/teacher/assessments/{assessment_id}/corrections")
async def create_test_corrections(assessment_id: str, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    result = db.table("assessments").select("title, class_id, type, config").eq("id", assessment_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Assessment not found")
    parent = result.data[0]
    verify_teacher_class_access(db, parent["class_id"], access["user"].id)
    if parent.get("type") != "test":
        raise HTTPException(status_code=422, detail="Corrections require a parent test.")
    class_result = db.table("classes").select("tool_policy").eq("id", parent["class_id"]).execute()
    if not class_result.data:
        raise HTTPException(status_code=404, detail="Class not found")
    policy = class_result.data[0].get("tool_policy") or {}
    passes = policy.get("mastery_required_passes", 2)
    if not isinstance(passes, int) or isinstance(passes, bool) or not 1 <= passes <= 4:
        raise HTTPException(status_code=422, detail="Invalid class mastery policy")
    db.table("assessment_submissions").select("id, student_id, details, responses").eq(
        "assessment_id", assessment_id
    ).execute()
    config = parent.get("config") or {}
    questions = config.get("questions")
    if not isinstance(questions, list):
        questions = [
            {"topic": block["topic"], "allow_hints": True}
            for block in config.get("blocks", [])
            for _ in range(int(block.get("count", 1)))
        ]
    source_blocks = config.get("blocks") or [
        {**question, "count": 1} for question in questions if isinstance(question, dict)
    ]
    if not source_blocks:
        raise HTTPException(status_code=422, detail="The parent assessment has no questions to import")
    blocks = [
        {
            **block,
            "source_block_id": block.get("source_block_id") or block.get("id"),
            "id": f"correction-{index}",
            "mode": "mastery",
            "required_passes": passes,
            "required_clean_passes": passes,
            "recovery_mode": "second_chance",
            "max_attempts": 6,
        }
        for index, block in enumerate(source_blocks)
    ]
    payload = {
        "title": f"{parent['title']} — Test Corrections",
        "type": "test_correction",
        "class_id": parent["class_id"],
        "parent_assessment_id": assessment_id,
        "is_active": True,
        "config": {
            "parent_assessment_id": assessment_id,
            "fallback_questions": questions,
            "blocks": blocks,
            "corrections_scope": "missed_steps",
            "correction_policy": "separate",
            "recovery_pct": 50,
            "mastery_required_passes": passes,
            "allow_hints": True,
        },
    }
    created = db.table("assessments").insert(payload).execute()
    if not created.data:
        raise HTTPException(status_code=500, detail="Could not create corrections")
    return {"status": "ok", "correction_assessment": created.data[0]}

@app.get("/api/teacher/classes/{class_id}/item-analysis")
async def get_teacher_class_item_analysis(
    class_id: str,
    authorization: Optional[str] = Header(None)
):
    """Aggregate topic scores and missed steps across active section assessments."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)

    assessments_res = (
        db.table("assessments")
        .select("id")
        .eq("class_id", class_id)
        .eq("is_active", True)
        .execute()
    )
    assessment_ids = [assessment["id"] for assessment in (assessments_res.data or [])]
    if not assessment_ids:
        return {"topics": [], "most_missed_steps": []}

    submissions_res = (
        db.table("assessment_submissions")
        .select("assessment_id, details")
        .in_("assessment_id", assessment_ids)
        .execute()
    )

    topic_totals: Dict[str, Dict[str, Any]] = {}
    step_totals: Dict[str, Dict[str, Any]] = {}
    for submission in (submissions_res.data or []):
        details = submission.get("details")
        breakdown = details.get("question_breakdown") if isinstance(details, dict) else None
        if not isinstance(breakdown, list):
            continue

        for question in breakdown:
            if not isinstance(question, dict):
                continue
            topic = question.get("topic")
            if not isinstance(topic, str) or not topic:
                continue
            title = question.get("title")
            if not isinstance(title, str) or not title:
                title = topic

            totals = topic_totals.setdefault(topic, {
                "topic": topic,
                "title": title,
                "total_attempts": 0,
                "score_total": 0.0,
                "score_count": 0,
                "first_try_steps": 0,
                "total_steps": 0,
            })
            totals["total_attempts"] += 1
            if isinstance(title, str) and title and totals["title"] == topic:
                totals["title"] = title

            earned = question.get("points_earned")
            possible = question.get("max_points")
            if (
                isinstance(earned, (int, float))
                and not isinstance(earned, bool)
                and isinstance(possible, (int, float))
                and not isinstance(possible, bool)
                and math.isfinite(earned)
                and math.isfinite(possible)
                and possible > 0
            ):
                totals["score_total"] += (earned / possible) * 100
                totals["score_count"] += 1

            first_try = question.get("steps_first_try")
            total_steps = question.get("total_steps")
            has_step_totals = (
                isinstance(first_try, int)
                and not isinstance(first_try, bool)
                and isinstance(total_steps, int)
                and not isinstance(total_steps, bool)
                and total_steps > 0
            )
            if has_step_totals:
                first_try_count = min(max(first_try, 0), total_steps)
                totals["first_try_steps"] += first_try_count
                totals["total_steps"] += total_steps
            else:
                first_try_count = 0

            missed_steps = question.get("missed_steps")
            if isinstance(missed_steps, list) and missed_steps:
                for missed_step in missed_steps:
                    step_topic = None
                    step_label = None
                    step_index = None
                    if isinstance(missed_step, dict):
                        step_topic = missed_step.get("step_topic")
                        step_label = (
                            missed_step.get("step_label")
                            or missed_step.get("label")
                        )
                        step_index = missed_step.get("step_index", missed_step.get("step_num"))
                    elif isinstance(missed_step, str):
                        step_label = missed_step
                    if (
                        (not isinstance(step_topic, str) or not step_topic)
                        and isinstance(step_index, int)
                        and not isinstance(step_index, bool)
                        and step_index > 0
                    ):
                        step_topic = f"step__{topic}__{step_index}"
                    if topic.startswith("step__"):
                        step_topic = topic
                    if not isinstance(step_topic, str) or not step_topic:
                        step_topic = topic
                    if not isinstance(step_label, str) or not step_label:
                        step_label = f"Step {step_index}" if isinstance(step_index, int) else "Unspecified step"

                    step_totals.setdefault(step_topic, {
                        "topic": topic,
                        "topic_title": title,
                        "step_topic": step_topic,
                        "step_label": step_label,
                        "miss_count": 0,
                    })["miss_count"] += 1
            elif has_step_totals and first_try_count < total_steps:
                step_totals.setdefault(topic, {
                    "topic": topic,
                    "topic_title": title,
                    "step_topic": topic,
                    "step_label": "Unspecified inference step",
                    "miss_count": 0,
                })["miss_count"] += total_steps - first_try_count

    topics = []
    for totals in topic_totals.values():
        topics.append({
            "topic": totals["topic"],
            "title": totals["title"],
            "total_attempts": totals["total_attempts"],
            "avg_score_pct": round(totals["score_total"] / totals["score_count"], 2)
            if totals["score_count"] else None,
            "first_try_rate": round(
                totals["first_try_steps"] / totals["total_steps"], 4
            ) if totals["total_steps"] else None,
        })
    topics.sort(key=lambda item: (
        item["avg_score_pct"] is None,
        item["avg_score_pct"] if item["avg_score_pct"] is not None else 0,
        item["title"].lower(),
    ))
    most_missed_steps = sorted(
        step_totals.values(),
        key=lambda item: (-item["miss_count"], item["step_label"].lower()),
    )
    return {"topics": topics, "most_missed_steps": most_missed_steps}


@app.get("/api/teacher/assessments/{class_id}")
async def get_class_assessments(
    class_id: str,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None)
):
    """Retrieves all assessments and student submission counts for a section."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    verify_teacher_class_access(db, class_id, access["user"].id)
    
    try:
        query = db.table("assessments").select("*").eq("class_id", class_id)
        if not include_archived:
            query = query.eq("is_active", True)
        res = query.order("created_at", desc=True).execute()
        assessments = res.data or []
        assessment_ids = [assessment["id"] for assessment in assessments]
        if assessment_ids:
            sub_res = (
                db.table("assessment_submissions")
                .select("id, assessment_id, status")
                .in_("assessment_id", assessment_ids)
                .execute()
            )
            completed_counts: Dict[str, int] = {}
            for submission in sub_res.data or []:
                if submission.get("status") in ("completed", "submitted"):
                    assessment_id = submission["assessment_id"]
                    completed_counts[assessment_id] = completed_counts.get(assessment_id, 0) + 1
            for assessment in assessments:
                assessment["assessment_submissions"] = [{
                    "count": completed_counts.get(assessment["id"], 0)
                }]
        else:
            assessments = []
        return assessments
    except Exception as e:
        print(f"Error fetching class assessments: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/api/teacher/assessments/{assessment_id}/details")
async def get_assessment_details(assessment_id: str, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    res = db.table("assessments").select("*").eq("id", assessment_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Assessment not found")
    verify_teacher_class_access(db, res.data[0]["class_id"], access["user"].id)
    submission_res = db.table("assessment_submissions").select("id").eq("assessment_id", assessment_id).execute()
    return {**res.data[0], "section_id": res.data[0]["class_id"], "submission_count": len(submission_res.data or [])}

@app.put("/api/teacher/assessments/{assessment_id}")
async def update_assessment(assessment_id: str, req: AssessmentUpdateRequest, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    existing = db.table("assessments").select("*").eq("id", assessment_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Assessment not found")
    current = existing.data[0]
    verify_teacher_class_access(db, current["class_id"], access["user"].id)
    class_id = req.class_id or req.section_id
    if not class_id or (req.class_id and req.section_id and req.class_id != req.section_id):
        raise HTTPException(status_code=422, detail="A consistent class_id or section_id is required")
    verify_teacher_class_access(db, class_id, access["user"].id)
    config = _prepare_access_code(req.config, req.type)
    reset_version = (current.get("config") or {}).get("_submission_reset_version")
    if reset_version:
        config["_submission_reset_version"] = reset_version
    else:
        config.pop("_submission_reset_version", None)
    fields_set = getattr(req, "model_fields_set", None)
    if fields_set is None:
        fields_set = getattr(req, "__fields_set__")
    payload = {
        "class_id": class_id, "title": req.title, "type": req.type,
        "parent_assessment_id": req.parent_assessment_id if "parent_assessment_id" in fields_set else current.get("parent_assessment_id"),
        "config": config, "due_date": req.due_date,
    }
    payload["config"] = _prepare_correction_config(
        db, class_id, req.type, payload["parent_assessment_id"], config
    )
    try:
        result = db.rpc("update_assessment_with_submission_action", {
            "p_assessment_id": assessment_id,
            "p_values": payload,
            "p_action": req.submission_action,
        }).execute()
    except Exception as exc:
        if "SUBMISSION_CHOICE_REQUIRED" in str(exc):
            raise HTTPException(status_code=409, detail="Choose whether to keep or reset existing submissions.") from exc
        raise HTTPException(status_code=400, detail=f"Could not save assessment: {exc}") from exc
    if not result.data:
        raise HTTPException(status_code=404, detail="Assessment could not be updated")
    if req.submission_action == "reset":
        try:
            db.table("assessment_drafts").delete().eq("assessment_id", assessment_id).execute()
        except Exception as exc:
            logger.warning("Could not clear assessment drafts on reset: %s", exc)
    updated = result.data[0] if isinstance(result.data, list) else result.data
    return {"status": "success", "assessment": updated}

@app.patch("/api/teacher/assessments/{assessment_id}/archive")
async def archive_assessment(assessment_id: str, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    assessment_res = (
        db.table("assessments")
        .select("id, class_id")
        .eq("id", assessment_id)
        .execute()
    )
    if not assessment_res.data:
        raise HTTPException(status_code=404, detail="Assessment not found")

    class_id = assessment_res.data[0]["class_id"]
    verify_teacher_class_access(db, class_id, access["user"].id)
    result = (
        db.table("assessments")
        .update({"is_active": False})
        .eq("id", assessment_id)
        .eq("class_id", class_id)
        .select("id")
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Assessment could not be archived")
    return {"status": "archived"}

@app.patch("/api/teacher/assessments/{assessment_id}/restore")
async def restore_assessment(assessment_id: str, authorization: Optional[str] = Header(None)):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    assessment_res = (
        db.table("assessments")
        .select("id, class_id")
        .eq("id", assessment_id)
        .execute()
    )
    if not assessment_res.data:
        raise HTTPException(status_code=404, detail="Assessment not found")

    class_id = assessment_res.data[0]["class_id"]
    verify_teacher_class_access(db, class_id, access["user"].id)
    result = (
        db.table("assessments")
        .update({"is_active": True})
        .eq("id", assessment_id)
        .eq("class_id", class_id)
        .select("id")
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Assessment could not be restored")
    return {"status": "restored"}

@app.get("/api/teacher/assessments/{assessment_id}/results")
@app.get("/api/teacher/assessment/{assessment_id}/submissions")
async def get_assessment_submissions(assessment_id: str, authorization: Optional[str] = Header(None)):
    """Fetches all student submissions, scores, and names for a specific assessment."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    assessment_res = (
        db.table("assessments")
        .select("class_id")
        .eq("id", assessment_id)
        .execute()
    )
    if not assessment_res.data:
        raise HTTPException(status_code=404, detail="Assessment not found")
    verify_teacher_class_access(db, assessment_res.data[0]["class_id"], access["user"].id)

    subs_res = (
        db.table("assessment_submissions")
        .select("id, student_id, status, score, responses, details, submitted_at")
        .eq("assessment_id", assessment_id)
        .order("submitted_at", desc=True)
        .execute()
    )
    submissions = subs_res.data or []
    if not submissions:
        return []

    student_ids = [submission["student_id"] for submission in submissions]
    prof_res = (
        db.table("profiles")
        .select("id, full_name, email")
        .in_("id", student_ids)
        .execute()
    )
    profile_names = {
        profile["id"]: profile.get("full_name") or profile.get("email") or "Student"
        for profile in (prof_res.data or [])
    }

    return [
        {
            "submission_id": submission["id"],
            "student_id": submission["student_id"],
            "student_name": profile_names.get(submission["student_id"], "Unknown Student"),
            "status": submission.get("status", "submitted"),
            "score": submission.get("score"),
            "responses": submission.get("responses"),
            "details": submission.get("details"),
            "submitted_at": submission.get("submitted_at")
        }
        for submission in submissions
    ]

@app.post("/api/student/submissions")
async def submit_student_assessment(
    req: StudentSubmissionRequest,
    authorization: Optional[str] = Header(None),
    launch_token: Optional[str] = Header(None, alias="X-Exam-Launch-Token"),
):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization[len("Bearer "):].strip()
    db = get_scoped_supabase(authorization)
    try:
        user = db.auth.get_user(token).user
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid user session") from exc
    if not user:
        raise HTTPException(status_code=401, detail="Invalid user session")
    assessment = db.table("assessments").select("class_id, config, is_active, type").eq("id", req.assessment_id).execute()
    if not assessment.data or not assessment.data[0].get("is_active"):
        tasks = db.rpc("student_assessment_list", {}).execute().data or []
        locked = next((item for item in tasks if str(item.get("id")) == req.assessment_id
                       and item.get("requires_access_code") and not item.get("access_unlocked")), None)
        if locked:
            raise HTTPException(status_code=403, detail="Test access code required to submit.")
        raise HTTPException(status_code=404, detail="Assessment not found or inactive")
    task = assessment.data[0]
    _verify_test_submission_lock(db, user, task, req.assessment_id)
    _verify_test_launch_token(db, user, task, req.assessment_id, launch_token)
    enrollment = db.table("enrollments").select("class_id").eq("class_id", task["class_id"]).eq("student_id", user.id).execute()
    if not enrollment.data:
        raise HTTPException(status_code=403, detail="Assessment is not assigned to this student")
    if (task.get("config") or {}).get("_submission_reset_version") != req.reset_version:
        raise HTTPException(status_code=409, detail="This assessment was reset. Reload it before submitting.")
    if not 0 <= req.score <= 100 or not isinstance(req.details.get("question_breakdown"), list):
        raise HTTPException(status_code=422, detail="Invalid score or question breakdown")
    breakdown = req.details["question_breakdown"]
    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("missed_steps", []), list)
        or not isinstance(item.get("exhausted_incorrect_steps", []), list)
        or any(key.startswith("teacher_override_") for key in item)
        for item in breakdown
    ):
        raise HTTPException(status_code=422, detail="Invalid missed-step breakdown")

    final_score = req.score
    server_graded = False
    server_earned_points: Optional[float] = None
    server_total_questions: Optional[int] = None
    submission_time_expired = False
    if task.get("type") == "test":
        try:
            draft_res = (
                db.table("assessment_drafts")
                .select("reset_version, state")
                .eq("assessment_id", req.assessment_id)
                .eq("student_id", user.id)
                .execute()
            )
            draft_row = draft_res.data[0] if getattr(draft_res, "data", None) else None
            if (
                isinstance(draft_row, dict)
                and draft_row.get("reset_version") == req.reset_version
                and isinstance(draft_row.get("state"), dict)
            ):
                draft_state = draft_row["state"]
                timer_info = compute_assessment_timer(task, draft_state)
                if timer_info and timer_info.get("expired"):
                    submission_time_expired = True
                locked_map = _extract_locked_problems(draft_state)
                if locked_map:
                    default_notation = _get_class_default_notation(db, task.get("class_id"))
                    specs = _extract_assessment_question_specs(req.assessment_id, task, default_notation)
                    server_total_questions = max(len(locked_map), len(specs))
                    final_score, server_earned_points = compute_server_assessment_score(
                        draft_state, server_total_questions
                    )
                    server_graded = True
        except Exception as exc:
            if not _is_missing_draft_table_error(exc):
                logger.warning("Could not verify server-graded assessment score: %s", exc)

    details = {
        **req.details,
        "question_breakdown": [{**item, "missed_steps": item.get("missed_steps", [])} for item in breakdown],
    }
    if server_graded:
        details["server_graded"] = True
        details["server_earned_points"] = round(float(server_earned_points or 0.0), 4)
        details["server_total_questions"] = server_total_questions
    if submission_time_expired:
        details["time_expired"] = True

    try:
        db.rpc("submit_assessment_with_details", {
            "p_assessment_id": req.assessment_id, "p_score": final_score,
            "p_responses": req.responses, "p_details": details,
            "p_reset_version": req.reset_version,
        }).execute()
    except Exception as exc:
        if "ASSESSMENT_RESET" in str(exc):
            raise HTTPException(status_code=409, detail="This assessment was reset. Reload it before submitting.") from exc
        if "Test access code required" in str(exc):
            raise HTTPException(status_code=403, detail="Test access code required to submit.") from exc
        raise HTTPException(status_code=400, detail=f"Could not submit assessment: {exc}") from exc
    try:
        db.table("assessment_drafts").delete().eq("assessment_id", req.assessment_id).eq("student_id", user.id).execute()
    except Exception as exc:
        logger.warning("Could not clear submitted assessment draft: %s", exc)
    out: Dict[str, Any] = {"status": "success", "score": final_score, "server_graded": server_graded}
    if server_graded:
        out["earned_points"] = round(float(server_earned_points or 0.0), 4)
        out["total_questions"] = server_total_questions
    return out


def _is_missing_draft_table_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "assessment_drafts" in message and any(
        token in message for token in ("does not exist", "could not find", "42p01", "pgrst205", "relation")
    )


def _generate_problem_for_topic(
    topic: str,
    reading_difficulty: str = "standard",
    notation: str = "ab",
) -> Dict[str, Any]:
    diff: Literal["standard", "advanced", "challenge"] = (
        reading_difficulty if reading_difficulty in ("standard", "advanced", "challenge") else "standard"
    )
    notation_style = "b0b1" if notation == "b0b1" else "ab"
    selected = str(topic or "random")
    if selected.startswith("frq_"):
        problem = generate_frq_problem(selected, diff)
        problem.pop("exemplar", None)
        problem.pop("solution", None)
        return problem
    if selected in SINGLE_STEP_TOPICS:
        return generate_single_step(selected, notation_style, diff)
    if selected.startswith("drill_graph_"):
        return tag_problem_input_types(apply_reading_difficulty(
            generate_foundations_problem(selected, diff), diff
        ))
    if selected.startswith("cond_") or selected.startswith("drill_"):
        drill_generators = {
            "drill_proc_ci_prop": lambda: generate_procedure_name_drill("ci_prop"),
            "drill_proc_ci_mean": lambda: generate_procedure_name_drill("ci_mean"),
            "drill_proc_ht_prop": lambda: generate_procedure_name_drill("ht_prop"),
            "drill_proc_ht_mean": lambda: generate_procedure_name_drill("ht_mean"),
            "drill_proc_matched_pairs": lambda: generate_procedure_name_drill("matched_pairs"),
            "drill_proc_chi_square": lambda: generate_procedure_name_drill("chi_square"),
            "drill_proc_slope": lambda: generate_procedure_name_drill("regression_slope"),
            "cond_check_prop": generate_condition_check_proportion,
            "drill_se_prop": generate_standard_error_drill_proportion,
            "drill_hypo_prop": generate_hypothesis_drill_proportion,
            "drill_stat_prop": generate_test_stat_drill_proportion,
            "drill_conclusion_prop": generate_conclusion_drill_proportion,
            "cond_check_mean": generate_condition_check_mean,
            "drill_se_mean": generate_standard_error_drill_mean,
            "drill_hypo_mean": generate_hypothesis_drill_mean,
            "drill_stat_mean": generate_test_stat_drill_mean,
            "drill_conclusion_mean": generate_conclusion_drill_mean,
        }
        gen = drill_generators.get(selected)
        if gen is None:
            raise ValueError(f"Unknown inference drill topic: {selected}")
        return tag_problem_input_types(apply_reading_difficulty(gen(), diff))
    if selected.startswith("study_"):
        return tag_problem_input_types(apply_reading_difficulty(
            generate_study_design_problem(
                "study_design" if selected == "study_design_full" else selected, diff
            ),
            diff,
        ))
    foundations_topics = {
        "prob_twoway", "prob_marginal_joint", "prob_conditional",
        "prob_tree", "prob_tree_joint", "prob_tree_bayes",
        "prob_venn", "prob_venn_full", "prob_venn_label",
        "prob_venn_union", "prob_addition_complement", "prob_venn_cond",
        "empirical_rule", "type_errors",
    }
    if selected.startswith("eda_") or selected.startswith("rv_") or selected in foundations_topics:
        return tag_problem_input_types(apply_reading_difficulty(
            generate_foundations_problem(
                "prob_venn" if selected == "prob_venn_full" else selected, diff
            ),
            diff,
        ))
    if selected.startswith("ht_"):
        return tag_problem_input_types(generate_ht_problem(selected, diff))
    if selected.startswith("chi_"):
        return tag_problem_input_types(generate_chi_problem(selected, diff))
    if selected.startswith("reg_"):
        return tag_problem_input_types(generate_regression_problem(selected, notation_style, diff))
    if selected.startswith("prob_") or selected.startswith("sampling_"):
        return tag_problem_input_types(apply_reading_difficulty(
            generate_prob_sampling_problem(selected, diff), diff
        ))
    if selected.startswith("ci_"):
        return tag_problem_input_types(generate_ci_problem(selected[3:], diff))
    return apply_reading_difficulty(generate_normal_problem(selected, diff), diff)


def _extract_assessment_question_specs(
    assessment_id: str,
    task: Dict[str, Any],
    default_notation: str = "ab",
) -> List[Dict[str, Any]]:
    config = task.get("config") or {}
    specs: List[Dict[str, Any]] = []
    if isinstance(config.get("blocks"), list) and config["blocks"]:
        for block_index, block in enumerate(config["blocks"]):
            if not isinstance(block, dict) or not block.get("topic"):
                continue
            try:
                count = max(1, min(50, int(block.get("count", 1))))
            except (TypeError, ValueError):
                count = 1
            block_id = str(block.get("id") or f"block-{block_index}")
            notation = block.get("notation_style") or default_notation
            raw_diff = block.get("reading_difficulty")
            diff = raw_diff if raw_diff in ("standard", "advanced", "challenge") else "standard"
            for _ in range(count):
                q_num = len(specs) + 1
                specs.append({
                    "questionIndex": q_num,
                    "topic": str(block["topic"]),
                    "reading_difficulty": diff,
                    "notation": notation,
                    "blockId": block_id,
                    "blockIndex": block_index,
                    "title": block.get("title") or str(block["topic"]),
                })
    elif isinstance(config.get("questions"), list) and config["questions"]:
        for question in config["questions"]:
            if not isinstance(question, dict) or not question.get("topic"):
                continue
            q_num = len(specs) + 1
            raw_diff = question.get("reading_difficulty")
            diff = raw_diff if raw_diff in ("standard", "advanced", "challenge") else "standard"
            specs.append({
                "questionIndex": q_num,
                "topic": str(question["topic"]),
                "reading_difficulty": diff,
                "notation": question.get("notation_style") or default_notation,
                "blockId": None,
                "blockIndex": None,
                "title": question.get("title") or str(question["topic"]),
            })
    elif isinstance(config.get("skills"), list) and config["skills"]:
        for skill in config["skills"]:
            if not isinstance(skill, dict) or not skill.get("topic"):
                continue
            try:
                count = max(1, min(50, int(skill.get("count", 1))))
            except (TypeError, ValueError):
                count = 1
            raw_diff = skill.get("reading_difficulty")
            diff = raw_diff if raw_diff in ("standard", "advanced", "challenge") else "standard"
            for _ in range(count):
                q_num = len(specs) + 1
                specs.append({
                    "questionIndex": q_num,
                    "topic": str(skill["topic"]),
                    "reading_difficulty": diff,
                    "notation": default_notation,
                    "blockId": None,
                    "blockIndex": None,
                    "title": skill.get("title") or str(skill["topic"]),
                })
    else:
        topics = [t for t in (config.get("topics") or []) if isinstance(t, str) and t]
        if not topics:
            single_topic = config.get("skill_topic") or config.get("topic") or "random"
            topics = [str(single_topic)]
        try:
            count = int(config.get("total_count") or config.get("count") or len(topics) or 5)
            count = max(1, min(50, count))
        except (TypeError, ValueError):
            count = max(1, len(topics))
        for idx in range(count):
            q_num = idx + 1
            topic = topics[idx % len(topics)]
            specs.append({
                "questionIndex": q_num,
                "topic": topic,
                "reading_difficulty": "standard",
                "notation": default_notation,
                "blockId": None,
                "blockIndex": None,
                "title": topic,
            })

    for spec in specs:
        spec["problemContext"] = {
            "taskId": str(assessment_id),
            "questionIndex": spec["questionIndex"],
            "topic": spec["topic"],
            "blockId": spec["blockId"],
            "blockIndex": spec["blockIndex"],
        }
    return specs


def _extract_locked_problems(state: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    locked: Dict[str, Dict[str, Any]] = {}
    if not isinstance(state, dict):
        return locked
    raw_locked = state.get("locked_problems")
    if isinstance(raw_locked, dict):
        for key, entry in raw_locked.items():
            if isinstance(entry, dict) and isinstance(entry.get("problem"), dict):
                locked[str(key)] = {
                    "problem": deepcopy(entry["problem"]),
                    "problemContext": deepcopy(entry.get("problemContext")),
                }
    q_states = state.get("questionsState")
    if isinstance(q_states, list):
        for idx, q_state in enumerate(q_states):
            key = str(idx + 1)
            if key not in locked and isinstance(q_state, dict) and isinstance(q_state.get("problem"), dict):
                locked[key] = {
                    "problem": deepcopy(q_state["problem"]),
                    "problemContext": deepcopy(q_state.get("problemContext")),
                }
    return locked


def _merge_locked_draft_state(
    existing_state: Optional[Dict[str, Any]],
    incoming_state: Dict[str, Any],
    *,
    lock_questions: bool = True,
) -> Dict[str, Any]:
    merged = deepcopy(incoming_state) if isinstance(incoming_state, dict) else {}
    existing_locked = _extract_locked_problems(existing_state)
    incoming_locked = _extract_locked_problems(merged)

    if lock_questions:
        combined_locked: Dict[str, Dict[str, Any]] = {}
        for key, entry in incoming_locked.items():
            combined_locked[key] = entry
        for key, entry in existing_locked.items():
            combined_locked[key] = entry

        merged["locked_problems"] = combined_locked
        q_states = merged.get("questionsState")
        if isinstance(q_states, list):
            for key, entry in existing_locked.items():
                try:
                    idx = int(key) - 1
                except ValueError:
                    continue
                if 0 <= idx < len(q_states):
                    current_slot = q_states[idx]
                    if isinstance(current_slot, dict):
                        current_slot["problem"] = deepcopy(entry["problem"])
                        if entry.get("problemContext") is not None:
                            current_slot["problemContext"] = deepcopy(entry["problemContext"])
                    else:
                        q_states[idx] = {
                            "problem": deepcopy(entry["problem"]),
                            "problemContext": deepcopy(entry.get("problemContext")),
                            "attempted": False,
                            "completed": False,
                            "correct": None,
                            "stageInputs": [],
                            "stepAttemptStates": [],
                            "stageStates": [],
                        }
    else:
        merged["locked_problems"] = incoming_locked

    if isinstance(existing_state, dict):
        merged["teacher_revision"] = int(existing_state.get("teacher_revision") or 0)
        if isinstance(existing_state.get("teacher_question_overrides"), dict):
            merged["teacher_question_overrides"] = deepcopy(existing_state["teacher_question_overrides"])
        else:
            merged.setdefault("teacher_question_overrides", {})
        if isinstance(existing_state.get("_server_grades"), dict):
            merged["_server_grades"] = deepcopy(existing_state["_server_grades"])
        else:
            merged.pop("_server_grades", None)
        if existing_state.get("_started_at"):
            merged["_started_at"] = existing_state["_started_at"]
        else:
            merged.pop("_started_at", None)
        if existing_state.get("_extra_time_minutes"):
            merged["_extra_time_minutes"] = int(existing_state["_extra_time_minutes"])
        else:
            merged.pop("_extra_time_minutes", None)
    else:
        merged["teacher_revision"] = int(merged.get("teacher_revision") or 0)
        merged["teacher_question_overrides"] = (
            deepcopy(merged["teacher_question_overrides"])
            if isinstance(merged.get("teacher_question_overrides"), dict)
            else {}
        )
        merged.pop("_server_grades", None)
        merged.pop("_started_at", None)
        merged.pop("_extra_time_minutes", None)
    return merged


def _recalculate_draft_totals(state: Dict[str, Any]) -> None:
    responses = [r for r in (state.get("responses") or []) if isinstance(r, dict)]
    state["responses"] = responses
    state["correctCount"] = sum(1 for r in responses if r.get("correct"))
    earned = 0.0
    for r in responses:
        score = r.get("score")
        if isinstance(score, (int, float)) and math.isfinite(score):
            earned += float(score)
        elif r.get("correct"):
            earned += 1.0
    state["earnedPoints"] = round(earned, 6)

    q_states = state.get("questionsState") or []
    q_queue = state.get("questionQueue") or []
    block_states = state.get("blockStates") or []
    if isinstance(block_states, list) and block_states and isinstance(q_queue, list):
        for b_idx, b_state in enumerate(block_states):
            if not isinstance(b_state, dict):
                continue
            block_q_indices = [
                q_idx for q_idx, q in enumerate(q_queue)
                if isinstance(q, dict) and q.get("blockIndex") == b_idx
            ]
            completed_in_block = sum(
                1 for q_idx in block_q_indices
                if q_idx < len(q_states) and isinstance(q_states[q_idx], dict) and q_states[q_idx].get("completed")
            )
            b_state["completedCount"] = completed_in_block
            b_state["completed"] = bool(block_q_indices) and completed_in_block >= max(1, int(b_state.get("count") or len(block_q_indices)))


def _extract_step_expected_display(step_def: Dict[str, Any]) -> List[str]:
    expected_out: List[str] = []
    inputs = step_def.get("inputs")
    if isinstance(inputs, list) and inputs:
        for inp in inputs:
            if not isinstance(inp, dict):
                continue
            exp = inp.get("expected")
            if isinstance(exp, list) and exp:
                val = str(exp[0])
            elif exp not in (None, ""):
                val = str(exp)
            else:
                continue
            lbl = str(inp.get("label") or "").strip()
            expected_out.append(f"{lbl}: {val}" if lbl else val)
    else:
        exp = step_def.get("expected")
        if isinstance(exp, list) and exp:
            expected_out.append(str(exp[0]))
        elif exp not in (None, ""):
            expected_out.append(str(exp))
    return expected_out


def _summarize_draft_questions(
    assessment_id: str,
    task: Dict[str, Any],
    state: Dict[str, Any],
    default_notation: str = "ab",
) -> List[Dict[str, Any]]:
    is_test = task.get("type") == "test"
    specs = _extract_assessment_question_specs(assessment_id, task, default_notation)
    q_queue = state.get("questionQueue") if isinstance(state.get("questionQueue"), list) else []
    q_states = state.get("questionsState") if isinstance(state.get("questionsState"), list) else []
    locked = _extract_locked_problems(state)
    overrides = state.get("teacher_question_overrides") if isinstance(state.get("teacher_question_overrides"), dict) else {}

    if not is_test and q_queue:
        total = max(len(q_queue), len(q_states))
    else:
        total = max(len(specs), len(q_queue), len(q_states))
    try:
        current_idx = int(state.get("currentIndex") or 1)
    except (TypeError, ValueError):
        current_idx = 1
    if total > 0:
        current_idx = max(1, min(total, current_idx))

    summaries: List[Dict[str, Any]] = []
    for idx in range(total):
        q_num = idx + 1
        key = str(q_num)
        spec = specs[idx] if idx < len(specs) else {}
        queued = q_queue[idx] if idx < len(q_queue) and isinstance(q_queue[idx], dict) else {}
        q_state = q_states[idx] if idx < len(q_states) and isinstance(q_states[idx], dict) else {}
        locked_entry = locked.get(key) or {}
        problem = q_state.get("problem") or locked_entry.get("problem") or {}
        override = overrides.get(key) if isinstance(overrides.get(key), dict) else {}

        step_states = [s for s in (q_state.get("stepAttemptStates") or []) if isinstance(s, dict)]
        steps_summary = []
        has_exhausted = False
        for s_idx, s in enumerate(step_states):
            used = int(s.get("attemptsUsed") or 0)
            max_att = int(s.get("maxAttempts") or 1)
            earned = bool(s.get("earnedCredit"))
            resolved = bool(s.get("resolved"))
            if resolved and not earned:
                has_exhausted = True
            steps_summary.append({
                "step_num": s_idx + 1,
                "attempts_used": used,
                "max_attempts": max_att,
                "earned_credit": earned,
                "resolved": resolved,
            })

        completed = bool(q_state.get("completed"))
        attempted = bool(q_state.get("attempted")) or any(s["attempts_used"] > 0 for s in steps_summary)
        score = q_state.get("score")
        if completed:
            if isinstance(score, (int, float)) and score >= 1 - 1e-6:
                status = "completed_correct"
            elif isinstance(score, (int, float)) and score > 1e-6:
                status = "completed_partial"
            elif q_state.get("correct") is True:
                status = "completed_correct"
            else:
                status = "completed_incorrect"
        elif attempted:
            status = "in_progress"
        elif problem:
            status = "locked_unattempted" if is_test else "in_progress"
        else:
            status = "not_opened"

        summaries.append({
            "q_num": q_num,
            "is_current": q_num == current_idx,
            "topic": queued.get("topic") or spec.get("topic") or "",
            "title": (problem.get("title") if isinstance(problem, dict) else None) or spec.get("title") or queued.get("topic") or f"Question {q_num}",
            "status": status,
            "completed": completed,
            "attempted": attempted,
            "score": score,
            "locked": bool(problem),
            "steps": steps_summary,
            "has_exhausted_step": has_exhausted or (completed and status != "completed_correct"),
            "extra_attempts": int(override.get("extra_attempts") or 0),
            "reset_count": int(override.get("reset_count") or 0),
        })
    return summaries


def _verify_student_draft_access(db: Client, user: Any, assessment_id: str) -> Dict[str, Any]:
    assessment = db.table("assessments").select("id, class_id, config, is_active, type, title").eq("id", assessment_id).execute()
    if not assessment.data or not assessment.data[0].get("is_active"):
        tasks = db.rpc("student_assessment_list", {}).execute().data or []
        locked = next((item for item in tasks if str(item.get("id")) == assessment_id
                       and item.get("requires_access_code") and not item.get("access_unlocked")), None)
        if locked:
            raise HTTPException(status_code=403, detail="Assessment access code required.")
        raise HTTPException(status_code=404, detail="Assessment not found or inactive")
    task = assessment.data[0]
    enrollment = db.table("enrollments").select("class_id").eq("class_id", task["class_id"]).eq("student_id", user.id).execute()
    if not enrollment.data:
        raise HTTPException(status_code=403, detail="Assessment is not assigned to this student")
    _verify_test_submission_lock(db, user, task, assessment_id)
    return task


def _get_class_default_notation(db: Client, class_id: Optional[str]) -> str:
    if not class_id:
        return "ab"
    try:
        res = db.table("classes").select("default_notation").eq("id", class_id).execute()
        if res.data and res.data[0].get("default_notation") == "b0b1":
            return "b0b1"
    except Exception:
        pass
    return "ab"


@app.get("/api/student/assessments/{assessment_id}/draft")
async def get_student_assessment_draft(
    assessment_id: str,
    authorization: Optional[str] = Header(None),
    launch_token: Optional[str] = Header(None, alias="X-Exam-Launch-Token"),
):
    db, user = verify_student_session(authorization)
    task = _verify_student_draft_access(db, user, assessment_id)
    _verify_test_launch_token(db, user, task, assessment_id, launch_token)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {"draft": None, "server_drafts_available": False}
        raise HTTPException(status_code=400, detail=f"Could not read assessment draft: {exc}") from exc
    if not res.data:
        return {"draft": None, "server_drafts_available": True}
    row = res.data[0]
    if row.get("reset_version") != current_reset_version:
        try:
            db.table("assessment_drafts").delete().eq("assessment_id", assessment_id).eq("student_id", user.id).execute()
        except Exception:
            pass
        return {"draft": None, "server_drafts_available": True}
    timer_info = compute_assessment_timer(task, row.get("state"))
    out_row = sanitize_draft_for_student_test(row) if task.get("type") == "test" else row
    return {"draft": out_row, "timer": timer_info, "server_drafts_available": True}


@app.post("/api/student/assessments/{assessment_id}/lock-questions")
async def lock_student_assessment_questions(
    assessment_id: str,
    req: AssessmentLockQuestionsRequest,
    authorization: Optional[str] = Header(None),
    launch_token: Optional[str] = Header(None, alias="X-Exam-Launch-Token"),
):
    """Generates and permanently locks all questions for a student's assessment attempt on the server."""
    db, user = verify_student_session(authorization)
    task = _verify_student_draft_access(db, user, assessment_id)
    _verify_test_launch_token(db, user, task, assessment_id, launch_token)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    if current_reset_version != req.reset_version:
        raise HTTPException(status_code=409, detail="This assessment was reset. Reload it before continuing.")

    existing_row = None
    server_drafts_available = True
    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
        if res.data:
            candidate = res.data[0]
            if candidate.get("reset_version") == current_reset_version:
                existing_row = candidate
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            server_drafts_available = False
        else:
            raise HTTPException(status_code=400, detail=f"Could not read assessment draft: {exc}") from exc

    default_notation = _get_class_default_notation(db, task.get("class_id"))
    specs = _extract_assessment_question_specs(assessment_id, task, default_notation)

    if existing_row and isinstance(existing_row.get("state"), dict):
        state = deepcopy(existing_row["state"])
    elif isinstance(req.initial_state, dict):
        state = deepcopy(req.initial_state)
    else:
        state = {
            "active": True,
            "taskId": assessment_id,
            "taskType": "test",
            "resetVersion": current_reset_version,
            "currentIndex": 1,
            "responses": [],
            "questionsState": [None] * len(specs),
        }

    locked = _extract_locked_problems(state)
    q_states = state.get("questionsState")
    if not isinstance(q_states, list):
        q_states = [None] * len(specs)
    while len(q_states) < len(specs):
        q_states.append(None)

    generated_any = False
    for spec in specs:
        q_num = spec["questionIndex"]
        key = str(q_num)
        if key not in locked:
            try:
                problem = _generate_problem_for_topic(
                    spec["topic"],
                    spec["reading_difficulty"],
                    spec["notation"],
                )
            except Exception as exc:
                logger.warning("Could not pre-generate locked question %s (%s): %s", q_num, spec["topic"], exc)
                continue
            locked[key] = {
                "problem": problem,
                "problemContext": spec["problemContext"],
            }
            generated_any = True
        idx = q_num - 1
        entry = locked[key]
        if isinstance(q_states[idx], dict):
            q_states[idx]["problem"] = deepcopy(entry["problem"])
            if entry.get("problemContext") is not None:
                q_states[idx]["problemContext"] = deepcopy(entry["problemContext"])
        else:
            q_states[idx] = {
                "problem": deepcopy(entry["problem"]),
                "problemContext": deepcopy(entry["problemContext"]),
                "attempted": False,
                "completed": False,
                "correct": None,
                "stageInputs": [],
                "stepAttemptStates": [],
                "stageStates": [],
            }

    state["questionsState"] = q_states
    state["locked_problems"] = locked
    state["teacher_revision"] = int(state.get("teacher_revision") or 0)
    if not isinstance(state.get("teacher_question_overrides"), dict):
        state["teacher_question_overrides"] = {}
    started_stamped = False
    if task.get("type") == "test" and not state.get("_started_at"):
        state["_started_at"] = datetime.now(timezone.utc).isoformat()
        started_stamped = True
    timer_info = compute_assessment_timer(task, state)

    if not server_drafts_available:
        return {
            "draft": None,
            "locked_problems": locked,
            "teacher_revision": state["teacher_revision"],
            "teacher_question_overrides": state["teacher_question_overrides"],
            "timer": timer_info,
            "server_drafts_available": False,
        }

    updated_at = (existing_row or {}).get("updated_at") or datetime.now(timezone.utc).isoformat()
    if existing_row is None or generated_any or started_stamped:
        updated_at = datetime.now(timezone.utc).isoformat()
        state["draftUpdatedAt"] = updated_at
        payload = {
            "assessment_id": assessment_id,
            "student_id": user.id,
            "reset_version": current_reset_version,
            "state": state,
            "updated_at": updated_at,
        }
        try:
            db.table("assessment_drafts").upsert(payload, on_conflict="assessment_id,student_id").execute()
        except Exception as exc:
            if _is_missing_draft_table_error(exc):
                return {
                    "draft": None,
                    "locked_problems": locked,
                    "teacher_revision": state["teacher_revision"],
                    "teacher_question_overrides": state["teacher_question_overrides"],
                    "timer": timer_info,
                    "server_drafts_available": False,
                }
            raise HTTPException(status_code=400, detail=f"Could not lock assessment questions: {exc}") from exc

    raw_draft = {
        "assessment_id": assessment_id,
        "reset_version": current_reset_version,
        "state": state,
        "updated_at": updated_at,
    }
    if task.get("type") == "test":
        out_draft = sanitize_draft_for_student_test(raw_draft)
        out_locked = {
            key: {
                "problem": sanitize_problem_for_student_test(entry["problem"]),
                "problemContext": deepcopy(entry.get("problemContext")),
            }
            for key, entry in locked.items()
        }
    else:
        out_draft = raw_draft
        out_locked = locked

    return {
        "draft": out_draft,
        "locked_problems": out_locked,
        "teacher_revision": state["teacher_revision"],
        "teacher_question_overrides": state["teacher_question_overrides"],
        "timer": timer_info,
        "server_drafts_available": True,
    }


@app.put("/api/student/assessments/{assessment_id}/draft")
async def save_student_assessment_draft(
    assessment_id: str,
    req: AssessmentDraftRequest,
    authorization: Optional[str] = Header(None),
):
    db, user = verify_student_session(authorization)
    task = _verify_student_draft_access(db, user, assessment_id)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    if current_reset_version != req.reset_version:
        raise HTTPException(status_code=409, detail="This assessment was reset. Reload it before continuing.")

    existing_row = None
    try:
        existing_res = (
            db.table("assessment_drafts")
            .select("assessment_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
        if existing_res.data and existing_res.data[0].get("reset_version") == current_reset_version:
            existing_row = existing_res.data[0]
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {"status": "local_only", "server_drafts_available": False}
        raise HTTPException(status_code=400, detail=f"Could not read assessment draft: {exc}") from exc

    existing_state = existing_row.get("state") if isinstance(existing_row, dict) else None
    existing_rev = int((existing_state or {}).get("teacher_revision") or 0)
    incoming_rev = int((req.state or {}).get("teacher_revision") or 0)
    if existing_row and existing_rev > incoming_rev:
        conflict_timer = compute_assessment_timer(task, existing_state)
        conflict_draft = (
            sanitize_draft_for_student_test(existing_row)
            if task.get("type") == "test"
            else existing_row
        )
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Your teacher updated this assessment.",
                "code": "teacher_updated",
                "draft": conflict_draft,
                "teacher_revision": existing_rev,
                "timer": conflict_timer,
            },
        )

    merged_state = _merge_locked_draft_state(
        existing_state,
        req.state,
        lock_questions=(task.get("type") == "test"),
    )
    if len(json.dumps(merged_state, separators=(",", ":"))) > 2_000_000:
        raise HTTPException(status_code=413, detail="Draft state exceeds maximum allowed size.")
    updated_at = datetime.now(timezone.utc).isoformat()
    merged_state["draftUpdatedAt"] = updated_at
    payload = {
        "assessment_id": assessment_id,
        "student_id": user.id,
        "reset_version": req.reset_version,
        "state": merged_state,
        "updated_at": updated_at,
    }
    try:
        db.table("assessment_drafts").upsert(payload, on_conflict="assessment_id,student_id").execute()
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {"status": "local_only", "server_drafts_available": False}
        raise HTTPException(status_code=400, detail=f"Could not save assessment draft: {exc}") from exc
    return {
        "status": "saved",
        "updated_at": updated_at,
        "teacher_revision": merged_state["teacher_revision"],
        "timer": compute_assessment_timer(task, merged_state),
        "server_drafts_available": True,
    }


def _get_question_block_config(task: Dict[str, Any], state: Dict[str, Any], q_idx: int) -> Dict[str, Any]:
    config = task.get("config") if isinstance(task.get("config"), dict) else {}
    blocks = config.get("blocks") if isinstance(config.get("blocks"), list) else []
    q_queue = state.get("questionQueue") if isinstance(state.get("questionQueue"), list) else []
    if q_idx < len(q_queue) and isinstance(q_queue[q_idx], dict):
        b_idx = q_queue[q_idx].get("blockIndex")
        if isinstance(b_idx, int) and 0 <= b_idx < len(blocks) and isinstance(blocks[b_idx], dict):
            return blocks[b_idx]
    if blocks:
        cursor = 0
        for block in blocks:
            if not isinstance(block, dict):
                continue
            try:
                cnt = max(1, min(50, int(block.get("count", 1))))
            except (TypeError, ValueError):
                cnt = 1
            if cursor <= q_idx < cursor + cnt:
                return block
            cursor += cnt
    questions = config.get("questions") if isinstance(config.get("questions"), list) else []
    if 0 <= q_idx < len(questions) and isinstance(questions[q_idx], dict):
        return questions[q_idx]
    return {}


@app.post("/api/student/assessments/{assessment_id}/grade")
async def grade_student_assessment_question(
    assessment_id: str,
    req: AssessmentGradeRequest,
    authorization: Optional[str] = Header(None),
    launch_token: Optional[str] = Header(None, alias="X-Exam-Launch-Token"),
):
    """Grades a student's Assessment submission on the server against the locked problem without exposing answer keys."""
    db, user = verify_student_session(authorization)
    task = _verify_student_draft_access(db, user, assessment_id)
    _verify_test_launch_token(db, user, task, assessment_id, launch_token)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    if current_reset_version != req.reset_version:
        raise HTTPException(status_code=409, detail="This assessment was reset. Reload it before continuing.")

    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(status_code=503, detail="Server assessment grading requires assessment_drafts.") from exc
        raise HTTPException(status_code=400, detail=f"Could not read assessment draft: {exc}") from exc

    if not res.data or res.data[0].get("reset_version") != current_reset_version:
        raise HTTPException(status_code=404, detail="Locked assessment questions not found. Reload the assessment.")

    state = deepcopy(res.data[0].get("state") or {})
    timer_info = compute_assessment_timer(task, state)
    if timer_info and timer_info.get("hard_expired"):
        raise HTTPException(status_code=403, detail="Time limit expired. Your assessment is being submitted.")
    locked = _extract_locked_problems(state)
    q_key = str(req.question_index)
    q_idx = req.question_index - 1
    locked_entry = locked.get(q_key)
    problem = locked_entry.get("problem") if isinstance(locked_entry, dict) else None
    if not isinstance(problem, dict):
        raise HTTPException(status_code=404, detail=f"Question {req.question_index} is not locked on the server.")

    block_cfg = _get_question_block_config(task, state, q_idx)
    overrides = state.get("teacher_question_overrides") if isinstance(state.get("teacher_question_overrides"), dict) else {}
    q_override = overrides.get(q_key) if isinstance(overrides.get(q_key), dict) else {}
    extra_attempts = max(0, int(q_override.get("extra_attempts") or 0))
    allow_reveal = bool(block_cfg.get("test_reveal_after_exhausted"))

    server_grades = state.get("_server_grades")
    if not isinstance(server_grades, dict):
        server_grades = {}
        state["_server_grades"] = server_grades
    q_grade = server_grades.get(q_key)
    if not isinstance(q_grade, dict):
        q_grade = {"steps": {}}
        server_grades[q_key] = q_grade

    def _persist_grade() -> None:
        updated_at = datetime.now(timezone.utc).isoformat()
        state["draftUpdatedAt"] = updated_at
        db.table("assessment_drafts").update({
            "state": state,
            "updated_at": updated_at,
        }).eq("assessment_id", assessment_id).eq("student_id", user.id).execute()

    if req.mode == "single":
        val = evaluate_student_numeric_input(req.user_answer)
        if val is None:
            raise HTTPException(status_code=422, detail="Enter a valid number or arithmetic expression.")
        expected_answers = problem.get("expected_answers")
        if not isinstance(expected_answers, list):
            raw_exp = problem.get("expected", problem.get("answer"))
            expected_answers = raw_exp if isinstance(raw_exp, list) else ([raw_exp] if raw_exp is not None else [])
        tol = float(problem.get("tolerance") if problem.get("tolerance") is not None else 0.005)
        is_correct = verify_normal_answer(val, expected_answers, tol)
        q_grade["completed"] = True
        q_grade["correct"] = bool(is_correct)
        q_grade["score"] = 1.0 if is_correct else 0.0
        _persist_grade()
        return {"correct": bool(is_correct), "score": q_grade["score"]}

    if req.mode == "full_frq":
        frq_retry_mode = str(block_cfg.get("frq_retry_mode") or req.retry_mode or "revision")
        max_frq_attempts = (1 if frq_retry_mode == "one_shot" else 2) + extra_attempts
        prev_attempts = int(q_grade.get("frq_attempts") or 0)
        attempt_num = prev_attempts + 1
        eval_payload = {
            "topic": (problem.get("data") or {}).get("topic"),
            "problem": problem,
            "attempt": attempt_num,
            "retry_mode": frq_retry_mode,
            "reading_difficulty": req.reading_difficulty or block_cfg.get("reading_difficulty") or "standard",
            "response_text": str(req.student_text or ""),
            "state_text": str(req.student_text or ""),
            "plan_text": str(req.student_text or ""),
            "do_text": str(req.student_text or ""),
            "conclude_text": str(req.student_text or ""),
        }
        result = evaluate_full_frq(eval_payload)
        sections = result.get("sections") or {}
        earned = (
            sum(
                1.0 if item.get("score_code") == "E" else (0.5 if item.get("score_code") == "P" else 0.0)
                for item in sections.values()
                if isinstance(item, dict)
            ) / 4.0
            if sections else 0.0
        )
        finished = frq_retry_mode == "one_shot" or bool(result.get("passed")) or attempt_num >= max_frq_attempts
        q_grade["frq_attempts"] = attempt_num
        q_grade["completed"] = finished
        q_grade["correct"] = bool(result.get("passed"))
        q_grade["score"] = earned
        _persist_grade()
        response_out = dict(result)
        if not finished:
            response_out["exemplar"] = {}
            response_out["model_conclusion"] = ""
        response_out["score"] = earned
        response_out["attempts_used"] = attempt_num
        response_out["max_attempts"] = max_frq_attempts
        return response_out

    steps = problem.get("steps")
    if not isinstance(steps, list) or not steps:
        raise HTTPException(status_code=400, detail="Locked question does not have graded steps.")
    step_grades = q_grade.get("steps")
    if not isinstance(step_grades, dict):
        step_grades = {}
        q_grade["steps"] = step_grades

    def _compute_steps_question_score() -> tuple[bool, float]:
        all_done = True
        earned_steps = 0.0
        for s_i in range(len(steps)):
            sg = step_grades.get(str(s_i))
            if not isinstance(sg, dict) or not sg.get("resolved"):
                all_done = False
                continue
            if "frq_score" in sg and sg["frq_score"] is not None:
                earned_steps += float(sg["frq_score"])
            elif sg.get("earned_credit"):
                earned_steps += 1.0
        return all_done, (earned_steps / len(steps) if steps else 0.0)

    if req.mode == "frq_conclusion":
        if req.step_index is None or not (0 <= req.step_index < len(steps)):
            raise HTTPException(status_code=400, detail="Invalid step_index.")
        meta = problem.get("metadata") if isinstance(problem.get("metadata"), dict) else {}
        param_desc = str(meta.get("parameter_description") or "")
        ignored = {
            "the", "true", "population", "proportion", "proportions", "mean", "difference",
            "between", "of", "and", "for", "in", "who", "paired", "after", "before", "group",
        }
        keywords = [
            w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9'-]*", param_desc)
            if len(w) > 2 and w.lower() not in ignored
        ]
        if not keywords or not meta.get("alternative"):
            raise HTTPException(status_code=422, detail="Question is missing context for FRQ conclusion evaluation.")
        c_req = ConclusionEvaluationRequest(
            student_text=str(req.student_text or ""),
            student_p_val=req.student_p_val,
            p_val=float(meta["expected_pval"]),
            alpha=float(meta["expected_alpha"]),
            decision=str(meta["expected_decision"]),
            direction=str(meta["alternative"]),
            context_keywords=keywords,
            alternative_statement=str(meta.get("alternative_statement") or ""),
        )
        eval_res = await evaluate_conclusion(c_req)
        s_key = str(req.step_index)
        prev = step_grades.get(s_key) if isinstance(step_grades.get(s_key), dict) else {}
        max_att = 2 + extra_attempts
        used = int(prev.get("attempts_used") or 0) + (0 if req.regrade else 1)
        passed = bool(eval_res.get("passed"))
        resolved = passed or used >= max_att
        frq_score = 1.0 if eval_res.get("score_code") == "E" else (0.5 if eval_res.get("score_code") == "P" else 0.0)
        step_grades[s_key] = {
            "attempts_used": used,
            "max_attempts": max_att,
            "resolved": resolved,
            "earned_credit": passed,
            "frq_score": frq_score,
            "score_code": eval_res.get("score_code"),
        }
        all_done, q_score = _compute_steps_question_score()
        q_grade["completed"] = all_done
        q_grade["score"] = q_score
        q_grade["correct"] = all_done and all(
            bool((step_grades.get(str(i)) or {}).get("earned_credit")) for i in range(len(steps))
        )
        _persist_grade()
        return {
            "score_code": eval_res.get("score_code"),
            "passed": passed,
            "feedback": eval_res.get("feedback", ""),
            "model_conclusion": "",
            "attempts_used": used,
            "max_attempts": max_att,
            "resolved": resolved,
            "earned_credit": passed,
        }

    if req.mode == "step":
        if req.step_index is None or not (0 <= req.step_index < len(steps)):
            raise HTTPException(status_code=400, detail="Invalid step_index.")
        step = steps[req.step_index]
        s_key = str(req.step_index)
        prev = step_grades.get(s_key) if isinstance(step_grades.get(s_key), dict) else {}
        max_att = max(
            int(prev.get("max_attempts") or 0),
            get_allowed_step_attempts(problem, step, block_cfg, extra_attempts),
        )
        if prev.get("resolved"):
            return {
                "correct": bool(prev.get("earned_credit")),
                "attempts_used": int(prev.get("attempts_used") or 0),
                "max_attempts": max_att,
                "exhausted": not bool(prev.get("earned_credit")),
                "resolved": True,
                "earned_credit": bool(prev.get("earned_credit")),
                "reveal_expected": None,
            }
        step_correct, expected_text = grade_step_answers(
            problem, step, list(req.answers or []), is_whole_question=False
        )
        used = int(prev.get("attempts_used") or 0) + 1
        exhausted = (not step_correct) and used >= max_att
        resolved = step_correct or exhausted
        step_grades[s_key] = {
            "attempts_used": used,
            "max_attempts": max_att,
            "resolved": resolved,
            "earned_credit": step_correct,
        }
        all_done, q_score = _compute_steps_question_score()
        q_grade["completed"] = all_done
        q_grade["score"] = q_score
        q_grade["correct"] = all_done and all(
            bool((step_grades.get(str(i)) or {}).get("earned_credit")) for i in range(len(steps))
        )
        _persist_grade()
        return {
            "correct": step_correct,
            "attempts_used": used,
            "max_attempts": max_att,
            "exhausted": exhausted,
            "resolved": resolved,
            "earned_credit": step_correct,
            "reveal_expected": expected_text if (exhausted and allow_reveal) else None,
            "all_resolved": all_done,
            "question_score": q_score,
        }

    # mode == "whole_question"
    incoming_map = req.step_answers if isinstance(req.step_answers, dict) else {}
    steps_out: List[Dict[str, Any]] = []
    for s_idx, step in enumerate(steps):
        s_key = str(s_idx)
        prev = step_grades.get(s_key) if isinstance(step_grades.get(s_key), dict) else {}
        max_att = max(
            int(prev.get("max_attempts") or 0),
            get_allowed_step_attempts(problem, step, block_cfg, extra_attempts),
        )
        if prev.get("resolved"):
            steps_out.append({
                "step_index": s_idx,
                "already_resolved": True,
                "correct": bool(prev.get("earned_credit")),
                "attempts_used": int(prev.get("attempts_used") or 0),
                "max_attempts": max_att,
                "exhausted": not bool(prev.get("earned_credit")),
                "resolved": True,
                "earned_credit": bool(prev.get("earned_credit")),
                "reveal_expected": None,
            })
            continue
        if s_key not in incoming_map:
            # FRQ conclusion step graded via mode="frq_conclusion" right before whole_question submit
            steps_out.append({
                "step_index": s_idx,
                "already_resolved": bool(prev.get("resolved")),
                "correct": bool(prev.get("earned_credit")),
                "attempts_used": int(prev.get("attempts_used") or 0),
                "max_attempts": max_att,
                "exhausted": bool(prev.get("resolved") and not prev.get("earned_credit")),
                "resolved": bool(prev.get("resolved")),
                "earned_credit": bool(prev.get("earned_credit")),
                "reveal_expected": None,
            })
            continue
        step_correct, expected_text = grade_step_answers(
            problem, step, list(incoming_map.get(s_key) or []), is_whole_question=True
        )
        used = int(prev.get("attempts_used") or 0) + 1
        exhausted = (not step_correct) and used >= max_att
        resolved = step_correct or exhausted
        step_grades[s_key] = {
            "attempts_used": used,
            "max_attempts": max_att,
            "resolved": resolved,
            "earned_credit": step_correct,
        }
        steps_out.append({
            "step_index": s_idx,
            "already_resolved": False,
            "correct": step_correct,
            "attempts_used": used,
            "max_attempts": max_att,
            "exhausted": exhausted,
            "resolved": resolved,
            "earned_credit": step_correct,
            "reveal_expected": expected_text if (exhausted and allow_reveal) else None,
        })

    all_done, q_score = _compute_steps_question_score()
    q_grade["completed"] = all_done
    q_grade["score"] = q_score
    q_grade["correct"] = all_done and all(
        bool((step_grades.get(str(i)) or {}).get("earned_credit")) for i in range(len(steps))
    )
    _persist_grade()
    return {
        "steps": steps_out,
        "all_resolved": all_done,
        "question_score": q_score,
        "correct": q_grade["correct"],
    }


@app.delete("/api/student/assessments/{assessment_id}/draft")
async def delete_student_assessment_draft(assessment_id: str, authorization: Optional[str] = Header(None)):
    db, user = verify_student_session(authorization)
    try:
        sub_res = (
            db.table("assessment_submissions")
            .select("id")
            .eq("assessment_id", assessment_id)
            .eq("student_id", user.id)
            .execute()
        )
    except Exception:
        sub_res = None
    if not getattr(sub_res, "data", None):
        raise HTTPException(
            status_code=403,
            detail="Active assessment drafts cannot be cleared before submission. Contact your teacher to reset a question.",
        )
    try:
        db.table("assessment_drafts").delete().eq("assessment_id", assessment_id).eq("student_id", user.id).execute()
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {"status": "local_only", "server_drafts_available": False}
        raise HTTPException(status_code=400, detail=f"Could not delete assessment draft: {exc}") from exc
    return {"status": "deleted", "server_drafts_available": True}


def _verify_teacher_assessment_access(db: Client, teacher_id: str, assessment_id: str) -> Dict[str, Any]:
    assess_res = (
        db.table("assessments")
        .select("id, class_id, title, type, config, is_active")
        .eq("id", assessment_id)
        .execute()
    )
    if not assess_res.data:
        raise HTTPException(status_code=404, detail="Assessment not found")
    task = assess_res.data[0]
    verify_teacher_class_access(db, task["class_id"], teacher_id)
    return task


@app.get("/api/teacher/assessments/{assessment_id}/in-progress")
async def get_teacher_assessment_in_progress(assessment_id: str, authorization: Optional[str] = Header(None)):
    """Returns in-progress student drafts and per-question statuses for live teacher intervention."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    default_notation = _get_class_default_notation(db, task.get("class_id"))

    time_limit_minutes = (task.get("config") or {}).get("time_limit_minutes") if task.get("type") == "test" else None

    try:
        draft_res = (
            db.table("assessment_drafts")
            .select("assessment_id, student_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .order("updated_at", desc=True)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {
                "drafts": [],
                "assessment_title": task.get("title") or "",
                "task_type": task.get("type") or "assignment",
                "time_limit_minutes": time_limit_minutes,
                "server_drafts_available": False,
            }
        raise HTTPException(status_code=400, detail=f"Could not load in-progress assessments: {exc}") from exc

    rows = [r for r in (draft_res.data or []) if r.get("reset_version") == current_reset_version]
    if not rows:
        return {
            "drafts": [],
            "assessment_title": task.get("title") or "",
            "task_type": task.get("type") or "assignment",
            "time_limit_minutes": time_limit_minutes,
            "server_drafts_available": True,
        }

    student_ids = [r["student_id"] for r in rows]
    prof_res = db.table("profiles").select("id, full_name, email").in_("id", student_ids).execute()
    profile_names = {
        p["id"]: p.get("full_name") or p.get("email") or "Student"
        for p in (prof_res.data or [])
    }

    drafts_out = []
    for row in rows:
        state = row.get("state") if isinstance(row.get("state"), dict) else {}
        questions = _summarize_draft_questions(assessment_id, task, state, default_notation)
        completed_count = sum(1 for q in questions if q["completed"])
        try:
            current_idx = int(state.get("currentIndex") or 1)
        except (TypeError, ValueError):
            current_idx = 1
        if questions:
            current_idx = max(1, min(len(questions), current_idx))
        progress = compute_draft_live_progress(task, state)
        drafts_out.append({
            "student_id": row["student_id"],
            "student_name": profile_names.get(row["student_id"], "Unknown Student"),
            "updated_at": row.get("updated_at"),
            "teacher_revision": int(state.get("teacher_revision") or 0),
            "task_type": task.get("type") or "assignment",
            "current_index": current_idx,
            "total_questions": len(questions),
            "completed_count": completed_count,
            "live_score": progress["live_score"],
            "completed_blocks": progress["completed_blocks"],
            "total_blocks": progress["total_blocks"],
            "block_summaries": progress["block_summaries"],
            "timer": compute_assessment_timer(task, state),
            "questions": questions,
        })
    return {
        "drafts": drafts_out,
        "assessment_title": task.get("title") or "",
        "task_type": task.get("type") or "assignment",
        "time_limit_minutes": time_limit_minutes,
        "server_drafts_available": True,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/reset-question")
async def teacher_reset_student_question(
    assessment_id: str,
    student_id: str,
    req: TeacherQuestionResetRequest,
    authorization: Optional[str] = Header(None),
):
    """Resets a single question for an in-progress student and locks a fresh replacement problem."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    default_notation = _get_class_default_notation(db, task.get("class_id"))

    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, student_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", student_id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(status_code=503, detail="Server assessment drafts are not enabled yet.") from exc
        raise HTTPException(status_code=400, detail=f"Could not read student draft: {exc}") from exc

    if not res.data or res.data[0].get("reset_version") != current_reset_version:
        raise HTTPException(status_code=404, detail="No active in-progress assessment found for this student.")

    state = deepcopy(res.data[0].get("state") or {})
    specs = _extract_assessment_question_specs(assessment_id, task, default_notation)
    q_idx = req.question_index - 1
    q_queue = state.get("questionQueue") if isinstance(state.get("questionQueue"), list) else []
    q_states = state.get("questionsState") if isinstance(state.get("questionsState"), list) else []
    if task.get("type") != "test" and q_queue:
        total_q = max(len(q_queue), len(q_states))
    else:
        total_q = max(len(specs), len(q_queue), len(q_states))
    if q_idx < 0 or q_idx >= total_q:
        raise HTTPException(status_code=400, detail=f"Question {req.question_index} is out of range.")

    spec = specs[q_idx] if q_idx < len(specs) else {}
    queued = q_queue[q_idx] if q_idx < len(q_queue) and isinstance(q_queue[q_idx], dict) else {}
    topic = queued.get("topic") or spec.get("topic")
    if not topic:
        raise HTTPException(status_code=400, detail="Could not determine topic for this question.")
    diff = queued.get("reading_difficulty") or spec.get("reading_difficulty") or "standard"
    notation = spec.get("notation") or default_notation

    prev_problem = (q_states[q_idx] or {}).get("problem") if q_idx < len(q_states) and isinstance(q_states[q_idx], dict) else None
    prev_prompt = prev_problem.get("prompt") if isinstance(prev_problem, dict) else None
    new_problem = _generate_problem_for_topic(topic, diff, notation)
    for _ in range(3):
        if not prev_prompt or new_problem.get("prompt") != prev_prompt:
            break
        new_problem = _generate_problem_for_topic(topic, diff, notation)

    if queued:
        problem_context = {
            "taskId": str(assessment_id),
            "questionIndex": req.question_index,
            "topic": topic,
            "blockId": str(queued["blockId"]) if queued.get("blockId") else None,
            "blockIndex": queued.get("blockIndex") if isinstance(queued.get("blockIndex"), int) else None,
        }
    else:
        problem_context = spec.get("problemContext") or {
            "taskId": str(assessment_id),
            "questionIndex": req.question_index,
            "topic": topic,
            "blockId": None,
            "blockIndex": None,
        }

    while len(q_states) <= q_idx:
        q_states.append(None)
    q_states[q_idx] = {
        "problem": deepcopy(new_problem),
        "problemContext": deepcopy(problem_context),
        "attempted": False,
        "completed": False,
        "correct": None,
        "score": None,
        "answer": "",
        "answerDisabled": False,
        "stageInputs": [],
        "stepAttemptStates": [],
        "stageStates": [],
        "feedbackHtml": "",
        "feedbackClass": "banner",
        "feedbackDisplay": "none",
        "solutionHtml": "",
        "solutionDisplay": "none",
    }
    state["questionsState"] = q_states

    locked = _extract_locked_problems(state)
    locked[str(req.question_index)] = {
        "problem": deepcopy(new_problem),
        "problemContext": deepcopy(problem_context),
    }
    state["locked_problems"] = locked

    state["responses"] = [
        r for r in (state.get("responses") or [])
        if isinstance(r, dict) and r.get("questionIndex") != req.question_index
    ]
    if isinstance(state.get("_server_grades"), dict):
        state["_server_grades"].pop(str(req.question_index), None)
    _recalculate_draft_totals(state)

    overrides = state.get("teacher_question_overrides")
    if not isinstance(overrides, dict):
        overrides = {}
    q_override = dict(overrides.get(str(req.question_index)) or {})
    q_override["reset_count"] = int(q_override.get("reset_count") or 0) + 1
    q_override["extra_attempts"] = 0
    q_override["last_action"] = "reset_question"
    q_override["updated_at"] = datetime.now(timezone.utc).isoformat()
    overrides[str(req.question_index)] = q_override
    state["teacher_question_overrides"] = overrides
    state["teacher_revision"] = int(state.get("teacher_revision") or 0) + 1
    updated_at = datetime.now(timezone.utc).isoformat()
    state["draftUpdatedAt"] = updated_at

    db.table("assessment_drafts").update({
        "state": state,
        "updated_at": updated_at,
    }).eq("assessment_id", assessment_id).eq("student_id", student_id).execute()

    questions = _summarize_draft_questions(assessment_id, task, state, default_notation)
    return {
        "status": "reset",
        "question_index": req.question_index,
        "teacher_revision": state["teacher_revision"],
        "question": questions[q_idx] if q_idx < len(questions) else None,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/extra-attempt")
async def teacher_grant_extra_attempt(
    assessment_id: str,
    student_id: str,
    req: TeacherExtraAttemptRequest,
    authorization: Optional[str] = Header(None),
):
    """Grants extra attempt(s) on a specific question without changing the locked problem or losing earned credit."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    default_notation = _get_class_default_notation(db, task.get("class_id"))

    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, student_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", student_id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(status_code=503, detail="Server assessment drafts are not enabled yet.") from exc
        raise HTTPException(status_code=400, detail=f"Could not read student draft: {exc}") from exc

    if not res.data or res.data[0].get("reset_version") != current_reset_version:
        raise HTTPException(status_code=404, detail="No active in-progress assessment found for this student.")

    state = deepcopy(res.data[0].get("state") or {})
    specs = _extract_assessment_question_specs(assessment_id, task, default_notation)
    q_idx = req.question_index - 1
    q_queue = state.get("questionQueue") if isinstance(state.get("questionQueue"), list) else []
    q_states = state.get("questionsState") if isinstance(state.get("questionsState"), list) else []
    if task.get("type") != "test" and q_queue:
        total_q = max(len(q_queue), len(q_states))
    else:
        total_q = max(len(specs), len(q_queue), len(q_states))
    if q_idx < 0 or q_idx >= total_q:
        raise HTTPException(status_code=400, detail=f"Question {req.question_index} is out of range.")

    overrides = state.get("teacher_question_overrides")
    if not isinstance(overrides, dict):
        overrides = {}
    q_override = dict(overrides.get(str(req.question_index)) or {})
    q_override["extra_attempts"] = int(q_override.get("extra_attempts") or 0) + req.extra_attempts
    q_override["last_action"] = "extra_attempt"
    q_override["updated_at"] = datetime.now(timezone.utc).isoformat()
    overrides[str(req.question_index)] = q_override
    state["teacher_question_overrides"] = overrides

    server_grades = state.get("_server_grades")
    if isinstance(server_grades, dict) and isinstance(server_grades.get(str(req.question_index)), dict):
        sg_q = server_grades[str(req.question_index)]
        sg_q["completed"] = False
        sg_steps = sg_q.get("steps")
        if isinstance(sg_steps, dict):
            for sg_step in sg_steps.values():
                if not isinstance(sg_step, dict) or sg_step.get("earned_credit"):
                    continue
                used = int(sg_step.get("attempts_used") or 0)
                cur_max = max(int(sg_step.get("max_attempts") or 1), used)
                sg_step["max_attempts"] = cur_max + req.extra_attempts
                sg_step["resolved"] = False

    if q_idx < len(q_states) and isinstance(q_states[q_idx], dict):
        q_state = q_states[q_idx]
        step_states = q_state.get("stepAttemptStates")
        stage_states = q_state.get("stageStates")
        unlocked_any = False

        if isinstance(step_states, list) and step_states:
            for s_idx, step_state in enumerate(step_states):
                if not isinstance(step_state, dict):
                    continue
                if step_state.get("earnedCredit"):
                    continue
                used = int(step_state.get("attemptsUsed") or 0)
                cur_max = max(int(step_state.get("maxAttempts") or 1), used)
                new_max = cur_max + req.extra_attempts
                step_state["maxAttempts"] = new_max
                step_state["resolved"] = False
                unlocked_any = True
                if isinstance(stage_states, list) and s_idx < len(stage_states) and isinstance(stage_states[s_idx], dict):
                    st = stage_states[s_idx]
                    st["disabled"] = False
                    if isinstance(st.get("disabledStates"), list):
                        st["disabledStates"] = [False] * len(st["disabledStates"])
                    st["buttonDisabled"] = False
                    st["className"] = "stage-box active"
                    st["revealDisplay"] = "none"
                    st["revealText"] = ""
                    remaining = max(1, new_max - used)
                    st["attemptWarning"] = f"Teacher granted +{req.extra_attempts} extra attempt ({remaining} remaining)."
                    st["attemptWarningDisplay"] = "block"
                    if "No attempts remaining" in str(st.get("status") or ""):
                        st["status"] = '<span style="color: #d97706;">Extra attempt granted</span>'
        else:
            q_state["answerDisabled"] = False
            unlocked_any = True

        if unlocked_any or q_state.get("completed"):
            q_state["completed"] = False
            q_state["feedbackHtml"] = f"Your teacher granted +{req.extra_attempts} extra attempt on this question."
            q_state["feedbackClass"] = "banner"
            q_state["feedbackDisplay"] = "block"
            q_state["solutionDisplay"] = "none"
            state["responses"] = [
                r for r in (state.get("responses") or [])
                if isinstance(r, dict) and r.get("questionIndex") != req.question_index
            ]
            _recalculate_draft_totals(state)

    state["teacher_revision"] = int(state.get("teacher_revision") or 0) + 1
    updated_at = datetime.now(timezone.utc).isoformat()
    state["draftUpdatedAt"] = updated_at

    db.table("assessment_drafts").update({
        "state": state,
        "updated_at": updated_at,
    }).eq("assessment_id", assessment_id).eq("student_id", student_id).execute()

    questions = _summarize_draft_questions(assessment_id, task, state, default_notation)
    return {
        "status": "granted",
        "question_index": req.question_index,
        "extra_attempts": q_override["extra_attempts"],
        "teacher_revision": state["teacher_revision"],
        "question": questions[q_idx] if q_idx < len(questions) else None,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/extra-time")
async def teacher_grant_extra_time(
    assessment_id: str,
    student_id: str,
    req: TeacherExtraTimeRequest,
    authorization: Optional[str] = Header(None),
):
    """Grants additional minutes to a specific in-progress student on a timed Assessment (e.g., IEP/504 accommodations)."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    if task.get("type") != "test" or not (task.get("config") or {}).get("time_limit_minutes"):
        raise HTTPException(status_code=400, detail="This assessment does not have a time limit configured.")
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")

    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, student_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", student_id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(status_code=503, detail="Server assessment drafts are not enabled yet.") from exc
        raise HTTPException(status_code=400, detail=f"Could not read student draft: {exc}") from exc

    if not res.data or res.data[0].get("reset_version") != current_reset_version:
        raise HTTPException(status_code=404, detail="No active in-progress assessment found for this student.")

    state = deepcopy(res.data[0].get("state") or {})
    state["_extra_time_minutes"] = max(0, int(state.get("_extra_time_minutes") or 0)) + req.minutes
    state["teacher_revision"] = int(state.get("teacher_revision") or 0) + 1
    updated_at = datetime.now(timezone.utc).isoformat()
    state["draftUpdatedAt"] = updated_at

    db.table("assessment_drafts").update({
        "state": state,
        "updated_at": updated_at,
    }).eq("assessment_id", assessment_id).eq("student_id", student_id).execute()

    return {
        "status": "granted",
        "added_minutes": req.minutes,
        "extra_time_minutes": state["_extra_time_minutes"],
        "teacher_revision": state["teacher_revision"],
        "timer": compute_assessment_timer(task, state),
    }


@app.get("/api/teacher/assessments/{assessment_id}/students/{student_id}/questions/{question_index}")
async def get_teacher_student_question_preview(
    assessment_id: str,
    student_id: str,
    question_index: int,
    authorization: Optional[str] = Header(None),
):
    """Returns the exact locked problem prompt, table/visuals, and student's current answers for a question."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    current_reset_version = (task.get("config") or {}).get("_submission_reset_version")
    default_notation = _get_class_default_notation(db, task.get("class_id"))

    try:
        res = (
            db.table("assessment_drafts")
            .select("assessment_id, student_id, reset_version, state, updated_at")
            .eq("assessment_id", assessment_id)
            .eq("student_id", student_id)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(status_code=503, detail="Server assessment drafts are not enabled yet.") from exc
        raise HTTPException(status_code=400, detail=f"Could not read student draft: {exc}") from exc

    if not res.data or res.data[0].get("reset_version") != current_reset_version:
        raise HTTPException(status_code=404, detail="No active in-progress assessment found for this student.")

    state = res.data[0].get("state") if isinstance(res.data[0].get("state"), dict) else {}
    specs = _extract_assessment_question_specs(assessment_id, task, default_notation)
    q_queue = state.get("questionQueue") if isinstance(state.get("questionQueue"), list) else []
    q_states = state.get("questionsState") if isinstance(state.get("questionsState"), list) else []
    locked = _extract_locked_problems(state)
    if task.get("type") != "test" and q_queue:
        total_q = max(len(q_queue), len(q_states))
    else:
        total_q = max(len(specs), len(q_queue), len(q_states))
    q_idx = question_index - 1
    if q_idx < 0 or q_idx >= total_q:
        raise HTTPException(status_code=400, detail=f"Question {question_index} is out of range.")

    key = str(question_index)
    spec = specs[q_idx] if q_idx < len(specs) else {}
    queued = q_queue[q_idx] if q_idx < len(q_queue) and isinstance(q_queue[q_idx], dict) else {}
    q_state = q_states[q_idx] if q_idx < len(q_states) and isinstance(q_states[q_idx], dict) else {}
    problem = q_state.get("problem") or (locked.get(key) or {}).get("problem")
    if not isinstance(problem, dict):
        raise HTTPException(status_code=404, detail=f"Question {question_index} has not been generated yet.")

    overrides = state.get("teacher_question_overrides") if isinstance(state.get("teacher_question_overrides"), dict) else {}
    override = overrides.get(key) if isinstance(overrides.get(key), dict) else {}

    step_states = q_state.get("stepAttemptStates") if isinstance(q_state.get("stepAttemptStates"), list) else []
    stage_states = q_state.get("stageStates") if isinstance(q_state.get("stageStates"), list) else []
    steps_out = []
    for s_idx, step_def in enumerate(problem.get("steps") or []):
        if not isinstance(step_def, dict):
            continue
        s_state = step_states[s_idx] if s_idx < len(step_states) and isinstance(step_states[s_idx], dict) else {}
        st_dom = stage_states[s_idx] if s_idx < len(stage_states) and isinstance(stage_states[s_idx], dict) else {}
        raw_vals = st_dom.get("values")
        if isinstance(raw_vals, list):
            student_values = [str(v) for v in raw_vals]
        elif st_dom.get("value") not in (None, ""):
            student_values = [str(st_dom.get("value"))]
        else:
            student_values = []
        steps_out.append({
            "step_num": step_def.get("step_num") or (s_idx + 1),
            "label": step_def.get("label") or f"Step {s_idx + 1}",
            "attempts_used": int(s_state.get("attemptsUsed") or 0),
            "max_attempts": int(s_state.get("maxAttempts") or 0),
            "earned_credit": bool(s_state.get("earnedCredit")),
            "resolved": bool(s_state.get("resolved")),
            "student_values": student_values,
            "expected": _extract_step_expected_display(step_def),
        })

    try:
        current_idx = int(state.get("currentIndex") or 1)
    except (TypeError, ValueError):
        current_idx = 1

    raw_expected_answer = problem.get("expected")
    if raw_expected_answer is None:
        raw_expected_answer = problem.get("answer")
    if isinstance(raw_expected_answer, list) and raw_expected_answer:
        expected_answer = str(raw_expected_answer[0])
    elif raw_expected_answer not in (None, ""):
        expected_answer = str(raw_expected_answer)
    else:
        expected_answer = ""

    return {
        "q_num": question_index,
        "is_current": question_index == current_idx,
        "task_type": task.get("type") or "assignment",
        "topic": queued.get("topic") or spec.get("topic") or "",
        "title": problem.get("title") or spec.get("title") or f"Question {question_index}",
        "prompt": problem.get("prompt") or "",
        "table_data": problem.get("table_data"),
        "solution": problem.get("solution") or "",
        "expected_answer": expected_answer,
        "completed": bool(q_state.get("completed")),
        "attempted": bool(q_state.get("attempted")),
        "score": q_state.get("score"),
        "answer": q_state.get("answer") or "",
        "extra_attempts": int(override.get("extra_attempts") or 0),
        "reset_count": int(override.get("reset_count") or 0),
        "steps": steps_out,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/reopen")
async def teacher_reopen_student_assessment(
    assessment_id: str,
    student_id: str,
    authorization: Optional[str] = Header(None),
):
    """Deletes a single student's submission (and any stale draft) so that student can retake the assessment."""
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    _verify_teacher_assessment_access(db, access["user"].id, assessment_id)

    sub_res = (
        db.table("assessment_submissions")
        .select("id, student_id")
        .eq("assessment_id", assessment_id)
        .eq("student_id", student_id)
        .execute()
    )
    if not sub_res.data:
        raise HTTPException(status_code=404, detail="No submission found for this student on this assessment.")

    del_res = (
        db.table("assessment_submissions")
        .delete()
        .eq("assessment_id", assessment_id)
        .eq("student_id", student_id)
        .execute()
    )
    if not getattr(del_res, "data", None):
        raise HTTPException(
            status_code=403,
            detail="Could not reopen submission. Apply the teacher reopen submission migration (20261211010000_teacher_reopen_submission.sql) in Supabase.",
        )

    try:
        db.table("assessment_drafts").delete().eq("assessment_id", assessment_id).eq("student_id", student_id).execute()
    except Exception as exc:
        if not _is_missing_draft_table_error(exc):
            logger.warning("Could not clear draft while reopening submission: %s", exc)

    return {
        "status": "reopened",
        "assessment_id": assessment_id,
        "student_id": student_id,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/reset")
async def teacher_reset_student_assessment_attempt(
    assessment_id: str,
    student_id: str,
    authorization: Optional[str] = Header(None),
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    if task.get("type") != "test":
        raise HTTPException(status_code=400, detail="Student attempt reset is available for tests only.")
    try:
        result = db.rpc("reset_student_assessment_attempt", {
            "p_assessment_id": assessment_id,
            "p_student_id": student_id,
        }).execute()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not reset student attempt: {exc}") from exc
    return result.data if isinstance(result.data, dict) else {
        "status": "reset",
        "assessment_id": assessment_id,
        "student_id": student_id,
    }


@app.post("/api/teacher/assessments/{assessment_id}/students/{student_id}/regenerate-unanswered")
async def teacher_regenerate_student_unanswered_questions(
    assessment_id: str,
    student_id: str,
    authorization: Optional[str] = Header(None),
):
    access = verify_teacher_access(authorization)
    db = get_scoped_supabase(authorization)
    task = _verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    if task.get("type") != "test":
        raise HTTPException(status_code=400, detail="Question regeneration is available for tests only.")
    try:
        result = db.rpc("regenerate_student_unanswered_questions", {
            "p_assessment_id": assessment_id,
            "p_student_id": student_id,
        }).execute()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not regenerate unanswered questions: {exc}") from exc
    try:
        draft_res = db.table("assessment_drafts").select("state").eq("assessment_id", assessment_id).eq("student_id", student_id).execute()
        if draft_res.data:
            state = deepcopy(draft_res.data[0].get("state") or {})
            state["regen_nonce"] = int(state.get("regen_nonce") or 0) + 1
            db.table("assessment_drafts").update({"state": state}).eq("assessment_id", assessment_id).eq("student_id", student_id).execute()
    except Exception as exc:
        if not _is_missing_draft_table_error(exc):
            logger.warning("Could not mark unanswered question regeneration in draft: %s", exc)
    return result.data if isinstance(result.data, dict) else {
        "status": "regenerated",
        "assessment_id": assessment_id,
        "student_id": student_id,
    }

def correction_step_topic(topic: str, step: Any) -> Optional[str]:
    if topic in SINGLE_STEP_TOPICS:
        return topic
    labels = TARGETED_STEP_LABELS.get(topic)
    if not labels:
        return None
    if isinstance(step, dict):
        index = step.get("step_index", step.get("step_num"))
        label = step.get("step_topic", step.get("step_label", step.get("label", "")))
    else:
        index, label = None, step
    if isinstance(index, int) and not isinstance(index, bool) and 1 <= index <= len(labels):
        return f"step__{topic}__{index}"
    if isinstance(label, str):
        prefix = f"step__{topic}__"
        if label.startswith(prefix) and label[len(prefix):].isdigit():
            index = int(label[len(prefix):])
            if 1 <= index <= len(labels):
                return f"{prefix}{index}"
        normalized = re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()
        matches = [
            i for i, candidate in enumerate(labels, 1)
            if re.sub(r"[^a-z0-9]+", " ", candidate.lower()).strip() in normalized
        ]
        if len(matches) == 1:
            return f"step__{topic}__{matches[0]}"
    return None


@app.post("/api/student/tasks/{assessment_id}/unlock")
async def unlock_student_test(
    assessment_id: str, req: TestUnlockRequest, authorization: Optional[str] = Header(None)
):
    db, user = verify_student_session(authorization)
    if req.student_id is not None and req.student_id != user.id:
        raise HTTPException(status_code=403, detail="Student ID mismatch")
    assessment = (
        db.table("assessments")
        .select("id, class_id, config, is_active, type")
        .eq("id", assessment_id)
        .execute()
    )
    task = assessment.data[0] if assessment.data else None
    if not task or not task.get("is_active"):
        raise HTTPException(status_code=404, detail="Assessment not found or inactive")
    _verify_test_submission_lock(db, user, task, assessment_id)
    result = db.rpc("unlock_test_access", {
        "p_assessment_id": assessment_id,
        "p_access_code": req.access_code.strip().upper(),
    }).execute()
    payload = result.data
    if isinstance(payload, dict):
        status = payload.get("status")
        launch_token = payload.get("launch_token")
    else:
        status = payload
        launch_token = None
    if status == "already_submitted":
        raise HTTPException(status_code=403, detail="This test has already been submitted and is locked.")
    if status == "incorrect":
        raise HTTPException(status_code=403, detail="Incorrect test access code. Check with your teacher.")
    if status == "rate_limited":
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in five minutes.")
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Assessment not found or not assigned to this student.")
    if status != "unlocked":
        raise HTTPException(status_code=500, detail="Could not verify the test access code.")
    out = {"unlocked": True}
    if launch_token:
        out["launch_token"] = launch_token
    return out


@app.get("/api/student/frq-reviews")
async def get_student_frq_reviews(authorization: Optional[str] = Header(None)):
    _, user = verify_student_session(authorization)
    rows = (
        get_service_supabase()
        .table("feedback_reports")
        .select("id, updated_at, resolved_at, status, topic_id, context, teacher_note")
        .eq("user_id", user.id)
        .in_("status", ["reviewed", "teacher_resolved", "resolved"])
        .order("updated_at", desc=True)
        .limit(100)
        .execute()
        .data or []
    )
    reviews = []
    for row in rows:
        context = row.get("context") or {}
        frq_review = context.get("frq_review") if isinstance(context, dict) else None
        if not isinstance(frq_review, dict):
            continue
        teacher_response = frq_review.get("teacher_response") or row.get("teacher_note")
        if not teacher_response:
            continue
        reviews.append({
            "id": row["id"],
            "topic": frq_review.get("topic") or row.get("topic_id") or "",
            "title": frq_review.get("title") or "",
            "question": frq_review.get("question") or "",
            "response": frq_review.get("response") or "",
            "sections": frq_review.get("sections") or {},
            "score_code": frq_review.get("score_code") or "",
            "score_override": frq_review.get("score_override"),
            "teacher_response": teacher_response,
            "reviewed_at": (
                frq_review.get("reviewed_at")
                or row.get("resolved_at")
                or row.get("updated_at")
            ),
            "status": row.get("status") or "",
        })
    return {"reviews": reviews}


@app.get("/api/student/tasks/{student_id}")
async def get_student_tasks(student_id: str, authorization: Optional[str] = Header(None)):
    """Fetches all active assignments, tests, and corrections for classes the student is enrolled in."""
    try:
        db, user = verify_student_session(authorization)
        if student_id != user.id:
            raise HTTPException(status_code=403, detail="Student ID mismatch")
        return _get_student_tasks(db, student_id)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in get_student_tasks: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e)) from e


def _get_student_tasks(db: Client, student_id: str):
    enroll_res = db.table("enrollments").select("class_id").eq("student_id", student_id).execute()
    class_ids = list({row["class_id"] for row in (enroll_res.data or []) if row.get("class_id")})
    if not class_ids:
        return []

    cls_res = db.table("classes").select("*").in_("id", class_ids).execute()
    class_rows = cls_res.data or []
    archived_class_ids = {course["id"] for course in class_rows if _is_class_archived(course)}
    class_map = {course["id"]: course for course in class_rows}

    # 2. Get active assessments for these classes (excluding archived courses)
    assess_res = db.rpc("student_assessment_list", {}).execute()
    assessments = [a for a in (assess_res.data or []) if a.get("class_id") not in archived_class_ids]
    if not assessments:
        return []

    assessment_ids = list({
        identifier
        for a in assessments
        for identifier in (a["id"], a.get("parent_assessment_id") if a.get("type") == "test_correction" else None)
        if identifier
    })

    # 3. Get existing student submission statuses and active drafts
    sub_res = db.table("assessment_submissions").select("*").eq("student_id", student_id).in_("assessment_id", assessment_ids).execute()
    submission_map = {s["assessment_id"]: s for s in (sub_res.data or [])}

    draft_map: Dict[str, Dict[str, Any]] = {}
    try:
        draft_res = (
            db.table("assessment_drafts")
            .select("assessment_id, reset_version, state, updated_at")
            .eq("student_id", student_id)
            .in_("assessment_id", assessment_ids)
            .execute()
        )
        for d in (draft_res.data or []):
            if d.get("assessment_id"):
                draft_map[d["assessment_id"]] = d
    except Exception:
        draft_map = {}

    # 4. Assemble student task view
    task_list = []
    for a in assessments:
        sub = submission_map.get(a["id"])
        student_config = dict(a.get("config") or {})
        student_config.pop("access_code", None)
        status = (sub.get("status") or "not_started") if sub else "not_started"
        score = sub.get("score") if sub else None
        in_progress = False
        completed_blocks = None
        total_blocks = None

        draft = draft_map.get(a["id"])
        expected_reset = (a.get("config") or {}).get("_submission_reset_version")
        if (
            draft is not None
            and draft.get("reset_version") == expected_reset
            and status not in ("submitted", "completed")
        ):
            status = "in_progress"
            in_progress = True
            if a.get("type") != "test":
                progress = compute_draft_live_progress(a, draft.get("state"))
                score = progress["live_score"]
                completed_blocks = progress["completed_blocks"]
                total_blocks = progress["total_blocks"]

        task = {
            "assessment_id": a["id"],
            "title": a["title"],
            "type": a["type"],
            "class_id": a["class_id"],
            "class_name": class_map.get(a["class_id"], {}).get("name") or "Class",
            "default_notation": class_map.get(a["class_id"], {}).get("default_notation"),
            "tool_policy": class_map.get(a["class_id"], {}).get("tool_policy"),
            "due_date": a.get("due_date"),
            "config": student_config,
            "requires_access_code": a["requires_access_code"],
            "access_unlocked": a["access_unlocked"],
            "already_submitted": bool(a.get("already_submitted")),
            "parent_assessment_id": a.get("parent_assessment_id"),
            "status": status,
            "score": score,
            "in_progress": in_progress,
            "completed_blocks": completed_blocks,
            "total_blocks": total_blocks,
        }
        parent_id = a.get("parent_assessment_id")
        if a["type"] == "test_correction" and parent_id:
            parent_sub = submission_map.get(parent_id)
            if parent_sub is not None and parent_sub.get("status") not in ("submitted", "completed"):
                parent_sub = None
            task["parent_submission_missing"] = parent_sub is None
            task["awaiting_parent_submission"] = parent_sub is None
            task["missed_questions"] = []
            task["perfect_on_parent"] = False
            if parent_sub is not None:
                details = parent_sub.get("details") or {}
                breakdown = details.get("question_breakdown") if isinstance(details, dict) else None
                if not isinstance(breakdown, list):
                    breakdown = parent_sub.get("responses")
                if isinstance(breakdown, list) and SUPABASE_URL and os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
                    service_db = get_service_supabase()
                    reports = (
                        service_db.table("feedback_reports").select("context, class_id, teacher_id")
                        .eq("user_id", student_id).eq("class_id", a["class_id"])
                        .eq("status", "reviewed").order("updated_at").execute().data or []
                    )
                    teacher_id = class_map.get(a["class_id"], {}).get("teacher_id")
                    updated = False
                    for report in reports:
                        if report.get("teacher_id") != teacher_id:
                            continue
                        context = resolve_frq_review_context(
                            service_db, {**report, "user_id": student_id}, report.get("context")
                        )
                        updated = apply_frq_review_override(
                            breakdown, context, parent_id
                        ) or updated
                    if updated:
                        if not isinstance(details, dict):
                            details = {}
                        if not isinstance(details.get("question_breakdown"), list):
                            details["question_breakdown"] = breakdown
                        saved = (
                            service_db.table("assessment_submissions").update({"details": details})
                            .eq("assessment_id", parent_id).eq("student_id", student_id)
                            .in_("status", ["submitted", "completed"]).execute()
                        )
                        if not saved.data:
                            raise HTTPException(status_code=409, detail="Could not sync FRQ review with the parent submission")
                if (not isinstance(breakdown, list) or not breakdown) and parent_sub.get("score") != 100:
                    task["correction_error"] = "The original submission has no question breakdown. Contact your teacher."
                else:
                    missed = []
                    config = a.get("config") or {}
                    scope = config.get("corrections_scope", "missed_steps")
                    responses = parent_sub.get("responses")
                    responses_by_number = {
                        item["questionIndex"]: item for item in responses
                        if isinstance(item, dict) and isinstance(item.get("questionIndex"), int)
                    } if isinstance(responses, list) else {}
                    if scope not in ("missed_steps", "full_questions"):
                        task["correction_error"] = "This correction has an invalid scope. Contact your teacher."
                    for response in breakdown or []:
                        if not isinstance(response, dict):
                            task["correction_error"] = "The original submission has an invalid question breakdown. Contact your teacher."
                            break
                        question = response.get("breakdown") if isinstance(response.get("breakdown"), dict) else response
                        earned, maximum = question.get("points_earned"), question.get("max_points")
                        correct = False if response.get("correct") is False else question.get("correct", response.get("correct"))
                        original_response = responses_by_number.get(question.get("q_num"), {})
                        if correct is None and isinstance(original_response.get("correct"), bool):
                            correct = original_response["correct"]
                        override = question.get("teacher_override_score")
                        if question.get("teacher_override_full_credit") is True or (
                            isinstance(override, (int, float)) and not isinstance(override, bool)
                            and isinstance(maximum, (int, float)) and not isinstance(maximum, bool)
                            and override >= maximum
                        ):
                            continue
                        if question.get("correction_eligible") is False:
                            continue
                        missed_steps = question.get("exhausted_incorrect_steps", question.get("missed_steps", []))
                        if not isinstance(missed_steps, list):
                            task["correction_error"] = "The original submission has an invalid step breakdown. Contact your teacher."
                            break
                        final_correct = question.get("final_correct")
                        if isinstance(final_correct, bool):
                            is_missed = not final_correct or (scope == "missed_steps" and bool(missed_steps))
                        elif isinstance(earned, (int, float)) and isinstance(maximum, (int, float)):
                            is_missed = earned == 0 or correct is False or (
                                correct is not True and (earned < maximum or bool(missed_steps))
                            )
                        elif isinstance(correct, bool):
                            is_missed = correct is False or bool(missed_steps)
                        else:
                            task["correction_error"] = "The original submission has an incomplete question breakdown. Contact your teacher."
                            break
                        if is_missed:
                            if not isinstance(question.get("topic"), str) or not question["topic"]:
                                task["correction_error"] = "A missed question has no topic. Contact your teacher."
                                break
                            topic = question["topic"]
                            blocks = config.get("blocks") or []
                            source_block_id = question.get("block_id") or response.get("blockId")
                            block = next((
                                b for b in blocks
                                if isinstance(b, dict) and source_block_id
                                and b.get("source_block_id") == source_block_id
                            ), None)
                            if block is None:
                                block = next((b for b in blocks if isinstance(b, dict) and b.get("topic") == topic), {})
                            passes = block.get("required_passes", block.get("required_clean_passes",
                                config.get("mastery_required_passes", (task["tool_policy"] or {}).get("mastery_required_passes", 2))))
                            if not isinstance(passes, int) or isinstance(passes, bool) or not 1 <= passes <= 5:
                                task["correction_error"] = "This correction has an invalid mastery requirement. Contact your teacher."
                                break
                            base = {
                                "mode": "mastery", "required_passes": passes,
                                "recovery_mode": "second_chance", "allow_hints": True,
                                "source_q": question.get("q_num", response.get("questionIndex")),
                                "allow_frq_conclusion": bool(block.get("allow_frq_conclusion")),
                            }
                            for setting in ("notation_style", "max_step_attempts", "reading_difficulty", "guidance_mode"):
                                if setting in block:
                                    base[setting] = block[setting]
                            if scope == "missed_steps" and missed_steps:
                                for step in missed_steps:
                                    label = step.get("step_label", step.get("label", "Missed step")) if isinstance(step, dict) else str(step)
                                    step_topic = correction_step_topic(topic, step)
                                    missed.append({
                                        **base, "topic": step_topic or topic,
                                        "step_label": label,
                                        "fallback_guided": step_topic is None,
                                    })
                            else:
                                missed.append({
                                    **base, "topic": topic,
                                    "fallback_guided": scope == "missed_steps" and topic not in SINGLE_STEP_TOPICS,
                                })
                    if "correction_error" not in task:
                        task["missed_questions"] = missed
                        task["perfect_on_parent"] = not missed
                        if task["perfect_on_parent"] and sub is None:
                            exempt = db.rpc("auto_exempt_correction", {
                                "p_assessment_id": a["id"], "p_student_id": student_id,
                            }).execute()
                            if exempt.data is not True:
                                raise HTTPException(status_code=409, detail="Could not confirm correction exemption")
                            synced = db.table("assessment_submissions").select("status, score").eq(
                                "assessment_id", a["id"]
                            ).eq("student_id", student_id).execute()
                            if not synced.data:
                                raise HTTPException(status_code=500, detail="Correction exemption was not saved")
                            task["status"] = synced.data[0]["status"]
                            task["score"] = synced.data[0].get("score")
        task_list.append(task)

    return task_list
