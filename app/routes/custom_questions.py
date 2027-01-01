"""Routes for teacher-created custom questions CRUD, preview, and authorized student fetching."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.engine.assessment_grading import get_step_input_definitions
from app.engine.custom_questions import (
    compile_custom_question,
    extract_custom_question_id,
    normalize_custom_question_payload,
)
from app.engine.seeded_rng import (
    fresh_seed,
    normalize_seed,
    seeded_generation,
    seeded_problem_request,
)

router = APIRouter()


class CustomQuestionSaveRequest(BaseModel):
    title: str
    category: str = "Teacher Created"
    question_type: str
    definition: Dict[str, Any]


class CustomQuestionImportRequest(BaseModel):
    questions: List[CustomQuestionSaveRequest]


class CustomQuestionArchiveRequest(BaseModel):
    is_archived: bool


class CustomQuestionPreviewDraftRequest(BaseModel):
    title: str
    category: str = "Teacher Created"
    question_type: str
    definition: Dict[str, Any]
    problem_seed: Optional[int] = None
    number_seed: Optional[int] = None


def is_missing_custom_questions_table_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "custom_questions" in message and any(
        token in message
        for token in ("does not exist", "could not find the table", "pgrst205", "42p01", "relation")
    )


def fetch_custom_question_row(
    db: Any,
    question_id: str,
    *,
    expected_teacher_id: Optional[str] = None,
    use_service_role: bool = False,
) -> Dict[str, Any]:
    """Load a custom_questions row with optional owner verification."""
    import main

    target_db = db
    if use_service_role and main.SUPABASE_URL and os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        target_db = main.get_service_supabase()
    if target_db is None:
        raise HTTPException(status_code=503, detail="Database connection unavailable for custom questions.")
    try:
        res = target_db.table("custom_questions").select("*").eq("id", question_id).execute()
    except Exception as exc:
        if is_missing_custom_questions_table_error(exc):
            raise HTTPException(
                status_code=503,
                detail="Custom questions table is not installed yet. Apply the custom_questions Supabase migration.",
            ) from exc
        raise HTTPException(status_code=400, detail=f"Could not load custom question: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=404, detail="Custom question not found.")
    row = res.data[0]
    if expected_teacher_id is not None and str(row.get("teacher_id")) != str(expected_teacher_id):
        raise HTTPException(status_code=403, detail="You do not have access to this custom question.")
    return row


def _build_preview_response(
    problem: Dict[str, Any],
    topic: str,
    p_seed: int,
    n_seed: int,
) -> Dict[str, Any]:
    import main

    steps_preview: List[Dict[str, Any]] = []
    for s_idx, step_def in enumerate(problem.get("steps") or []):
        if not isinstance(step_def, dict):
            continue
        defs: List[Dict[str, Any]] = []
        try:
            defs = get_step_input_definitions(problem, step_def)
        except Exception:
            defs = []
        fields_summary: List[Dict[str, Any]] = []
        for field in defs:
            if not isinstance(field, dict):
                continue
            raw_options = field.get("options") if isinstance(field.get("options"), list) else []
            option_labels = [
                str(opt.get("label") or opt.get("value") or "")
                if isinstance(opt, dict)
                else str(opt)
                for opt in raw_options
            ]
            fields_summary.append({
                "id": str(field.get("id") or ""),
                "label": str(field.get("label") or field.get("title") or field.get("venn_region") or "").strip(),
                "placeholder": str(field.get("placeholder") or ""),
                "type": "select" if option_labels else str(field.get("type") or field.get("input_type") or "text"),
                "options": option_labels,
            })
        steps_preview.append({
            "step_num": step_def.get("step_num") or (s_idx + 1),
            "label": step_def.get("label") or f"Step {s_idx + 1}",
            "expected": main._extract_step_expected_display(step_def, problem),
            "fields": fields_summary,
        })

    return {
        "topic": topic,
        "title": problem.get("title") or topic,
        "reading_difficulty": "standard",
        "problem_mode": problem.get("problem_mode") or ("multi_stage" if problem.get("steps") else "single"),
        "prompt": problem.get("prompt") or "",
        "table_data": problem.get("table_data"),
        "venn_diagram": problem.get("venn_diagram"),
        "plot_data": problem.get("plot_data"),
        "input_label": problem.get("input_label") or "",
        "steps": steps_preview,
        "expected_answer": main._extract_problem_expected_answer(problem),
        "solution": main._extract_problem_solution_html(problem),
        "exemplar": problem.get("exemplar"),
        "problem": problem,
        "problem_seed": p_seed,
        "number_seed": n_seed,
    }


@router.get("/api/teacher/custom-questions")
def list_teacher_custom_questions(
    include_archived: bool = False,
    authorization: Optional[str] = Header(None),
):
    """List the signed-in teacher's custom questions."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    try:
        query = db.table("custom_questions").select("*").eq("teacher_id", access["user"].id)
        if not include_archived:
            query = query.eq("is_archived", False)
        res = query.order("updated_at", desc=True).execute()
        return {
            "questions": res.data or [],
            "custom_questions_available": True,
        }
    except Exception as exc:
        if is_missing_custom_questions_table_error(exc):
            return {
                "questions": [],
                "custom_questions_available": False,
            }
        raise HTTPException(status_code=400, detail=f"Could not load custom questions: {exc}") from exc


