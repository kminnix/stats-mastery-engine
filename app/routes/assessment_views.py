"""Routes for teacher results release, student exam review, and printable worksheets/keys."""

from __future__ import annotations

from copy import deepcopy
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.engine.assessment_views import (
    build_printable_assessment_payload,
    build_student_submission_review,
    is_results_released,
    normalize_results_release_mode,
)
from app.engine.seeded_rng import derive_seed

router = APIRouter()


class ResultsReleaseUpdateRequest(BaseModel):
    results_release_mode: Literal["hidden", "full_review"]


@router.get("/teacher/assessments/{assessment_id}/print", response_class=HTMLResponse)
async def serve_teacher_assessment_print(request: Request, assessment_id: str):
    """Dedicated print-ready worksheet / paper exam and teacher answer key page."""
    import main

    return main.templates.TemplateResponse(
        request=request,
        name="teacher_print.html",
        context={
            "assessment_id": assessment_id,
            "supabase_url": main.SUPABASE_URL,
            "supabase_key": main.SUPABASE_ANON_KEY,
            "v": main.STATIC_VERSION,
            "static_version": main.STATIC_VERSION,
        },
    )


@router.patch("/api/teacher/assessments/{assessment_id}/results-release")
def update_assessment_results_release(
    assessment_id: str,
    req: ResultsReleaseUpdateRequest,
    authorization: Optional[str] = Header(None),
):
    """Toggle whether submitted students can review graded questions, steps, and worked solutions."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    task = main._verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    if task.get("type") != "test":
        raise HTTPException(
            status_code=400,
            detail="Results release controls apply to Assessments only.",
        )

    config = deepcopy(task.get("config") or {})
    mode = normalize_results_release_mode(req.results_release_mode)
    config["results_release_mode"] = mode

    res = (
        db.table("assessments")
        .update({"config": config})
        .eq("id", assessment_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Assessment could not be updated.")

    return {
        "assessment_id": assessment_id,
        "results_release_mode": mode,
        "status": "updated",
    }


@router.get("/api/student/assessments/{assessment_id}/review")
def get_student_assessment_review(
    assessment_id: str,
    authorization: Optional[str] = Header(None),
):
    """Return a read-only post-submission review when the teacher has released results."""
    import main

    db, user = main.verify_student_session(authorization)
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
    if cls_res.data and main._is_class_archived(cls_res.data[0]):
        raise HTTPException(status_code=403, detail="This class is archived.")

    sub_res = (
        db.table("assessment_submissions")
        .select("id, assessment_id, student_id, status, score, responses, details, submitted_at")
        .eq("assessment_id", assessment_id)
        .eq("student_id", user.id)
        .execute()
    )
    if not sub_res.data:
        raise HTTPException(status_code=404, detail="No submission found for this assessment.")
    submission = sub_res.data[0]
    if submission.get("status") not in ("submitted", "completed"):
        raise HTTPException(status_code=403, detail="Submit the assessment before reviewing results.")

    if not is_results_released(task, submission.get("status"), already_submitted=True):
        raise HTTPException(status_code=403, detail="Your teacher has not released results for review yet.")

    return build_student_submission_review(task, submission)


@router.get("/api/teacher/assessments/{assessment_id}/printable")
def get_teacher_assessment_printable(
    assessment_id: str,
    version_seed: Optional[int] = Query(default=None, ge=1, le=2_147_483_647),
    authorization: Optional[str] = Header(None),
):
    """Generate a printable worksheet / paper exam and matching teacher answer key."""
    import main

    access = main.verify_teacher_access(authorization)
    db = access.get("db") or main.get_scoped_supabase(authorization)
    task = main._verify_teacher_assessment_access(db, access["user"].id, assessment_id)
    default_notation = main._get_class_default_notation(db, task.get("class_id"))
    seed = int(version_seed) if version_seed is not None else derive_seed(7919, str(assessment_id), "print_form_a")

    return build_printable_assessment_payload(
        assessment_id=assessment_id,
        task=task,
        default_notation=default_notation,
        version_seed=seed,
        extract_specs_fn=main._extract_assessment_question_specs,
        generate_topic_fn=lambda topic, diff, notation: main._generate_problem_for_topic(
            topic, diff, notation, db=db, expected_teacher_id=access["user"].id
        ),
        extract_step_expected_fn=main._extract_step_expected_display,
        extract_expected_fn=main._extract_problem_expected_answer,
        extract_solution_fn=main._extract_problem_solution_html,
    )
