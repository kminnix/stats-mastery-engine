"""Student progress, unit mastery aggregation, and missed-skills practice endpoint."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException

from app.engine.assessment_views import is_results_released
from app.engine.catalog import (
    FRQ_TOPIC_MAP,
    FRQ_TOPIC_TITLES,
    TOPIC_BY_ID,
    TOPIC_CATALOG,
    resolve_topic_title,
)
from app.engine.custom_questions import is_custom_topic
from app.engine.step_slicer import SINGLE_STEP_TOPICS

router = APIRouter()

_STEP_TOPIC_RE = re.compile(r"^step__(.+)__(\d+)$")
_FRQ_TO_PARENT: Dict[str, str] = {frq_id: parent_id for parent_id, frq_id in FRQ_TOPIC_MAP.items()}
_KNOWN_PRACTICE_TOPICS = (
    {item["id"] for item in TOPIC_CATALOG}
    | set(FRQ_TOPIC_TITLES.keys())
    | set(SINGLE_STEP_TOPICS)
)
_UNIT_ORDER: List[str] = list(dict.fromkeys(item["topic"] for item in TOPIC_CATALOG))


def _main():
    import main

    return main


def _resolve_unit_name(topic_id: str) -> str:
    if not topic_id or is_custom_topic(topic_id):
        return "Custom / Other"
    candidates = [topic_id]
    step_m = _STEP_TOPIC_RE.match(topic_id)
    if step_m:
        candidates.append(step_m.group(1))
    expanded: List[str] = []
    for cand in candidates:
        expanded.append(cand)
        if cand in _FRQ_TO_PARENT:
            expanded.append(_FRQ_TO_PARENT[cand])
        if not cand.startswith("ci_") and f"ci_{cand}" in TOPIC_BY_ID:
            expanded.append(f"ci_{cand}")
    for cand in expanded:
        entry = TOPIC_BY_ID.get(cand)
        if entry and entry.get("topic"):
            return str(entry["topic"])
    if topic_id == "frq_study_design":
        return "Sampling, Experiments & Sampling Distributions"
    if topic_id == "frq_probability":
        return "Probability & Random Variables"
    if topic_id == "frq_eda_graphs":
        return "Exploring One-Variable Data"
    return "Custom / Other"


def _submission_has_teacher_comment(details: Dict[str, Any], responses: List[Dict[str, Any]]) -> bool:
    snapshots = details.get("question_snapshots")
    snap_iter = snapshots.values() if isinstance(snapshots, dict) else (snapshots if isinstance(snapshots, list) else [])
    for snap in snap_iter:
        if isinstance(snap, dict) and str(snap.get("teacher_comment") or "").strip():
            return True
    for item in details.get("question_breakdown") or []:
        if not isinstance(item, dict):
            continue
        inner = item.get("breakdown") if isinstance(item.get("breakdown"), dict) else item
        if str(inner.get("teacher_comment") or "").strip():
            return True
    for resp in responses:
        if isinstance(resp, dict) and str(resp.get("teacher_comment") or "").strip():
            return True
    return False


def _extract_question_outcomes(submission: Dict[str, Any]) -> List[Dict[str, Any]]:
    details = submission.get("details") if isinstance(submission.get("details"), dict) else {}
    responses = submission.get("responses") if isinstance(submission.get("responses"), list) else []
    breakdown = details.get("question_breakdown") if isinstance(details.get("question_breakdown"), list) else []

    bd_by_q: Dict[int, Dict[str, Any]] = {}
    for item in breakdown:
        if not isinstance(item, dict):
            continue
        inner = item.get("breakdown") if isinstance(item.get("breakdown"), dict) else item
        q_num = inner.get("q_num")
        if isinstance(q_num, int):
            bd_by_q[q_num] = inner

    snap_by_q: Dict[int, Dict[str, Any]] = {}
    raw_snaps = details.get("question_snapshots")
    if isinstance(raw_snaps, dict):
        for k, v in raw_snaps.items():
            if not isinstance(v, dict):
                continue
            q_n = v.get("q_num")
            if not isinstance(q_n, int) and str(k).isdigit():
                q_n = int(k)
            if isinstance(q_n, int):
                snap_by_q[q_n] = v
    elif isinstance(raw_snaps, list):
        for v in raw_snaps:
            if isinstance(v, dict) and isinstance(v.get("q_num"), int):
                snap_by_q[v["q_num"]] = v

    outcomes: List[Dict[str, Any]] = []
    if snap_by_q:
        for q_num, snap in snap_by_q.items():
            bd = bd_by_q.get(q_num) or {}
            topic_id = str(snap.get("topic") or bd.get("topic") or "").strip()
            if not topic_id:
                continue
            raw_score = snap.get("score")
            if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool):
                earned = max(0.0, min(1.0, float(raw_score)))
            else:
                earned = 1.0 if snap.get("correct") else 0.0
            outcomes.append({
                "topic_id": topic_id,
                "title": str(snap.get("title") or bd.get("title") or "").strip(),
                "earned": earned,
            })
        return outcomes

    resp_by_q = {
        r["questionIndex"]: r
        for r in responses
        if isinstance(r, dict) and isinstance(r.get("questionIndex"), int)
    }
    for q_num in sorted(set(bd_by_q) | set(resp_by_q)):
        bd = bd_by_q.get(q_num) or {}
        resp = resp_by_q.get(q_num) or {}
        topic_id = str(bd.get("topic") or resp.get("topic") or "").strip()
        if not topic_id:
            continue
        max_pts = float(bd.get("max_points") or 1.0)
        if bd.get("teacher_override_full_credit"):
            earned = 1.0
        else:
            raw_pts = bd.get("teacher_override_score")
            if raw_pts is None:
                raw_pts = bd.get("points_earned")
            if raw_pts is not None and max_pts > 0:
                earned = max(0.0, min(1.0, float(raw_pts) / max_pts))
            elif resp.get("score") is not None:
                earned = max(0.0, min(1.0, float(resp["score"])))
            else:
                earned = 1.0 if (bd.get("final_correct") or resp.get("correct")) else 0.0
        outcomes.append({
            "topic_id": topic_id,
            "title": str(bd.get("title") or "").strip(),
            "earned": earned,
        })
    return outcomes


@router.get("/api/student/progress")
def get_student_progress(authorization: Optional[str] = Header(None)):
    """Return unit-by-unit mastery, missed skills, and past submitted scores for the signed-in student."""
    m = _main()
    db, user = m.verify_student_session(authorization)

    enroll_res = db.table("enrollments").select("class_id").eq("student_id", user.id).execute()
    class_ids = list({row["class_id"] for row in (enroll_res.data or []) if row.get("class_id")})
    if not class_ids:
        return {
            "summary": {
                "submitted_count": 0,
                "average_score": None,
                "topics_practiced": 0,
                "mastered_topics_count": 0,
                "needs_practice_count": 0,
            },
            "units": [],
            "missed_skills": [],
            "recent_submissions": [],
        }

    cls_res = db.table("classes").select("*").in_("id", class_ids).execute()
    class_rows = cls_res.data or []
    archived_class_ids = {c["id"] for c in class_rows if m._is_class_archived(c)}
    class_names = {c["id"]: c.get("name") or "Class" for c in class_rows}

    assess_res = db.rpc("student_assessment_list", {}).execute()
    assessments = [a for a in (assess_res.data or []) if a.get("class_id") not in archived_class_ids]
    assess_by_id = {a["id"]: a for a in assessments if a.get("id")}
    if not assess_by_id:
        return {
            "summary": {
                "submitted_count": 0,
                "average_score": None,
                "topics_practiced": 0,
                "mastered_topics_count": 0,
                "needs_practice_count": 0,
            },
            "units": [],
            "missed_skills": [],
            "recent_submissions": [],
        }

    sub_res = (
        db.table("assessment_submissions")
        .select("id, assessment_id, status, score, responses, details, submitted_at")
        .eq("student_id", user.id)
        .in_("assessment_id", list(assess_by_id.keys()))
        .execute()
    )
    raw_subs = sub_res.data or []

    topic_stats: Dict[str, Dict[str, Any]] = {}
    recent_submissions: List[Dict[str, Any]] = []
    numeric_scores: List[float] = []

    for sub in raw_subs:
        if sub.get("status") not in ("submitted", "completed"):
            continue
        details = sub.get("details") if isinstance(sub.get("details"), dict) else {}
        if details.get("auto_exempt") is True:
            continue
        task = assess_by_id.get(sub.get("assessment_id"))
        if not task:
            continue
        responses = sub.get("responses") if isinstance(sub.get("responses"), list) else []
        score_val = sub.get("score")
        if isinstance(score_val, (int, float)) and not isinstance(score_val, bool):
            numeric_scores.append(float(score_val))

        recent_submissions.append({
            "assessment_id": sub.get("assessment_id"),
            "title": task.get("title") or "Assessment",
            "class_name": class_names.get(task.get("class_id"), "Class"),
            "type": task.get("type") or "assignment",
            "score": score_val,
            "submitted_at": sub.get("submitted_at"),
            "results_released": is_results_released(task, sub.get("status"), already_submitted=True),
            "has_teacher_comments": _submission_has_teacher_comment(details, responses),
        })

        for outcome in _extract_question_outcomes(sub):
            tid = outcome["topic_id"]
            if tid not in topic_stats:
                unit_name = _resolve_unit_name(tid)
                display_title = resolve_topic_title(tid) or outcome["title"] or tid
                practiceable = (not is_custom_topic(tid)) and (tid in _KNOWN_PRACTICE_TOPICS)
                topic_stats[tid] = {
                    "topic_id": tid,
                    "title": display_title,
                    "unit": unit_name,
                    "attempts": 0,
                    "earned_sum": 0.0,
                    "practiceable": practiceable,
                }
            topic_stats[tid]["attempts"] += 1
            topic_stats[tid]["earned_sum"] += outcome["earned"]

    recent_submissions.sort(key=lambda r: str(r.get("submitted_at") or ""), reverse=True)

    unit_buckets: Dict[str, List[Dict[str, Any]]] = {}
    all_topics_out: List[Dict[str, Any]] = []
    for rec in topic_stats.values():
        attempts = rec["attempts"]
        pct = int(round((rec["earned_sum"] / attempts) * 100.0)) if attempts > 0 else 0
        status = "mastered" if pct >= 80 else ("developing" if pct >= 60 else "needs_practice")
        item = {
            "topic_id": rec["topic_id"],
            "title": rec["title"],
            "unit": rec["unit"],
            "attempts": attempts,
            "earned_sum": round(rec["earned_sum"], 4),
            "accuracy_pct": pct,
            "status": status,
            "practiceable": rec["practiceable"],
        }
        all_topics_out.append(item)
        unit_buckets.setdefault(rec["unit"], []).append(item)

    ordered_unit_names = [u for u in _UNIT_ORDER if u in unit_buckets]
    for u in sorted(unit_buckets):
        if u not in ordered_unit_names:
            ordered_unit_names.append(u)

    units_out: List[Dict[str, Any]] = []
    for unit_name in ordered_unit_names:
        items = sorted(unit_buckets[unit_name], key=lambda t: (t["accuracy_pct"], t["title"].lower()))
        u_attempts = sum(t["attempts"] for t in items)
        u_earned = sum(t["earned_sum"] for t in items)
        u_pct = int(round((u_earned / u_attempts) * 100.0)) if u_attempts > 0 else 0
        units_out.append({
            "unit": unit_name,
            "attempts": u_attempts,
            "mastery_pct": u_pct,
            "topics": items,
        })

    missed_skills = sorted(
        [t for t in all_topics_out if t["practiceable"] and t["accuracy_pct"] < 80],
        key=lambda t: (t["accuracy_pct"], -t["attempts"], t["title"].lower()),
    )[:10]

    mastered_count = sum(1 for t in all_topics_out if t["status"] == "mastered")
    needs_count = sum(1 for t in all_topics_out if t["status"] == "needs_practice")
    avg_score = int(round(sum(numeric_scores) / len(numeric_scores))) if numeric_scores else None

    return {
        "summary": {
            "submitted_count": len(recent_submissions),
            "average_score": avg_score,
            "topics_practiced": len(all_topics_out),
            "mastered_topics_count": mastered_count,
            "needs_practice_count": needs_count,
        },
        "units": units_out,
        "missed_skills": missed_skills,
        "recent_submissions": recent_submissions,
    }
