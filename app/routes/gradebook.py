"""Teacher gradebook aggregation, CSV export, and Canvas gradebook matching routes."""

import csv
from decimal import Decimal, InvalidOperation
import io
import math
import re
import sys
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from supabase import Client

from app.engine.assignment_progress import compute_draft_live_progress

router = APIRouter()


def _main():
    return sys.modules["main"]


class CanvasGradebookRequest(BaseModel):
    canvas_csv: str = Field(min_length=1, max_length=5_000_000)
    student_matches: Dict[str, int] = Field(default_factory=dict)
    assignment_matches: Dict[str, int] = Field(default_factory=dict)



def _gradebook_data(db: Client, class_id: str) -> Dict[str, Any]:
    enroll_res = (
        db.table("enrollments").select("student_id, profiles(id, full_name, email)")
        .eq("class_id", class_id).execute()
    )
    raw_roster = enroll_res.data or []
    roster_by_student: Dict[Any, Dict[str, Any]] = {}
    for enrollment in raw_roster:
        sid = enrollment.get("student_id")
        if not sid:
            continue
        profile = enrollment.get("profiles") or {}
        if sid not in roster_by_student:
            roster_by_student[sid] = {"student_id": sid, "profiles": profile}
        elif not (roster_by_student[sid].get("profiles") or {}).get("full_name") and profile.get("full_name"):
            roster_by_student[sid]["profiles"] = profile
    roster = list(roster_by_student.values())
    student_ids = [enrollment["student_id"] for enrollment in roster]
    assess_res = (
        db.table("assessments")
        .select("id, title, type, created_at, parent_assessment_id, config")
        .eq("class_id", class_id)
        .eq("is_active", True)
        .order("created_at")
        .execute()
    )
    assessments = assess_res.data or []
    assess_by_id = {a["id"]: a for a in assessments}
    for assessment in assessments:
        policy = _main()._correction_policy(assessment.get("config") or {})[0] if assessment.get("type") == "test_correction" else "separate"
        assessment["counts_towards_average"] = policy == "separate"
    students = []
    for enrollment in roster:
        profile = enrollment.get("profiles") or {}
        students.append({
            "id": enrollment["student_id"],
            "name": profile.get("full_name") or profile.get("email") or "Student",
            "email": profile.get("email") or "",
        })
    students.sort(key=lambda student: student["name"].lower())
    assessment_ids = [assessment["id"] for assessment in assessments]
    grades: Dict[str, Dict[str, Dict[str, Any]]] = {}
    if student_ids and assessment_ids:
        sub_res = (
            db.table("assessment_submissions")
            .select("assessment_id, student_id, score, status, auto_exempt:details->>auto_exempt")
            .in_("assessment_id", assessment_ids)
            .in_("student_id", student_ids)
            .execute()
        )
        for submission in sub_res.data or []:
            status = submission.get("status", "submitted")
            score = submission.get("score") if status in ("completed", "submitted") else None
            if score is not None:
                try:
                    score = float(score)
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=500, detail="A gradebook score is invalid.") from exc
                if not math.isfinite(score) or not 0 <= score <= 100:
                    raise HTTPException(status_code=500, detail="A gradebook score is outside 0–100.")
            raw_auto_exempt = submission.get("auto_exempt")
            is_auto_exempt = (
                raw_auto_exempt is True
                or str(raw_auto_exempt).lower() == "true"
                or (isinstance(submission.get("details"), dict) and submission["details"].get("auto_exempt") is True)
            )
            grades.setdefault(submission["student_id"], {})[submission["assessment_id"]] = {
                "score": score,
                "status": status,
                "in_progress": False,
                "auto_exempt": is_auto_exempt,
            }

        # Merge live in-progress drafts so teachers see real-time assignment scores & test status
        try:
            draft_res = (
                db.table("assessment_drafts")
                .select("assessment_id, student_id, reset_version, state, updated_at")
                .in_("assessment_id", assessment_ids)
                .in_("student_id", student_ids)
                .execute()
            )
            draft_rows = draft_res.data or []
        except Exception:
            draft_rows = []

        for draft in draft_rows:
            a_id = draft.get("assessment_id")
            s_id = draft.get("student_id")
            assessment = assess_by_id.get(a_id)
            if not assessment or not s_id:
                continue
            expected_reset = (assessment.get("config") or {}).get("_submission_reset_version")
            if draft.get("reset_version") != expected_reset:
                continue
            existing = grades.get(s_id, {}).get(a_id)
            if existing and existing.get("status") in ("completed", "submitted") and existing.get("score") is not None:
                existing["has_draft"] = True
                continue
            state = draft.get("state") if isinstance(draft.get("state"), dict) else {}
            if assessment.get("type") == "test":
                grades.setdefault(s_id, {})[a_id] = {
                    "score": None,
                    "status": "in_progress",
                    "in_progress": True,
                    "auto_exempt": False,
                    "updated_at": draft.get("updated_at"),
                }
            else:
                progress = compute_draft_live_progress(assessment, state)
                grades.setdefault(s_id, {})[a_id] = {
                    "score": float(progress["live_score"]),
                    "status": "in_progress",
                    "in_progress": True,
                    "auto_exempt": False,
                    "completed_blocks": progress["completed_blocks"],
                    "total_blocks": progress["total_blocks"],
                    "updated_at": draft.get("updated_at"),
                }

    active_ids = set(assessment_ids)
    for student_grades in grades.values():
        original_scores = {key: value["score"] for key, value in student_grades.items()}
        for assessment in assessments:
            if assessment.get("type") != "test_correction":
                continue
            policy, recovery = _main()._correction_policy(assessment.get("config") or {})
            parent_id = assessment.get("parent_assessment_id")
            parent_score = original_scores.get(parent_id)
            correction_score = original_scores.get(assessment["id"])
            if policy == "separate" or parent_id not in active_ids or parent_score is None or correction_score is None:
                continue
            candidate = correction_score if policy == "overwrite" else float(
                Decimal(str(parent_score)) + Decimal(str(recovery)) / 100
                * (100 - Decimal(str(parent_score))) * Decimal(str(correction_score)) / 100
            )
            parent = student_grades[parent_id]
            if candidate > parent["score"]:
                parent["original_score"] = parent_score
                parent["score"] = candidate
    visible_assessments = [
        {key: value for key, value in assessment.items() if key not in ("config", "parent_assessment_id")}
        for assessment in assessments
    ]
    return {"students": students, "assessments": visible_assessments, "grades": grades}


