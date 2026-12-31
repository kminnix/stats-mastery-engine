"""Focused regression tests for classroom feedback fixes:
1. Formula sheet one-sample & two-sample inference formulas
2. Calculator conservative vs. non-conservative (Welch) degrees of freedom + persistence
3. Unsubmitted student work preservation & per-question navigation across question switches
4. Completed/submitted assessment lockout (backend + frontend)
5. Non-blocking routes, student auth cache, & /grade stage-state persistence
6. Teacher live & post-submission grading overrides, side-by-side answer key, snapshots, and auto-exempt cleanup
"""

import inspect
import json
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
from tests.test_assessment_experience import FakeDB, FakeDraftTable
from tests.test_server_assessment_grading import _sample_multistep_problem

ROOT = Path(__file__).resolve().parents[1]


class MultiAssessmentFakeDB(FakeDB):
    """FakeDB extension supporting child correction rows and submission RPCs."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.extra_assessments = []
        self.rpc_calls = []

    def table(self, name):
        if name == "assessments":
            cfg = dict(self.config)
            if self.reset_version:
                cfg["_submission_reset_version"] = self.reset_version
            rows = [] if self.locked else [{
                "id": "assess-1",
                "class_id": "cls-1",
                "title": "Midterm Exam" if self.assessment_type == "test" else "Unit 4 Practice Assignment",
                "type": self.assessment_type,
                "is_active": True,
                "config": cfg,
            }]
            rows.extend(dict(a) for a in self.extra_assessments)
            return FakeDraftTable(rows)
        if name == "assessment_submissions":
            outer = self

            class SubTable(FakeDraftTable):
                def _matches(self, row):
                    eq_ok = True
                    for k, v in self._filters:
                        if k == "details->>auto_exempt":
                            val = str(((row.get("details") or {}).get("auto_exempt"))).lower()
                            if val != str(v).lower():
                                eq_ok = False
                        elif str(row.get(k)) != str(v):
                            eq_ok = False
                    in_ok = all(str(row.get(k)) in vals for k, vals in self._in_filters)
                    return eq_ok and in_ok

            return SubTable(outer.submissions)
        return super().table(name)

    def rpc(self, name, params):
        self.rpc_calls.append((name, dict(params)))
        if name == "student_assessment_list":
            cfg = dict(self.config)
            if self.reset_version:
                cfg["_submission_reset_version"] = self.reset_version
            already_sub = any(
                s.get("assessment_id") == "assess-1"
                and s.get("student_id") == "student-1"
                and s.get("status") in ("submitted", "completed")
                for s in self.submissions
            )
            data = [] if self.locked else [{
                "id": "assess-1",
                "class_id": "cls-1",
                "title": "Midterm Exam",
                "type": self.assessment_type,
                "config": {} if (self.assessment_type == "test" and already_sub) else cfg,
                "requires_access_code": False,
                "access_unlocked": True,
                "already_submitted": already_sub,
            }]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "submit_assessment_with_details":
            aid = params["p_assessment_id"]
            existing_sub = next(
                (
                    s for s in self.submissions
                    if s.get("assessment_id") == aid
                    and s.get("student_id") == "student-1"
                    and s.get("status") in ("submitted", "completed")
                ),
                None,
            )
            if self.assessment_type == "test" and existing_sub:
                raise RuntimeError("TEST_ALREADY_SUBMITTED")
            new_row = {
                "id": f"sub-{len(self.submissions) + 1}",
                "assessment_id": aid,
                "student_id": "student-1",
                "status": "submitted",
                "score": params["p_score"],
                "responses": params["p_responses"],
                "details": params["p_details"],
                "submitted_at": "2026-12-18T12:00:00+00:00",
            }
            self.submissions[:] = [
                s for s in self.submissions
                if not (s.get("assessment_id") == aid and s.get("student_id") == "student-1")
            ]
            self.submissions.append(new_row)
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=None))
        if name == "unlock_test_access":
            already_sub = any(
                s.get("assessment_id") == params["p_assessment_id"]
                and s.get("student_id") == "student-1"
                and s.get("status") in ("submitted", "completed")
                for s in self.submissions
            )
            status = "already_submitted" if already_sub else "unlocked"
            return SimpleNamespace(execute=lambda: SimpleNamespace(data={"status": status, "launch_token": "tok-new"}))
        return super().rpc(name, params)


def test_formula_sheet_includes_one_sample_and_two_sample_tests():
    html = (ROOT / "app" / "templates" / "tables_workspace.html").read_text(encoding="utf-8")
    assert "General Test Statistic" in html
    assert "One-Sample z-Test for a Proportion" in html
    assert "One-Sample t-Test for a Mean" in html
    assert r"z = \frac{\hat{p} - p_0}{\sqrt{\frac{p_0(1 - p_0)}{n}}}" in html
    assert r"t = \frac{\bar{x} - \mu_0}{s / \sqrt{n}}" in html
    assert r"Hypothesis Test: $$z = \frac{(\hat{p}_1 - \hat{p}_2) - 0}{SE_0}" in html
    assert r"df_{\text{conservative}} = \min(n_1 - 1, n_2 - 1)" in html


def test_calculator_df_defaults_conservative_switches_welch_and_persists():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to test stats_grapher.js")

    grapher_path = ROOT / "app" / "static" / "stats_grapher.js"
    script = r"""
const fs = require('fs');
const assert = require('assert');
const fields = {};
const makeField = (id) => ({
    id,
    value: '',
    disabled: false,
    hidden: false,
    textContent: '',
    innerHTML: '',
    dataset: {},
    listeners: {},
    classList: { toggle() {}, add() {}, remove() {} },
    replaceChildren() { this.innerHTML = ''; },
    appendChild() {},
    querySelectorAll() { return []; },
    querySelector() { return null; },
    addEventListener(ev, fn) { this.listeners[ev] = fn; },
    dispatchEvent(ev) { if (this.listeners[ev.type]) this.listeners[ev.type](ev); }
});
const field = id => fields[id] || (fields[id] = makeField(id));
field('stats-var-x-1var').value = 'X';
field('stats-var-x-2var').value = 'X';
field('stats-var-y-2var').value = 'Y';

const store = {};
global.localStorage = { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = String(value); } };
global.window = { dockManager: { register() {} }, innerWidth: 800, innerHeight: 600 };
global.document = {
    getElementById: id => fields[id] || field(id),
    querySelectorAll: () => [],
    addEventListener() {},
    createElement: () => makeField('tmp'),
    createElementNS: () => ({})
};
console.error = () => {};

const anchor = "    document.addEventListener('DOMContentLoaded', () => {";
const source = fs.readFileSync(process.argv[process.argv.length - 1], 'utf8');
assert(source.includes(anchor));
eval(source.replace(anchor, `
    window.t = { state, inference, renderInference, calculateInference, saveStatsState, hydrateStatsState, fields, store };
${anchor}`));

const t = window.t;
// 1. Defaults to conservative
assert.equal(t.inference.dfMethod, 'conservative');
field('inf-procedure').value = '2samp_t_test';
t.renderInference();
assert(field('inf-inputs-container').innerHTML.includes("Non-conservative (Welch's Approximation)"));
assert.equal(field('inf-df-method').value, 'conservative');

// Fill summary inputs for 2-sample t test
field('inf-alternative').value = 'ne';
field('inf-pooled').value = 'no';
field('inf-mean1').value = '50';
field('inf-sd1').value = '4';
field('inf-n1').value = '10';
field('inf-mean2').value = '46';
field('inf-sd2').value = '5';
field('inf-n2').value = '20';

t.calculateInference();
assert(field('inf-results-container').innerHTML.includes('Conservative: min(n₁ − 1, n₂ − 1)'));
assert(field('inf-results-container').innerHTML.includes('<span class="stats-card-label">df</span><strong>9</strong>'));

// 2. Switch to Non-conservative (Welch) and verify change + localStorage persistence
field('inf-df-method').value = 'welch';
field('inf-df-method').listeners.change({ target: field('inf-df-method') });
assert.equal(t.inference.dfMethod, 'welch');
t.calculateInference();
assert(field('inf-results-container').innerHTML.includes('Non-conservative (Welch&#39;s Approximation)'));
assert(!field('inf-results-container').innerHTML.includes('<span class="stats-card-label">df</span><strong>9</strong>'));

// 3. Re-hydrate from localStorage and verify Welch selection persisted
t.inference.dfMethod = 'conservative';
t.hydrateStatsState();
assert.equal(t.inference.dfMethod, 'welch');
t.renderInference();
assert.equal(field('inf-df-method').value, 'welch');

// 4. Setting Pooled = Yes disables df selector and reveals pooled note
field('inf-pooled').value = 'yes';
field('inf-pooled').listeners.change();
assert.equal(field('inf-df-method').disabled, true);
assert.equal(field('inf-df-pooled-note').hidden, false);
"""
    res = subprocess.run([node, "-e", script, "--", str(grapher_path)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_student_question_switching_preserves_unsubmitted_work_and_per_question_test_nav():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to test app.js navigation and capture/restore")

    app_js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    # Also confirm mountProbabilityTreeBuilder runs before restoreTaskQuestionState in loadProblem
    lp_start = app_js.index("async function loadProblem(")
    lp_end = app_js.index("function showMissingAnswerWarning(", lp_start) if "function showMissingAnswerWarning(" in app_js[lp_start:] else lp_start + 5000
    load_problem_slice = app_js[lp_start:lp_end]
    assert load_problem_slice.index("mountProbabilityTreeBuilder(step, index)") < load_problem_slice.index("restoreTaskQuestionState(cachedQuestion)")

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

const navCode = sliceFn('function usesPerQuestionTaskNavigation(', 'function showTaskAdvanceButton()');
const jumpCode = sliceFn('async function jumpToTaskQuestion(targetIndex)', 'async function advanceToNextOrSummary()');
const submittedHelper = sliceFn('function isSubmittedTestTask(task)', 'async function startStudentTask(task)');
const draftFetchCode = sliceFn('async function fetchServerTestDraft(assessmentId)', 'async function applyTeacherAssessmentUpdate(');

class FakeEl {
    constructor(id = '', value = '', tag = 'INPUT') {
        this.id = id;
        this.value = value;
        this.tagName = tag;
        this.disabled = false;
        this.readOnly = false;
        this.hidden = false;
        this.textContent = '';
        this.innerHTML = '';
        this.className = '';
        this.style = {};
        this.dataset = {};
        this.classList = { add() {}, remove() {}, toggle() {}, contains() { return false; } };
        this.children = [];
        this.listeners = {};
    }
    matches(sel) {
        if (sel === 'math-field') return this.tagName === 'MATH-FIELD';
        return false;
    }
    setAttribute() {}
    getAttribute() { return null; }
    focus() {}
    querySelectorAll() { return []; }
    querySelector() { return null; }
    getValue() { return this.value; }
    setValue(v) { this.value = v; }
    appendChild(c) { this.children.push(c); return c; }
    replaceChildren(...items) { this.children = items; }
    addEventListener(ev, fn) { this.listeners[ev] = fn; }
}

const dom = new Map();
const touched = new Set();
const makeEl = (id, value = '', tag = 'INPUT') => { const el = new FakeEl(id, value, tag); dom.set(id, el); return el; };

makeEl('task-nav-bar');
makeEl('task-question-chips');
makeEl('btn-task-prev');
makeEl('btn-task-next');
makeEl('answer-input');
makeEl('submit-btn');
makeEl('frq-response-input', '', 'TEXTAREA');
makeEl('frq-full-feedback');
makeEl('frq-exemplar');
makeEl('frq-submit-full');
makeEl('frq-next-question');
makeEl('feedback-banner');
makeEl('solution-card');
makeEl('solution-content');
makeEl('s0-n0', '0');
makeEl('s1-mf0', '\\frac{1}{2}', 'MATH-FIELD');
for (const i of [0, 1]) {
    makeEl(`stage-box-${i}`);
    makeEl(`stage-status-${i}`);
    makeEl(`stage-reveal-${i}`);
    makeEl(`stage-btn-${i}`);
    makeEl(`stage-input-warning-${i}`);
    makeEl(`stage-attempts-${i}`);
}

const problem1 = {
    prompt: 'P1',
    steps: [
        { step_num: 1, inputs: [{ id: 'n0', type: 'number', expected: [0] }] },
        { step_num: 2, inputs: [{ id: 'mf0', type: 'math', expected: [0.5] }] }
    ]
};
const activeTaskState = {
    active: true,
    taskType: 'test',
    isVerifying: false,
    currentIndex: 1,
    currentBlockIndex: 0,
    totalQuestions: 4,
    blocks: [{ title: 'Block A', count: 2 }, { title: 'Block B', count: 2 }],
    blockStates: [{}, {}],
    questionQueue: [
        { topic: 'eda_mean_sd', blockIndex: 0 },
        { topic: 'eda_mean_sd', blockIndex: 0 },
        { topic: 'ht_prop_one', blockIndex: 1 },
        { topic: 'ht_prop_one', blockIndex: 1 },
    ],
    questionsState: [null, null, null, null],
};
const loadedCalls = [];

const sandbox = new Function(
    'activeTaskState', 'currentProblem', 'currentProblemContext', 'document', 'currentSession',
    'getAssessmentChipStatus', 'getStageControlElements', 'markAnswerControlTouched',
    'updateAttemptsBadge', 'bindOptionalStepButtons', 'showTaskAdvanceButton', 'hideTaskAdvanceButton',
    'updateLongSelectText', 'getTaskProblemContext', 'isTaskProblemContextValid', 'sameTaskProblemContext',
    'supportsLiveTaskDraft', 'queueSaveTestDraft', 'loadTaskQuestion', 'readControlValue', 'writeControlValue',
    'currentQuestionAnswers', 'currentStepAttemptStates', 'currentFrqAttemptCount', 'currentFrqEvaluation',
    'fetch', 'window',
    `
    ${navCode}
    ${jumpCode}
    ${submittedHelper}
    ${draftFetchCode}
    return {
        usesPerQuestionTaskNavigation, renderTaskNavigationChips, captureCurrentQuestionState,
        captureTaskQuestionState, restoreTaskQuestionState, jumpToTaskQuestion, stepTaskQuestion,
        isSubmittedTestTask, fetchServerTestDraft, lockAssessmentQuestionsOnServer
    };`
)(
    activeTaskState,
    problem1,
    { taskId: 'assess-1', questionIndex: 1 },
    {
        getElementById: id => dom.get(id) || null,
        createElement: tag => new FakeEl('', '', tag.toUpperCase())
    },
    { access_token: 'tok' },
    () => ({ status: 'unattempted', mark: '' }),
    (idx) => idx === 0 ? [dom.get('s0-n0')] : [dom.get('s1-mf0')],
    el => touched.add(el.id),
    () => {}, () => {}, () => {}, () => {}, () => {},
    () => ({ taskId: 'assess-1', questionIndex: 1 }),
    () => true,
    () => true,
    () => true,
    () => {},
    async (idx) => { loadedCalls.push(idx); },
    el => el.matches('math-field') ? el.getValue() : el.value,
    (el, v) => el.matches('math-field') ? el.setValue(v) : (el.value = v),
    [],
    [
        { attemptsUsed: 0, maxAttempts: 2, resolved: false, earnedCredit: false },
        { attemptsUsed: 0, maxAttempts: 2, resolved: false, earnedCredit: false }
    ],
    0,
    null,
    async () => ({ ok: false, status: 403, json: async () => ({ detail: 'This test has already been submitted and is locked.' }) }),
    { _activeExamLaunchTokens: {} }
);

(async () => {
    // 1. Multi-question block test uses per-question Q1..Q4 navigation
    assert.equal(sandbox.usesPerQuestionTaskNavigation(), true);
    sandbox.renderTaskNavigationChips();
    assert.equal(dom.get('task-question-chips').children.length, 4);
    assert.equal(dom.get('task-question-chips').children[2].textContent, 'Q3');

    // 2. Switching Q1 -> Q3 preserves unsubmitted '0' and math-field, keeps disabled=false, and re-marks touched
    await sandbox.jumpToTaskQuestion(3);
    assert.deepEqual(loadedCalls, [3]);
    const savedQ1 = activeTaskState.questionsState[0];
    assert.equal(savedQ1.stageStates[0].values[0], '0');
    assert.equal(savedQ1.stageStates[0].disabled, false);
    assert.equal(savedQ1.stageStates[1].values[0], '\\frac{1}{2}');

    // Wipe DOM then restore Q1
    dom.get('s0-n0').value = '';
    dom.get('s0-n0').disabled = true;
    dom.get('s1-mf0').value = '';
    dom.get('s1-mf0').readOnly = true;
    touched.clear();
    sandbox.restoreTaskQuestionState(savedQ1);
    assert.equal(dom.get('s0-n0').value, '0');
    assert.equal(dom.get('s0-n0').disabled, false);
    assert.equal(touched.has('s0-n0'), true); // "0" stays marked as touched!
    assert.equal(dom.get('s1-mf0').value, '\\frac{1}{2}');
    assert.equal(dom.get('s1-mf0').readOnly, false);

    // 3. stepTaskQuestion moves by 1 question on tests
    await sandbox.stepTaskQuestion(1);
    assert.deepEqual(loadedCalls, [3, 2]);

    // 4. isSubmittedTestTask checks submitted, completed, and already_submitted
    assert.equal(sandbox.isSubmittedTestTask({ type: 'test', status: 'submitted' }), true);
    assert.equal(sandbox.isSubmittedTestTask({ type: 'test', status: 'completed' }), true);
    assert.equal(sandbox.isSubmittedTestTask({ type: 'test', status: 'not_started', already_submitted: true }), true);
    assert.equal(sandbox.isSubmittedTestTask({ type: 'assignment', status: 'submitted' }), false);

    // 5. 403 error on draft/lock fetches throws instead of swallowing
    await assert.rejects(() => sandbox.fetchServerTestDraft('assess-1'), /already been submitted/);
    await assert.rejects(() => sandbox.lockAssessmentQuestionsOnServer('assess-1', {}), /already been submitted/);
})().catch(err => {
    console.error(err);
    process.exit(1);
});
"""
    res = subprocess.run([node, "-e", script], input=app_js, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("terminal_status", ["submitted", "completed"])
def test_completed_assessment_lockout_for_submitted_and_completed(monkeypatch, terminal_status):
    cfg = {"blocks": [{"id": "b1", "topic": "ht_prop_one", "count": 1, "mode": "no_hints"}]}
    db = MultiAssessmentFakeDB(config=cfg, assessment_type="test")
    db.submissions.append({
        "id": "sub-1",
        "assessment_id": "assess-1",
        "student_id": "student-1",
        "status": terminal_status,
        "score": 85,
        "responses": [],
        "details": {"question_breakdown": []},
        "submitted_at": "2026-12-18T10:00:00+00:00",
    })
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)

    client = TestClient(main.app)
    headers = {"Authorization": "Bearer student-tok"}

    assert client.get("/api/student/assessments/assess-1/draft", headers=headers).status_code == 403
    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=headers,
        json={"reset_version": None},
    ).status_code == 403
    assert client.post(
        "/api/student/submissions",
        headers=headers,
        json={"assessment_id": "assess-1", "score": 100, "responses": [], "details": {"question_breakdown": []}},
    ).status_code == 403
    assert client.post(
        "/api/student/tasks/assess-1/unlock",
        headers=headers,
        json={"access_code": "ANY"},
    ).status_code == 403

    tasks_res = client.get("/api/student/tasks/student-1", headers=headers)
    assert tasks_res.status_code == 200
    tasks = tasks_res.json()
    assert len(tasks) == 1
    assert tasks[0]["already_submitted"] is True
    assert tasks[0]["access_unlocked"] is False
    assert tasks[0]["config"] == {}


