import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import main
from app.engine.assessment_grading import (
    compute_server_assessment_score,
    evaluate_student_numeric_input,
    sanitize_draft_for_student_test,
    sanitize_problem_for_student_test,
)
from tests.test_assessment_experience import FakeDB


def _collect_forbidden_keys(obj, forbidden, path=""):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path}.{k}" if path else str(k)
            if k in forbidden:
                hits.append(sub)
            hits.extend(_collect_forbidden_keys(v, forbidden, sub))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(_collect_forbidden_keys(item, forbidden, f"{path}[{i}]"))
    return hits


def _sample_multistep_problem():
    return {
        "title": "One-Sample z-Test",
        "prompt": "A survey of 100 students found 62 prefer morning classes. Test H0: p = 0.5 vs Ha: p > 0.5 at alpha = 0.05.",
        "solution": "<p>Worked teacher solution: z = 2.40, p = 0.0082, reject H0.</p>",
        "metadata": {
            "confidence": 95,
            "alpha": 0.05,
            "expected_pval": 0.0082,
            "expected_alpha": 0.05,
            "expected_decision": "reject",
            "alternative": ">",
            "alternative_statement": "more than 50% of students prefer morning classes",
            "parameter_description": "the true proportion of students who prefer morning classes",
            "stat": 2.40,
        },
        "data": {
            "topic": "ht_prop_one",
            "is_test": True,
            "p_val": 0.0082,
            "z_score": 2.40,
        },
        "steps": [
            {
                "step_num": 1,
                "label": "Test Statistic",
                "input_type": "compound",
                "tolerance": 0.01,
                "inputs": [{"id": "z", "label": "z", "expected": [2.40], "tolerance": 0.01}],
            },
            {
                "step_num": 2,
                "label": "P-value",
                "components": [{"id": "stage-pval", "label": "p-value", "tolerance": 0.005}],
            },
            {
                "step_num": 3,
                "label": "Conclusion",
                "components": [
                    {
                        "id": "conclusion-decision",
                        "type": "select",
                        "options": ["Reject H0", "Fail to reject H0"],
                        "expected": ["Reject H0"],
                    }
                ],
            },
        ],
    }


def _sample_single_problem():
    return {
        "title": "Standard Error",
        "prompt": "Compute 12 / sqrt(16).",
        "expected_answers": [3.0],
        "tolerance": 0.01,
        "solution": "<p>12 / 4 = 3</p>",
    }


def test_evaluate_student_numeric_input_and_safety():
    assert evaluate_student_numeric_input("42") == 42.0
    assert evaluate_student_numeric_input("-3.14") == -3.14
    assert evaluate_student_numeric_input("25%") == 0.25
    assert evaluate_student_numeric_input("3/4") == 0.75
    assert evaluate_student_numeric_input("12/sqrt(16)") == 3.0
    assert evaluate_student_numeric_input("√(9)") == 3.0
    assert evaluate_student_numeric_input("2^3") == 8.0
    assert evaluate_student_numeric_input("3²") == 9.0
    assert evaluate_student_numeric_input(r"\frac{12}{\sqrt{16}}") == 3.0
    assert evaluate_student_numeric_input(r"2 \cdot 3") == 6.0
    assert evaluate_student_numeric_input(r"\left(1+2\right)/3") == 1.0
    assert evaluate_student_numeric_input("2(3+1)") == 8.0

    # Unsafe / invalid inputs must safely return None
    assert evaluate_student_numeric_input("") is None
    assert evaluate_student_numeric_input("abc") is None
    assert evaluate_student_numeric_input("1/0") is None
    assert evaluate_student_numeric_input("2^10000") is None
    assert evaluate_student_numeric_input("__import__('os').system('id')") is None


def test_sanitize_problem_and_draft_strips_all_answer_keys():
    raw = _sample_multistep_problem()
    sanitized = sanitize_problem_for_student_test(raw)

    assert sanitized["_server_graded"] is True
    assert sanitized["metadata"]["frq_conclusion_eligible"] is True
    assert sanitized["metadata"]["alpha"] == 0.05
    assert sanitized["data"]["topic"] == "ht_prop_one"
    assert sanitized["data"]["is_test"] is True

    forbidden = {
        "expected",
        "expected_answers",
        "answer",
        "solution",
        "exemplar",
        "model_conclusion",
        "expected_pval",
        "expected_alpha",
        "expected_decision",
        "alternative",
        "alternative_statement",
        "parameter_description",
        "stat",
        "p_val",
        "z_score",
    }
    assert _collect_forbidden_keys(sanitized, forbidden) == []
    # Original object must remain untouched
    assert raw["solution"]
    assert raw["steps"][0]["inputs"][0]["expected"] == [2.40]

    draft_row = {
        "assessment_id": "assess-1",
        "state": {
            "_server_grades": {"1": {"score": 1.0}},
            "locked_problems": {"1": {"problem": raw}},
            "questionsState": [{"problem": raw, "solutionHtml": "<p>secret</p>"}],
            "blockStates": [{"cachedProblem": raw}],
        },
    }
    clean_row = sanitize_draft_for_student_test(draft_row)
    assert "_server_grades" not in clean_row["state"]
    assert "solutionHtml" not in clean_row["state"]["questionsState"][0]
    assert _collect_forbidden_keys(clean_row, forbidden | {"_server_grades"}) == []


