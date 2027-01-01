"""Classroom, roster, class settings, and archive routes."""

from datetime import datetime, timezone
import sys
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from supabase import Client

router = APIRouter()


def _main():
    return sys.modules["main"]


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


@router.post("/api/classes/create")
def create_class(payload: CreateClassPayload, authorization: Optional[str] = Header(None)):
    m = _main()
    access = m.verify_teacher_access(authorization)
    if payload.teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = access.get("db") or m.get_scoped_supabase(authorization)
    code = m.generate_join_code()

    res = db.table("classes").insert({
        "teacher_id": payload.teacher_id,
        "name": payload.name,
        "join_code": code
    }).execute()

    if not res.data:
        raise HTTPException(status_code=400, detail="Could not create class")
    created = res.data[0]
    if created.get("id"):
        m._warm_teacher_class_access_cache(payload.teacher_id, [created["id"]])
    return created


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


@router.post("/api/classes/join")
def join_class(payload: JoinClassPayload, authorization: Optional[str] = Header(None)):
    m = _main()
    db = m.get_scoped_supabase(authorization)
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


@router.get("/api/teacher/classes/{teacher_id}")
def list_teacher_classes(
    teacher_id: str,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None),
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    if teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = access.get("db") or m.get_scoped_supabase(authorization)
    classes_res = db.table("classes").select("*").eq("teacher_id", teacher_id).order("created_at").execute()
    rows = [_normalize_class_row(row) for row in (classes_res.data or [])]
    m._warm_teacher_class_access_cache(teacher_id, [row["id"] for row in rows if row.get("id")])
    if not include_archived:
        rows = [row for row in rows if not row["is_archived"]]
    return rows


@router.patch("/api/teacher/classes/{class_id}")
def rename_teacher_class(
    class_id: str,
    payload: RenameClassPayload,
    authorization: Optional[str] = Header(None)
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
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


@router.patch("/api/teacher/classes/{class_id}/settings")
def update_teacher_class_settings(
    class_id: str,
    payload: ClassSettingsPayload,
    authorization: Optional[str] = Header(None)
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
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


@router.post("/api/teacher/classes/{class_id}/join-code")
def regenerate_teacher_class_join_code(
    class_id: str,
    authorization: Optional[str] = Header(None)
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
    join_code = m.generate_join_code()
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


@router.patch("/api/teacher/classes/{class_id}/archive")
def archive_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None),
):
    """Archives a class section so it leaves the active working list while remaining accessible later."""
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
    updated = _set_class_archive_state(db, class_id, access["user"].id, archived=True)
    return {"status": "archived", "is_archived": True, "archived_at": updated.get("archived_at"), "class": updated}


@router.patch("/api/teacher/classes/{class_id}/restore")
def restore_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None),
):
    """Unarchives a class section back into the teacher's active working classes."""
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
    updated = _set_class_archive_state(db, class_id, access["user"].id, archived=False)
    return {"status": "restored", "is_archived": False, "archived_at": None, "class": updated}


@router.delete("/api/teacher/classes/{class_id}")
def delete_teacher_class(
    class_id: str,
    authorization: Optional[str] = Header(None)
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
    db.table("classes").delete().eq("id", class_id).eq("teacher_id", access["user"].id).execute()
    m._invalidate_teacher_class_access_cache(access["user"].id, class_id)
    return {"status": "deleted"}


@router.get("/api/teacher/classes/{teacher_id}/tasks")
def get_teacher_class_tasks(
    teacher_id: str,
    class_id: Optional[str] = None,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None)
):
    """Fetches active assessments for one or all active classes owned by a teacher."""
    m = _main()
    access = m.verify_teacher_access(authorization)
    if teacher_id != access["user"].id:
        raise HTTPException(status_code=403, detail="Forbidden: Teacher ID mismatch")
    db = access.get("db") or m.get_scoped_supabase(authorization)
    classes_res = (
        db.table("classes")
        .select("*")
        .eq("teacher_id", teacher_id)
        .execute()
    )
    all_classes = [_normalize_class_row(item) for item in (classes_res.data or [])]
    m._warm_teacher_class_access_cache(teacher_id, [item["id"] for item in all_classes if item.get("id")])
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


@router.get("/api/teacher/roster/{class_id}")
def get_class_roster(class_id: str, authorization: Optional[str] = Header(None)):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)

    res = (
        db.table("enrollments")
        .select("student_id, profiles(id, full_name, email)")
        .eq("class_id", class_id)
        .execute()
    )
    roster_by_student: Dict[Any, Dict[str, Any]] = {}
    for row in (res.data or []):
        sid = row.get("student_id")
        if not sid:
            continue
        prof = row.get("profiles") or {}
        if sid not in roster_by_student:
            roster_by_student[sid] = {
                "id": sid,
                "name": prof.get("full_name") or "Unknown Student",
                "email": prof.get("email") or "",
                "joined_at": "Enrolled"
            }
        elif roster_by_student[sid]["name"] == "Unknown Student" and prof.get("full_name"):
            roster_by_student[sid]["name"] = prof.get("full_name")
            if not roster_by_student[sid]["email"] and prof.get("email"):
                roster_by_student[sid]["email"] = prof.get("email")
    roster = sorted(roster_by_student.values(), key=lambda item: item["name"].lower())
    return roster


@router.delete("/api/teacher/classes/{class_id}/students/{student_id}")
def remove_student_from_class(
    class_id: str,
    student_id: str,
    authorization: Optional[str] = Header(None)
):
    m = _main()
    access = m.verify_teacher_access(authorization)
    db = access.get("db") or m.get_scoped_supabase(authorization)
    m.verify_teacher_class_access(db, class_id, access["user"].id)
    db.table("enrollments").delete().eq("class_id", class_id).eq("student_id", student_id).execute()
    return {"status": "removed"}