def test_sync_route_offloading_and_student_auth_cache(monkeypatch):
    # Verify blocking Supabase routes are sync def so FastAPI runs them in its worker pool
    for route_fn in (
        main.get_assessment_submissions,
        main.submit_student_assessment,
        main.get_student_assessment_draft,
        main.lock_student_assessment_questions,
        main.save_student_assessment_draft,
        main.delete_student_assessment_draft,
        main.get_teacher_assessment_in_progress,
        main.teacher_reset_student_question,
        main.teacher_grant_extra_attempt,
        main.teacher_grant_extra_time,
        main.get_teacher_student_question_preview,
        main.teacher_override_live_step,
        main.teacher_override_submission,
        main.teacher_reopen_student_assessment,
        main.teacher_reset_student_assessment_attempt,
        main.teacher_regenerate_student_unanswered_questions,
        main.unlock_student_test,
        main.get_student_tasks,
    ):
        assert not inspect.iscoroutinefunction(route_fn), f"{route_fn.__name__} must be sync def"
    assert inspect.iscoroutinefunction(main.grade_student_assessment_question)

    # Verify auth token caching when default get_scoped_supabase + SUPABASE_URL is active
    calls = []

    class FakeAuthDB:
        class _Auth:
            @staticmethod
            def get_user(token):
                calls.append(token)
                return SimpleNamespace(user=SimpleNamespace(id="student-cached"))
        auth = _Auth()
        postgrest = SimpleNamespace(auth=lambda _tok: None)

    fake_db = FakeAuthDB()
    monkeypatch.setattr(main, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(main, "SUPABASE_KEY", "test-anon-key")
    monkeypatch.setattr(main, "supabase_client", fake_db)
    monkeypatch.setattr(main, "create_client", lambda _url, _key: fake_db)
    monkeypatch.setattr(main, "get_scoped_supabase", main._DEFAULT_GET_SCOPED_SUPABASE)
    with main._STUDENT_AUTH_CACHE_LOCK:
        main._STUDENT_AUTH_CACHE.clear()

    _, u1 = main.verify_student_session("Bearer header.eyJleHAiOjk5OTk5OTk5OTl9.sig")
    _, u2 = main.verify_student_session("Bearer header.eyJleHAiOjk5OTk5OTk5OTl9.sig")
    assert u1.id == "student-cached" and u2.id == "student-cached"
    assert len(calls) == 1  # second call hits in-memory cache

    # Different token misses cache cleanly
    _, u3 = main.verify_student_session("Bearer other-token")
    assert len(calls) == 2

    with main._STUDENT_AUTH_CACHE_LOCK:
        main._STUDENT_AUTH_CACHE.clear()


def test_teacher_expected_display_extracts_components_pval_fields_and_frq_meta():
    prob = _sample_multistep_problem()
    prob["steps"].append({
        "step_num": 4,
        "label": "Compound Fields",
        "input_type": "compound",
        "fields": [{"id": "df", "label": "df", "expected": [24]}],
    })
    prob["steps"].append({
        "step_num": 5,
        "label": "FRQ Conclusion",
        "input_type": "frq",
    })

    # Stage 2 uses component id="stage-pval" reading metadata["expected_pval"]
    assert main._extract_step_expected_display(prob["steps"][1], prob) == ["p-value: 0.0082"]
    # Stage 3 uses component select
    assert main._extract_step_expected_display(prob["steps"][2], prob) == ["Reject H0"]
    # Stage 4 uses fields
    assert main._extract_step_expected_display(prob["steps"][3], prob) == ["df: 24"]
    # Stage 5 falls back to FRQ conclusion metadata
    s5_expected = main._extract_step_expected_display(prob["steps"][4], prob)
    assert len(s5_expected) == 1 and "reject" in s5_expected[0].lower() and "0.0082" in s5_expected[0]


def test_teacher_live_override_submission_snapshots_post_submission_override_and_auto_exempt_cleanup(monkeypatch):
    cfg = {"blocks": [{"id": "b1", "topic": "ht_prop_one", "count": 2, "mode": "no_hints"}]}
    db = MultiAssessmentFakeDB(config=cfg, assessment_type="test")
    # Child test_correction assessment with an existing auto_exempt row for student-1
    db.extra_assessments.append({
        "id": "corr-1",
        "class_id": "cls-1",
        "title": "Midterm Corrections",
        "type": "test_correction",
        "parent_assessment_id": "assess-1",
        "is_active": True,
        "config": {},
    })
    db.submissions.append({
        "id": "sub-exempt-1",
        "assessment_id": "corr-1",
        "student_id": "student-1",
        "status": "completed",
        "score": 100,
        "responses": [],
        "details": {"auto_exempt": True},
    })

    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_multistep_problem())

    client = TestClient(main.app)
    s_headers = {"Authorization": "Bearer student-tok"}
    t_headers = {"Authorization": "Bearer teacher-tok"}

    # 1. Lock 2 test questions
    lock_res = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=s_headers,
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    )
    assert lock_res.status_code == 200

    # 2. Student submits Q1 with Step 0 right, Step 1 (stage-pval) wrong, Step 2 right, plus stage_state snapshot
    grade_res = client.post(
        "/api/student/assessments/assess-1/grade",
        headers=s_headers,
        json={
            "question_index": 1,
            "mode": "whole_question",
            "step_answers": {"0": ["2.4"], "1": ["0.99"], "2": ["Reject H0"]},
            "question_stage_states": [{"values": ["2.4"]}, {"values": ["0.99"]}, {"values": ["Reject H0"]}],
        },
    )
    assert grade_res.status_code == 200
    assert grade_res.json()["all_resolved"] is False  # Step 1 has 1 retry left

    # Retry Step 1 wrongly to exhaust Q1 (Step 0 already resolved -> 2/3 credit)
    grade_res2 = client.post(
        "/api/student/assessments/assess-1/grade",
        headers=s_headers,
        json={
            "question_index": 1,
            "mode": "whole_question",
            "step_answers": {"1": ["0.88"]},
        },
    )
    assert grade_res2.status_code == 200
    assert grade_res2.json()["all_resolved"] is True
    assert grade_res2.json()["question_score"] == pytest.approx(2 / 3)

    # 3. Preview Q1 live -> side-by-side values & stage-pval expected present
    preview = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/1",
        headers=t_headers,
    )
    assert preview.status_code == 200
    p_data = preview.json()
    assert p_data["source"] == "draft"
    assert p_data["steps"][1]["student_values"] == ["0.88"]
    assert p_data["steps"][1]["expected"] == ["p-value: 0.0082"]

    # 4. Teacher marks Step 2 (1-based step_index=2) ✔ Correct live
    ov_live = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/override-step",
        headers=t_headers,
        json={"question_index": 1, "step_index": 2, "earned_credit": True},
    )
    assert ov_live.status_code == 200
    assert ov_live.json()["teacher_revision"] == 1
    assert ov_live.json()["question"]["score"] == pytest.approx(1.0)
    assert ov_live.json()["question"]["steps"][1]["teacher_override"] is True

    # Student solves Q2 completely right too
    assert client.post(
        "/api/student/assessments/assess-1/grade",
        headers=s_headers,
        json={
            "question_index": 2,
            "mode": "whole_question",
            "step_answers": {"0": ["2.4"], "1": ["0.0082"], "2": ["Reject H0"]},
        },
    ).status_code == 200

    # 5. Student submits test (including attempted client spoof of question_snapshots -> must be stripped!)
    sub_res = client.post(
        "/api/student/submissions",
        headers=s_headers,
        json={
            "assessment_id": "assess-1",
            "score": 10,
            "responses": [
                {"questionIndex": 1, "correct": False, "score": 0.67},
                {"questionIndex": 2, "correct": True, "score": 1.0},
            ],
            "details": {
                "question_snapshots": {"1": {"title": "SPOOFED"}},
                "question_breakdown": [
                    {"q_num": 1, "topic": "ht_prop_one", "points_earned": 0.67, "max_points": 1, "missed_steps": [{"step_index": 2}], "exhausted_incorrect_steps": [{"step_index": 2}]},
                    {"q_num": 2, "topic": "ht_prop_one", "points_earned": 1.0, "max_points": 1, "missed_steps": [], "exhausted_incorrect_steps": []},
                ],
            },
        },
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["score"] == 100
    assert db.drafts == []  # draft deleted after submit

    # Verify results include questions summary and snapshots preserved after draft deletion
    res_list = client.get("/api/teacher/assessments/assess-1/results", headers=t_headers).json()
    assert res_list[0]["questions"][0]["title"] == "One-Sample z-Test"
    assert res_list[0]["questions"][0]["teacher_override"] is True

    sub_preview = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/1?source=submission",
        headers=t_headers,
    )
    assert sub_preview.status_code == 200
    sp_data = sub_preview.json()
    assert sp_data["source"] == "submission"
    assert sp_data["has_snapshot"] is True
    assert sp_data["title"] == "One-Sample z-Test"  # NOT "SPOOFED"!
    assert sp_data["steps"][1]["expected"] == ["p-value: 0.0082"]

    # 6. Teacher changes Q1 Step 2 post-submission to Incorrect (score drops below 100%) -> auto_exempt cleared!
    ov_sub = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/submission-override",
        headers=t_headers,
        json={"question_index": 1, "step_index": 2, "earned_credit": False},
    )
    assert ov_sub.status_code == 200
    ov_data = ov_sub.json()
    assert ov_data["score"] == 83  # (2/3 + 1.0) / 2 = 0.8333 -> 83%
    bd1 = ov_data["details"]["question_breakdown"][0]
    assert bd1["teacher_override_full_credit"] is False
    assert [m["step_index"] for m in bd1["missed_steps"]] == [2]
    # Child auto_exempt correction submission was cleared so student retakes corrections if needed
    assert not any(s.get("assessment_id") == "corr-1" for s in db.submissions)


def test_teacher_pages_include_confirm_and_side_by_side_hooks():
    live_html = (ROOT / "app" / "templates" / "teacher_live.html").read_text(encoding="utf-8")
    live_js = (ROOT / "app" / "static" / "teacher_live.js").read_text(encoding="utf-8")
    assert "/static/teacher_live.js" in live_html
    teacher_js = (ROOT / "app" / "static" / "teacher.js").read_text(encoding="utf-8")
    for text in (live_html + "\n" + live_js, teacher_js):
        assert "window.showConfirm" in text
        assert "Save Change" in text
        assert "/override-step" in text
        assert "/submission-override" in text
        assert "?source=" in text
        assert "Teacher Answer Key" in text
        assert "Student Work" in text