def test_live_assessment_hides_answer_keys_while_teacher_preview_keeps_them(monkeypatch):
    cfg = {
        "blocks": [
            {
                "id": "b1",
                "topic": "ht_prop_one",
                "count": 1,
                "mode": "no_hints",
                "test_submission_mode": "whole_question",
                "test_reveal_after_exhausted": False,
            }
        ]
    }
    db = FakeDB(config=cfg, assessment_type="test")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_multistep_problem())

    client = TestClient(main.app)
    forbidden = {
        "expected",
        "expected_answers",
        "answer",
        "solution",
        "exemplar",
        "model_conclusion",
        "expected_pval",
        "_server_grades",
    }

    # 1. lock-questions strips answer keys in student response
    lock_res = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer student-tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 1}},
    )
    assert lock_res.status_code == 200, lock_res.text
    lock_body = lock_res.json()
    assert lock_body["locked_problems"]["1"]["problem"]["_server_graded"] is True
    assert _collect_forbidden_keys(lock_body, forbidden) == []

    # 2. GET /draft strips answer keys in student response
    get_res = client.get(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
    )
    assert get_res.status_code == 200, get_res.text
    assert _collect_forbidden_keys(get_res.json(), forbidden) == []

    # 3. Stored DB row & Teacher Preview STILL have full expected & solution
    preview_res = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/1",
        headers={"Authorization": "Bearer teacher-tok"},
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_body = preview_res.json()
    assert "Worked teacher solution" in (preview_body.get("solution") or "")
    assert preview_body["steps"][0]["expected"] == ["z: 2.4"]

    # 4. Trigger 409 teacher_updated on PUT /draft -> response draft is also sanitized
    db.drafts[0]["state"]["teacher_revision"] = 2
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
        json={"reset_version": None, "state": {"teacher_revision": 0, "currentIndex": 1}},
    )
    assert put_res.status_code == 409, put_res.text
    assert _collect_forbidden_keys(put_res.json(), forbidden) == []

    # 5. Assignments (type == 'assignment') are NOT stripped
    assign_db = FakeDB(config=cfg, assessment_type="assignment")
    assign_db.drafts.append({
        "assessment_id": "assess-1",
        "student_id": "student-1",
        "reset_version": None,
        "state": {"questionsState": [{"problem": _sample_multistep_problem()}]},
        "updated_at": "2026-12-11T12:00:00Z",
    })
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (assign_db, SimpleNamespace(id="student-1")))
    assign_res = client.get(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["draft"]["state"]["questionsState"][0]["problem"]["solution"]


def test_server_grade_whole_question_step_single_and_reveal_policy(monkeypatch):
    cfg = {
        "blocks": [
            {
                "id": "b1",
                "topic": "ht_prop_one",
                "count": 1,
                "mode": "no_hints",
                "test_submission_mode": "whole_question",
                "test_reveal_after_exhausted": False,
            },
            {
                "id": "b2",
                "topic": "ht_prop_one",
                "count": 1,
                "mode": "no_hints",
                "test_submission_mode": "step_by_step",
                "test_reveal_after_exhausted": True,
            },
            {
                "id": "b3",
                "topic": "single_calc",
                "count": 1,
                "mode": "no_hints",
            },
        ]
    }
    db = FakeDB(config=cfg, assessment_type="test")
    problems = [_sample_multistep_problem(), _sample_multistep_problem(), _sample_single_problem()]
    gen_iter = iter(problems)
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: next(gen_iter))

    client = TestClient(main.app)
    lock_res = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 3}},
    )
    assert lock_res.status_code == 200

    # Q1 whole_question (reveal=False): Attempt 1 -> Step 0 right, Step 1 wrong, Step 2 right
    g1 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={
            "question_index": 1,
            "mode": "whole_question",
            "step_answers": {"0": ["2.40"], "1": ["0.5"], "2": ["Reject H0"]},
        },
    )
    assert g1.status_code == 200, g1.text
    steps1 = {s["step_index"]: s for s in g1.json()["steps"]}
    assert steps1[0]["correct"] is True and steps1[0]["resolved"] is True
    assert steps1[1]["correct"] is False and steps1[1]["resolved"] is False and steps1[1]["attempts_used"] == 1
    assert steps1[1]["reveal_expected"] is None
    assert steps1[2]["correct"] is True and steps1[2]["resolved"] is True

    # Q1 whole_question Attempt 2: Step 1 still wrong -> exhausted, reveal_expected stays None because reveal=False
    g2 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={
            "question_index": 1,
            "mode": "whole_question",
            "step_answers": {"1": ["0.9"]},
        },
    )
    assert g2.status_code == 200
    steps2 = {s["step_index"]: s for s in g2.json()["steps"]}
    assert steps2[1]["exhausted"] is True and steps2[1]["resolved"] is True
    assert steps2[1]["reveal_expected"] is None
    assert g2.json()["all_resolved"] is True
    assert abs(g2.json()["question_score"] - (2.0 / 3.0)) < 1e-6

    # Q2 step_by_step (reveal=True): Attempt 1 wrong -> no reveal; Attempt 2 wrong -> reveals 2.4
    s1 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 2, "mode": "step", "step_index": 0, "answers": ["0.5"]},
    )
    assert s1.status_code == 200
    assert s1.json()["correct"] is False
    assert s1.json()["exhausted"] is False
    assert s1.json()["reveal_expected"] is None

    s2 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 2, "mode": "step", "step_index": 0, "answers": ["0.1"]},
    )
    assert s2.status_code == 200
    assert s2.json()["exhausted"] is True
    assert s2.json()["reveal_expected"] == "2.4"

    # Q3 single mode with math expression
    single_res = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 3, "mode": "single", "user_answer": "12/sqrt(16)"},
    )
    assert single_res.status_code == 200
    assert single_res.json()["correct"] is True
    assert single_res.json()["score"] == 1.0


