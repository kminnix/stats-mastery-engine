"""Focused regression tests for Teacher-Created Questions (Custom Question Bank)."""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

import main
from app.engine.assessment_grading import (
    grade_step_answers,
    sanitize_problem_for_student_test,
)
from app.engine.custom_questions import (
    _eval_formula,
    compile_custom_question,
    evaluate_custom_frq,
    extract_custom_question_id,
    is_custom_topic,
    normalize_custom_question_payload,
)
from app.engine.seeded_rng import seeded_generation

REPO_ROOT = Path(__file__).resolve().parent.parent


def _numeric_def():
    return {
        "prompt": "Find the sample proportion when \\(x = {{x}}\\) and \\(n = {{n}}\\).",
        "variables": [
            {"name": "n", "kind": "int", "min": 40, "max": 80, "step": 10},
            {"name": "x", "kind": "int", "min": 10, "max": 30, "step": 2},
        ],
        "expected": ["{{x / n}}"],
        "tolerance": 0.005,
        "input_label": "Sample proportion p̂:",
        "input_mode": "number",
        "solution": "Compute {{x}} / {{n}} = {{round(x / n, 4)}}.",
        "hint": "Divide successes by total sample size.",
    }


def _mc_def():
    return {
        "prompt": "Which statement describes a Type I error?",
        "options": [
            "Rejecting a true null hypothesis",
            "Failing to reject a false null hypothesis",
            "Accepting a true alternative hypothesis",
        ],
        "correct_index": 0,
        "shuffle_options": False,
        "solution": "A Type I error rejects H0 when H0 is actually true.",
    }


def _multistep_def():
    return {
        "prompt": "In a sample of {{n}} voters, {{x}} support the levy.",
        "variables": [
            {"name": "n", "kind": "choice", "choices": [100, 200]},
            {"name": "x", "kind": "choice", "choices": [56, 112]},
        ],
        "steps": [
            {
                "label": "Compute sample proportion",
                "step_type": "numeric",
                "expected": ["{{x / n}}"],
                "tolerance": 0.005,
                "input_mode": "math",
            },
            {
                "label": "Choose the parameter symbol",
                "step_type": "multiple_choice",
                "options": ["p", "μ", "χ²"],
                "correct_index": 0,
            },
            {
                "label": "State your decision",
                "step_type": "short_text",
                "expected": ["Reject H0", "Reject"],
            },
        ],
    }


def _frq_rubric_def():
    return {
        "prompt": "Interpret a 95% CI of (0.42, 0.58) for the proportion of cyclists wearing helmets.",
        "grading_mode": "rubric_keywords",
        "rubric_criteria": [
            {"label": "Confidence Level", "keywords": ["95%", "confident"], "min_matches": 2},
            {"label": "Context & Bounds", "keywords": ["proportion", "helmet", "0.42", "0.58"], "min_matches": 2},
        ],
        "exemplar": "We are 95% confident that the true proportion of cyclists wearing helmets is between 0.42 and 0.58.",
        "hint": "Mention confidence level, parameter in context, and interval bounds.",
    }


def _frq_teacher_review_def():
    return {
        "prompt": "Explain why random assignment supports causal inference.",
        "grading_mode": "teacher_review",
        "exemplar": "Random assignment balances confounding variables across treatment groups on average.",
        "hint": "Discuss confounding variables and treatment groups.",
    }