def test_supabase_migrations_handle_unlock_return_type_and_teacher_rls():
    mig_15 = (ROOT / "supabase" / "migrations" / "20261215010000_test_submission_hardening.sql").read_text(encoding="utf-8")
    mig_18 = (ROOT / "supabase" / "migrations" / "20261218000000_teacher_submission_grading.sql").read_text(encoding="utf-8")

    for sql_text in (mig_15, mig_18):
        drop_stmt = "DROP FUNCTION IF EXISTS public.unlock_test_access(uuid, text);"
        create_stmt = "CREATE OR REPLACE FUNCTION public.unlock_test_access(p_assessment_id uuid, p_access_code text)"
        assert drop_stmt in sql_text
        assert sql_text.index(drop_stmt) < sql_text.index(create_stmt)
        assert "RETURNS jsonb" in sql_text
        assert "REVOKE ALL ON FUNCTION public.unlock_test_access(uuid, text) FROM PUBLIC;" in sql_text
        assert "GRANT EXECUTE ON FUNCTION public.unlock_test_access(uuid, text) TO authenticated;" in sql_text

        fn_start = sql_text.index("CREATE OR REPLACE FUNCTION public.test_access_granted")
        fn_end = sql_text.index("$$;", fn_start)
        granted_fn = sql_text[fn_start:fn_end]
        assert granted_fn.index("FROM public.classes") < granted_fn.index("FROM public.assessment_submissions")

    assert "assessment_submissions_teacher_update" in mig_18
    assert "ADD COLUMN IF NOT EXISTS active_launch_token text" in mig_18
    assert "ADD COLUMN IF NOT EXISTS unlocked_at timestamptz" in mig_18
    assert "ADD COLUMN IF NOT EXISTS consumed_at timestamptz" in mig_18
    assert "GRANT SELECT ON public.test_access_unlocks TO authenticated;" in mig_18
    assert "test_access_unlocks_student_select_own" in mig_18
    assert "s.status IN ('submitted', 'completed')" in mig_18


def test_put_draft_enforces_launch_token_and_preserves_monotonic_tab_switches(monkeypatch):
    class LockdownFakeDB(MultiAssessmentFakeDB):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.unlocks = [
                {
                    "assessment_id": "assess-1",
                    "student_id": "student-1",
                    "active_launch_token": "tok-valid",
                }
            ]

        def table(self, name):
            if name == "test_access_unlocks":
                return FakeDraftTable(self.unlocks)
            return super().table(name)

    cfg = {
        "access_code": "LOCK1",
        "blocks": [{"id": "b1", "topic": "ht_prop_one", "count": 2, "mode": "no_hints"}],
    }
    db = LockdownFakeDB(config=cfg, assessment_type="test")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", lambda *_args, **_kwargs: _sample_multistep_problem())

    client = TestClient(main.app)
    s_bad = {"Authorization": "Bearer student-tok"}
    s_wrong = {"Authorization": "Bearer student-tok", "X-Exam-Launch-Token": "tok-old"}
    s_good = {"Authorization": "Bearer student-tok", "X-Exam-Launch-Token": "tok-valid"}
    t_headers = {"Authorization": "Bearer teacher-tok"}

    # Missing or stale X-Exam-Launch-Token is rejected with 409
    assert client.put("/api/student/assessments/assess-1/draft", headers=s_bad, json={"state": {"totalQuestions": 2}}).status_code == 409
    assert client.put("/api/student/assessments/assess-1/draft", headers=s_wrong, json={"state": {"totalQuestions": 2}}).status_code == 409

    # Valid token locks & saves initial tab switch count=2
    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=s_good,
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    ).status_code == 200
    put1 = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=s_good,
        json={
            "reset_version": None,
            "state": {
                "totalQuestions": 2,
                "tabSwitches": 2,
                "tabSwitchLog": ["2026-12-18T18:00:00Z", "2026-12-18T18:01:00Z"],
            },
        },
    )
    assert put1.status_code == 200

    # Student attempts to spoof tabSwitches down to 0 -> server keeps monotonic count=2 and unioned log
    put2 = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=s_good,
        json={
            "reset_version": None,
            "state": {
                "totalQuestions": 2,
                "tabSwitches": 0,
                "tabSwitchLog": ["2026-12-18T18:02:00Z"],
            },
        },
    )
    assert put2.status_code == 200
    in_prog = client.get("/api/teacher/assessments/assess-1/in-progress", headers=t_headers)
    assert in_prog.status_code == 200
    draft_info = in_prog.json()["drafts"][0]
    assert draft_info["tab_switches"] == 3
    assert draft_info["tab_switch_log"] == [
        "2026-12-18T18:00:00Z",
        "2026-12-18T18:01:00Z",
        "2026-12-18T18:02:00Z",
    ]

    # Submit with spoofed tab_switches=0 -> server merges with draft telemetry monotonically
    sub_res = client.post(
        "/api/student/submissions",
        headers=s_good,
        json={
            "assessment_id": "assess-1",
            "score": 0,
            "responses": [],
            "details": {"tab_switches": 0, "tab_switch_log": [], "question_breakdown": []},
        },
    )
    assert sub_res.status_code == 200
    assert db.submissions[0]["details"]["tab_switches"] == 3
    assert len(db.submissions[0]["details"]["tab_switch_log"]) == 3


def test_regenerate_unanswered_replaces_only_unanswered_locked_questions(monkeypatch):
    class RegenFakeDB(MultiAssessmentFakeDB):
        def rpc(self, name, params):
            if name == "regenerate_student_unanswered_questions":
                self.rpc_calls.append((name, dict(params)))
                return SimpleNamespace(execute=lambda: SimpleNamespace(data={"status": "regenerated", "regen_nonce": 1}))
            return super().rpc(name, params)

    cfg = {"blocks": [{"id": "b1", "topic": "ht_prop_one", "count": 2, "mode": "no_hints"}]}
    db = RegenFakeDB(config=cfg, assessment_type="test")
    counter = {"n": 0}

    def fake_gen(*_args, **_kwargs):
        counter["n"] += 1
        prob = _sample_multistep_problem()
        prob["prompt"] = f"<p>Generated version {counter['n']}</p>"
        prob["title"] = f"Version {counter['n']}"
        return prob

    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="student-1")))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)
    monkeypatch.setattr(main, "_generate_problem_for_topic", fake_gen)

    client = TestClient(main.app)
    s_headers = {"Authorization": "Bearer student-tok"}
    t_headers = {"Authorization": "Bearer teacher-tok"}

    assert client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=s_headers,
        json={"reset_version": None, "initial_state": {"totalQuestions": 2}},
    ).status_code == 200
    orig_q1_prompt = db.drafts[0]["state"]["locked_problems"]["1"]["problem"]["prompt"]
    orig_q2_prompt = db.drafts[0]["state"]["locked_problems"]["2"]["problem"]["prompt"]

    # Student answers Q1, leaves Q2 unanswered
    assert client.post(
        "/api/student/assessments/assess-1/grade",
        headers=s_headers,
        json={
            "question_index": 1,
            "mode": "whole_question",
            "step_answers": {"0": ["2.4"], "1": ["0.0082"], "2": ["Reject H0"]},
        },
    ).status_code == 200

    regen = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/regenerate-unanswered",
        headers=t_headers,
    )
    assert regen.status_code == 200
    body = regen.json()
    assert body["regenerated_questions"] == [2]
    assert body["regenerated_count"] == 1
    assert body["teacher_revision"] == 1

    new_state = db.drafts[0]["state"]
    assert new_state["regen_nonce"] == 1
    assert new_state["locked_problems"]["1"]["problem"]["prompt"] == orig_q1_prompt
    assert new_state["locked_problems"]["2"]["problem"]["prompt"] != orig_q2_prompt
    assert new_state["questionsState"][1]["problem"]["prompt"] == new_state["locked_problems"]["2"]["problem"]["prompt"]


def test_frontend_lockscreen_pin_prompt_copy_reset_and_submit_jump_chips():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to test app.js exam-lockdown handlers")

    app_js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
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

const pinCode = sliceFn('function openTestPinModal(', 'function computeGuidedCreditPct(');
const copyCode = sliceFn('function applyTestPromptCopyPolicy(', 'function computeAssignmentProgress(');
const modalCode = sliceFn('function openAssessmentSubmitConfirmModal(', 'function closeAssessmentSubmitConfirmModal(');

class FakeEl {
    constructor(id = '') {
        this.id = id;
        this.value = '';
        this.textContent = '';
        this.hidden = false;
        this.disabled = false;
        this.open = false;
        this.style = {};
        this.dataset = {};
        this.children = [];
        this.listeners = {};
    }
    showModal() { this.open = true; }
    close() { this.open = false; }
    focus() {}
    replaceChildren(...items) { this.children = items; }
    appendChild(c) { this.children.push(c); return c; }
    addEventListener(ev, fn) { this.listeners[ev] = fn; }
}

const dom = new Map();
const getEl = id => {
    if (!dom.has(id)) dom.set(id, new FakeEl(id));
    return dom.get(id);
};
getEl('test-pin-input').value = 'LOCK1';

const calls = { start: 0, sync: 0, jumped: [], toasts: [] };
const windowObj = {
    _activeExamLaunchTokens: {},
    showToast: (msg) => calls.toasts.push(msg),
};
const activeTaskState = {
    active: true,
    taskId: 'assess-1',
    taskType: 'test',
    isSubmitting: false,
    submitted: false,
    totalQuestions: 4,
    blocks: [{ title: 'A', count: 2 }, { title: 'B', count: 2 }],
    questionQueue: [
        { blockIndex: 0 },
        { blockIndex: 0 },
        { blockIndex: 1 },
        { blockIndex: 1 },
    ],
    questionsState: [
        { completed: true, attempted: true },
        { completed: false, attempted: true },
        { completed: false, attempted: false },
        { completed: false, attempted: false },
    ],
};

const sandbox = new Function(
    'document', 'window', 'currentUser', 'currentSession', 'unlockedTestIds', 'activeTaskState',
    'fetch', 'fetchAssignedTask', 'syncServerAssessmentDraft', 'startStudentTask', 'restoreActiveSession',
    'completeStudentTask', 'captureTaskQuestionState', 'closeAssessmentSubmitConfirmModal',
    'usesPerQuestionTaskNavigation', 'jumpToTaskQuestion', 'getIncompleteAssessmentQuestions',
    `
    let pendingTestUnlock = null;
    ${pinCode}
    ${copyCode}
    ${modalCode}
    return { openTestPinModal, submitTestPin, applyTestPromptCopyPolicy, openAssessmentSubmitConfirmModal };
    `
)(
    { getElementById: getEl, createElement: tag => new FakeEl(tag) },
    windowObj,
    { id: 'student-1' },
    { access_token: 'tok' },
    new Set(),
    activeTaskState,
    async () => ({ ok: true, json: async () => ({ unlocked: true, launch_token: 'tok-reunlocked' }) }),
    async () => ({ assessment_id: 'assess-1', requires_access_code: true, access_unlocked: true, config: {} }),
    async () => { calls.sync += 1; },
    async () => { calls.start += 1; },
    async () => false,
    async () => {},
    () => {},
    () => {},
    () => true,
    (q) => { calls.jumped.push(q); },
    () => ({ total: 4, completedCount: 1, inProgress: [2], unanswered: [3, 4] })
);

(async () => {
    // 1. lockScreen modal hides Cancel, sets locked title, and submitTestPin syncs instead of restarting test
    sandbox.openTestPinModal({ assessment_id: 'assess-1', type: 'test' }, null, false, { lockScreen: true });
    assert.equal(getEl('test-pin-modal').open, true);
    assert.equal(getEl('test-pin-cancel').hidden, true);
    assert.equal(getEl('test-pin-title').textContent, 'Test Locked — Re-enter Access Code');

    await sandbox.submitTestPin({ preventDefault() {} });
    assert.equal(getEl('test-pin-modal').open, false);
    assert.equal(windowObj._activeExamLaunchTokens['assess-1'], 'tok-reunlocked');
    assert.equal(calls.start, 0);
    assert.equal(calls.sync, 1);

    // 2. applyTestPromptCopyPolicy turns on and resets cleanly without binding duplicate listeners
    sandbox.applyTestPromptCopyPolicy({ disable_prompt_copy: true });
    assert.equal(getEl('problem-prompt').style.userSelect, 'none');
    sandbox.applyTestPromptCopyPolicy(null);
    assert.equal(getEl('problem-prompt').style.userSelect, '');

    // 3. Multi-block test submit confirmation "Go to Q3" jumps to 1-based qNum (3), NOT blockIndex (1)
    sandbox.openAssessmentSubmitConfirmModal();
    const chips = getEl('submit-confirm-jump-chips').children;
    assert.equal(chips.length, 3);
    assert.equal(chips[1].textContent, 'Go to Q3');
    chips[1].listeners.click();
    assert.deepEqual(calls.jumped, [3]);
})().catch(err => {
    console.error(err);
    process.exit(1);
});
"""
    res = subprocess.run([node, "-e", script], input=app_js, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_teacher_routes_sync_offloading_auth_cache_and_light_projections(monkeypatch):
    from app.routes import feedback as feedback_routes
    from app.routes import gradebook as gradebook_routes

    # 1. All blocking teacher/gradebook/feedback routes must be sync def for threadpool concurrency
    for route_fn in (
        main.create_class,
        main.join_class,
        main.list_teacher_classes,
        main.rename_teacher_class,
        main.update_teacher_class_settings,
        main.regenerate_teacher_class_join_code,
        main.archive_teacher_class,
        main.restore_teacher_class,
        main.delete_teacher_class,
        main.get_teacher_class_tasks,
        main.get_class_roster,
        main.remove_student_from_class,
        main.create_assessment,
        main.create_test_corrections,
        main.get_teacher_class_item_analysis,
        main.get_class_assessments,
        main.get_assessment_details,
        main.update_assessment,
        main.archive_assessment,
        main.restore_assessment,
        gradebook_routes.get_class_gradebook,
        gradebook_routes.export_gradebook_csv,
        gradebook_routes.preview_canvas_gradebook,
        gradebook_routes.export_canvas_gradebook,
        feedback_routes.submit_feedback,
        feedback_routes.list_teacher_feedback,
        feedback_routes.get_teacher_feedback,
        feedback_routes.resolve_teacher_feedback,
        feedback_routes.escalate_teacher_feedback,
        feedback_routes.reply_to_frq_review,
        feedback_routes.admin_check,
        feedback_routes.admin_overview,
        feedback_routes.list_admin_feedback,
        feedback_routes.get_admin_feedback,
        feedback_routes.update_admin_feedback,
    ):
        assert not inspect.iscoroutinefunction(route_fn), f"{route_fn.__name__} must be sync def"

    # 2. Verify verify_teacher_access and verify_teacher_class_access cache hits and invalidation
    auth_calls = []
    profile_calls = []
    class_calls = []

    class FakeTeacherDB:
        class _Auth:
            @staticmethod
            def get_user(token):
                auth_calls.append(token)
                return SimpleNamespace(user=SimpleNamespace(id="teacher-cached"))

        auth = _Auth()
        postgrest = SimpleNamespace(auth=lambda _tok: None)

        def table(self, name):
            class _Q:
                def select(self, *_a, **_kw): return self
                def eq(self, *_a, **_kw): return self
                def single(self): return self
                def execute(self):
                    if name == "profiles":
                        profile_calls.append(name)
                        return SimpleNamespace(data={"role": "teacher"})
                    if name == "classes":
                        class_calls.append(name)
                        return SimpleNamespace(data=[{"id": "cls-cached"}])
                    return SimpleNamespace(data=[])
            return _Q()

    fake_db = FakeTeacherDB()
    monkeypatch.setattr(main, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(main, "SUPABASE_KEY", "test-anon-key")
    monkeypatch.setattr(main, "supabase_client", fake_db)
    monkeypatch.setattr(main, "create_client", lambda _url, _key: fake_db)
    monkeypatch.setattr(main, "get_scoped_supabase", main._DEFAULT_GET_SCOPED_SUPABASE)
    with main._TEACHER_AUTH_CACHE_LOCK:
        main._TEACHER_AUTH_CACHE.clear()
    with main._TEACHER_CLASS_ACCESS_CACHE_LOCK:
        main._TEACHER_CLASS_ACCESS_CACHE.clear()

    tok = "Bearer header.eyJleHAiOjk5OTk5OTk5OTl9.sig"
    a1 = main.verify_teacher_access(tok)
    a2 = main.verify_teacher_access(tok)
    assert a1["user"].id == "teacher-cached" and a2["user"].id == "teacher-cached"
    assert a1["db"] is fake_db and a2["db"] is fake_db
    assert len(auth_calls) == 1
    assert len(profile_calls) == 1

    # Class access check hits cache on second call and misses after invalidation
    main.verify_teacher_class_access(fake_db, "cls-cached", "teacher-cached")
    main.verify_teacher_class_access(fake_db, "cls-cached", "teacher-cached")
    assert len(class_calls) == 1
    main._invalidate_teacher_class_access_cache("teacher-cached", "cls-cached")
    main.verify_teacher_class_access(fake_db, "cls-cached", "teacher-cached")
    assert len(class_calls) == 2

    with main._TEACHER_AUTH_CACHE_LOCK:
        main._TEACHER_AUTH_CACHE.clear()
    with main._TEACHER_CLASS_ACCESS_CACHE_LOCK:
        main._TEACHER_CLASS_ACCESS_CACHE.clear()

    # 3. Verify gradebook handles projected `auto_exempt` string without full `details` blob
    class ProjectedGradebookDB:
        def table(self, name):
            class _Q:
                def select(self, *_a, **_kw): return self
                def eq(self, *_a, **_kw): return self
                def in_(self, *_a, **_kw): return self
                def order(self, *_a, **_kw): return self
                def execute(self):
                    if name == "enrollments":
                        return SimpleNamespace(data=[{
                            "student_id": "s1",
                            "profiles": {"id": "s1", "full_name": "Ada", "email": "ada@example.edu"},
                        }])
                    if name == "assessments":
                        return SimpleNamespace(data=[{
                            "id": "a1", "title": "Corr", "type": "test_correction",
                            "created_at": "2026-12-18T00:00:00Z", "parent_assessment_id": None, "config": {},
                        }])
                    if name == "assessment_submissions":
                        return SimpleNamespace(data=[{
                            "assessment_id": "a1", "student_id": "s1",
                            "score": 100, "status": "completed", "auto_exempt": "true",
                        }])
                    return SimpleNamespace(data=[])
            return _Q()

    gb = gradebook_routes._gradebook_data(ProjectedGradebookDB(), "cls-1")
    assert gb["grades"]["s1"]["a1"]["auto_exempt"] is True
    assert gb["grades"]["s1"]["a1"]["score"] == 100.0

    # 4. Verify teacher.js boots on DOMContentLoaded instead of window load
    teacher_js = (ROOT / "app" / "static" / "teacher.js").read_text(encoding="utf-8")
    assert "document.addEventListener('DOMContentLoaded', initTeacherAuth" in teacher_js
    assert "window.addEventListener('load', initTeacherAuth)" not in teacher_js


def test_color_blind_safe_second_attempt_feedback_badges_and_persistence():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for frontend feedback sandbox test")

    app_js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")

    def extract_block(marker, end_marker=None):
        start = app_js.index(marker)
        if end_marker:
            end = app_js.index(end_marker, start)
            return app_js[start:end]
        paren_depth = 0
        body_start = None
        for idx in range(start, len(app_js)):
            ch = app_js[idx]
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth -= 1
            elif ch == "{" and paren_depth == 0:
                body_start = idx
                break
        assert body_start is not None, f"Could not find body brace for {marker}"
        depth = 0
        for idx in range(body_start, len(app_js)):
            ch = app_js[idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return app_js[start:idx + 1]
        raise AssertionError(f"Unclosed block for {marker}")

    helpers_code = extract_block(
        "const controlFeedbackBadges = new WeakMap();",
        "function resetAnswerControlState(control)",
    )
    capture_code = extract_block("function captureCurrentQuestionState(")
    restore_code = extract_block("function restoreTaskQuestionState(")
    submit_stage_code = extract_block("async function submitStage(")
    submit_test_code = extract_block("async function submitTestQuestion(")

    script = f"""