def test_server_grade_frq_conclusion_and_full_frq(monkeypatch):
    cfg = {
        "blocks": [
            {"id": "b1", "topic": "ht_prop_one", "count": 1, "mode": "no_hints"},
            {"id": "b2", "topic": "frq_prop_test", "count": 1, "mode": "no_hints", "frq_retry_mode": "revision"},
        ]
    }
    db = FakeDB(config=cfg, assessment_type="test")
    full_frq_prob = {
        "title": "Full FRQ",
        "prompt": "Perform a full significance test.",
        "problem_mode": "full_frq",
        "data": {"topic": "frq_prop_test", "is_test": True, "p_val": 0.01},
        "exemplar": {"state": "secret state", "plan": "secret plan", "do": "secret do", "conclude": "secret conclude"},
    }
    gen_iter = iter([_sample_multistep_problem(), full_frq_prob])
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: next(gen_iter))
    monkeypatch.setattr(
        main,
        "evaluate_full_frq",
        lambda payload: {
            "passed": payload["attempt"] >= 2,
            "score_code": "E" if payload["attempt"] >= 2 else "P",
            "sections": {
                "state": {"score_code": "E", "score_label": "Full Credit", "feedback": "Good"},
                "plan": {"score_code": "E" if payload["attempt"] >= 2 else "I", "score_label": "Credit", "feedback": "Plan"},
                "do": {"score_code": "E", "score_label": "Full Credit", "feedback": "Good"},
                "conclude": {"score_code": "E", "score_label": "Full Credit", "feedback": "Good"},
            },
            "exemplar": payload["problem"]["exemplar"],
            "model_conclusion": "secret model conclusion",
        },
    )

    client = TestClient(main.app)
    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    ).status_code == 200

    # FRQ conclusion step graded on server without student sending expected_pval/keywords
    conc_res = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={
            "question_index": 1,
            "mode": "frq_conclusion",
            "step_index": 2,
            "student_text": "Because the p-value of 0.0082 is less than alpha = 0.05, we reject H0. There is convincing evidence that the true proportion of students who prefer morning classes is greater than 0.5.",
            "student_p_val": 0.0082,
        },
    )
    assert conc_res.status_code == 200, conc_res.text
    conc_body = conc_res.json()
    assert conc_body["passed"] is True
    assert conc_body["score_code"] == "E"
    assert conc_body["model_conclusion"] == ""  # Never leaked during live test

    # Full FRQ Attempt 1 (not finished) -> exemplar must be stripped
    frq1 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 2, "mode": "full_frq", "student_text": "Draft attempt"},
    )
    assert frq1.status_code == 200, frq1.text
    assert frq1.json()["exemplar"] == {}
    assert frq1.json()["attempts_used"] == 1
    assert abs(frq1.json()["score"] - 0.75) < 1e-6

    # Full FRQ Attempt 2 (passed & finished) -> full score recorded
    frq2 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 2, "mode": "full_frq", "student_text": "Revised full response"},
    )
    assert frq2.status_code == 200, frq2.text
    assert frq2.json()["passed"] is True
    assert frq2.json()["score"] == 1.0