class _FakeTable:
    def __init__(self, rows: List[Dict[str, Any]], *, table_name: str, missing_custom: bool = False):
        self.rows = rows
        self.table_name = table_name
        self.missing_custom = missing_custom
        self._op = "select"
        self._filters: List[tuple[str, Any]] = []
        self._payload: Any = None
        self._next_id = 100

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = copy.deepcopy(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = copy.deepcopy(payload)
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = copy.deepcopy(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, key, val):
        self._filters.append((key, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def _matches(self, row: Dict[str, Any]) -> bool:
        return all(str(row.get(k)) == str(v) for k, v in self._filters)

    def execute(self):
        if self.table_name == "custom_questions" and self.missing_custom:
            raise RuntimeError('relation "public.custom_questions" does not exist')
        if self._op == "select":
            return SimpleNamespace(data=[copy.deepcopy(r) for r in self.rows if self._matches(r)])
        if self._op == "insert":
            row = copy.deepcopy(self._payload)
            if "id" not in row:
                row["id"] = f"cq-{len(self.rows) + 1}"
            self.rows.append(row)
            return SimpleNamespace(data=[copy.deepcopy(row)])
        if self._op == "update":
            updated = []
            for row in self.rows:
                if self._matches(row):
                    row.update(copy.deepcopy(self._payload))
                    updated.append(copy.deepcopy(row))
            return SimpleNamespace(data=updated)
        if self._op == "upsert":
            if self.table_name == "assessment_drafts":
                key = (str(self._payload["assessment_id"]), str(self._payload["student_id"]))
                for idx, row in enumerate(self.rows):
                    if (str(row["assessment_id"]), str(row["student_id"])) == key:
                        self.rows[idx] = copy.deepcopy(self._payload)
                        return SimpleNamespace(data=[copy.deepcopy(self._payload)])
            self.rows.append(copy.deepcopy(self._payload))
            return SimpleNamespace(data=[copy.deepcopy(self._payload)])
        if self._op == "delete":
            removed = [copy.deepcopy(r) for r in self.rows if self._matches(r)]
            self.rows[:] = [r for r in self.rows if not self._matches(r)]
            return SimpleNamespace(data=removed)
        return SimpleNamespace(data=[])


class _FakeCustomDB:
    def __init__(self, *, missing_custom: bool = False):
        self.missing_custom = missing_custom
        self.tables: Dict[str, List[Dict[str, Any]]] = {
            "custom_questions": [],
            "classes": [{"id": "cls-1", "teacher_id": "teacher-1", "name": "AP Stats", "default_notation": "ab", "is_archived": False}],
            "enrollments": [{"class_id": "cls-1", "student_id": "student-1"}],
            "assessments": [],
            "assessment_drafts": [],
            "assessment_submissions": [],
        }

    def table(self, name: str):
        self.tables.setdefault(name, [])
        return _FakeTable(self.tables[name], table_name=name, missing_custom=self.missing_custom)


# ---------------------------------------------------------------------------
# Engine tests
# ---------------------------------------------------------------------------

def test_custom_topic_helpers():
    assert is_custom_topic("custom_abc123")
    assert not is_custom_topic("ht_prop_one")
    assert extract_custom_question_id("custom_abc-123_def") == "abc-123_def"
    assert extract_custom_question_id("custom_../../bad") is None
    assert extract_custom_question_id("custom_ab") is None


def test_safe_formula_ast_rejects_unsafe_and_invalid():
    assert abs(_eval_formula("sqrt(x / n)", {"x": 16, "n": 4}) - 2.0) < 1e-9
    assert abs(_eval_formula("round(norm_cdf(0), 3)", {}) - 0.5) < 1e-9
    for bad in [
        "__import__('os').system('echo hi')",
        "x.__class__",
        "unknown_var + 1",
        "10 / 0",
        "2 ** 500",
    ]:
        with pytest.raises(ValueError):
            _eval_formula(bad, {"x": 10})


def test_normalize_and_compile_all_four_types():
    num = normalize_custom_question_payload("Sample Prop", "Proportions", "numeric", _numeric_def())
    with seeded_generation("same_prompt_same_numbers", prompt_seed=42, number_seed=42):
        p1 = compile_custom_question({"id": "q_num_1", **num})
    with seeded_generation("same_prompt_same_numbers", prompt_seed=42, number_seed=42):
        p2 = compile_custom_question({"id": "q_num_1", **num})
    assert p1["type"] == "custom_numeric"
    assert p1["topic_id"] == "custom_q_num_1"
    assert p1["prompt"] == p2["prompt"]
    assert p1["steps"][0]["expected"] == p2["steps"][0]["expected"]

    # Different number seed rolls different numbers (check across a few seeds)
    other_prompts = set()
    for ns in range(100, 120):
        with seeded_generation("same_prompt_diff_numbers", prompt_seed=42, number_seed=ns):
            other_prompts.add(compile_custom_question({"id": "q_num_1", **num})["prompt"])
    assert len(other_prompts) > 1

    mc = normalize_custom_question_payload("Type I Error", "Inference", "multiple_choice", _mc_def())
    p_mc = compile_custom_question({"id": "q_mc_1", **mc})
    assert p_mc["type"] == "custom_multiple_choice"
    assert p_mc["steps"][0]["input_type"] == "select"
    assert p_mc["steps"][0]["expected"] == ["Rejecting a true null hypothesis"]

    ms = normalize_custom_question_payload("Levy Multi-Step", "Proportions", "multi_step", _multistep_def())
    with seeded_generation("same_prompt_same_numbers", prompt_seed=77, number_seed=77):
        p_ms = compile_custom_question({"id": "q_ms_1", **ms})
    assert p_ms["type"] == "custom_multi_step"
    assert [s["input_type"] for s in p_ms["steps"]] == ["math", "select", "text"]

    frq = normalize_custom_question_payload("Helmet CI", "CI", "free_response", _frq_rubric_def())
    p_frq = compile_custom_question({"id": "q_frq_1", **frq})
    assert p_frq["type"] == "custom_frq"
    assert p_frq["problem_mode"] == "full_frq"
    assert p_frq["exemplar"]["response"].startswith("We are 95% confident")


def test_xss_escaping_in_prompt_and_solution():
    norm = normalize_custom_question_payload(
        "XSS Test",
        "Safety",
        "numeric",
        {
            "prompt": "Find 2+2 <script>alert(1)</script> **bold**",
            "expected": [4],
            "solution": "<img src=x onerror=alert(1)> Answer is 4",
        },
    )
    compiled = compile_custom_question({"id": "q_xss", **norm})
    assert "<script>" not in compiled["prompt"]
    assert "&lt;script&gt;" in compiled["prompt"]
    assert "<strong>bold</strong>" in compiled["prompt"]
    assert "<img" not in compiled["solution"]
    assert "&lt;img" in compiled["solution"]


def test_evaluate_custom_frq_modes_and_short_text_grading():
    frq_norm = normalize_custom_question_payload("Helmet CI", "CI", "free_response", _frq_rubric_def())
    p_frq = compile_custom_question({"id": "q_frq_r", **frq_norm})
    res_good = evaluate_custom_frq(
        p_frq,
        "We are 95% confident the true proportion of helmet wearers is between 0.42 and 0.58.",
        is_test=True,
    )
    assert res_good["passed"] is True
    assert res_good["score"] == 1.0
    assert res_good["exemplar"] == {}

    res_partial = evaluate_custom_frq(p_frq, "We are 95% confident.", is_test=False)
    assert res_partial["score"] == 0.5
    assert res_partial["passed"] is False
    assert res_partial["exemplar"]["response"]

    tr_norm = normalize_custom_question_payload("Random Assign", "Design", "free_response", _frq_teacher_review_def())
    p_tr = compile_custom_question({"id": "q_frq_tr", **tr_norm})
    tr_test = evaluate_custom_frq(p_tr, "It balances confounders.", is_test=True)
    assert tr_test["pending_teacher_grade"] is True
    assert tr_test["passed"] is False
    assert tr_test["score"] == 0.0
    assert tr_test["exemplar"] == {}

    tr_practice_with_ex = evaluate_custom_frq(p_tr, "It balances confounders.", is_test=False)
    assert tr_practice_with_ex["pending_teacher_grade"] is True
    assert "Compare with Model Response" in tr_practice_with_ex["sections"]["response"]["score_label"]

    p_tr_stripped = copy.deepcopy(p_tr)
    p_tr_stripped.pop("exemplar", None)
    tr_practice_no_ex = evaluate_custom_frq(p_tr_stripped, "It balances confounders.", is_test=False)
    assert tr_practice_no_ex["sections"]["response"]["score_label"] == "Recorded for Teacher Review"

    # Sanitization strips answer keys and rubric_criteria but keeps safe fields
    sanitized = sanitize_problem_for_student_test(p_frq)
    assert "exemplar" not in sanitized
    assert "solution" not in sanitized
    assert "rubric_criteria" not in sanitized["data"]
    assert sanitized["data"]["komorebi_hint"] == _frq_rubric_def()["hint"]
    assert sanitized["data"]["grading_mode"] == "rubric_keywords"
    assert sanitized["metadata"]["custom_question_type"] == "free_response"

    # Short text grading: case-insensitive + collapsed whitespace
    step = {"input_type": "text", "expected": ["Reject H0", "Reject"]}
    assert grade_step_answers({}, step, ["  reject   h0 "]) == (True, "Reject H0")
    assert grade_step_answers({}, step, ["fail to reject"])[0] is False


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------

def _wire_fake_auth(monkeypatch, db: _FakeCustomDB, *, role: str = "teacher", user_id: str = "teacher-1"):
    def _verify_teacher(authorization=None):
        if authorization == "Bearer teacher-1":
            return {"user": SimpleNamespace(id="teacher-1"), "db": db}
        if authorization == "Bearer teacher-2":
            return {"user": SimpleNamespace(id="teacher-2"), "db": db}
        from fastapi import HTTPException
        if authorization == "Bearer student-1":
            raise HTTPException(status_code=403, detail="Teacher access required.")
        raise HTTPException(status_code=401, detail="Auth required.")

    def _verify_student(authorization=None):
        from fastapi import HTTPException
        if authorization == "Bearer student-1":
            return db, SimpleNamespace(id="student-1")
        raise HTTPException(status_code=401, detail="Student auth required.")

    monkeypatch.setattr(main, "verify_teacher_access", _verify_teacher)
    monkeypatch.setattr(main, "verify_student_session", _verify_student)
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth=None: db)
    monkeypatch.setattr(main, "get_service_supabase", lambda: db)
    monkeypatch.setattr(main, "_verify_teacher_assessment_access", lambda _db, uid, aid: next(
        a for a in db.tables["assessments"] if a["id"] == aid
    ))
    monkeypatch.setattr(main, "_verify_student_draft_access", lambda _db, _u, aid: next(
        a for a in db.tables["assessments"] if a["id"] == aid
    ))
    monkeypatch.setattr(main, "_verify_test_launch_token", lambda *_args, **_kwargs: None)


def test_teacher_custom_question_crud_and_missing_table(monkeypatch):
    db = _FakeCustomDB()
    _wire_fake_auth(monkeypatch, db)
    client = TestClient(main.app)
    h1 = {"Authorization": "Bearer teacher-1"}
    h2 = {"Authorization": "Bearer teacher-2"}

    # Preview draft
    prev = client.post(
        "/api/teacher/custom-questions/preview-draft",
        json={"title": "Draft Num", "category": "Props", "question_type": "numeric", "definition": _numeric_def(), "problem_seed": 11, "number_seed": 11},
        headers=h1,
    )
    assert prev.status_code == 200
    assert prev.json()["problem"]["type"] == "custom_numeric"

    # Create
    created = client.post(
        "/api/teacher/custom-questions",
        json={"title": "My Prop Q", "category": "Proportions", "question_type": "numeric", "definition": _numeric_def()},
        headers=h1,
    )
    assert created.status_code == 200
    qid = created.json()["question"]["id"]

    # List & get
    listed = client.get("/api/teacher/custom-questions", headers=h1)
    assert listed.status_code == 200
    assert listed.json()["custom_questions_available"] is True
    assert len(listed.json()["questions"]) == 1

    # Cross-teacher 403
    assert client.get(f"/api/teacher/custom-questions/{qid}", headers=h2).status_code == 403

    # Update
    upd = client.put(
        f"/api/teacher/custom-questions/{qid}",
        json={"title": "My Prop Q v2", "category": "Proportions", "question_type": "numeric", "definition": _numeric_def()},
        headers=h1,
    )
    assert upd.status_code == 200
    assert upd.json()["question"]["title"] == "My Prop Q v2"

    # Duplicate
    dup = client.post(f"/api/teacher/custom-questions/{qid}/duplicate", headers=h1)
    assert dup.status_code == 200
    dup_id = dup.json()["question"]["id"]
    assert dup_id != qid

    # Archive & filter
    arch = client.patch(f"/api/teacher/custom-questions/{dup_id}/archive", json={"is_archived": True}, headers=h1)
    assert arch.status_code == 200
    assert len(client.get("/api/teacher/custom-questions", headers=h1).json()["questions"]) == 1
    assert len(client.get("/api/teacher/custom-questions?include_archived=true", headers=h1).json()["questions"]) == 2

    # Delete
    assert client.delete(f"/api/teacher/custom-questions/{dup_id}", headers=h1).status_code == 200

    # Missing table graceful fallback
    db_missing = _FakeCustomDB(missing_custom=True)
    _wire_fake_auth(monkeypatch, db_missing)
    fallback = client.get("/api/teacher/custom-questions", headers=h1)
    assert fallback.status_code == 200
    assert fallback.json() == {"questions": [], "custom_questions_available": False}


def test_problem_custom_auth_and_frq_exemplar_stripping(monkeypatch):
    db = _FakeCustomDB()
    _wire_fake_auth(monkeypatch, db)
    client = TestClient(main.app)

    frq_row = client.post(
        "/api/teacher/custom-questions",
        json={"title": "Helmet CI", "category": "CI", "question_type": "free_response", "definition": _frq_rubric_def()},
        headers={"Authorization": "Bearer teacher-1"},
    ).json()["question"]
    topic = f"custom_{frq_row['id']}"

    db.tables["assessments"].append({
        "id": "hw-1",
        "class_id": "cls-1",
        "title": "HW 1",
        "type": "assignment",
        "is_active": True,
        "config": {"blocks": [{"id": "b1", "topic": topic, "count": 1}]},
    })
    db.tables["assessments"].append({
        "id": "test-1",
        "class_id": "cls-1",
        "title": "Unit Test",
        "type": "test",
        "is_active": True,
        "config": {"blocks": [{"id": "b1", "topic": topic, "count": 1}]},
    })

    # Unauthenticated -> 401
    assert client.get(f"/api/problem/custom?topic={topic}").status_code == 401
    # Student without assessment_id -> 403
    assert client.get(f"/api/problem/custom?topic={topic}", headers={"Authorization": "Bearer student-1"}).status_code == 403
    # Student attempting test via direct endpoint -> 403
    assert client.get(
        f"/api/problem/custom?topic={topic}&assessment_id=test-1",
        headers={"Authorization": "Bearer student-1"},
    ).status_code == 403
    # Student fetching assignment -> 200 with exemplar & solution stripped
    stu_res = client.get(
        f"/api/problem/custom?topic={topic}&assessment_id=hw-1",
        headers={"Authorization": "Bearer student-1"},
    )
    assert stu_res.status_code == 200
    body = stu_res.json()
    assert "exemplar" not in body
    assert "solution" not in body
    # Teacher preview -> includes exemplar
    t_res = client.get(f"/api/problem/custom?topic={topic}", headers={"Authorization": "Bearer teacher-1"})
    assert t_res.status_code == 200
    assert t_res.json().get("exemplar", {}).get("response")


def test_lock_grade_print_and_check_preview_custom_questions(monkeypatch):
    db = _FakeCustomDB()
    _wire_fake_auth(monkeypatch, db)
    client = TestClient(main.app)
    th = {"Authorization": "Bearer teacher-1"}
    sh = {"Authorization": "Bearer student-1"}

    q_ms = client.post(
        "/api/teacher/custom-questions",
        json={"title": "Levy Multi", "category": "Props", "question_type": "multi_step", "definition": _multistep_def()},
        headers=th,
    ).json()["question"]
    q_frq = client.post(
        "/api/teacher/custom-questions",
        json={"title": "Random Assign", "category": "Design", "question_type": "free_response", "definition": _frq_teacher_review_def()},
        headers=th,
    ).json()["question"]

    db.tables["assessments"].append({
        "id": "exam-custom",
        "class_id": "cls-1",
        "title": "Custom Exam",
        "type": "test",
        "is_active": True,
        "config": {
            "_submission_reset_version": "rv-1",
            "blocks": [
                {"id": "b1", "topic": f"custom_{q_ms['id']}", "title": "Levy Multi", "count": 1, "variation_mode": "same_prompt_same_numbers", "problem_seed": 77, "number_seed": 77, "test_submission_mode": "step_by_step"},
                {"id": "b2", "topic": f"custom_{q_frq['id']}", "title": "Random Assign", "count": 1, "test_submission_mode": "whole_question"},
            ],
        },
    })

    lock_res = client.post(
        "/api/student/assessments/exam-custom/lock-questions",
        json={"reset_version": "rv-1"},
        headers=sh,
    )
    assert lock_res.status_code == 200
    locked_problems = lock_res.json()["draft"]["state"]["locked_problems"]
    q1 = locked_problems["1"]["problem"]
    q2 = locked_problems["2"]["problem"]
    assert "expected" not in q1["steps"][0]
    assert "exemplar" not in q2
    assert "rubric_criteria" not in q2.get("data", {})

    # Grade short_text step (index 2) on Q1
    g_step = client.post(
        "/api/student/assessments/exam-custom/grade",
        json={"reset_version": "rv-1", "question_index": 1, "mode": "step", "step_index": 2, "answers": ["  REJECT  h0 "]},
        headers=sh,
    )
    assert g_step.status_code == 200
    assert g_step.json()["correct"] is True

    # Grade custom teacher-review FRQ on Q2
    g_frq = client.post(
        "/api/student/assessments/exam-custom/grade",
        json={"reset_version": "rv-1", "question_index": 2, "mode": "full_frq", "student_text": "Random assignment balances confounders."},
        headers=sh,
    )
    assert g_frq.status_code == 200
    assert g_frq.json()["pending_teacher_grade"] is True
    assert g_frq.json()["score"] == 0.0
    assert g_frq.json()["exemplar"] == {}

    # Printable worksheet & key includes custom questions
    printable = client.get("/api/teacher/assessments/exam-custom/printable", headers=th)
    assert printable.status_code == 200
    assert len(printable.json()["questions"]) == 2
    assert "Model Response" in printable.json()["questions"][1]["solution"]

    # Teacher check-preview for short_text and custom_frq
    compiled_ms = compile_custom_question(q_ms)
    chk_text = client.post(
        "/api/teacher/check-preview",
        json={"mode": "step", "problem": compiled_ms, "step_index": 2, "answers": ["reject h0"]},
        headers=th,
    )
    assert chk_text.status_code == 200
    assert chk_text.json()["correct"] is True

    compiled_frq = compile_custom_question(q_frq)
    chk_frq = client.post(
        "/api/teacher/check-preview",
        json={"mode": "full_frq", "problem": compiled_frq, "response_text": "Balances confounders."},
        headers=th,
    )
    assert chk_frq.status_code == 200
    assert chk_frq.json()["frq_result"]["pending_teacher_grade"] is True


# ---------------------------------------------------------------------------
# SQL migration & frontend wiring assertions
# ---------------------------------------------------------------------------

def test_custom_questions_migration_and_frontend_wiring():
    sql = (REPO_ROOT / "supabase" / "migrations" / "20261231000000_custom_questions.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS public.custom_questions" in sql
    assert "REVOKE ALL ON public.custom_questions FROM PUBLIC, anon" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "teacher_id = auth.uid()" in sql
    assert "results_release_mode" in sql
    assert "'config', '{}'::jsonb" in sql or "'config', '{}'::JSONB" in sql or "jsonb_build_object" in sql

    teacher_html = (REPO_ROOT / "app" / "templates" / "teacher.html").read_text(encoding="utf-8")
    builder_html = (REPO_ROOT / "app" / "templates" / "create_assessment.html").read_text(encoding="utf-8")
    app_js = (REPO_ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    assert "/static/custom_questions.js" in teacher_html
    assert "nav-questions-btn" in teacher_html
    assert "questions-view" in teacher_html
    assert "/static/custom_questions.js" in builder_html
    assert "topic.startsWith('custom_')" in app_js
    assert "/api/problem/custom" in app_js
    assert "exportCustomQuestionsJSON" in teacher_html
    assert "importCustomQuestionsJSON" in teacher_html
    assert "review-teacher-feedback" in app_js

    live_html = (REPO_ROOT / "app" / "templates" / "teacher_live.html").read_text(encoding="utf-8")
    assert "grade-by-question-panel" in live_html
    assert "results-needs-grading-pill" in live_html


def test_custom_question_image_validation_and_rendering():
    import base64

    tiny_png = base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")
    valid_url = f"data:image/png;base64,{tiny_png}"

    norm = normalize_custom_question_payload(
        "Image Q",
        "Visuals",
        "numeric",
        {
            "prompt": "Read the attached diagram.",
            "expected": [5],
            "image": {"data_url": valid_url, "alt": "Plot <script>alert(1)</script>"},
        },
    )
    compiled = compile_custom_question({"id": "q_img_1", **norm})
    assert '<figure class="custom-question-figure"' in compiled["prompt"]
    assert f'<img src="{valid_url}"' in compiled["prompt"]
    assert "&lt;script&gt;" in compiled["prompt"]
    assert "<script>" not in compiled["prompt"]

    # Reject disallowed MIME, bad base64, and oversized data URL
    oversized = "data:image/png;base64," + base64.b64encode(b"\x00" * 451_000).decode("ascii")
    for bad_url in [
        "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
        "https://evil.example/a.png",
        "data:image/png;base64,!!!not-base64!!!",
        oversized,
    ]:
        with pytest.raises(ValueError):
            normalize_custom_question_payload(
                "Bad Image",
                "Visuals",
                "numeric",
                {"prompt": "Test", "expected": [1], "image": {"data_url": bad_url}},
            )


@pytest.mark.parametrize(
    "chart_spec",
    [
        {"chart_type": "boxplot", "title": "Scores <script>", "x_label": "Pts & %", "y_label": "", "values": [60, 65, 70, 75, 80, 90]},
        {"chart_type": "histogram", "title": "Dist", "x_label": "X", "y_label": "Freq", "values": [1, 2, 2, 3, 4, 4, 4, 5]},
        {"chart_type": "dotplot", "title": "Dots", "x_label": "Count", "y_label": "", "values": [1, 1, 2, 3, 3, 3, 4]},
        {"chart_type": "scatterplot", "title": "XY", "x_label": "Hours", "y_label": "Score", "points": [[1, 50], [2, 60], [3, 72], [4, 80]]},
    ],
)
def test_custom_question_svg_charts_and_escaping(chart_spec):
    norm = normalize_custom_question_payload(
        "Chart Q",
        "Data",
        "numeric",
        {"prompt": "Use the chart.", "expected": [1], "chart_spec": chart_spec},
    )
    compiled = compile_custom_question({"id": "q_svg_1", **norm})
    assert '<svg viewBox="0 0 520 260"' in compiled["prompt"]
    assert 'role="img"' in compiled["prompt"]
    assert "<script>" not in compiled["prompt"]
    if "<script>" in chart_spec["title"]:
        assert "&lt;script&gt;" in compiled["prompt"]
    if "&" in chart_spec["x_label"]:
        assert "&amp;" in compiled["prompt"]


def test_custom_question_chart_validation_errors():
    for bad_spec in [
        {"chart_type": "pie", "values": [1, 2, 3]},
        {"chart_type": "boxplot", "values": [1, 2]},
        {"chart_type": "histogram", "values": [1, float("nan"), 3]},
        {"chart_type": "scatterplot", "points": [[1, 2], [3, 4]]},
    ]:
        with pytest.raises(ValueError):
            normalize_custom_question_payload(
                "Bad Chart",
                "Data",
                "numeric",
                {"prompt": "Bad chart", "expected": [1], "chart_spec": bad_spec},
            )


def test_custom_questions_batch_import_endpoint(monkeypatch):
    db = _FakeCustomDB()
    _wire_fake_auth(monkeypatch, db)
    client = TestClient(main.app)
    th = {"Authorization": "Bearer teacher-1"}

    good_items = [
        {"title": "Import 1", "category": "Props", "question_type": "numeric", "definition": _numeric_def()},
        {"title": "Import 2", "category": "Inference", "question_type": "multiple_choice", "definition": _mc_def()},
    ]
    res = client.post("/api/teacher/custom-questions/import", json={"questions": good_items}, headers=th)
    assert res.status_code == 200
    assert res.json()["imported_count"] == 2
    assert len(db.tables["custom_questions"]) == 2
    assert all(r["teacher_id"] == "teacher-1" for r in db.tables["custom_questions"])

    # Invalid item stops entire batch with 422
    bad_items = [
        {"title": "Good", "category": "Props", "question_type": "numeric", "definition": _numeric_def()},
        {"title": "Broken", "category": "Props", "question_type": "numeric", "definition": {"prompt": "", "expected": [1]}},
    ]
    bad_res = client.post("/api/teacher/custom-questions/import", json={"questions": bad_items}, headers=th)
    assert bad_res.status_code == 422
    assert "Question 2" in bad_res.json()["detail"]
    assert len(db.tables["custom_questions"]) == 2

    # Missing table -> 503
    db_missing = _FakeCustomDB(missing_custom=True)
    _wire_fake_auth(monkeypatch, db_missing)
    m_res = client.post("/api/teacher/custom-questions/import", json={"questions": good_items}, headers=th)
    assert m_res.status_code == 503


def test_teacher_override_comment_needs_grading_and_review(monkeypatch):
    from app.engine.assessment_views import build_student_submission_review

    db = _FakeCustomDB()
    _wire_fake_auth(monkeypatch, db)
    db.tables["profiles"] = [{"id": "student-1", "full_name": "Ada Lovelace", "email": "ada@example.com"}]
    task = {
        "id": "exam-frq",
        "class_id": "cls-1",
        "title": "FRQ Exam",
        "type": "test",
        "is_active": True,
        "config": {"results_release_mode": "full_review", "blocks": []},
    }
    db.tables["assessments"].append(task)
    db.tables["assessment_submissions"].append({
        "id": "sub-1",
        "assessment_id": "exam-frq",
        "student_id": "student-1",
        "status": "submitted",
        "score": 0,
        "responses": [{"questionIndex": 1, "correct": False, "score": 0.0, "answer": "My FRQ work."}],
        "details": {
            "server_total_questions": 1,
            "question_breakdown": [
                {"q_num": 1, "topic": "frq_prop", "title": "Prop FRQ", "points_earned": 0.0, "max_points": 1.0, "final_correct": False}
            ],
            "question_snapshots": {
                "1": {
                    "q_num": 1,
                    "topic": "frq_prop",
                    "title": "Prop FRQ",
                    "problem_mode": "full_frq",
                    "prompt": "Interpret the test.",
                    "score": 0.0,
                    "correct": False,
                    "completed": True,
                    "frq_response_text": "My FRQ work.",
                    "frq_evaluation": {"pending_teacher_grade": True, "score": 0.0},
                    "steps": [],
                }
            },
        },
        "submitted_at": "2026-12-31T00:00:00Z",
    })

    # Patch _FakeTable to support in_ for profiles lookup
    orig_eq = _FakeTable.eq

    def _in_(self, key, values):
        val_set = {str(v) for v in values}
        self._filters.append(("__in__", (key, val_set)))
        return self

    def _matches(self, row):
        for k, v in self._filters:
            if k == "__in__":
                if str(row.get(v[0])) not in v[1]:
                    return False
            elif str(row.get(k)) != str(v):
                return False
        return True

    monkeypatch.setattr(_FakeTable, "in_", _in_, raising=False)
    monkeypatch.setattr(_FakeTable, "_matches", _matches)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args, **_kwargs: None)

    client = TestClient(main.app)
    th = {"Authorization": "Bearer teacher-1"}

    # Initially 1 item needs grading
    res_before = client.get("/api/teacher/assessments/exam-frq/results", headers=th)
    assert res_before.status_code == 200
    assert res_before.json()[0]["needs_grading_count"] == 1
    assert res_before.json()[0]["questions"][0]["pending_teacher_grade"] is True

    # Override with score 3/4 and comment
    ov = client.post(
        "/api/teacher/assessments/exam-frq/students/student-1/submission-override",
        json={
            "question_index": 1,
            "earned_credit": False,
            "question_score": 0.75,
            "teacher_comment": "Great context; missing 10% check.",
        },
        headers=th,
    )
    assert ov.status_code == 200
    assert ov.json()["score"] == 75
    assert ov.json()["teacher_comment"] == "Great context; missing 10% check."
    assert ov.json()["questions"][0]["pending_teacher_grade"] is False

    # After override, needs_grading_count drops to 0
    res_after = client.get("/api/teacher/assessments/exam-frq/results", headers=th)
    assert res_after.status_code == 200
    assert res_after.json()[0]["needs_grading_count"] == 0
    assert res_after.json()[0]["questions"][0]["teacher_comment"] == "Great context; missing 10% check."

    # Question preview returns comment & pending=False
    prev = client.get("/api/teacher/assessments/exam-frq/students/student-1/questions/1?source=submission", headers=th)
    assert prev.status_code == 200
    assert prev.json()["teacher_comment"] == "Great context; missing 10% check."
    assert prev.json()["pending_teacher_grade"] is False

    # Student exam review payload includes teacher comment
    review = build_student_submission_review(task, db.tables["assessment_submissions"][0])
    assert review["questions"][0]["teacher_comment"] == "Great context; missing 10% check."
    assert review["questions"][0]["pending_teacher_grade"] is False
    _ = orig_eq


# ---------------------------------------------------------------------------
# Custom Question Editor UX upgrades (zero-AI authoring helpers)
# ---------------------------------------------------------------------------

def test_table_data_allows_blank_corner_header_and_rejects_all_blank_headers():
    norm = normalize_custom_question_payload(
        "Two-Way Table",
        "Probability",
        "numeric",
        {
            "prompt": "Find the joint count.",
            "expected": [18],
            "table_data": {
                "headers": ["", "Yes", "No", "Total"],
                "rows": [
                    ["Group A", "18", "12", "30"],
                    ["Group B", "10", "20", "30"],
                    ["Total", "28", "32", "60"],
                ],
            },
        },
    )
    assert norm["definition"]["table_data"]["headers"] == ["", "Yes", "No", "Total"]
    compiled = compile_custom_question({"id": "twoway01", **norm})
    assert compiled["table_data"]["headers"] == ["", "Yes", "No", "Total"]
    assert len(compiled["table_data"]["rows"]) == 3

    # All-blank headers with non-empty rows should be rejected
    with pytest.raises(ValueError, match="column headers"):
        normalize_custom_question_payload(
            "Broken Table",
            "Probability",
            "numeric",
            {
                "prompt": "Bad table.",
                "expected": [1],
                "table_data": {"headers": ["", ""], "rows": [["A", "1"]]},
            },
        )


def test_teacher_templates_load_mathlive():
    for tpl_name in ("teacher.html", "create_assessment.html"):
        html = (REPO_ROOT / "app" / "templates" / tpl_name).read_text(encoding="utf-8")
        assert "https://unpkg.com/mathlive" in html


def test_custom_question_editor_helpers_in_node():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to test custom_questions.js helpers")

    js_path = REPO_ROOT / "app" / "static" / "custom_questions.js"
    script = r"""
const assert = require('assert');
const fs = require('fs');

global.window = {};
global.document = {
    getElementById: () => null,
    createElement: () => ({ textContent: '', innerHTML: '', appendChild() {}, setAttribute() {} }),
    head: { appendChild() {} },
    body: { appendChild() {} },
};

eval(fs.readFileSync(process.argv[process.argv.length - 1], 'utf8'));
const h = window.CustomQuestionEditor._helpers;
assert(h, 'Expected CustomQuestionEditor._helpers');

// 1. Math delimiter detection & enclosing lookup
assert.strictEqual(h.isInsideInlineMath('hello \\(x + 1\\) world', 10), true);
assert.strictEqual(h.isInsideInlineMath('hello \\(x + 1\\) world', 16), false);
assert.strictEqual(h.isInsideInlineMath('block \\[a/b\\] outside', 9), true);
assert.strictEqual(h.isInsideInlineMath('escaped \\\\(not math', 15), false);
const enc = h.findEnclosingInlineMath('Compute \\(\\hat{p} = x/n\\) now.', 14);
assert(enc && enc.inner === '\\hat{p} = x/n');
assert.strictEqual(h.findEnclosingInlineMath('Compute \\(\\hat{p}\\) now.', 2), null);

// 2. Smart insertMathSnippet (auto-wrap outside math, bare inside math, selection wrapping)
function makeTa(value, start, end = start) {
    return {
        value,
        selectionStart: start,
        selectionEnd: end,
        focus() {},
        setSelectionRange(s, e) { this.selectionStart = s; this.selectionEnd = e; },
    };
}
const taOut = makeTa('Find ', 5);
h.insertMathSnippet(taOut, '\\hat{p}');
assert.strictEqual(taOut.value, 'Find \\(\\hat{p}\\)');

const taIn = makeTa('Find \\(x = \\)', 11);
h.insertMathSnippet(taIn, '\\hat{p}');
assert.strictEqual(taIn.value, 'Find \\(x = \\hat{p}\\)');

const taFrac = makeTa('Compute x+1', 8, 11);
h.insertMathSnippet(taFrac, '', { template: 'frac' });
assert.strictEqual(taFrac.value, 'Compute \\(\\frac{x+1}{b}\\)');

const taSqrt = makeTa('Compute np', 8, 10);
h.insertMathSnippet(taSqrt, '', { template: 'sqrt' });
assert.strictEqual(taSqrt.value, 'Compute \\(\\sqrt{np}\\)');

const taBold = makeTa('Note this word', 5, 9);
h.formatBoldSelection(taBold);
assert.strictEqual(taBold.value, 'Note **this** word');

// 3. Paste grid parser (TSV from Excel/Sheets and CSV with quotes)
assert.deepStrictEqual(
    h.parsePastedGrid('Group\tYes\tNo\r\nA\t12\t8\r\nB\t15\t5\r\n'),
    [['Group', 'Yes', 'No'], ['A', '12', '8'], ['B', '15', '5']]
);
assert.deepStrictEqual(
    h.parsePastedGrid('City,Count\n"Portland, OR",120\nSeattle,80'),
    [['City', 'Count'], ['Portland, OR', '120'], ['Seattle', '80']]
);

// 4. Auto-totals grid (calculates & is idempotent)
const baseGrid = {
    headers: ['', 'Yes', 'No'],
    rows: [['Group A', '18', '12'], ['Group B', '10', '20']],
};
const tot1 = h.computeAutoTotalsGrid(baseGrid);
assert.deepStrictEqual(tot1, {
    headers: ['', 'Yes', 'No', 'Total'],
    rows: [
        ['Group A', '18', '12', '30'],
        ['Group B', '10', '20', '30'],
        ['Total', '28', '32', '60'],
    ],
});
assert.deepStrictEqual(h.computeAutoTotalsGrid(tot1), tot1);

// Non-numeric text column stays blank in Total row
const mixedGrid = {
    headers: ['Group', 'Note', 'n'],
    rows: [['A', 'fast', '10'], ['B', 'slow', '15']],
};
const totMixed = h.computeAutoTotalsGrid(mixedGrid);
assert.deepStrictEqual(totMixed.rows[2], ['Total', '', '25', '25']);

// 5. Formula-to-LaTeX symbolic & substituted conversion
assert.strictEqual(h.formulaToLatex('{{x / n}}'), '\\frac{x}{n}');
assert.strictEqual(h.formulaToSubstitutedLatex('{{x / n}}', ['x', 'n']), '\\frac{ {{x}} }{ {{n}} }');
assert.strictEqual(h.formulaToLatex('round(sqrt(p0 * (1 - p0) / n), 4)'), '\\sqrt{\\frac{p_0 \\cdot (1 - p_0)}{n}}');

// 6. Zero-AI autoDraftSolution for all 4 question types
const dNum = h.autoDraftSolution({
    question_type: 'numeric',
    variables: [{ name: 'x' }, { name: 'n' }],
    num_expected: '{{x / n}}',
    num_tolerance: '0.002',
    hint: 'Divide successes by sample size.',
});
assert(dNum.includes('**Formula:** \\(\\frac{x}{n}\\)'));
assert(dNum.includes('\\frac{ {{x}} }{ {{n}} }'));
assert(dNum.includes('{{round(x / n, 4)}}'));
assert(dNum.includes('±0.002'));

const dMc = h.autoDraftSolution({
    question_type: 'multiple_choice',
    mc_options: ['Option A', 'Option B', 'Option C'],
    mc_correct_index: 1,
    hint: 'Matches the definition of p-value.',
});
assert(dMc.includes('**Correct Answer:** Option B'));
assert(dMc.includes('"Option A"'));
assert(dMc.includes('"Option C"'));

const dMs = h.autoDraftSolution({
    question_type: 'multi_step',
    variables: [{ name: 'x' }, { name: 'n' }],
    steps: [
        { label: 'Compute p̂', step_type: 'numeric', expected_text: '{{x / n}}', tolerance: '0.002', hint: 'x / n' },
        { label: 'Parameter', step_type: 'multiple_choice', options: ['p', 'μ'], correct_index: 0, hint: '' },
        { label: 'Decision', step_type: 'short_text', expected_text: 'reject H0, reject', hint: '' },
    ],
});
assert(dMs.includes('**Step 1 — Compute p̂:**'));
assert(dMs.includes('**Step 2 — Parameter:**'));
assert(dMs.includes('Select **p**.'));
assert(dMs.includes('**Step 3 — Decision:**'));
assert(dMs.includes('**reject H0**'));

const dFrq = h.autoDraftSolution({
    question_type: 'free_response',
    frq_grading_mode: 'rubric_keywords',
    frq_criteria: [{ label: 'Context', keywords_text: 'voters, proportion', min_matches: 2 }],
    frq_exemplar: 'We are 95% confident...',
    hint: 'Include units.',
});
assert(dFrq.includes('**Scoring Checklist:**'));
assert(dFrq.includes('Context'));
assert(dFrq.includes('Model Exemplar above'));
"""
    res = subprocess.run([node, "-e", script, "--", str(js_path)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Helper tests failed:\n{res.stdout}\n{res.stderr}"