const assert = require('assert');

class FakeClassList {{
    constructor(el) {{
        this._el = el;
        this._set = new Set();
    }}
    _sync(str) {{
        this._set = new Set(String(str || '').split(/\\s+/).filter(Boolean));
    }}
    add(...names) {{ names.forEach(n => n && this._set.add(n)); this._el._className = [...this._set].join(' '); }}
    remove(...names) {{ names.forEach(n => this._set.delete(n)); this._el._className = [...this._set].join(' '); }}
    contains(name) {{ return this._set.has(name); }}
}}

class FakeNode {{
    constructor(tag, id = '') {{
        this.tagName = tag.toUpperCase();
        this.id = id;
        this.value = '';
        this.disabled = false;
        this.readOnly = false;
        this.style = {{}};
        this.dataset = {{}};
        this.attributes = {{}};
        this._className = '';
        this.classList = new FakeClassList(this);
        this.children = [];
        this.parentNode = null;
        this.innerHTML = '';
        this._textContent = '';
    }}
    get className() {{ return this._className; }}
    set className(val) {{ this._className = String(val || ''); this.classList._sync(this._className); }}
    get textContent() {{
        if (this.children.length) return this.children.map(c => c.textContent).join('');
        return this._textContent;
    }}
    set textContent(val) {{ this._textContent = String(val ?? ''); this.children = []; }}
    get nextElementSibling() {{
        if (!this.parentNode) return null;
        const idx = this.parentNode.children.indexOf(this);
        return idx >= 0 ? (this.parentNode.children[idx + 1] || null) : null;
    }}
    setAttribute(k, v) {{ this.attributes[k] = String(v); }}
    getAttribute(k) {{ return this.attributes[k] ?? null; }}
    removeAttribute(k) {{ delete this.attributes[k]; }}
    matches(sel) {{
        if (sel === 'math-field') return this.tagName === 'MATH-FIELD';
        if (sel === 'select.stage-long-select') return this.tagName === 'SELECT' && this.classList.contains('stage-long-select');
        return false;
    }}
    closest(sel) {{
        const cls = sel.startsWith('.') ? sel.slice(1) : null;
        let cur = this;
        while (cur) {{
            if (cls && cur.classList.contains(cls)) return cur;
            cur = cur.parentNode;
        }}
        return null;
    }}
    appendChild(child) {{
        if (child.parentNode) child.remove();
        child.parentNode = this;
        this.children.push(child);
        return child;
    }}
    append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
    insertAdjacentElement(pos, el) {{
        if (pos !== 'afterend' || !this.parentNode) return null;
        if (el.parentNode) el.remove();
        const idx = this.parentNode.children.indexOf(this);
        el.parentNode = this.parentNode;
        this.parentNode.children.splice(idx + 1, 0, el);
        return el;
    }}
    remove() {{
        if (!this.parentNode) return;
        const idx = this.parentNode.children.indexOf(this);
        if (idx >= 0) this.parentNode.children.splice(idx, 1);
        this.parentNode = null;
    }}
    querySelectorAll(sel) {{
        const cls = sel.startsWith('.') ? sel.slice(1) : null;
        const out = [];
        const walk = node => {{
            for (const c of node.children) {{
                if (cls && c.classList.contains(cls)) out.push(c);
                walk(c);
            }}
        }};
        walk(this);
        return out;
    }}
}}

const dom = new Map();
function reg(tag, id, parent = null) {{
    const el = new FakeNode(tag, id);
    if (id) dom.set(id, el);
    if (parent) parent.appendChild(el);
    return el;
}}

const row0 = new FakeNode('div');
const s0a = reg('input', 's0-a', row0);
const s0b = reg('input', 's0-b', row0);
const row1 = new FakeNode('div');
const s1a = reg('input', 's1-a', row1);
const s1b = reg('input', 's1-b', row1);

for (const i of [0, 1]) {{
    reg('div', `stage-box-${{i}}`);
    reg('span', `stage-status-${{i}}`);
    reg('span', `stage-attempts-${{i}}`);
    reg('div', `stage-reveal-${{i}}`);
    reg('div', `stage-input-warning-${{i}}`);
    reg('button', `stage-btn-${{i}}`);
}}
reg('button', 'test-submit-answer');
reg('div', 'feedback-banner');
reg('div', 'solution-content');
reg('div', 'solution-card');

const document = {{
    getElementById: id => dom.get(id) || null,
    createElement: tag => new FakeNode(tag),
}};

let activeTaskState = {{
    active: true,
    taskType: 'assignment',
    isVerifying: false,
    currentIndex: 1,
    questionsState: [{{ attempted: false, completed: false }}],
}};
let currentProblem = {{
    steps: [
        {{ step_num: 1, label: 'Step 1', tolerance: 0, inputs: [{{ id: 'a', expected: [10] }}, {{ id: 'b', expected: [20] }}] }},
        {{ step_num: 2, label: 'Step 2', tolerance: 0, inputs: [{{ id: 'a', expected: [5] }}, {{ id: 'b', expected: [15] }}] }},
    ],
}};
let currentStepAttemptStates = [
    {{ attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false }},
    {{ attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false }},
];
let currentQuestionAnswers = [];
let currentStageIdx = 0;
let hadStageMistake = false;
const state = {{ selectedTopic: 'eda_five_num' }};

    const helpers_code = {json.dumps(helpers_code)};
    const capture_code = {json.dumps(capture_code)};
    const restore_code = {json.dumps(restore_code)};
    const submit_stage_code = {json.dumps(submit_stage_code)};
    const submit_test_code = {json.dumps(submit_test_code)};

    const runner = new Function(
        'document', 'state', 'getTaskState', 'getProblem', 'getStepStates', 'setStepStates',
        'getQuestionAnswers', 'setQuestionAnswers',
        'validateProbabilityTreeInputs', 'getStageInputDefinitions', 'getStageControlId',
        'getStageControlElements', 'trackAnswerControl', 'isUnansweredRequiredControl',
        'showMissingAnswerWarning', 'showStageInputWarning', 'isSelectDefinition',
        'getStageControlValue', 'evaluateMathInput', 'updateEvaluationDisplay',
        'updateAttemptsBadge', 'updateCurrentTopicName', 'updateStageBlueprint',
        'setStageControlDisabled', 'unlockNextStage', 'captureTaskQuestionState',
        'supportsLiveTaskDraft', 'renderTaskNavigationChips', 'persistActiveSession',
        'shouldRevealExhaustedTestStep', 'getAllowedStepAttempts', 'finalizeProblem',
        `
        let activeTaskState = getTaskState();
        let currentProblem = getProblem();
        let currentStepAttemptStates = getStepStates();
        let currentQuestionAnswers = getQuestionAnswers();
        let currentStageIdx = 0;
        let hadStageMistake = false;
        let currentFrqAttemptCount = 0;
        let currentFrqEvaluation = null;
        const bindOptionalStepButtons = () => {{}};
        const showTaskAdvanceButton = () => {{}};
        const hideTaskAdvanceButton = () => {{}};
        ${{helpers_code}}
        ${{capture_code}}
        ${{restore_code}}
        ${{submit_stage_code}}
        ${{submit_test_code}}
        return {{
            setControlFeedbackState,
            inferControlFeedbackState,
            captureCurrentQuestionState,
            restoreTaskQuestionState,
            submitStage,
            submitTestQuestion,
            syncFromOuter: () => {{
                activeTaskState = getTaskState();
                currentProblem = getProblem();
                currentStepAttemptStates = getStepStates();
                currentQuestionAnswers = getQuestionAnswers();
            }},
            getStepStates: () => currentStepAttemptStates,
        }};
        `
    )(
    document,
    state,
    () => activeTaskState,
    () => currentProblem,
    () => currentStepAttemptStates,
    v => {{ currentStepAttemptStates = v; }},
    () => currentQuestionAnswers,
    v => {{ currentQuestionAnswers = v; }},
    () => true,
    step => step.inputs,
    (stepIdx, def) => `s${{stepIdx}}-${{def.id}}`,
    (stepIdx, step) => step.inputs.map(def => dom.get(`s${{stepIdx}}-${{def.id}}`)),
    () => {{}},
    el => !String(el.value || '').trim(),
    () => {{}},
    (idx, msg) => {{ dom.get(`stage-input-warning-${{idx}}`).textContent = msg; }},
    () => false,
    el => el.value,
    v => Number(v),
    () => {{}},
    (el, used, max) => {{ el.textContent = `Attempts remaining: ${{max - used}} of ${{max}}`; }},
    () => {{}},
    () => {{}},
    (el, disabled) => {{ el.disabled = disabled; }},
    () => {{}},
    () => {{}},
    () => false,
    () => {{}},
    () => {{}},
    () => false,
    () => 2,
    async () => {{}}
);