def test_server_grades_tamper_protection_and_authoritative_submission_score(monkeypatch):
    cfg = {
        "blocks": [
            {"id": "b1", "topic": "single_calc", "count": 2, "mode": "no_hints"},
        ]
    }
    class SubmissionFakeDB(FakeDB):
        def rpc(self, name, params):
            if name == "submit_assessment_with_details":
                self.submissions.append({
                    "assessment_id": params["p_assessment_id"],
                    "score": params["p_score"],
                    "responses": params["p_responses"],
                    "details": params["p_details"],
                })
                return SimpleNamespace(execute=lambda: SimpleNamespace(data={"status": "submitted"}))
            return super().rpc(name, params)

    db = SubmissionFakeDB(config=cfg, assessment_type="test")
    db.auth = SimpleNamespace(get_user=lambda _tok: SimpleNamespace(user=SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_single_problem())

    client = TestClient(main.app)
    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    ).status_code == 200

    # Student gets Q1 right (1.0) and Q2 wrong (0.0)
    assert client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 1, "mode": "single", "user_answer": "3"},
    ).json()["correct"] is True
    assert client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 2, "mode": "single", "user_answer": "999"},
    ).json()["correct"] is False

    # Student tries to forge _server_grades via PUT /draft
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer tok"},
        json={
            "reset_version": None,
            "state": {
                "totalQuestions": 2,
                "_server_grades": {"1": {"score": 1.0}, "2": {"score": 1.0}},
            },
        },
    )
    assert put_res.status_code == 200, put_res.text
    # Server must NOT allow client PUT /draft to overwrite _server_grades
    assert db.drafts[0]["state"]["_server_grades"]["2"]["score"] == 0.0

    # Student submits Assessment with forged score: 100
    sub_res = client.post(
        "/api/student/submissions",
        headers={"Authorization": "Bearer tok"},
        json={
            "assessment_id": "assess-1",
            "score": 100,
            "responses": [{"questionIndex": 1, "correct": True}, {"questionIndex": 2, "correct": True}],
            "details": {"question_breakdown": []},
            "reset_version": None,
        },
    )
    assert sub_res.status_code == 200, sub_res.text
    sub_body = sub_res.json()
    assert sub_body["server_graded"] is True
    assert sub_body["score"] == 50
    assert sub_body["earned_points"] == 1.0
    assert sub_body["total_questions"] == 2
    assert db.submissions[0]["score"] == 50
    assert db.submissions[0]["details"]["server_graded"] is True


def test_teacher_reset_and_extra_attempt_update_server_grades(monkeypatch):
    cfg = {
        "blocks": [
            {"id": "b1", "topic": "ht_prop_one", "count": 1, "mode": "no_hints", "max_step_attempts": 1},
        ]
    }
    db = FakeDB(config=cfg, assessment_type="test")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_multistep_problem())

    client = TestClient(main.app)
    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 1}},
    ).status_code == 200

    # Exhaust Step 0 (max_step_attempts=1) with wrong answer
    first_try = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 1, "mode": "step", "step_index": 0, "answers": ["0.0"]},
    )
    assert first_try.status_code == 200
    assert first_try.json()["resolved"] is True
    assert first_try.json()["earned_credit"] is False

    # Teacher grants +1 extra attempt -> unlocks Step 0 in _server_grades
    extra_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/extra-attempt",
        headers={"Authorization": "Bearer teacher-tok"},
        json={"question_index": 1, "delta": 1},
    )
    assert extra_res.status_code == 200, extra_res.text

    # Student can now submit the right answer and earn credit!
    retry = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer tok"},
        json={"question_index": 1, "mode": "step", "step_index": 0, "answers": ["2.40"]},
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["correct"] is True
    assert retry.json()["earned_credit"] is True
    assert retry.json()["attempts_used"] == 2
    assert retry.json()["max_attempts"] == 2

    # Teacher resets Q1 -> clears _server_grades["1"]
    reset_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/reset-question",
        headers={"Authorization": "Bearer teacher-tok"},
        json={"question_index": 1},
    )
    assert reset_res.status_code == 200, reset_res.text
    assert "1" not in (db.drafts[0]["state"].get("_server_grades") or {})


