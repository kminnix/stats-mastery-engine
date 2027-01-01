"""Shared builders for student exam review and printable assessment/key payloads."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable, Dict, List, Optional

from .frq_inference import generate_frq_problem
from .seeded_rng import derive_seed, normalize_seed, normalize_variation_mode, seeded_generation


def normalize_results_release_mode(value: Any) -> str:
    return "full_review" if value == "full_review" else "hidden"


def is_results_released(task: Optional[Dict[str, Any]], submission_status: Optional[str], already_submitted: bool = False) -> bool:
    if not isinstance(task, dict) or task.get("type") != "test":
        return False
    submitted = bool(already_submitted) or submission_status in ("submitted", "completed")
    if not submitted:
        return False
    cfg = task.get("config") if isinstance(task.get("config"), dict) else {}
    mode = task.get("results_release_mode") or cfg.get("results_release_mode")
    return normalize_results_release_mode(mode) == "full_review"


def _index_snapshots(raw_snapshots: Any) -> Dict[int, Dict[str, Any]]:
    indexed: Dict[int, Dict[str, Any]] = {}
    if isinstance(raw_snapshots, dict):
        for k, val in raw_snapshots.items():
            if not isinstance(val, dict):
                continue
            q_num = val.get("q_num")
            if q_num is None:
                try:
                    q_num = int(k)
                except (TypeError, ValueError):
                    continue
            indexed[int(q_num)] = val
    elif isinstance(raw_snapshots, list):
        for val in raw_snapshots:
            if not isinstance(val, dict):
                continue
            q_num = val.get("q_num")
            if isinstance(q_num, int):
                indexed[q_num] = val
    return indexed


def _index_breakdown(raw_breakdown: Any) -> Dict[int, Dict[str, Any]]:
    indexed: Dict[int, Dict[str, Any]] = {}
    if not isinstance(raw_breakdown, list):
        return indexed
    for item in raw_breakdown:
        if not isinstance(item, dict):
            continue
        inner = item.get("breakdown") if isinstance(item.get("breakdown"), dict) else item
        q_num = inner.get("q_num")
        if isinstance(q_num, int):
            indexed[q_num] = inner
    return indexed


def _index_responses(raw_responses: Any) -> Dict[int, Dict[str, Any]]:
    indexed: Dict[int, Dict[str, Any]] = {}
    if not isinstance(raw_responses, list):
        return indexed
    for item in raw_responses:
        if not isinstance(item, dict):
            continue
        q_num = item.get("questionIndex")
        if isinstance(q_num, int):
            indexed[q_num] = item
    return indexed


def build_student_submission_review(
    task: Dict[str, Any],
    submission: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble a read-only student review payload combining snapshots, responses, and teacher overrides."""
    details = submission.get("details") if isinstance(submission.get("details"), dict) else {}
    snap_by_q = _index_snapshots(details.get("question_snapshots"))
    bd_by_q = _index_breakdown(details.get("question_breakdown"))
    resp_by_q = _index_responses(submission.get("responses"))

    all_q_nums = sorted(set(snap_by_q) | set(bd_by_q) | set(resp_by_q))
    questions: List[Dict[str, Any]] = []

    for q_num in all_q_nums:
        snap = deepcopy(snap_by_q[q_num]) if q_num in snap_by_q else None
        bd = bd_by_q.get(q_num)
        resp = resp_by_q.get(q_num)

        if snap is not None:
            frq_eval = snap.get("frq_evaluation") if isinstance(snap.get("frq_evaluation"), dict) else {}
            is_override = bool(snap.get("teacher_override") or (bd or {}).get("teacher_override_score") is not None or (bd or {}).get("teacher_override_full_credit"))
            entry: Dict[str, Any] = {
                "q_num": q_num,
                "has_snapshot": True,
                "topic": snap.get("topic") or (bd or {}).get("topic") or "",
                "title": snap.get("title") or (bd or {}).get("title") or (bd or {}).get("topic") or f"Question {q_num}",
                "problem_mode": snap.get("problem_mode"),
                "prompt": snap.get("prompt") or "",
                "table_data": snap.get("table_data"),
                "score": snap.get("score"),
                "correct": snap.get("correct"),
                "answer": snap.get("answer") or "",
                "expected_answer": snap.get("expected_answer") or "",
                "solution": snap.get("solution") or "",
                "frq_response_text": snap.get("frq_response_text") or "",
                "frq_evaluation": snap.get("frq_evaluation"),
                "teacher_override": bool(snap.get("teacher_override")),
                "teacher_comment": str(snap.get("teacher_comment") or (bd or {}).get("teacher_comment") or "").strip(),
                "pending_teacher_grade": bool(frq_eval.get("pending_teacher_grade")) and not is_override,
                "steps": snap.get("steps") if isinstance(snap.get("steps"), list) else [],
            }
        else:
            total_steps = (bd or {}).get("total_steps")
            missed = (bd or {}).get("exhausted_incorrect_steps") or (bd or {}).get("missed_steps") or []
            missed_indices = {
                m.get("step_index") for m in missed if isinstance(m, dict) and isinstance(m.get("step_index"), int)
            }
            missed_labels = {
                m.get("step_index"): (m.get("step_label") or m.get("label") or f"Step {m.get('step_index')}")
                for m in missed if isinstance(m, dict) and isinstance(m.get("step_index"), int)
            }
            steps_fb: List[Dict[str, Any]] = []
            if isinstance(total_steps, int) and total_steps > 0:
                for s_num in range(1, total_steps + 1):
                    steps_fb.append({
                        "step_num": s_num,
                        "label": missed_labels.get(s_num, f"Step {s_num}"),
                        "earned_credit": s_num not in missed_indices,
                        "resolved": True,
                        "teacher_override": bool((bd or {}).get("teacher_override_full_credit")),
                        "student_values": [],
                        "expected": [],
                    })
            entry = {
                "q_num": q_num,
                "has_snapshot": False,
                "topic": (bd or {}).get("topic") or "",
                "title": (bd or {}).get("title") or (bd or {}).get("topic") or f"Question {q_num}",
                "problem_mode": None,
                "prompt": "",
                "table_data": None,
                "score": None,
                "correct": None,
                "answer": str((resp or {}).get("answer") or "") if (resp or {}).get("answer") is not None else "",
                "expected_answer": "",
                "solution": "",
                "frq_response_text": "",
                "frq_evaluation": None,
                "teacher_override": False,
                "teacher_comment": str((bd or {}).get("teacher_comment") or (resp or {}).get("teacher_comment") or "").strip(),
                "pending_teacher_grade": False,
                "steps": steps_fb,
            }

        # Overlay post-submission teacher overrides & canonical breakdown scores
        if bd is not None:
            max_pts = float(bd.get("max_points") or 1.0)
            ov_score = bd.get("teacher_override_score")
            if ov_score is not None:
                entry["teacher_override"] = True
                entry["score"] = round(max(0.0, min(1.0, float(ov_score) / max_pts)) if max_pts > 0 else 0.0, 6)
            elif bd.get("teacher_override_full_credit") is True:
                entry["teacher_override"] = True
                entry["score"] = 1.0
                entry["correct"] = True
            elif entry["score"] is None and bd.get("points_earned") is not None and max_pts > 0:
                entry["score"] = round(max(0.0, min(1.0, float(bd["points_earned"]) / max_pts)), 6)

            if bd.get("teacher_override_full_credit") is True:
                for step in entry["steps"]:
                    if isinstance(step, dict):
                        step["earned_credit"] = True
                        step["resolved"] = True
                        step["teacher_override"] = True
            elif isinstance(bd.get("final_correct"), bool) and entry["correct"] is None:
                entry["correct"] = bd["final_correct"]
            if ov_score is not None and isinstance(bd.get("missed_steps"), list):
                missed_set = {
                    m.get("step_index")
                    for m in bd["missed_steps"]
                    if isinstance(m, dict) and isinstance(m.get("step_index"), int)
                }
                for step in entry["steps"]:
                    if isinstance(step, dict) and isinstance(step.get("step_num"), int):
                        should_earn = step["step_num"] not in missed_set
                        if step.get("earned_credit") != should_earn:
                            step["earned_credit"] = should_earn
                            step["resolved"] = True
                            step["teacher_override"] = True

        if entry["score"] is None and resp is not None:
            raw_score = resp.get("score")
            if raw_score is not None:
                entry["score"] = round(max(0.0, min(1.0, float(raw_score))), 6)
            elif isinstance(resp.get("correct"), bool):
                entry["score"] = 1.0 if resp["correct"] else 0.0
        if entry["score"] is None:
            entry["score"] = 0.0
        if entry["correct"] is None:
            entry["correct"] = float(entry["score"]) >= 1.0 - 1e-6

        if entry["correct"] and float(entry["score"]) >= 1.0 - 1e-6:
            status = "completed_correct"
        elif float(entry["score"]) > 1e-6:
            status = "completed_partial"
        else:
            status = "completed_incorrect"
        entry["status"] = status
        questions.append(entry)

    return {
        "assessment_id": task.get("id") or submission.get("assessment_id"),
        "title": task.get("title") or "Assessment Review",
        "type": task.get("type") or "test",
        "score": submission.get("score"),
        "status": submission.get("status") or "submitted",
        "submitted_at": submission.get("submitted_at"),
        "results_release_mode": "full_review",
        "questions": questions,
    }