(async () => {{
    // 1. Multi-input Practice Attempt 1: s0-a RIGHT (10), s0-b WRONG (99)
    s0a.value = '10';
    s0b.value = '99';
    await runner.submitStage(0);

    assert(s0a.classList.contains('answer-feedback-correct'), 'Correct sub-input needs solid correct class');
    assert.equal(s0a.dataset.feedbackState, 'correct');
    const badgeA = row0.querySelectorAll('.input-feedback-badge').find(b => b.dataset.feedbackFor === 's0-a');
    assert(badgeA, 'Correct sub-input must render explicit badge');
    assert(badgeA.classList.contains('input-feedback-badge-correct'));
    assert(badgeA.textContent.includes('✔') && badgeA.textContent.includes('Correct'));

    assert(s0b.classList.contains('answer-feedback-incorrect'), 'Wrong sub-input needs dashed incorrect class');
    assert.equal(s0b.dataset.feedbackState, 'incorrect');
    assert.equal(s0b.getAttribute('aria-invalid'), 'true');
    const badgeB = row0.querySelectorAll('.input-feedback-badge').find(b => b.dataset.feedbackFor === 's0-b');
    assert(badgeB, 'Incorrect sub-input must render explicit badge');
    assert(badgeB.classList.contains('input-feedback-badge-incorrect'));
    assert(badgeB.textContent.includes('✘') && badgeB.textContent.includes('Incorrect'));

    assert(dom.get('stage-box-0').classList.contains('retry-needed'), 'Retry stage box must have retry-needed class');
    assert(dom.get('stage-status-0').innerHTML.includes('stage-status-retry'));

    // 2. Capture state -> wipe controls -> restore -> verify badges survive question switch!
    const snapshot = runner.captureCurrentQuestionState();
    assert.deepEqual(snapshot.stageStates[0].feedbackStates, [
        {{ state: 'correct', showBadge: true }},
        {{ state: 'incorrect', showBadge: true }},
    ]);
    runner.setControlFeedbackState(s0a, '');
    runner.setControlFeedbackState(s0b, '');
    assert.equal(row0.querySelectorAll('.input-feedback-badge').length, 0);

    runner.restoreTaskQuestionState(snapshot);
    const restoredBadges = row0.querySelectorAll('.input-feedback-badge');
    assert.equal(restoredBadges.length, 2, 'Restored question must re-render both feedback badges');
    assert(s0a.classList.contains('answer-feedback-correct'));
    assert(s0b.classList.contains('answer-feedback-incorrect'));

    // 2b. Legacy snapshot without feedbackStates infers from feedbackStyles
    const legacySnapshot = JSON.parse(JSON.stringify(snapshot));
    delete legacySnapshot.stageStates[0].feedbackStates;
    legacySnapshot.stageStates[0].feedbackStyles = [
        {{ borderColor: '#16a34a', backgroundColor: '#f0fdf4' }},
        {{ borderColor: '#dc2626', backgroundColor: '#fef2f2' }},
    ];
    runner.setControlFeedbackState(s0a, '');
    runner.setControlFeedbackState(s0b, '');
    runner.restoreTaskQuestionState(legacySnapshot);
    assert.equal(s0a.dataset.feedbackState, 'correct');
    assert.equal(s0b.dataset.feedbackState, 'incorrect');

    // 3. Attempt 2: Student fixes s0-b -> 20 and passes!
    s0b.value = '20';
    await runner.submitStage(0);
    assert.equal(dom.get('stage-box-0').className, 'stage-box completed');
    assert(dom.get('stage-status-0').innerHTML.includes('stage-status-correct'));
    assert.equal(row0.querySelectorAll('.input-feedback-badge').length, 0, 'Completed step clears old retry badges');
    assert(s0a.classList.contains('answer-feedback-correct'));
    assert(s0b.classList.contains('answer-feedback-correct'));

    // 4. Exhausted multi-input practice step (Step 2): 2 attempts wrong -> keeps per-input ✔/✘ badges
    s1a.value = '5';
    s1b.value = '999';
    await runner.submitStage(1);
    await runner.submitStage(1);
    assert.equal(dom.get('stage-box-1').className, 'stage-box revealed');
    assert(dom.get('stage-status-1').innerHTML.includes('stage-status-incorrect'));
    const exBadgeA = row1.querySelectorAll('.input-feedback-badge').find(b => b.dataset.feedbackFor === 's1-a');
    const exBadgeB = row1.querySelectorAll('.input-feedback-badge').find(b => b.dataset.feedbackFor === 's1-b');
    assert(exBadgeA && exBadgeA.textContent.includes('✔') && exBadgeA.textContent.includes('Correct'));
    assert(exBadgeB && exBadgeB.textContent.includes('✘') && exBadgeB.textContent.includes('Incorrect'));

    // 5. Whole-question Test retry: missed step uses uniform ↻ Recheck (never leaks per-input ✔)
    activeTaskState = {{
        active: true, taskType: 'test', isVerifying: false, currentIndex: 1,
        questionsState: [{{ attempted: false, completed: false }}],
    }};
    currentStepAttemptStates = [
        {{ attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false }},
        {{ attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false }},
    ];
    runner.syncFromOuter();
    s0a.value = '10'; s0b.value = '20';
    s1a.value = '5';  s1b.value = '999'; // 1 right, 1 wrong on a Test!
    await runner.submitTestQuestion();

    assert.equal(dom.get('stage-box-0').className, 'stage-box completed');
    assert(dom.get('stage-status-0').innerHTML.includes('stage-status-correct'));
    assert.equal(dom.get('stage-box-1').className, 'stage-box active retry-needed');
    assert(dom.get('stage-status-1').innerHTML.includes('stage-status-retry'));
    assert(s1a.classList.contains('answer-feedback-retry'));
    assert(s1b.classList.contains('answer-feedback-retry'));
    assert.equal(s1a.style.borderColor, '#d97706');
    assert.equal(s1b.style.borderColor, '#d97706');
    const testBadges = row1.querySelectorAll('.input-feedback-badge');
    assert.equal(testBadges.length, 2);
    testBadges.forEach(b => {{
        assert(b.classList.contains('input-feedback-badge-retry'));
        assert(b.textContent.includes('↻') && b.textContent.includes('Recheck'));
    }});
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""

    res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Node test failed:\\nSTDOUT:\\n{res.stdout}\\nSTDERR:\\n{res.stderr}"


def test_color_blind_safe_css_distinct_border_patterns_and_pills():
    css = (ROOT / "app" / "static" / "style.css").read_text(encoding="utf-8")
    assert ".answer-feedback-correct" in css
    assert "border: 2px solid #0f766e !important;" in css
    assert ".answer-feedback-incorrect" in css
    assert "border: 2px dashed #b91c1c !important;" in css
    assert ".answer-feedback-retry" in css
    assert "border: 2px dashed #b45309 !important;" in css
    assert ".input-feedback-badge-correct" in css
    assert ".input-feedback-badge-incorrect" in css
    assert ".input-feedback-badge-retry" in css
    assert ".stage-status-pill" in css
    assert ".stage-box.active.retry-needed" in css
    assert "border: 2px dashed #b91c1c;" in css
    assert "border: 2px dotted #b45309;" in css


def test_roster_deduplication_and_teacher_js_no_undefined_teacher_classes(monkeypatch):
    from app.routes import gradebook as gradebook_routes

    teacher_js = (ROOT / "app" / "static" / "teacher.js").read_text(encoding="utf-8")
    assert "teacherClasses." not in teacher_js
    assert "teacherClasses " not in teacher_js
    assert "teacherClasses)" not in teacher_js

    class DuplicateEnrollmentDB:
        def table(self, name):
            class _Q:
                def select(self, *_a, **_kw): return self
                def eq(self, *_a, **_kw): return self
                def in_(self, *_a, **_kw): return self
                def order(self, *_a, **_kw): return self
                def execute(self):
                    if name == "enrollments":
                        return SimpleNamespace(data=[
                            {"student_id": "s2", "profiles": {"id": "s2", "full_name": "Zoe", "email": "zoe@school.edu"}},
                            {"student_id": "s1", "profiles": {"id": "s1", "full_name": "", "email": "ada@school.edu"}},
                            {"student_id": "s1", "profiles": {"id": "s1", "full_name": "Ada Lovelace", "email": "ada@school.edu"}},
                            {"student_id": "s2", "profiles": {"id": "s2", "full_name": "Zoe", "email": "zoe@school.edu"}},
                        ])
                    return SimpleNamespace(data=[])
            return _Q()

    fake_db = DuplicateEnrollmentDB()
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="t1"), "db": fake_db})
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: {"id": "cls-1"})

    client = TestClient(main.app)
    res = client.get("/api/teacher/roster/cls-1", headers={"Authorization": "Bearer tok"})
    assert res.status_code == 200
    roster = res.json()
    assert [row["id"] for row in roster] == ["s1", "s2"]
    assert roster[0]["name"] == "Ada Lovelace"

    gb = gradebook_routes._gradebook_data(fake_db, "cls-1")
    assert [row["id"] for row in gb["students"]] == ["s1", "s2"]
    assert gb["students"][0]["name"] == "Ada Lovelace"


def test_item_analysis_resolves_frq_step_and_legacy_topic_codes(monkeypatch):
    from app.engine.catalog import resolve_topic_title

    assert resolve_topic_title("frq_ht_prop_1samp") == "Full FRQ: 1-Sample z-Test for Proportion (p)"
    assert resolve_topic_title("frq_ht_mean_1samp") == "Full FRQ: 1-Sample t-Test for Mean (μ)"
    assert resolve_topic_title("eda_graphs") == "Comparing Two Distributions (Graphs)"
    assert resolve_topic_title("step__ht_prop_z__3") == "1-Sample z-Test for Proportion — Step 3: Conditions"
    assert resolve_topic_title("synthetic_unknown_topic") is None

    class ItemAnalysisDB:
        def table(self, name):
            class _Q:
                def select(self, *_a, **_kw): return self
                def eq(self, *_a, **_kw): return self
                def in_(self, *_a, **_kw): return self
                def execute(self):
                    if name == "assessments":
                        return SimpleNamespace(data=[{"id": "a1"}])
                    if name == "assessment_submissions":
                        return SimpleNamespace(data=[{
                            "assessment_id": "a1",
                            "question_breakdown": [
                                {"topic": "frq_ht_prop_1samp", "title": "frq_ht_prop_1samp", "points_earned": 0.25, "max_points": 1,
                                 "missed_steps": [{"step_index": 2, "step_label": "Conditions"}]},
                                {"topic": "frq_ht_mean_1samp", "points_earned": 0.5, "max_points": 1},
                                {"topic": "eda_graphs", "title": "", "points_earned": 1, "max_points": 1},
                                {"topic": "step__ht_prop_z__3", "title": "step__ht_prop_z__3", "points_earned": 0, "max_points": 1,
                                 "missed_steps": [{"step_index": 1, "step_label": "Conditions"}]},
                                {"topic": "custom_alpha", "title": "Custom Alpha Title", "points_earned": 1, "max_points": 1},
                            ],
                        }])
                    return SimpleNamespace(data=[])
            return _Q()

    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="t1"), "db": ItemAnalysisDB()})
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: {"id": "cls-1"})

    client = TestClient(main.app)
    res = client.get("/api/teacher/classes/cls-1/item-analysis", headers={"Authorization": "Bearer tok"})
    assert res.status_code == 200
    by_topic = {item["topic"]: item["title"] for item in res.json()["topics"]}
    assert by_topic["frq_ht_prop_1samp"] == "Full FRQ: 1-Sample z-Test for Proportion (p)"
    assert by_topic["frq_ht_mean_1samp"] == "Full FRQ: 1-Sample t-Test for Mean (μ)"
    assert by_topic["eda_graphs"] == "Comparing Two Distributions (Graphs)"
    assert by_topic["step__ht_prop_z__3"] == "1-Sample z-Test for Proportion — Step 3: Conditions"
    assert by_topic["custom_alpha"] == "Custom Alpha Title"
    step_titles = {item["topic"]: item["topic_title"] for item in res.json()["most_missed_steps"]}
    assert step_titles["frq_ht_prop_1samp"] == "Full FRQ: 1-Sample z-Test for Proportion (p)"