@router.get("/api/teacher/gradebook/{class_id}")
def get_class_gradebook(class_id: str, authorization: Optional[str] = Header(None)):
    """Fetches all enrolled students, section assessments, and effective scores."""
    access = _main().verify_teacher_access(authorization)
    db = access.get("db") or _main().get_scoped_supabase(authorization)
    _main().verify_teacher_class_access(db, class_id, access["user"].id)
    return _gradebook_data(db, class_id)

@router.get("/api/teacher/gradebook/{class_id}/export-csv")
def export_gradebook_csv(class_id: str, authorization: Optional[str] = Header(None)):
    """Exports enrolled students' active assessment scores as a CSV gradebook."""
    access = _main().verify_teacher_access(authorization)
    db = access.get("db") or _main().get_scoped_supabase(authorization)
    _main().verify_teacher_class_access(db, class_id, access["user"].id)

    data = _gradebook_data(db, class_id)
    assessments, grades = data["assessments"], data["grades"]

    def generate_csv_rows():
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            ["Student Name", "Email"]
            + [assessment.get("title") or "Untitled Assessment" for assessment in assessments]
            + ["Class Average"]
        )
        yield output.getvalue()

        for student in data["students"]:
            scores = grades.get(student["id"], {})
            valid_scores = []
            row_scores = []
            for assessment in assessments:
                score = scores.get(assessment["id"], {}).get("score")
                if score is not None:
                    row_scores.append(score)
                    if assessment["counts_towards_average"]:
                        valid_scores.append(score)
                    continue
                row_scores.append(None)

            class_average = (
                sum(valid_scores) / len(valid_scores)
                if valid_scores
                else None
            )
            output.seek(0)
            output.truncate(0)
            writer.writerow(
                [
                    student["name"],
                    student["email"],
                    *[
                        f"{_format_grade(score)}%" if score is not None else "--"
                        for score in row_scores
                    ],
                    f"{class_average:.2f}%" if class_average is not None else "--"
                ]
            )
            yield output.getvalue()

    return StreamingResponse(
        generate_csv_rows(),
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                'attachment; filename="gradebook_'
                + "".join(character for character in class_id if character.isalnum() or character in "-_")
                + '.csv"'
            )
        }
    )