def _generate_printable_problem(
    spec: Dict[str, Any],
    assessment_id: str,
    version_seed: int,
    generate_topic_fn: Callable[[str, str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    topic = str(spec["topic"])
    diff = spec.get("reading_difficulty") or "standard"
    notation = spec.get("notation") or "ab"
    q_num = int(spec.get("questionIndex") or 1)
    q_in_block = int(spec.get("qInBlock") or 0)
    v_mode = normalize_variation_mode(spec.get("variation_mode"))
    p_seed = normalize_seed(spec.get("problem_seed"))
    n_seed = normalize_seed(spec.get("number_seed"))

    def _run_gen() -> Dict[str, Any]:
        if topic.startswith("frq_"):
            # Preserve exemplar and solution for the teacher answer key on printouts.
            return generate_frq_problem(topic, diff)
        return generate_topic_fn(topic, diff, notation)

    if v_mode == "same_prompt_same_numbers" and p_seed is not None:
        base_n = n_seed or p_seed
        eff_n = base_n if q_in_block == 0 else derive_seed(base_n, "same_numbers_slot", q_in_block)
        with seeded_generation("same_prompt_same_numbers", prompt_seed=p_seed, number_seed=eff_n):
            return _run_gen()
    if v_mode == "same_prompt_diff_numbers" and p_seed is not None:
        eff_n = derive_seed(p_seed, "printable_diff_numbers", str(assessment_id), str(version_seed), q_num)
        with seeded_generation("same_prompt_diff_numbers", prompt_seed=p_seed, number_seed=eff_n):
            return _run_gen()
    eff_p = derive_seed(version_seed, "printable_prompt", str(assessment_id), q_num)
    eff_n = derive_seed(version_seed, "printable_number", str(assessment_id), q_num)
    with seeded_generation("same_prompt_same_numbers", prompt_seed=eff_p, number_seed=eff_n):
        return _run_gen()


def build_printable_assessment_payload(
    assessment_id: str,
    task: Dict[str, Any],
    default_notation: str,
    version_seed: int,
    extract_specs_fn: Callable[[str, Dict[str, Any], str], List[Dict[str, Any]]],
    generate_topic_fn: Callable[[str, str, str], Dict[str, Any]],
    extract_step_expected_fn: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], List[str]],
    extract_expected_fn: Callable[[Optional[Dict[str, Any]], Optional[Dict[str, Any]]], str],
    extract_solution_fn: Callable[[Optional[Dict[str, Any]], Optional[Dict[str, Any]]], str],
) -> Dict[str, Any]:
    """Generate a deterministic printable worksheet + teacher answer key payload."""
    specs = extract_specs_fn(assessment_id, task, default_notation)
    cfg = task.get("config") if isinstance(task.get("config"), dict) else {}
    questions: List[Dict[str, Any]] = []

    for spec in specs:
        prob = _generate_printable_problem(spec, assessment_id, version_seed, generate_topic_fn)
        steps_out: List[Dict[str, Any]] = []
        for s_idx, step_def in enumerate(prob.get("steps") or []):
            if not isinstance(step_def, dict):
                continue
            step_inputs = []
            for inp in (step_def.get("inputs") or step_def.get("fields") or []):
                if isinstance(inp, dict):
                    step_inputs.append({
                        "label": inp.get("label") or inp.get("title") or "",
                        "input_type": inp.get("input_type") or inp.get("type") or "text",
                    })
            options = [
                {"value": opt.get("value"), "label": opt.get("label", opt.get("value"))}
                if isinstance(opt, dict) else {"value": opt, "label": str(opt)}
                for opt in (step_def.get("options") or [])
            ]
            steps_out.append({
                "step_num": step_def.get("step_num") or (s_idx + 1),
                "label": step_def.get("label") or f"Step {s_idx + 1}",
                "input_type": step_def.get("input_type") or "text",
                "options": options,
                "inputs": step_inputs,
                "expected": extract_step_expected_fn(step_def, prob),
            })

        raw_options = [
            {"value": opt.get("value"), "label": opt.get("label", opt.get("value"))}
            if isinstance(opt, dict) else {"value": opt, "label": str(opt)}
            for opt in (prob.get("options") or [])
        ]

        questions.append({
            "q_num": int(spec.get("questionIndex") or len(questions) + 1),
            "topic": spec.get("topic") or "",
            "title": prob.get("title") or spec.get("title") or spec.get("topic") or "Question",
            "reading_difficulty": spec.get("reading_difficulty") or "standard",
            "variation_mode": normalize_variation_mode(spec.get("variation_mode")),
            "problem_mode": prob.get("problem_mode"),
            "input_type": prob.get("input_type") or "number",
            "input_label": prob.get("input_label") or "",
            "prompt": prob.get("prompt") or "",
            "table_data": prob.get("table_data"),
            "plot_data": prob.get("plot_data"),
            "venn_diagram": prob.get("venn_diagram"),
            "options": raw_options,
            "steps": steps_out,
            "expected_answer": extract_expected_fn(prob, None),
            "solution": extract_solution_fn(prob, None),
            "exemplar": prob.get("exemplar") if isinstance(prob.get("exemplar"), dict) else None,
        })

    return {
        "assessment_id": assessment_id,
        "title": task.get("title") or "Untitled Assessment",
        "type": task.get("type") or "assignment",
        "due_date": task.get("due_date"),
        "time_limit_minutes": cfg.get("time_limit_minutes") if task.get("type") == "test" else None,
        "version_seed": int(version_seed),
        "question_count": len(questions),
        "questions": questions,
    }