def test_teacher_preview_problem_endpoint_across_difficulties_and_frq(monkeypatch):
    assert not inspect.iscoroutinefunction(main.preview_teacher_problem)

    client = TestClient(main.app)

    # Unauthenticated request is rejected
    def deny(_auth):
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Unauthorized")

    monkeypatch.setattr(main, "verify_teacher_access", deny)
    assert client.get("/api/teacher/preview-problem?topic=ci_prop_z").status_code == 401

    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="t1")})
    for diff in ("standard", "advanced", "challenge"):
        res = client.get(
            f"/api/teacher/preview-problem?topic=ci_prop_z&reading_difficulty={diff}",
            headers={"Authorization": "Bearer tok"},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["topic"] == "ci_prop_z"
        assert data["reading_difficulty"] == diff
        assert data["prompt"]
        assert isinstance(data["steps"], list) and len(data["steps"]) > 0
        assert any(step.get("expected") for step in data["steps"])

    frq_res = client.get(
        "/api/teacher/preview-problem?topic=frq_ht_prop_1samp&reading_difficulty=challenge",
        headers={"Authorization": "Bearer tok"},
    )
    assert frq_res.status_code == 200, frq_res.text
    frq_data = frq_res.json()
    assert frq_data["title"] == "Full FRQ: 1-Sample z-Test for Proportion (p)"
    assert frq_data["problem_mode"] == "full_frq"
    assert isinstance(frq_data.get("exemplar"), dict) and frq_data["exemplar"]

    step_res = client.get(
        "/api/teacher/preview-problem?topic=step__ht_prop_z__1&reading_difficulty=standard",
        headers={"Authorization": "Bearer tok"},
    )
    assert step_res.status_code == 200, step_res.text
    assert step_res.json()["prompt"]


def test_gradebook_assessments_and_preview_ui_contracts():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for teacher UI sandbox test")

    teacher_html = (ROOT / "app" / "templates" / "teacher.html").read_text(encoding="utf-8")
    teacher_js = (ROOT / "app" / "static" / "teacher.js").read_text(encoding="utf-8")
    builder_html = (ROOT / "app" / "templates" / "create_assessment.html").read_text(encoding="utf-8")
    builder_js = (ROOT / "app" / "static" / "create_assessment.js").read_text(encoding="utf-8")

    # Gradebook legend and clean Assessments table headers (no Type column)
    assert "gradebook-legend-chip is-completed" in teacher_html
    assert "gradebook-legend-chip is-inprogress" in teacher_html
    assert "handleAssessSort('type')" not in teacher_html
    assert "question-preview-dialog" in builder_html
    assert ".qprev-layout" in builder_html
    assert "flex: 0 0 auto;" in builder_html
    assert "qprev-col-prompt" in builder_js
    assert "qprev-col-steps" in builder_js
    assert "skill-preview-trigger" in builder_js
    assert "block-preview-trigger" in builder_js
    assert "openSkillPreviewModal" in builder_js

    def extract_fn(source, marker):
        start = source.index(marker)
        paren_depth = 0
        body_start = None
        for idx in range(start, len(source)):
            ch = source[idx]
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth -= 1
            elif ch == "{" and paren_depth == 0:
                body_start = idx
                break
        assert body_start is not None, f"No body brace for {marker}"
        depth = 0
        for idx in range(body_start, len(source)):
            if source[idx] == "{":
                depth += 1
            elif source[idx] == "}":
                depth -= 1
                if depth == 0:
                    return source[start:idx + 1]
        raise AssertionError(f"Unclosed block for {marker}")

    gb_code = extract_fn(teacher_js, "function renderGradebook(")
    assess_code = extract_fn(teacher_js, "function renderAssessmentsList(")
    preview_variants_code = extract_fn(builder_js, "function getSkillPreviewVariants(")

    script = f"""
const assert = require('assert');
class FakeEl {{
    constructor(tag, id = '') {{
        this.tagName = tag.toUpperCase();
        this.id = id;
        this.className = '';
        this.textContent = '';
        this.innerHTML = '';
        this.title = '';
        this.style = {{}};
        this.dataset = {{}};
        this.attrs = {{}};
        this.children = [];
        this.listeners = {{}};
    }}
    setAttribute(k, v) {{ this.attrs[k] = String(v); }}
    getAttribute(k) {{ return this.attrs[k] ?? null; }}
    appendChild(c) {{ this.children.push(c); return c; }}
    append(...cs) {{ cs.forEach(c => this.appendChild(c)); }}
    replaceChildren(...cs) {{ this.children = [...cs]; }}
    addEventListener(k, fn) {{ this.listeners[k] = fn; }}
    querySelector(sel) {{
        const cls = sel.startsWith('.') ? sel.slice(1) : null;
        if (this._slots && cls && this._slots[cls]) return this._slots[cls];
        return null;
    }}
}}
const dom = new Map();
const reg = (tag, id) => {{ const el = new FakeEl(tag, id); dom.set(id, el); return el; }};
reg('thead', 'gradebook-thead');
reg('tbody', 'gradebook-tbody');
reg('tfoot', 'gradebook-tfoot');
reg('tbody', 'assess-tbody');

const makeTr = () => {{
    const tr = new FakeEl('tr');
    tr._slots = {{
        'title-cell-wrap': new FakeEl('span'),
        'results-cell': new FakeEl('td'),
        'actions-cell': new FakeEl('td'),
    }};
    return tr;
}};

const document = {{
    getElementById: id => dom.get(id) || null,
    createElement: tag => tag === 'tr' ? makeTr() : new FakeEl(tag),
}};

const renderGradebook = new Function('document', 'window', {json.dumps(gb_code)} + '; return renderGradebook;')(document, {{ open: () => {{}} }});
renderGradebook({{
    students: [
        {{ id: 's1', name: 'Mark Voight', email: 'mark1@school.edu' }},
        {{ id: 's2', name: 'Mark Voight', email: 'mark2@school.edu' }},
        {{ id: 's3', name: 'Cade Cook', email: 'cade@school.edu' }},
    ],
    assessments: [
        {{ id: 'a1', title: 'Review 1', type: 'assignment', counts_towards_average: true }},
        {{ id: 'a2', title: 'Final Part 1', type: 'test', counts_towards_average: true }},
        {{ id: 'a3', title: 'Corrections', type: 'test_correction', counts_towards_average: false }},
    ],
    grades: {{
        s1: {{
            a1: {{ score: 70.48, status: 'completed', in_progress: false }},
            a2: {{ score: null, status: 'in_progress', in_progress: true }},
            a3: {{ score: 36, status: 'in_progress', in_progress: true }},
        }},
    }},
}});

const headerRow = dom.get('gradebook-thead').children[0];
assert.equal(headerRow.children[1].children.length, 1, 'No badge-type pill in assessment headers');
assert.equal(headerRow.children[3].children[1].textContent, 'Excluded from avg');

const row1 = dom.get('gradebook-tbody').children[0];
assert.equal(row1.children[0].children[0].textContent, 'mark1@school.edu', 'Duplicate student names show email');
const doneBtn = row1.children[1].children[0];
assert(doneBtn.className.includes('is-completed'));
assert.equal(doneBtn.textContent, '70.5%');
assert(!doneBtn.textContent.includes('In Progress'));
const liveExamBtn = row1.children[2].children[0];
assert(liveExamBtn.className.includes('is-inprogress'));
assert.equal(liveExamBtn.textContent, '…');
assert(!liveExamBtn.textContent.includes('In Progress'));
const liveCorrBtn = row1.children[3].children[0];
assert(liveCorrBtn.className.includes('is-inprogress'));
assert.equal(liveCorrBtn.textContent, '36%');
assert(!liveCorrBtn.textContent.includes('In Progress'));

const row3 = dom.get('gradebook-tbody').children[2];
assert.equal(row3.children[0].children.length, 0, 'Unique student name stays clean');

const renderAssessmentsList = new Function(
    'document', 'currentAssessments', 'sortAssessmentsArray', 'showArchivedAssessments',
    'escapeHtml', 'editAssessment', 'duplicateAssessment', 'createTestCorrections',
    'archiveAssessment', 'restoreAssessment',
    {json.dumps(assess_code)} + '; return renderAssessmentsList;'
)(
    document,
    [{{ id: 'a1', title: 'Unit 4 Quiz', type: 'test', due_date: null, config: {{ access_code: '1234', time_limit_minutes: 45 }}, assessment_submissions: [{{ count: 3 }}] }}],
    items => items,
    false,
    s => String(s),
    () => {{}}, () => {{}}, () => {{}}, () => {{}}, () => {{}}
);
renderAssessmentsList();
const aRow = dom.get('assess-tbody').children[0];
const actionButtons = aRow._slots['actions-cell'].children[0].children;
assert.equal(actionButtons[0].textContent, '✎', 'Edit button must be icon-only');
assert.equal(actionButtons[0].dataset.tooltip, 'Edit assignment');
assert.equal(actionButtons[0].title, 'Edit assignment');
assert.equal(actionButtons[1].dataset.tooltip, 'Duplicate');
assert.equal(actionButtons[2].dataset.tooltip, 'Create test corrections');
assert.equal(actionButtons[3].dataset.tooltip, 'Print worksheet / answer key');
assert.equal(actionButtons[4].dataset.tooltip, 'Move to Trash');
assert.equal(aRow._slots['results-cell'].children[0].target, '_blank');

const getVariants = new Function(
    'FRQ_TOPIC_MAP', 'supportsAdvancedReading',
    {json.dumps(preview_variants_code)} + '; return getSkillPreviewVariants;'
)({{ ci_prop_z: 'frq_ci_prop_1samp' }}, id => id === 'ci_prop_z' || id === 'prob_tree');
assert.deepEqual(
    getVariants({{ id: 'ci_prop_z' }}).map(v => v.label),
    ['Compute', 'Apply', 'Challenge', 'FRQ Compute', 'FRQ Apply', 'FRQ Challenge']
);
assert.deepEqual(
    getVariants({{ id: 'prob_tree' }}).map(v => v.label),
    ['Compute', 'Apply', 'Challenge']
);
"""
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Node UI test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"


def test_teacher_check_preview_interactive_grading_across_modes(monkeypatch):
    from fastapi import HTTPException
    from app.engine.assessment_grading import get_step_input_definitions, is_select_definition

    assert not inspect.iscoroutinefunction(main.check_teacher_preview_answer)

    client = TestClient(main.app)

    def deny(_auth):
        raise HTTPException(status_code=401, detail="Unauthorized")

    monkeypatch.setattr(main, "verify_teacher_access", deny)
    assert client.post(
        "/api/teacher/check-preview",
        json={"mode": "single", "problem": {"expected_answers": [1.0]}, "user_answer": "1"},
    ).status_code == 401

    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="t1")})
    headers = {"Authorization": "Bearer tok"}

    preview_res = client.get("/api/teacher/preview-problem?topic=ci_prop_z&reading_difficulty=standard", headers=headers)
    assert preview_res.status_code == 200, preview_res.text
    preview_data = preview_res.json()
    assert isinstance(preview_data.get("problem"), dict)
    problem = preview_data["problem"]

    # Find a multi-input step containing at least one numeric field
    step_idx = None
    defs = []
    for idx, step in enumerate(problem.get("steps") or []):
        cand = get_step_input_definitions(problem, step)
        if len(cand) >= 2 and any(not is_select_definition(d) for d in cand):
            step_idx, defs = idx, cand
            break
    assert step_idx is not None, "Expected ci_prop_z to expose a multi-field step with numeric input"

    def correct_value(d):
        raw = d.get("expected")
        first = raw[0] if isinstance(raw, list) and raw else raw
        return str(first)

    correct_answers = [correct_value(d) for d in defs]
    numeric_idx = next(i for i, d in enumerate(defs) if not is_select_definition(d))
    num_val = float(correct_answers[numeric_idx])
    expr_answers = list(correct_answers)
    expr_answers[numeric_idx] = f"sqrt(({num_val})^2)" if num_val >= 0 else f"({num_val}*2)/2"

    all_ok = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "step", "problem": problem, "step_index": step_idx, "answers": expr_answers},
    )
    assert all_ok.status_code == 200, all_ok.text
    ok_body = all_ok.json()
    assert ok_body["correct"] is True
    assert all(item["correct"] is True for item in ok_body["field_results"])
    assert ok_body["field_results"][numeric_idx]["evaluated"] is not None

    partial_answers = list(correct_answers)
    partial_answers[numeric_idx] = str(num_val + 999)
    partial_res = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "step", "problem": problem, "step_index": step_idx, "answers": partial_answers},
    )
    assert partial_res.status_code == 200, partial_res.text
    partial_body = partial_res.json()
    assert partial_body["correct"] is False
    assert partial_body["field_results"][numeric_idx]["correct"] is False
    assert any(item["correct"] is True for i, item in enumerate(partial_body["field_results"]) if i != numeric_idx)

    bad_expr_answers = list(correct_answers)
    bad_expr_answers[numeric_idx] = "abc"
    bad_res = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "step", "problem": problem, "step_index": step_idx, "answers": bad_expr_answers},
    )
    assert bad_res.status_code == 200, bad_res.text
    bad_body = bad_res.json()
    assert bad_body["correct"] is False
    assert bad_body["invalid_expression"] is True
    assert bad_body["invalid_index"] == numeric_idx

    # Single mode on left_tail
    single_prev = client.get("/api/teacher/preview-problem?topic=left_tail&reading_difficulty=standard", headers=headers)
    assert single_prev.status_code == 200, single_prev.text
    single_prob = single_prev.json()["problem"]
    expected_single = float((single_prob.get("expected_answers") or single_prob.get("expected"))[0])
    s_ok = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "single", "problem": single_prob, "user_answer": f"({expected_single}*4)/4"},
    )
    assert s_ok.status_code == 200, s_ok.text
    assert s_ok.json()["correct"] is True
    assert s_ok.json()["evaluated"] == pytest.approx(round(expected_single, 4), abs=1e-4)

    s_wrong = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "single", "problem": single_prob, "user_answer": str(expected_single + 0.5)},
    )
    assert s_wrong.status_code == 200, s_wrong.text
    assert s_wrong.json()["correct"] is False

    # Full FRQ mode on frq_ht_prop_1samp
    frq_prev = client.get("/api/teacher/preview-problem?topic=frq_ht_prop_1samp&reading_difficulty=standard", headers=headers)
    assert frq_prev.status_code == 200, frq_prev.text
    frq_json = frq_prev.json()
    frq_prob = frq_json["problem"]
    exemplar = frq_json["exemplar"]
    combined = "\n\n".join(exemplar[k] for k in ("state", "plan", "do", "conclude") if exemplar.get(k))
    frq_ok = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "full_frq", "problem": frq_prob, "response_text": combined, "reading_difficulty": "standard"},
    )
    assert frq_ok.status_code == 200, frq_ok.text
    frq_ok_body = frq_ok.json()
    assert frq_ok_body["correct"] is True
    assert frq_ok_body["frq_result"]["score_code"] == "E"

    frq_bad = client.post(
        "/api/teacher/check-preview",
        headers=headers,
        json={"mode": "full_frq", "problem": frq_prob, "response_text": "p is probably different.", "reading_difficulty": "standard"},
    )
    assert frq_bad.status_code == 200, frq_bad.text
    frq_bad_body = frq_bad.json()
    assert frq_bad_body["correct"] is False
    assert isinstance(frq_bad_body["frq_result"].get("sections"), dict) and frq_bad_body["frq_result"]["sections"]