def _format_grade(score: float) -> str:
    return str(score).removesuffix(".0")


def _parse_canvas_template(text: str) -> Dict[str, Any]:
    try:
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True))
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="The Canvas CSV could not be parsed.") from exc
    if not rows:
        raise HTTPException(status_code=422, detail="The Canvas CSV is empty.")
    headers = [header.strip() for header in rows[0]]
    required = ("Student", "ID", "SIS Login ID", "Section")
    if any(headers.count(name) != 1 for name in required):
        raise HTTPException(status_code=422, detail="The Canvas CSV must contain Student, ID, SIS Login ID, and Section headers.")
    if any(len(row) != len(headers) for row in rows[1:] if row):
        raise HTTPException(status_code=422, detail="The Canvas CSV contains rows with inconsistent column counts.")
    student_col, id_col, login_col, section_col = (headers.index(name) for name in required)
    points_rows = [row for row in rows[1:] if row and row[student_col].strip() == "Points Possible"]
    if len(points_rows) != 1:
        raise HTTPException(status_code=422, detail="The Canvas CSV must have one Points Possible row.")
    points = points_rows[0]
    assignments = []
    for index, header in enumerate(headers):
        match = re.fullmatch(r"(.+?)\s+\((\d+)\)", header)
        if match:
            assignments.append({
                "index": index, "title": match.group(1).strip(),
                "header": header, "canvas_id": match.group(2), "points_possible": points[index].strip(),
            })
    students = []
    for index, row in enumerate(rows[1:], start=1):
        if not row or row[student_col].strip() == "Points Possible":
            continue
        canvas_id = row[id_col].strip()
        if not canvas_id.isdigit():
            raise HTTPException(status_code=422, detail="Every student row in the Canvas CSV needs a numeric Canvas ID.")
        students.append({
            "index": index, "name": row[student_col], "canvas_id": canvas_id,
            "sis_login_id": row[login_col], "section": row[section_col],
        })
    return {"rows": rows, "students": students, "assignments": assignments}


def _canvas_match_suggestions(items: List[Dict[str, Any]], candidates: List[Dict[str, Any]], item_key: str, candidate_key: str) -> Dict[str, int]:
    suggestions: Dict[str, int] = {}
    item_counts: Dict[str, int] = {}
    candidate_indices: Dict[str, List[int]] = {}
    for candidate in candidates:
        value = str(candidate.get(candidate_key) or "").strip().casefold()
        if value:
            candidate_indices.setdefault(value, []).append(candidate["index"])
    for item in items:
        value = str(item.get(item_key) or "").strip().casefold()
        if value:
            item_counts[value] = item_counts.get(value, 0) + 1
    for item in items:
        value = str(item.get(item_key) or "").strip().casefold()
        matches = candidate_indices.get(value, [])
        if value and item_counts[value] == 1 and len(matches) == 1:
            suggestions[str(item["id"])] = matches[0]
    return suggestions