@router.post("/api/teacher/custom-questions/preview-draft")
def preview_custom_question_draft(
    req: CustomQuestionPreviewDraftRequest,
    authorization: Optional[str] = Header(None),
):
    """Validate and compile an unsaved custom question draft for live teacher preview."""
    import main

    main.verify_teacher_access(authorization)
    try:
        normalized = normalize_custom_question_payload(
            req.title, req.category, req.question_type, req.definition
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    p_seed = normalize_seed(req.problem_seed) or fresh_seed()
    n_seed = normalize_seed(req.number_seed) or p_seed
    with seeded_generation("same_prompt_same_numbers", prompt_seed=p_seed, number_seed=n_seed):
        problem = compile_custom_question({"id": "draft_preview", **normalized})
    return _build_preview_response(problem, problem["topic_id"], p_seed, n_seed)


@router.post("/api/teacher/custom-questions/import")
def import_custom_questions(
    req: CustomQuestionImportRequest,
    authorization: Optional[str] = Header(None),
):
    """Validate and batch-import up to 50 custom questions under the signed-in teacher."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    if not req.questions:
        raise HTTPException(status_code=422, detail="Import file contains no questions.")
    if len(req.questions) > 50:
        raise HTTPException(status_code=422, detail="You can import at most 50 questions at a time.")

    normalized_items: List[Dict[str, Any]] = []
    for idx, item in enumerate(req.questions):
        try:
            normalized_items.append(
                normalize_custom_question_payload(
                    item.title, item.category, item.question_type, item.definition
                )
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Question {idx + 1} ({item.title or 'Untitled'}): {exc}",
            ) from exc

    now_iso = datetime.now(timezone.utc).isoformat()
    created: List[Dict[str, Any]] = []
    for normalized in normalized_items:
        payload = {
            "teacher_id": access["user"].id,
            **normalized,
            "is_archived": False,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        try:
            res = db.table("custom_questions").insert(payload).execute()
        except Exception as exc:
            if is_missing_custom_questions_table_error(exc):
                raise HTTPException(
                    status_code=503,
                    detail="Custom questions table is not installed yet. Apply the custom_questions Supabase migration.",
                ) from exc
            raise HTTPException(status_code=400, detail=f"Could not import custom question: {exc}") from exc
        if res.data:
            created.append(res.data[0])
    return {"status": "imported", "imported_count": len(created), "questions": created}


@router.post("/api/teacher/custom-questions")
def create_custom_question(
    req: CustomQuestionSaveRequest,
    authorization: Optional[str] = Header(None),
):
    """Create a new teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    try:
        normalized = normalize_custom_question_payload(
            req.title, req.category, req.question_type, req.definition
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "teacher_id": access["user"].id,
        **normalized,
        "is_archived": False,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    try:
        res = db.table("custom_questions").insert(payload).execute()
    except Exception as exc:
        if is_missing_custom_questions_table_error(exc):
            raise HTTPException(
                status_code=503,
                detail="Custom questions table is not installed yet. Apply the custom_questions Supabase migration.",
            ) from exc
        raise HTTPException(status_code=400, detail=f"Could not save custom question: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=400, detail="Could not create custom question.")
    return {"status": "created", "question": res.data[0]}


@router.get("/api/teacher/custom-questions/{question_id}")
def get_custom_question(
    question_id: str,
    authorization: Optional[str] = Header(None),
):
    """Retrieve a single teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    row = fetch_custom_question_row(db, question_id, expected_teacher_id=access["user"].id)
    return {"question": row}


@router.put("/api/teacher/custom-questions/{question_id}")
def update_custom_question(
    question_id: str,
    req: CustomQuestionSaveRequest,
    authorization: Optional[str] = Header(None),
):
    """Update a teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    fetch_custom_question_row(db, question_id, expected_teacher_id=access["user"].id)
    try:
        normalized = normalize_custom_question_payload(
            req.title, req.category, req.question_type, req.definition
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    update_payload = {
        **normalized,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        res = (
            db.table("custom_questions")
            .update(update_payload)
            .eq("id", question_id)
            .eq("teacher_id", access["user"].id)
            .execute()
        )
    except Exception as exc:
        if is_missing_custom_questions_table_error(exc):
            raise HTTPException(
                status_code=503,
                detail="Custom questions table is not installed yet. Apply the custom_questions Supabase migration.",
            ) from exc
        raise HTTPException(status_code=400, detail=f"Could not update custom question: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=404, detail="Custom question not found.")
    return {"status": "updated", "question": res.data[0]}


@router.post("/api/teacher/custom-questions/{question_id}/duplicate")
def duplicate_custom_question(
    question_id: str,
    authorization: Optional[str] = Header(None),
):
    """Clone a teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    source = fetch_custom_question_row(db, question_id, expected_teacher_id=access["user"].id)
    now_iso = datetime.now(timezone.utc).isoformat()
    copy_title = f"{str(source.get('title') or 'Custom Question').strip()} (Copy)"[:180]
    payload = {
        "teacher_id": access["user"].id,
        "title": copy_title,
        "category": source.get("category") or "Teacher Created",
        "question_type": source.get("question_type"),
        "definition": source.get("definition") or {},
        "is_archived": False,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    try:
        res = db.table("custom_questions").insert(payload).execute()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not duplicate custom question: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=400, detail="Could not duplicate custom question.")
    return {"status": "duplicated", "question": res.data[0]}


@router.patch("/api/teacher/custom-questions/{question_id}/archive")
def archive_custom_question(
    question_id: str,
    req: CustomQuestionArchiveRequest,
    authorization: Optional[str] = Header(None),
):
    """Archive or restore a teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    fetch_custom_question_row(db, question_id, expected_teacher_id=access["user"].id)
    try:
        res = (
            db.table("custom_questions")
            .update({
                "is_archived": bool(req.is_archived),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            .eq("id", question_id)
            .eq("teacher_id", access["user"].id)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not update archive status: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=404, detail="Custom question not found.")
    return {"status": "updated", "question": res.data[0]}


@router.delete("/api/teacher/custom-questions/{question_id}")
def delete_custom_question(
    question_id: str,
    authorization: Optional[str] = Header(None),
):
    """Permanently delete a teacher-owned custom question."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    fetch_custom_question_row(db, question_id, expected_teacher_id=access["user"].id)
    try:
        res = (
            db.table("custom_questions")
            .delete()
            .eq("id", question_id)
            .eq("teacher_id", access["user"].id)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not delete custom question: {exc}") from exc
    if not res.data:
        raise HTTPException(status_code=404, detail="Custom question not found.")
    return {"status": "deleted"}


def _assessment_contains_topic(config: Any, topic: str) -> bool:
    if not isinstance(config, dict):
        return False
    for block in (config.get("blocks") or []):
        if isinstance(block, dict) and str(block.get("topic") or "") == topic:
            return True
    for question in (config.get("questions") or []):
        if isinstance(question, dict) and str(question.get("topic") or "") == topic:
            return True
    return False


@router.get("/api/problem/custom")
def get_custom_problem(
    topic: str,
    assessment_id: Optional[str] = None,
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
    authorization: Optional[str] = Header(None),
):
    """Compile and return a custom question for its owner teacher or an enrolled student assignment."""
    import main

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")

    question_id = extract_custom_question_id(topic)
    if not question_id:
        raise HTTPException(status_code=400, detail="Invalid custom question topic ID.")

    # Teachers may preview their own custom questions directly.
    teacher_access = None
    try:
        teacher_access = main.verify_teacher_access(authorization)
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        teacher_access = None

    if teacher_access is not None:
        db = teacher_access.get("db") or main.get_scoped_supabase(authorization)
        row = fetch_custom_question_row(
            db, question_id, expected_teacher_id=teacher_access["user"].id
        )
        with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
            return compile_custom_question(row)

    # Students may only fetch custom questions assigned in an active non-test task they are enrolled in.
    db, user = main.verify_student_session(authorization)
    if not assessment_id:
        raise HTTPException(status_code=403, detail="An assigned task is required to load custom questions.")

    assess_res = (
        db.table("assessments")
        .select("id, class_id, title, type, config, is_active")
        .eq("id", assessment_id)
        .execute()
    )
    if not assess_res.data or not assess_res.data[0].get("is_active"):
        raise HTTPException(status_code=404, detail="Assessment not found or inactive.")
    task = assess_res.data[0]

    enroll_res = (
        db.table("enrollments")
        .select("class_id")
        .eq("class_id", task["class_id"])
        .eq("student_id", user.id)
        .execute()
    )
    if not enroll_res.data:
        raise HTTPException(status_code=403, detail="You are not enrolled in this class.")

    cls_res = db.table("classes").select("*").eq("id", task["class_id"]).execute()
    class_row = cls_res.data[0] if cls_res.data else None
    if class_row and main._is_class_archived(class_row):
        raise HTTPException(status_code=403, detail="This class is archived.")

    if task.get("type") == "test":
        raise HTTPException(
            status_code=403,
            detail="Assessment questions must be loaded via locked exam session.",
        )

    if not _assessment_contains_topic(task.get("config"), topic):
        raise HTTPException(status_code=403, detail="This custom question is not part of the assigned task.")

    class_teacher_id = class_row.get("teacher_id") if isinstance(class_row, dict) else None
    row = fetch_custom_question_row(
        db,
        question_id,
        expected_teacher_id=class_teacher_id,
        use_service_role=True,
    )
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        problem = compile_custom_question(row)
    if problem.get("type") == "custom_frq":
        problem.pop("exemplar", None)
        problem.pop("solution", None)
    return problem