def test_interactive_question_preview_dom_and_key_toggle():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for interactive Question Preview DOM test")

    builder_html = (ROOT / "app" / "templates" / "create_assessment.html").read_text(encoding="utf-8")
    builder_js = (ROOT / "app" / "static" / "create_assessment.js").read_text(encoding="utf-8")

    assert 'id="question-preview-reset-btn"' in builder_html
    assert "↺ Clear Inputs" in builder_html
    assert 'id="question-preview-key-btn" class="btn-subtle" aria-pressed="false">🔑 Show Answer Key</button>' in builder_html

    start = builder_js.index("function buildPreviewVennSvg(")
    end = builder_js.index("window.addEventListener('load',", start)
    preview_code = builder_js[start:end]

    script = (
        "const assert = require('assert');\n"
        "class FakeClassList {\n"
        "    constructor(el) { this._el = el; this._set = new Set(); }\n"
        "    _sync(str) { this._set = new Set(String(str || '').split(/\\s+/).filter(Boolean)); }\n"
        "    add(...ns) { ns.forEach(n => n && this._set.add(n)); this._el._className = [...this._set].join(' '); }\n"
        "    remove(...ns) { ns.forEach(n => this._set.delete(n)); this._el._className = [...this._set].join(' '); }\n"
        "    contains(n) { return this._set.has(n); }\n"
        "}\n"
        "function matchesSel(node, sel) {\n"
        "    if (sel.startsWith('.')) return Boolean(node.classList && node.classList.contains(sel.slice(1)));\n"
        "    if (sel === '[data-qprev-answer-key=\"true\"]') return node.getAttribute && node.getAttribute('data-qprev-answer-key') === 'true';\n"
        "    if (sel === '[data-venn-value]') return node.getAttribute && node.getAttribute('data-venn-value') !== null;\n"
        "    const vm = sel.match(/^\\[data-venn-value=\"([^\"]+)\"\\]$/);\n"
        "    if (vm) return node.getAttribute && node.getAttribute('data-venn-value') === vm[1];\n"
        "    return node.tagName === sel.toUpperCase();\n"
        "}\n"
        "class FakeEl {\n"
        "    constructor(tag, id = '') {\n"
        "        this.tagName = String(tag).toUpperCase();\n"
        "        this.id = id; this.value = ''; this.hidden = false; this.disabled = false;\n"
        "        this.style = {}; this.dataset = {}; this.attrs = {}; this._className = '';\n"
        "        this.classList = new FakeClassList(this); this.children = []; this.parentNode = null;\n"
        "        this.listeners = {}; this.innerHTML = ''; this._text = '';\n"
        "    }\n"
        "    get className() { return this._className; }\n"
        "    set className(v) { this._className = String(v || ''); this.classList._sync(this._className); }\n"
        "    get textContent() {\n"
        "        if (this.children.length) return this.children.map(c => typeof c === 'string' ? c : c.textContent).join('');\n"
        "        return this._text;\n"
        "    }\n"
        "    set textContent(v) { this._text = String(v ?? ''); this.children = []; }\n"
        "    setAttribute(k, v) { this.attrs[k] = String(v); }\n"
        "    getAttribute(k) { return this.attrs[k] ?? null; }\n"
        "    removeAttribute(k) { delete this.attrs[k]; }\n"
        "    appendChild(c) {\n"
        "        const node = typeof c === 'string' ? { tagName: '#TEXT', textContent: c, classList: { contains: () => false }, getAttribute: () => null, children: [] } : c;\n"
        "        if (node.parentNode && node.remove) node.remove();\n"
        "        node.parentNode = this; this.children.push(node); return node;\n"
        "    }\n"
        "    append(...cs) { cs.forEach(c => this.appendChild(c)); }\n"
        "    replaceChildren(...cs) { this.children = []; cs.forEach(c => this.appendChild(c)); }\n"
        "    remove() {\n"
        "        if (!this.parentNode) return;\n"
        "        const i = this.parentNode.children.indexOf(this);\n"
        "        if (i >= 0) this.parentNode.children.splice(i, 1);\n"
        "        this.parentNode = null;\n"
        "    }\n"
        "    addEventListener(k, fn) { this.listeners[k] = fn; }\n"
        "    querySelectorAll(sel) {\n"
        "        const parts = sel.split(',').map(s => s.trim());\n"
        "        const out = [];\n"
        "        const walk = n => {\n"
        "            for (const c of (n.children || [])) {\n"
        "                if (parts.some(p => matchesSel(c, p))) out.push(c);\n"
        "                walk(c);\n"
        "            }\n"
        "        };\n"
        "        walk(this); return out;\n"
        "    }\n"
        "    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }\n"
        "}\n"
        "const dom = new Map();\n"
        "const reg = (tag, id) => { const el = new FakeEl(tag, id); dom.set(id, el); return el; };\n"
        "const body = reg('div', 'question-preview-body');\n"
        "const keyBtn = reg('button', 'question-preview-key-btn');\n"
        "const document = {\n"
        "    getElementById: id => dom.get(id) || null,\n"
        "    createElement: tag => new FakeEl(tag),\n"
        "    createElementNS: (_ns, tag) => new FakeEl(tag),\n"
        "    createTextNode: txt => String(txt),\n"
        "};\n"
        f"const previewCode = {json.dumps(preview_code)};\n"
        "const api = new Function('document', 'triggerKaTeX', 'getAuthHeaders', 'fetch',\n"
        "    'let activePreviewState = { skill: { id: \"demo\", title: \"Demo\" }, variants: [], activeVariant: { difficulty: \"standard\", label: \"Compute\", topicId: \"demo\" }, showAnswerKey: false, notation: \"ab\", requestVersion: 0, lastData: null };\\n' +\n"
        "    previewCode +\n"
        "    '\\nreturn { renderSkillPreviewPayload, syncPreviewAnswerKeyVisibility, resetPreviewInputs, setShowKey: v => { activePreviewState.showAnswerKey = v; } };'\n"
        ")(document, () => {}, () => ({}), async () => ({ ok: true, json: async () => ({}) }));\n"
        "\n"
        "// 1. Multi-step cloze + Venn payload\n"
        "api.renderSkillPreviewPayload({\n"
        "    topic: 'venn_prob',\n"
        "    prompt: '<p>Find Venn probabilities.</p>',\n"
        "    venn_diagram: { label_a: 'Cats', label_b: 'Dogs' },\n"
        "    steps: [\n"
        "        { step_num: 1, label: 'Decision', expected: ['Reject'] },\n"
        "        { step_num: 2, label: 'Regions', expected: ['0.2', '0.3', '0.1', '0.4'] },\n"
        "    ],\n"
        "    solution: '<p>Worked steps</p>',\n"
        "    problem: {\n"
        "        steps: [\n"
        "            { input_type: 'cloze', parts: ['We ', { component: 'dec' }, ' H0.'], components: [{ id: 'dec', type: 'select', options: [{ value: 'Reject', label: 'Reject' }, { value: 'Fail', label: 'Fail to reject' }], expected: ['Reject'] }] },\n"
        "            { venn_regions: true, input_type: 'compound', inputs: [\n"
        "                { id: 'r1', venn_region: 'p_a_only', expected: [0.2] },\n"
        "                { id: 'r2', venn_region: 'p_both', expected: [0.3] },\n"
        "                { id: 'r3', venn_region: 'p_b_only', expected: [0.1] },\n"
        "                { id: 'r4', venn_region: 'p_neither', expected: [0.4] },\n"
        "            ] },\n"
        "        ],\n"
        "    },\n"
        "});\n"
        "const selects = body.querySelectorAll('select');\n"
        "const inputs = body.querySelectorAll('input');\n"
        "const checkBtns = body.querySelectorAll('.qprev-check-btn');\n"
        "assert.equal(selects.length, 1);\n"
        "assert.equal(inputs.length, 4);\n"
        "assert.equal(checkBtns.length, 2);\n"
        "assert.equal(checkBtns[0].textContent, 'Check Step');\n"
        "const keys = body.querySelectorAll('[data-qprev-answer-key=\"true\"]');\n"
        "assert.equal(keys.length, 3);\n"
        "assert(keys.every(k => k.hidden === true), 'Keys must default hidden');\n"
        "\n"
        "selects[0].value = 'Reject';\n"
        "inputs[0].value = '0.2';\n"
        "inputs[0].listeners.input();\n"
        "assert.equal(body.querySelector('[data-venn-value=\"p_a_only\"]').textContent, '0.2');\n"
        "api.setShowKey(true);\n"
        "api.syncPreviewAnswerKeyVisibility();\n"
        "assert(keys.every(k => k.hidden === false), 'Keys reveal in place');\n"
        "assert.equal(keyBtn.getAttribute('aria-pressed'), 'true');\n"
        "assert.equal(selects[0].value, 'Reject', 'Select value preserved when revealing key');\n"
        "assert.equal(inputs[0].value, '0.2', 'Input value preserved when revealing key');\n"
        "api.resetPreviewInputs();\n"
        "assert.equal(selects[0].value, '');\n"
        "assert.equal(inputs[0].value, '');\n"
        "assert.equal(body.querySelector('[data-venn-value=\"p_a_only\"]').textContent, '');\n"
        "\n"
        "// 2. Single-answer payload\n"
        "api.setShowKey(false);\n"
        "api.renderSkillPreviewPayload({\n"
        "    topic: 'left_tail', prompt: '<p>Find area.</p>', input_label: 'Area',\n"
        "    expected_answer: '0.1587', problem: { input_type: 'math', expected_answers: [0.1587] },\n"
        "});\n"
        "assert.equal(body.querySelectorAll('input').length, 1);\n"
        "assert.equal(body.querySelectorAll('.qprev-check-btn')[0].textContent, 'Check Answer');\n"
        "assert.equal(body.querySelectorAll('.qprev-math-btn').length, 3);\n"
        "assert.equal(body.querySelector('[data-qprev-answer-key=\"true\"]').hidden, true);\n"
        "\n"
        "// 3. Full FRQ payload\n"
        "api.renderSkillPreviewPayload({\n"
        "    topic: 'frq_ht_prop_1samp', problem_mode: 'full_frq', prompt: '<p>Test p.</p>',\n"
        "    exemplar: { state: 'S', plan: 'P', do: 'D', conclude: 'C' },\n"
        "    problem: { type: 'frq_ht_prop_1samp', data: { is_test: true } },\n"
        "});\n"
        "const ta = body.querySelector('textarea');\n"
        "assert(ta, 'FRQ textarea must render');\n"
        "assert.equal(body.querySelectorAll('.qprev-check-btn')[0].textContent, 'Grade Free Response');\n"
        "assert(body.querySelectorAll('.qprev-symbol-pill').length >= 10);\n"
        "assert.equal(body.querySelector('[data-qprev-answer-key=\"true\"]').hidden, true);\n"
        "ta.value = 'phat = 0.5 and h0: p = 0.4';\n"
        "ta.listeners.input();\n"
        "assert(ta.value.includes('p̂') && ta.value.includes('H₀'), 'FRQ shorthand converts');\n"
        "api.setShowKey(true);\n"
        "api.syncPreviewAnswerKeyVisibility();\n"
        "assert.equal(body.querySelector('[data-qprev-answer-key=\"true\"]').hidden, false);\n"
        "assert(ta.value.includes('p̂'), 'FRQ text survives toggling exemplar key');\n"
        "api.resetPreviewInputs();\n"
        "assert.equal(ta.value, '');\n"
    )
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Interactive preview DOM test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"


def test_seeded_rng_same_prompt_diff_and_same_numbers_across_engines():
    import random as stdlib_random
    import re
    from app.engine.seeded_rng import seeded_generation

    def _strip_nums(text: str) -> str:
        return re.sub(r"\d+(?:\.\d+)?", "#", str(text or ""))

    def _extract_scenario_sig(topic: str, problem: dict) -> str:
        meta = problem.get("metadata") or {}
        if topic == "ci_prop_z":
            return str(meta.get("parameter_description") or _strip_nums(problem.get("prompt", "").split("<p>Assume")[0]))
        if topic == "ht_mean_t":
            return _strip_nums(re.split(r"<p>(?:Assume|Participants|The observations|The study)", problem.get("prompt", ""))[0])
        if topic == "chi_independence":
            return str(problem.get("table_data", {}).get("headers") or "") + "|" + _strip_nums(problem.get("prompt", ""))[:80]
        if topic == "reg_lsrl":
            return _strip_nums(problem.get("prompt", "").split("<table")[0])
        if topic == "prob_venn":
            vd = problem.get("venn_diagram") or {}
            return f"{vd.get('label_a')}|{vd.get('label_b')}"
        if topic == "prob_tree":
            return _strip_nums(problem.get("prompt", ""))
        if topic == "eda_graph_compare":
            return str(meta.get("graph_type") or "") + "|" + _strip_nums(problem.get("prompt", "").split("<figure")[0])
        if topic == "left_tail":
            return _strip_nums(problem.get("prompt", ""))
        if topic == "frq_ht_prop_1samp":
            return _strip_nums(re.split(r"<p>(?:Assume|Participants|The observations|The study)", problem.get("prompt", ""))[0])
        if topic == "step__ht_prop_z__1":
            return _strip_nums(re.split(r"<p>(?:Assume|Participants|The observations|The study)", problem.get("prompt", ""))[0])
        return _strip_nums(problem.get("prompt", ""))

    def _gen(topic: str):
        if topic == "frq_ht_prop_1samp":
            from app.engine.frq_inference import generate_frq_problem
            return generate_frq_problem(topic, "standard")
        if topic == "prob_tree":
            return main._generate_problem_for_topic(topic, "advanced", "ab")
        return main._generate_problem_for_topic(topic, "standard", "ab")

    topics = [
        "ci_prop_z",
        "ht_mean_t",
        "chi_independence",
        "reg_lsrl",
        "prob_venn",
        "prob_tree",
        "eda_graph_compare",
        "left_tail",
        "frq_ht_prop_1samp",
        "step__ht_prop_z__1",
    ]
    prompt_seed = 424242421
    num_seeds = [111111111, 222222222, 333333333, 444444444, 555555555]

    stdlib_random.seed(987654)
    state_before = stdlib_random.getstate()

    for topic in topics:
        with seeded_generation("same_prompt_same_numbers", prompt_seed, prompt_seed):
            p1 = _gen(topic)
        with seeded_generation("same_prompt_same_numbers", prompt_seed, prompt_seed):
            p2 = _gen(topic)
        assert p1.get("prompt") == p2.get("prompt"), f"{topic} prompt differed under same_prompt_same_numbers"
        if p1.get("steps") is not None:
            assert p1["steps"] == p2["steps"], f"{topic} steps differed under same_prompt_same_numbers"
        if p1.get("expected_answers") is not None:
            assert p1["expected_answers"] == p2["expected_answers"], f"{topic} expected_answers differed"

        base_sig = _extract_scenario_sig(topic, p1)
        variants = []
        for ns in num_seeds:
            with seeded_generation("same_prompt_diff_numbers", prompt_seed, ns):
                pv = _gen(topic)
            assert _extract_scenario_sig(topic, pv) == base_sig, (
                f"{topic} scenario changed across number seeds: {base_sig!r} vs {_extract_scenario_sig(topic, pv)!r}"
            )
            variants.append((pv.get("prompt"), str(pv.get("expected_answers") or pv.get("steps"))))
        assert len({v[0] for v in variants}) >= 2 or len({v[1] for v in variants}) >= 2, (
            f"{topic} did not vary numbers across distinct number seeds"
        )

    assert stdlib_random.getstate() == state_before, "seeded_generation must not mutate stdlib random state"


def test_assessment_lock_questions_and_problem_routes_respect_variation_modes(monkeypatch):
    class FakeSeedLockDB:
        def __init__(self, assessment):
            self.assessment = assessment
            self.drafts = {}

        def table(self, name):
            db = self

            class _Q:
                def __init__(self):
                    self.filters = {}
                    self.payload = None
                    self.op = "select"

                def select(self, *_a, **_kw):
                    self.op = "select"
                    return self

                def eq(self, col, val):
                    self.filters[col] = val
                    return self

                def upsert(self, payload, **_kw):
                    self.op = "upsert"
                    self.payload = payload
                    return self

                def execute(self):
                    if name == "classes":
                        return SimpleNamespace(data=[{"id": "cls-1", "default_notation": "ab"}])
                    if name == "assessment_drafts":
                        if self.op == "upsert":
                            key = (self.payload["assessment_id"], self.payload["student_id"])
                            db.drafts[key] = self.payload
                            return SimpleNamespace(data=[self.payload])
                        key = (self.filters.get("assessment_id"), self.filters.get("student_id"))
                        row = db.drafts.get(key)
                        return SimpleNamespace(data=[row] if row else [])
                    return SimpleNamespace(data=[])

            return _Q()

    task = {
        "id": "assess-var-1",
        "class_id": "cls-1",
        "type": "test",
        "config": {
            "blocks": [
                {
                    "id": "b1",
                    "topic": "ci_prop_z",
                    "title": "Fixed CI",
                    "count": 1,
                    "reading_difficulty": "standard",
                    "variation_mode": "same_prompt_same_numbers",
                    "problem_seed": 314159265,
                    "number_seed": 271828182,
                },
                {
                    "id": "b2",
                    "topic": "ci_prop_z",
                    "title": "Same Prompt Diff Nums CI",
                    "count": 1,
                    "reading_difficulty": "standard",
                    "variation_mode": "same_prompt_diff_numbers",
                    "problem_seed": 555666777,
                    "number_seed": None,
                },
                {
                    "id": "b3",
                    "topic": "left_tail",
                    "title": "Random Normal",
                    "count": 1,
                    "reading_difficulty": "standard",
                    "variation_mode": "random",
                    "problem_seed": None,
                    "number_seed": None,
                },
            ]
        },
    }
    db = FakeSeedLockDB(task)
    current_student = {"id": "student-1"}

    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id=current_student["id"])))
    monkeypatch.setattr(main, "_verify_student_draft_access", lambda *_args: task)
    monkeypatch.setattr(main, "_verify_test_launch_token", lambda *_args: None)
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="t1")})

    client = TestClient(main.app)
    headers = {"Authorization": "Bearer tok"}

    current_student["id"] = "student-1"
    r1 = client.post(
        "/api/student/assessments/assess-var-1/lock-questions",
        headers=headers,
        json={"reset_version": None, "initial_state": {"totalQuestions": 3}},
    )
    assert r1.status_code == 200, r1.text
    lp1 = r1.json()["locked_problems"]

    current_student["id"] = "student-2"
    r2 = client.post(
        "/api/student/assessments/assess-var-1/lock-questions",
        headers=headers,
        json={"reset_version": None, "initial_state": {"totalQuestions": 3}},
    )
    assert r2.status_code == 200, r2.text
    lp2 = r2.json()["locked_problems"]

    raw_lp1 = db.drafts[("assess-var-1", "student-1")]["state"]["locked_problems"]
    raw_lp2 = db.drafts[("assess-var-1", "student-2")]["state"]["locked_problems"]

    # Q1: same_prompt_same_numbers -> identical prompt & server-side steps; student payload stays sanitized
    assert lp1["1"]["problem"]["prompt"] == lp2["1"]["problem"]["prompt"]
    assert raw_lp1["1"]["problem"]["steps"] == raw_lp2["1"]["problem"]["steps"]
    assert "expected" not in lp1["1"]["problem"]["steps"][0]

    # Q2: same_prompt_diff_numbers -> same scenario parameter, different numbers/prompt/steps
    import re
    def strip_n(s): return re.sub(r"\d+(?:\.\d+)?", "#", str(s or ""))
    assert strip_n(lp1["2"]["problem"]["prompt"].split("<p>Assume")[0]) == strip_n(
        lp2["2"]["problem"]["prompt"].split("<p>Assume")[0]
    )
    assert raw_lp1["2"]["problem"]["metadata"]["parameter_description"] == raw_lp2["2"]["problem"]["metadata"]["parameter_description"]
    assert lp1["2"]["problem"]["prompt"] != lp2["2"]["problem"]["prompt"]
    assert raw_lp1["2"]["problem"]["steps"] != raw_lp2["2"]["problem"]["steps"]

    # Teacher preview-problem returns seeds, replays identically, and re-numbers while keeping scenario
    pv1 = client.get("/api/teacher/preview-problem?topic=ci_prop_z&reading_difficulty=standard", headers=headers)
    assert pv1.status_code == 200, pv1.text
    d1 = pv1.json()
    assert isinstance(d1.get("problem_seed"), int) and d1["problem_seed"] > 0
    assert isinstance(d1.get("number_seed"), int) and d1["number_seed"] > 0

    pv_replay = client.get(
        f"/api/teacher/preview-problem?topic=ci_prop_z&reading_difficulty=standard"
        f"&variation_mode=same_prompt_same_numbers&problem_seed={d1['problem_seed']}&number_seed={d1['number_seed']}",
        headers=headers,
    )
    assert pv_replay.status_code == 200, pv_replay.text
    assert pv_replay.json()["prompt"] == d1["prompt"]

    renum_prompts = set()
    for _ in range(4):
        pv_new = client.get(
            f"/api/teacher/preview-problem?topic=ci_prop_z&reading_difficulty=standard"
            f"&variation_mode=same_prompt_diff_numbers&problem_seed={d1['problem_seed']}",
            headers=headers,
        )
        assert pv_new.status_code == 200, pv_new.text
        dn = pv_new.json()
        assert dn["problem"]["metadata"]["parameter_description"] == d1["problem"]["metadata"]["parameter_description"]
        renum_prompts.add(dn["prompt"])
    assert len(renum_prompts) >= 2

    # Stateless GET /api/problem/ci for Homework Assignments
    hw1 = client.get("/api/problem/ci?topic=prop_z&variation_mode=same_prompt_same_numbers&problem_seed=987654321&number_seed=987654321&slot=0")
    hw2 = client.get("/api/problem/ci?topic=prop_z&variation_mode=same_prompt_same_numbers&problem_seed=987654321&number_seed=987654321&slot=0")
    assert hw1.status_code == 200 and hw2.status_code == 200
    assert hw1.json()["prompt"] == hw2.json()["prompt"]

    hw_diff_prompts = set()
    hw_base_param = hw1.json()["metadata"]["parameter_description"]
    for _ in range(4):
        hwd = client.get("/api/problem/ci?topic=prop_z&variation_mode=same_prompt_diff_numbers&problem_seed=987654321")
        assert hwd.status_code == 200
        assert hwd.json()["metadata"]["parameter_description"] == hw_base_param
        hw_diff_prompts.add(hwd.json()["prompt"])
    assert len(hw_diff_prompts) >= 2