@router.post("/api/teacher/gradebook/{class_id}/canvas-preview")
def preview_canvas_gradebook(class_id: str, req: CanvasGradebookRequest, authorization: Optional[str] = Header(None)):
    access = _main().verify_teacher_access(authorization)
    db = access.get("db") or _main().get_scoped_supabase(authorization)
    _main().verify_teacher_class_access(db, class_id, access["user"].id)
    gradebook = _gradebook_data(db, class_id)
    template = _parse_canvas_template(req.canvas_csv)
    return {
        "students": gradebook["students"],
        "assessments": [{"id": item["id"], "title": item.get("title") or "Untitled Assessment",
                         "counts_towards_average": item["counts_towards_average"]}
                        for item in gradebook["assessments"]],
        "canvas_students": template["students"],
        "canvas_assignments": template["assignments"],
        "student_suggestions": _canvas_match_suggestions(gradebook["students"], template["students"], "email", "sis_login_id"),
        "assignment_suggestions": _canvas_match_suggestions(gradebook["assessments"], template["assignments"], "title", "title"),
    }


@router.post("/api/teacher/gradebook/{class_id}/export-canvas")
def export_canvas_gradebook(class_id: str, req: CanvasGradebookRequest, authorization: Optional[str] = Header(None)):
    access = _main().verify_teacher_access(authorization)
    db = access.get("db") or _main().get_scoped_supabase(authorization)
    _main().verify_teacher_class_access(db, class_id, access["user"].id)
    gradebook = _gradebook_data(db, class_id)
    template = _parse_canvas_template(req.canvas_csv)
    students = {item["index"]: item for item in template["students"]}
    assignments = {item["index"]: item for item in template["assignments"]}

    def checked_matches(items: List[Dict[str, Any]], matches: Dict[str, int], available: Dict[int, Dict[str, Any]], label: str) -> List[Dict[str, Any]]:
        if set(matches) != {str(item["id"]) for item in items} or any(index not in available for index in matches.values()):
            raise HTTPException(status_code=422, detail=f"Match every {label} to an entry in the Canvas CSV.")
        selected = [available[matches[str(item["id"])]] for item in items]
        if len({item["canvas_id"] for item in selected}) != len(selected):
            raise HTTPException(status_code=422, detail=f"Each {label} must map to a different Canvas ID.")
        return selected

    matched_students = checked_matches(gradebook["students"], req.student_matches, students, "student")
    matched_assignments = checked_matches(gradebook["assessments"], req.assignment_matches, assignments, "assignment")
    for assignment in matched_assignments:
        try:
            points = Decimal(assignment["points_possible"])
        except InvalidOperation as exc:
            raise HTTPException(status_code=422, detail=f"Canvas assignment {assignment['header']} must have 100 points possible.") from exc
        if not points.is_finite() or points != 100:
            raise HTTPException(status_code=422, detail=f"Canvas assignment {assignment['header']} must have 100 points possible.")

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    template_rows = template["rows"]
    headers = [header.strip() for header in template_rows[0]]
    identity_columns = [headers.index(name) for name in ("Student", "ID", "SIS Login ID", "Section")]
    matched_columns = [item["index"] for item in matched_assignments]
    matched_column_set = set(matched_columns)
    selected_column_set = set(identity_columns) | matched_column_set
    extra_columns = [index for index in range(len(headers)) if index not in selected_column_set]
    selected_columns = identity_columns + matched_columns + extra_columns
    points_row = next(row for row in template_rows[1:] if row and row[identity_columns[0]].strip() == "Points Possible")
    writer.writerow([headers[index] for index in selected_columns])
    writer.writerow([100 if index in matched_column_set else points_row[index] for index in selected_columns])
    matched_student_indices = set()
    for student, canvas_student in zip(gradebook["students"], matched_students):
        matched_student_indices.add(canvas_student["index"])
        original_row = template_rows[canvas_student["index"]]
        scores = gradebook["grades"].get(student["id"], {})
        row = list(original_row)
        for assessment, canvas_assignment in zip(gradebook["assessments"], matched_assignments):
            score = scores.get(assessment["id"], {}).get("score")
            if score is not None:
                row[canvas_assignment["index"]] = _format_grade(score)
        writer.writerow([row[index] for index in selected_columns])
    for canvas_student in template["students"]:
        if canvas_student["index"] not in matched_student_indices:
            row = template_rows[canvas_student["index"]]
            writer.writerow([row[index] for index in selected_columns])
    filename = "".join(character for character in class_id if character.isalnum() or character in "-_")
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="canvas_gradebook_{filename}.csv"'},
    )