def test_frontend_app_js_server_graded_whole_question_step_and_single():
    node = shutil.which("node")
    assert node, "Node.js is required to test app.js server-graded paths"
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")

    script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');

function sliceFn(startMarker, endMarker) {
    const start = src.indexOf(startMarker);
    assert(start >= 0, 'Missing ' + startMarker);
    const end = src.indexOf(endMarker, start);
    assert(end > start, 'Missing ' + endMarker);
    return src.slice(start, end);
}

const usesHelperCode = sliceFn('function usesServerAssessmentGrading(', 'function updateTaskRunnerUI()');
const submitTestCode = sliceFn('async function submitTestQuestion()', 'async function submitStage(idx)');
const submitStageCode = sliceFn('async function submitStage(idx)', 'function showStageInputWarning(');
const submitSingleCode = sliceFn('async function submitSingleAnswer()', 'function targetedStepTopic(');

class FakeEl {
    constructor(id = '', value = '') {
        this.id = id;
        this.value = value;
        this.disabled = false;
        this.textContent = '';
        this.innerHTML = '';
        this.className = '';
        this.style = {};
        this.classList = { contains: () => false, add: () => {}, remove: () => {}, toggle: () => {} };
    }
    matches() { return false; }
}

const dom = new Map();
const makeEl = (id, value = '') => { const el = new FakeEl(id, value); dom.set(id, el); return el; };

// Sanitized problem: NO expected / expected_answers / solution!
const sanitizedProblem = {
    _server_graded: true,
    steps: [
        { step_num: 1, label: 'Step 1', inputs: [{ id: 's1' }] },
        { step_num: 2, label: 'Step 2', inputs: [{ id: 'a' }, { id: 'b' }] },
    ]
};

makeEl('s0-s1', '10');
makeEl('s1-a', '99');
makeEl('s1-b', '5');
for (const i of [0, 1]) {
    makeEl(`stage-attempts-${i}`);
    makeEl(`stage-status-${i}`);
    makeEl(`stage-box-${i}`);
    makeEl(`stage-reveal-${i}`);
    makeEl(`stage-input-warning-${i}`);
    makeEl(`stage-btn-${i}`);
}
makeEl('test-submit-answer');
makeEl('feedback-banner');
makeEl('answer-input', '12/sqrt(16)');
makeEl('submit-btn');

const serverCalls = [];
const fakeFetch = async (url, opts) => {
    const body = JSON.parse(opts.body);
    serverCalls.push({ url, body });
    if (body.mode === 'whole_question') {
        if (body.step_answers['1']?.[0] === '99') {
            return {
                ok: true,
                json: async () => ({
                    steps: [
                        { step_index: 0, correct: true, attempts_used: 1, max_attempts: 2, exhausted: false, resolved: true, earned_credit: true, reveal_expected: null },
                        { step_index: 1, correct: false, attempts_used: 1, max_attempts: 2, exhausted: false, resolved: false, earned_credit: false, reveal_expected: null },
                    ],
                    all_resolved: false,
                    question_score: 0.5,
                })
            };
        }
        return {
            ok: true,
            json: async () => ({
                steps: [
                    { step_index: 0, already_resolved: true, correct: true, attempts_used: 1, max_attempts: 2, exhausted: false, resolved: true, earned_credit: true, reveal_expected: null },
                    { step_index: 1, correct: false, attempts_used: 2, max_attempts: 2, exhausted: true, resolved: true, earned_credit: false, reveal_expected: '20, 5' },
                ],
                all_resolved: true,
                question_score: 0.5,
            })
        };
    }
    if (body.mode === 'step') {
        return {
            ok: true,
            json: async () => ({
                correct: false, attempts_used: 2, max_attempts: 2, exhausted: true, resolved: true, earned_credit: false, reveal_expected: '42'
            })
        };
    }
    if (body.mode === 'single') {
        return { ok: true, json: async () => ({ correct: true, score: 1.0 }) };
    }
    throw new Error('Unexpected mode ' + body.mode);
};

let finalized = [];
const taskState = {
    active: true,
    taskId: 'assess-1',
    taskType: 'test',
    isPreview: false,
    isVerifying: false,
    currentIndex: 1,
    resetVersion: 'v1',
    questionsState: [{ attempted: false, completed: false }]
};