def test_builder_variation_mode_controls_and_preview_locking_ui():
    builder_html = (ROOT / "app" / "templates" / "create_assessment.html").read_text(encoding="utf-8")
    builder_js = (ROOT / "app" / "static" / "create_assessment.js").read_text(encoding="utf-8")
    app_js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")

    assert 'id="question-preview-renumber-btn"' in builder_html
    assert 'id="question-preview-variation-select"' in builder_html
    assert "variation-mode-" in builder_js
    assert "same_prompt_diff_numbers" in builder_js
    assert "same_prompt_same_numbers" in builder_js
    assert "normalizeBlockVariationMode" in builder_js
    assert "function getActiveTaskSeedParams()" in app_js
    assert "same_prompt_diff_numbers" in app_js
    assert "same_prompt_same_numbers" in app_js


def test_normal_and_prob_sampling_multi_scenarios_and_challenge_rigor():
    from app.engine.normal_dist import generate_normal_problem, verify_normal_answer
    from app.engine.probability_sampling import (
        generate_binomial_geom_problem,
        generate_discrete_rv_problem,
        generate_sampling_dist_problem,
    )
    from app.engine.seeded_rng import seeded_generation

    # Multiple distinct scenarios for normal_dist advanced
    for topic in ("between", "left_tail", "right_tail", "inverse"):
        openings = set()
        for seed in range(1, 25):
            with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
                p = generate_normal_problem(topic, "advanced")
            openings.add(p["prompt"].split(" are approximately")[0])
        assert len(openings) >= 3, f"Expected scenario variety for {topic}"

    # Normal challenge rigor
    between_ch_variants = set()
    for seed in range(1, 25):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            p = generate_normal_problem("between", "challenge")
        assert "population variance" in p["prompt"].lower()
        assert verify_normal_answer(p["expected_answers"][0], p["expected_answers"], p["tolerance"])
        if "outside" in p["prompt"].lower():
            between_ch_variants.add("outside")
        elif "within" in p["prompt"].lower():
            between_ch_variants.add("symmetric_radius")
    assert between_ch_variants == {"outside", "symmetric_radius"}

    for topic in ("left_tail", "right_tail"):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=11, number_seed=11):
            p = generate_normal_problem(topic, "challenge")
        assert "population variance" in p["prompt"].lower()
        assert "specification" in p["prompt"].lower()

    inv_labels = set()
    for seed in range(1, 25):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            p = generate_normal_problem("inverse", "challenge")
        inv_labels.add(p["input_label"])
        assert p["tolerance"] >= 0.35
        assert verify_normal_answer(p["expected_answers"][0], p["expected_answers"], p["tolerance"])
    assert inv_labels == {"Population Mean (μ):", "Standard Deviation (σ):"}

    # Discrete RV scenario expansion & non-consecutive challenge outcomes
    drv_headers = set()
    for seed in range(1, 30):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            p = generate_discrete_rv_problem("challenge")
        drv_headers.add(p["table_data"]["headers"][0])
        xs = [int(r[0]) for r in p["table_data"]["rows"]]
        assert xs != list(range(len(xs))), "Challenge discrete RV should use non-consecutive outcomes"
        assert "probability of" in p["steps"][0]["label"].lower()
        assert "mean" in p["steps"][1]["label"].lower()
        assert "standard deviation" in p["steps"][2]["label"].lower()
    assert len(drv_headers) >= 4

    # Binomial/Geometric advanced keeps "inspector" and expands contexts; challenge uses complement + strict/interval
    bg_adv_prompts = set()
    for seed in range(1, 30):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            p = generate_binomial_geom_problem("advanced")
        assert "inspector" in p["prompt"].lower()
        bg_adv_prompts.add(p["prompt"].split(" Let X")[0])
    assert len(bg_adv_prompts) >= 4

    for seed in range(1, 25):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            p = generate_binomial_geom_problem("challenge")
        assert p["steps"][1]["label"] == "Requested probability:"
        assert "1 -" in p["solution"]
        assert "strictly" in p["prompt"].lower() or "inclusive" in p["prompt"].lower()

    # Sampling distributions: no "using a normal model" in advanced/challenge; challenge mean variance/two-sided & prop count
    seen_mean_ch = False
    seen_prop_ch = False
    for seed in range(1, 40):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            adv = generate_sampling_dist_problem("advanced")
            ch = generate_sampling_dist_problem("challenge")
        assert "using a normal model" not in adv["prompt"].lower()
        assert "using a normal model" not in ch["prompt"].lower()
        if ch["type"] == "sampling_mean":
            seen_mean_ch = True
            assert "population variance" in ch["prompt"].lower()
            assert "differs from" in ch["prompt"].lower()
        else:
            seen_prop_ch = True
            assert "sampled individuals" in ch["prompt"].lower()
    assert seen_mean_ch and seen_prop_ch


def test_student_exam_review_release_gating_and_teacher_overrides(monkeypatch):
    class FakeReviewDB:
        def __init__(self, assessment, classes, enrollments, submissions):
            self.assessment = assessment
            self.classes = classes
            self.enrollments = enrollments
            self.submissions = submissions

        def rpc(self, name, _params):
            class _Rpc:
                def execute(inner):
                    if name == "student_assessment_list":
                        return SimpleNamespace(data=[{
                            **self.assessment,
                            "requires_access_code": False,
                            "access_unlocked": True,
                            "already_submitted": True,
                        }])
                    return SimpleNamespace(data=[])
            return _Rpc()

        def table(self, name):
            db = self

            class _Q:
                def __init__(self):
                    self.filters = {}
                    self.in_filters = {}
                    self.op = "select"
                    self.payload = None

                def select(self, *_a, **_kw):
                    self.op = "select"
                    return self

                def update(self, payload):
                    self.op = "update"
                    self.payload = payload
                    return self

                def eq(self, col, val):
                    self.filters[col] = val
                    return self

                def in_(self, col, vals):
                    self.in_filters[col] = list(vals)
                    return self

                def execute(self):
                    if name == "assessments":
                        if self.op == "update":
                            if self.filters.get("id") == db.assessment["id"]:
                                db.assessment.update(self.payload)
                                return SimpleNamespace(data=[db.assessment])
                            return SimpleNamespace(data=[])
                        return SimpleNamespace(data=[db.assessment] if self.filters.get("id") == db.assessment["id"] else [])
                    if name == "classes":
                        rows = db.classes
                        if "id" in self.filters:
                            rows = [c for c in rows if c["id"] == self.filters["id"]]
                        if "id" in self.in_filters:
                            rows = [c for c in rows if c["id"] in self.in_filters["id"]]
                        return SimpleNamespace(data=rows)
                    if name == "enrollments":
                        rows = [
                            e for e in db.enrollments
                            if ("class_id" not in self.filters or e["class_id"] == self.filters["class_id"])
                            and ("student_id" not in self.filters or e["student_id"] == self.filters["student_id"])
                        ]
                        return SimpleNamespace(data=rows)
                    if name == "assessment_submissions":
                        rows = [
                            s for s in db.submissions
                            if ("assessment_id" not in self.filters or s["assessment_id"] == self.filters["assessment_id"])
                            and ("student_id" not in self.filters or s["student_id"] == self.filters["student_id"])
                            and ("assessment_id" not in self.in_filters or s["assessment_id"] in self.in_filters["assessment_id"])
                        ]
                        return SimpleNamespace(data=rows)
                    return SimpleNamespace(data=[])

            return _Q()

    assessment = {
        "id": "exam-rev-1",
        "class_id": "cls-1",
        "title": "Midterm Exam",
        "type": "test",
        "is_active": True,
        "config": {"blocks": []},
    }
    submission = {
        "id": "sub-1",
        "assessment_id": "exam-rev-1",
        "student_id": "stu-1",
        "status": "submitted",
        "score": 83,
        "submitted_at": "2026-12-30T12:00:00Z",
        "responses": [{"questionIndex": 1, "score": 0.0, "correct": False, "answer": "0.10"}],
        "details": {
            "question_snapshots": {
                "1": {
                    "q_num": 1,
                    "title": "Normal Left Tail",
                    "topic": "left_tail",
                    "prompt": "Find P(X < 40).",
                    "score": 0.0,
                    "correct": False,
                    "expected_answer": "0.2500",
                    "solution": "<p>Step solution</p>",
                    "steps": [
                        {
                            "step_num": 1,
                            "label": "Probability:",
                            "earned_credit": False,
                            "resolved": True,
                            "student_values": ["0.10"],
                            "expected": ["0.2500"],
                        }
                    ],
                }
            },
            "question_breakdown": [
                {
                    "q_num": 1,
                    "topic": "left_tail",
                    "max_points": 1.0,
                    "points_earned": 0.0,
                    "teacher_override_full_credit": True,
                    "missed_steps": [],
                }
            ],
        },
    }
    db = FakeReviewDB(
        assessment=assessment,
        classes=[{"id": "cls-1", "name": "AP Stats", "teacher_id": "t-1", "default_notation": "ab"}],
        enrollments=[{"class_id": "cls-1", "student_id": "stu-1"}],
        submissions=[submission],
    )

    monkeypatch.setattr(main, "verify_teacher_access", lambda _a: {"user": SimpleNamespace(id="t-1"), "db": db})
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_a: None)
    monkeypatch.setattr(main, "verify_student_session", lambda _a: (db, SimpleNamespace(id="stu-1")))

    client = TestClient(main.app)
    headers = {"Authorization": "Bearer tok"}

    # Hidden by default
    blocked = client.get("/api/student/assessments/exam-rev-1/review", headers=headers)
    assert blocked.status_code == 403
    assert main._get_student_tasks(db, "stu-1")[0]["results_released"] is False

    # Teacher releases results
    rel = client.patch(
        "/api/teacher/assessments/exam-rev-1/results-release",
        headers=headers,
        json={"results_release_mode": "full_review"},
    )
    assert rel.status_code == 200
    assert rel.json()["results_release_mode"] == "full_review"
    assert main._get_student_tasks(db, "stu-1")[0]["results_released"] is True

    # Student can now read review, with teacher override overlaid from question_breakdown
    rev = client.get("/api/student/assessments/exam-rev-1/review", headers=headers)
    assert rev.status_code == 200
    data = rev.json()
    q1 = data["questions"][0]
    assert q1["teacher_override"] is True
    assert q1["score"] == 1.0
    assert q1["steps"][0]["earned_credit"] is True
    assert q1["solution"] == "<p>Step solution</p>"

    # Non-test rejects results release toggle
    assessment["type"] = "assignment"
    bad_type = client.patch(
        "/api/teacher/assessments/exam-rev-1/results-release",
        headers=headers,
        json={"results_release_mode": "full_review"},
    )
    assert bad_type.status_code == 400

    # UI wiring checks
    assert "test-results-release-mode" in (ROOT / "app" / "templates" / "create_assessment.html").read_text(encoding="utf-8")
    assert "live-release-results-btn" in (ROOT / "app" / "templates" / "teacher_live.html").read_text(encoding="utf-8")
    assert "student-exam-review-dialog" in (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    assert "openStudentAssessmentReview" in (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")


def test_teacher_printable_assessment_endpoint_and_page(monkeypatch):
    task = {
        "id": "print-1",
        "class_id": "cls-1",
        "title": "Unit 5 Printable Quiz",
        "type": "test",
        "due_date": "2027-01-15",
        "config": {
            "time_limit_minutes": 35,
            "blocks": [
                {
                    "id": "b1",
                    "topic": "left_tail",
                    "title": "Normal Left Tail",
                    "count": 1,
                    "reading_difficulty": "standard",
                    "variation_mode": "same_prompt_same_numbers",
                    "problem_seed": 222333444,
                    "number_seed": 222333444,
                },
                {
                    "id": "b2",
                    "topic": "frq_ci_prop_1samp",
                    "title": "1-Prop CI FRQ",
                    "count": 1,
                    "reading_difficulty": "standard",
                    "variation_mode": "random",
                    "problem_seed": None,
                    "number_seed": None,
                },
            ],
        },
    }
    fake_db = SimpleNamespace(
        table=lambda _name: SimpleNamespace(
            select=lambda *_a, **_kw: SimpleNamespace(
                eq=lambda *_a2, **_kw2: SimpleNamespace(
                    execute=lambda: SimpleNamespace(data=[{"id": "cls-1", "default_notation": "ab"}])
                )
            )
        )
    )
    monkeypatch.setattr(main, "verify_teacher_access", lambda _a: {"user": SimpleNamespace(id="t-1"), "db": fake_db})
    monkeypatch.setattr(main, "_verify_teacher_assessment_access", lambda *_a: task)

    client = TestClient(main.app)
    page = client.get("/teacher/assessments/print-1/print")
    assert page.status_code == 200
    assert "/static/teacher_print.js" in page.text
    for elem_id in ("print-toggle-workspace", "print-toggle-key", "print-toggle-solutions", "print-reroll-btn"):
        assert elem_id in page.text

    headers = {"Authorization": "Bearer tok"}
    r1 = client.get("/api/teacher/assessments/print-1/printable?version_seed=12345", headers=headers)
    r2 = client.get("/api/teacher/assessments/print-1/printable?version_seed=12345", headers=headers)
    r3 = client.get("/api/teacher/assessments/print-1/printable?version_seed=67890", headers=headers)
    assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 200
    p1, p2, p3 = r1.json(), r2.json(), r3.json()
    assert p1 == p2
    assert p1["questions"][0]["prompt"] == p3["questions"][0]["prompt"]  # same_prompt_same_numbers locked
    assert p1["questions"][1]["exemplar"] or p1["questions"][1]["solution"]  # FRQ exemplar preserved for key
    assert p1["questions"][0]["plot_data"] is not None