const runner = new Function(
    'activeTaskState', 'currentProblem', 'currentSession', 'fetch', 'document', 'state',
    'validateProbabilityTreeInputs', 'getStageInputDefinitions', 'getStageControlId', 'getStageControlElements',
    'trackAnswerControl', 'isUnansweredRequiredControl', 'showMissingAnswerWarning',
    'showStageInputWarning', 'isSelectDefinition', 'getStageControlValue', 'evaluateMathInput',
    'shouldRevealExhaustedTestStep', 'getAllowedStepAttempts', 'updateAttemptsBadge',
    'setStageControlDisabled', 'captureTaskQuestionState', 'renderTaskNavigationChips',
    'persistActiveSession', 'saveTestDraftToServer', 'updateCurrentTopicName', 'updateStageBlueprint',
    'unlockNextStage', 'finalizeProblem', 'supportsLiveTaskDraft',
    `let currentQuestionAnswers = [];
     let currentStageIdx = 0;
     let hadStageMistake = false;
     let currentStepAttemptStates = [
         { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false },
         { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false },
     ];
     ${usesHelperCode}
     ${submitTestCode}
     ${submitStageCode}
     ${submitSingleCode}
     return { usesServerAssessmentGrading, submitTestQuestion, submitStage, submitSingleAnswer, getStates: () => currentStepAttemptStates, resetStates: s => { currentStepAttemptStates = s; } };`
)(
    taskState,
    sanitizedProblem,
    { access_token: 'tok-123' },
    fakeFetch,
    { getElementById: id => dom.get(id) || null },
    { selectedTopic: 'ht_prop_one' },
    () => true,
    step => step.inputs,
    (stepIdx, def) => `s${stepIdx}-${def.id}`,
    (stepIdx, step) => step.inputs.map(def => dom.get(`s${stepIdx}-${def.id}`)),
    () => {},
    el => !el.value.trim(),
    () => {},
    (idx, msg) => { dom.get(`stage-input-warning-${idx}`).textContent = msg; },
    () => false,
    el => el.value,
    v => v === '12/sqrt(16)' ? 3 : Number(v),
    () => false,
    () => 2,
    (el, used, max) => { el.textContent = `${used}/${max}`; },
    (el, disabled) => { el.disabled = disabled; },
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    async (ok, answers, score) => { finalized.push({ ok, answers, score }); },
    () => true
);

(async () => {
    assert.equal(runner.usesServerAssessmentGrading(), true);

    // 1. Whole-question Attempt 1: Step 0 right, Step 1 wrong (amber, no reveal)
    await runner.submitTestQuestion();
    assert.equal(serverCalls.length, 1);
    assert.equal(serverCalls[0].url, '/api/student/assessments/assess-1/grade');
    assert.equal(serverCalls[0].body.mode, 'whole_question');
    assert.equal(dom.get('s0-s1').disabled, true);
    assert.equal(dom.get('s1-a').style.borderColor, '#d97706');
    assert.equal(dom.get('s1-b').style.borderColor, '#d97706');
    assert.equal(dom.get('stage-reveal-1').textContent, '');

    // 2. Whole-question Attempt 2: Step 1 exhausted -> displays server reveal_expected ('20, 5')
    dom.get('s1-a').value = '88';
    await runner.submitTestQuestion();
    assert.equal(serverCalls.length, 2);
    assert(dom.get('stage-reveal-1').textContent.includes('20, 5'));
    assert.equal(finalized.length, 1);
    assert.equal(finalized[0].score, 0.5);

    // 3. Step-by-step mode exhausted -> uses server reveal_expected ('42')
    runner.resetStates([
        { attemptsUsed: 1, maxAttempts: 2, firstAttemptCorrect: false, resolved: false, earnedCredit: false, frqEnabled: false }
    ]);
    dom.get('s0-s1').disabled = false;
    await runner.submitStage(0);
    assert.equal(serverCalls[2].body.mode, 'step');
    assert(dom.get('stage-reveal-0').textContent.includes('42'));

    // 4. Single-input mode -> grades on server without expected_answers
    await runner.submitSingleAnswer();
    assert.equal(serverCalls[3].body.mode, 'single');
    assert.equal(serverCalls[3].body.user_answer, '12/sqrt(16)');
    assert.equal(finalized[1].ok, true);
})().catch(err => {
    console.error(err);
    process.exit(1);
});
"""
    result = subprocess.run(
        [node, "-e", script],
        input=app_js,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_assessment_timer_unit_and_config_validation():
    from datetime import datetime, timedelta, timezone
    import pytest
    from fastapi import HTTPException
    from app.engine.assessment_grading import compute_assessment_timer

    # Config validation via _prepare_access_code
    assert main._prepare_access_code({"time_limit_minutes": 45}, "test")["time_limit_minutes"] == 45
    assert main._prepare_access_code({"time_limit_minutes": ""}, "test")["time_limit_minutes"] is None
    assert main._prepare_access_code({"time_limit_minutes": None}, "test")["time_limit_minutes"] is None
    assert "time_limit_minutes" not in main._prepare_access_code({"time_limit_minutes": 45}, "assignment")
    for bad in (0, -5, 481, 12.5, "abc", True):
        with pytest.raises(HTTPException) as exc:
            main._prepare_access_code({"time_limit_minutes": bad}, "test")
        assert exc.value.status_code == 422

    # Untimed or non-test returns None
    assert compute_assessment_timer({"type": "assignment", "config": {"time_limit_minutes": 30}}, {}) is None
    assert compute_assessment_timer({"type": "test", "config": {}}, {}) is None

    # Active timer + extra time + grace window + hard expiry
    base_now = datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)
    task = {"type": "test", "config": {"time_limit_minutes": 30}}
    state = {"_started_at": base_now.isoformat(), "_extra_time_minutes": 10}

    mid = compute_assessment_timer(task, state, now=base_now + timedelta(minutes=25))
    assert mid["total_limit_minutes"] == 40
    assert mid["remaining_seconds"] == 15 * 60
    assert mid["expired"] is False and mid["hard_expired"] is False

    # 10s past expiry -> expired (UI submits), still within 15s server grace window
    grace = compute_assessment_timer(task, state, now=base_now + timedelta(minutes=40, seconds=10))
    assert grace["remaining_seconds"] == 0
    assert grace["expired"] is True
    assert grace["hard_expired"] is False

    # 20s past expiry -> hard_expired (server rejects /grade)
    hard = compute_assessment_timer(task, state, now=base_now + timedelta(minutes=40, seconds=20))
    assert hard["expired"] is True
    assert hard["hard_expired"] is True


def test_server_enforced_time_limit_extra_time_and_submission(monkeypatch):
    from datetime import datetime, timedelta, timezone

    cfg = {
        "time_limit_minutes": 30,
        "blocks": [{"id": "b1", "topic": "single_calc", "count": 2, "mode": "no_hints"}],
    }

    class TimedSubmissionDB(FakeDB):
        def rpc(self, name, params):
            if name == "submit_assessment_with_details":
                self.submissions.append({
                    "assessment_id": params["p_assessment_id"],
                    "score": params["p_score"],
                    "details": params["p_details"],
                })
                return SimpleNamespace(execute=lambda: SimpleNamespace(data={"status": "submitted"}))
            return super().rpc(name, params)

    db = TimedSubmissionDB(config=cfg, assessment_type="test")
    db.auth = SimpleNamespace(get_user=lambda _tok: SimpleNamespace(user=SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_single_problem())

    client = TestClient(main.app)

    # 1. lock-questions stamps _started_at and returns active timer
    lock_res = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers={"Authorization": "Bearer student-tok"},
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    )
    assert lock_res.status_code == 200, lock_res.text
    lock_body = lock_res.json()
    assert lock_body["timer"]["time_limit_minutes"] == 30
    assert lock_body["timer"]["remaining_seconds"] > 29 * 60
    assert "_started_at" not in lock_body["draft"]["state"]
    original_started = db.drafts[0]["state"]["_started_at"]
    assert original_started

    # 2. Student cannot forge _started_at or _extra_time_minutes via PUT /draft
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
        json={
            "reset_version": None,
            "state": {
                "totalQuestions": 2,
                "_started_at": "2099-01-01T00:00:00+00:00",
                "_extra_time_minutes": 120,
            },
        },
    )
    assert put_res.status_code == 200
    assert db.drafts[0]["state"]["_started_at"] == original_started
    assert not db.drafts[0]["state"].get("_extra_time_minutes")

    # 3. Grade Q1 while time remains -> succeeds
    g1 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer student-tok"},
        json={"question_index": 1, "mode": "single", "user_answer": "3"},
    )
    assert g1.status_code == 200 and g1.json()["correct"] is True

    # 4. Simulate time expiring 35 minutes ago -> /grade is rejected with 403
    db.drafts[0]["state"]["_started_at"] = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
    g2_expired = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer student-tok"},
        json={"question_index": 2, "mode": "single", "user_answer": "3"},
    )
    assert g2_expired.status_code == 403
    assert "Time limit expired" in g2_expired.json()["detail"]

    # 5. Teacher views in-progress live feed (sees time_limit_minutes & expired timer) and grants +15m
    live_res = client.get(
        "/api/teacher/assessments/assess-1/in-progress",
        headers={"Authorization": "Bearer teacher-tok"},
    )
    assert live_res.status_code == 200
    assert live_res.json()["time_limit_minutes"] == 30
    assert live_res.json()["drafts"][0]["timer"]["expired"] is True

    extra_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/extra-time",
        headers={"Authorization": "Bearer teacher-tok"},
        json={"minutes": 15},
    )
    assert extra_res.status_code == 200, extra_res.text
    assert extra_res.json()["extra_time_minutes"] == 15
    assert extra_res.json()["teacher_revision"] == 1
    assert extra_res.json()["timer"]["expired"] is False
    assert extra_res.json()["timer"]["remaining_seconds"] > 9 * 60

    # 6. Student can now grade Q2 after receiving extra time!
    g2_ok = client.post(
        "/api/student/assessments/assess-1/grade",
        headers={"Authorization": "Bearer student-tok"},
        json={"question_index": 2, "mode": "single", "user_answer": "3"},
    )
    assert g2_ok.status_code == 200 and g2_ok.json()["correct"] is True

    # 7. Even if time expires again before final submit, submission still succeeds & flags time_expired
    db.drafts[0]["state"]["_started_at"] = (datetime.now(timezone.utc) - timedelta(minutes=60)).isoformat()
    sub_res = client.post(
        "/api/student/submissions",
        headers={"Authorization": "Bearer student-tok"},
        json={
            "assessment_id": "assess-1",
            "score": 0,
            "responses": [],
            "details": {"question_breakdown": []},
            "reset_version": None,
        },
    )
    assert sub_res.status_code == 200, sub_res.text
    assert sub_res.json()["score"] == 100
    assert db.submissions[0]["details"]["time_expired"] is True


def test_frontend_assessment_countdown_timer_and_autosubmit():
    node = shutil.which("node")
    assert node, "Node.js is required to test countdown timer helpers"
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")

    script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');

const start = src.indexOf('let assessmentCountdownInterval = null;');
assert(start >= 0);
const end = src.indexOf('function stopAssessmentUpdatePolling()', start);
assert(end > start);
const timerCode = src.slice(start, end);

const pill = { hidden: true, textContent: '', title: '', className: '' };
const feedback = { style: {}, className: '', textContent: '' };
let completedCount = 0;
let intervals = [];

const taskState = { active: true, taskType: 'test', isPreview: false, isSubmitting: false, submitted: false };

const api = new Function(
    'activeTaskState', 'supportsLiveTaskDraft', 'document', 'completeStudentTask', 'setInterval', 'clearInterval',
    `${timerCode}
     return { formatAssessmentCountdown, syncAssessmentTimer, stopAssessmentTimer, renderAssessmentTimerTick };`
)(
    taskState,
    () => true,
    { getElementById: id => id === 'assessment-timer-pill' ? pill : id === 'feedback-banner' ? feedback : null },
    () => { completedCount += 1; },
    fn => { intervals.push(fn); return intervals.length; },
    () => {}
);

assert.equal(api.formatAssessmentCountdown(90), '1:30');
assert.equal(api.formatAssessmentCountdown(3665), '1:01:05');

// Normal state (20 min left)
api.syncAssessmentTimer({ time_limit_minutes: 30, extra_time_minutes: 0, remaining_seconds: 1200 });
assert.equal(pill.hidden, false);
assert.equal(pill.className, 'assessment-timer-pill');
assert(pill.textContent.includes('20:00'));

// Warning state (4 min left + 15m extra time)
api.syncAssessmentTimer({ time_limit_minutes: 30, extra_time_minutes: 15, remaining_seconds: 240 });
assert.equal(pill.className, 'assessment-timer-pill timer-warning');
assert(pill.textContent.includes('(+15m)'));

// Critical state (30s left)
api.syncAssessmentTimer({ time_limit_minutes: 30, extra_time_minutes: 0, remaining_seconds: 30 });
assert.equal(pill.className, 'assessment-timer-pill timer-critical');
assert.equal(completedCount, 0);

// Expired (0s left) -> triggers auto-submit exactly once
api.syncAssessmentTimer({ time_limit_minutes: 30, extra_time_minutes: 0, remaining_seconds: 0 });
assert(pill.textContent.includes('Time up'));
assert.equal(completedCount, 1);
api.renderAssessmentTimerTick();
assert.equal(completedCount, 1);

api.stopAssessmentTimer(true);
assert.equal(pill.hidden, true);
"""
    result = subprocess.run(
        [node, "-e", script],
        input=app_js,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

