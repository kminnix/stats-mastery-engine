import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main


class FakeDraftTable:
    def __init__(self, rows, *, missing_table=False):
        self.rows = rows
        self.missing_table = missing_table
        self._op = "select"
        self._filters = []
        self._in_filters = []
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def eq(self, key, value):
        self._filters.append((key, value))
        return self

    def in_(self, key, values):
        self._in_filters.append((key, set(str(v) for v in values)))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = dict(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def _matches(self, row):
        eq_ok = all(str(row.get(k)) == str(v) for k, v in self._filters)
        in_ok = all(str(row.get(k)) in vals for k, vals in self._in_filters)
        return eq_ok and in_ok

    def execute(self):
        if self.missing_table:
            raise RuntimeError('relation "public.assessment_drafts" does not exist')
        if self._op == "select":
            return SimpleNamespace(data=[dict(r) for r in self.rows if self._matches(r)])
        if self._op == "update":
            updated = []
            for row in self.rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)
        if self._op == "upsert":
            key = (str(self._payload["assessment_id"]), str(self._payload["student_id"]))
            for idx, row in enumerate(self.rows):
                if (str(row["assessment_id"]), str(row["student_id"])) == key:
                    self.rows[idx] = dict(self._payload)
                    return SimpleNamespace(data=[dict(self._payload)])
            self.rows.append(dict(self._payload))
            return SimpleNamespace(data=[dict(self._payload)])
        if self._op == "delete":
            removed = [r for r in self.rows if self._matches(r)]
            self.rows[:] = [r for r in self.rows if not self._matches(r)]
            return SimpleNamespace(data=removed)
        return SimpleNamespace(data=[])


class FakeDB:
    def __init__(self, *, enrolled=True, locked=False, reset_version=None, missing_draft_table=False, config=None, assessment_type="test"):
        self.enrolled = enrolled
        self.locked = locked
        self.reset_version = reset_version
        self.missing_draft_table = missing_draft_table
        self.assessment_type = assessment_type
        self.drafts = []
        self.submissions = []
        self.profiles = [{"id": "student-1", "full_name": "Ada Lovelace", "email": "ada@example.com"}]
        self.config = dict(config) if isinstance(config, dict) else {}
        self.class_row = {
            "id": "cls-1",
            "teacher_id": "teacher-1",
            "default_notation": "ab",
            "tool_policy": {},
        }

    def table(self, name):
        if name == "assessment_drafts":
            return FakeDraftTable(self.drafts, missing_table=self.missing_draft_table)
        if name == "assessment_submissions":
            return FakeDraftTable(self.submissions)
        if name == "profiles":
            return FakeDraftTable(self.profiles)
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
            return FakeDraftTable(rows)
        if name == "enrollments":
            rows = [{"class_id": "cls-1", "student_id": "student-1"}] if self.enrolled else []
            return FakeDraftTable(rows)
        if name == "classes":
            outer = self
            class ClassTable(FakeDraftTable):
                def update(self, values):
                    self._op = "update"
                    self._payload = dict(values)
                    return self

                def execute(self):
                    if self._op == "update":
                        outer.class_row.update(self._payload)
                        return SimpleNamespace(data=[dict(outer.class_row)])
                    return super().execute()
            return ClassTable([self.class_row])
        raise AssertionError(f"Unexpected table {name}")

    def rpc(self, name, _params):
        if name == "student_assessment_list":
            data = [{"id": "assess-1", "requires_access_code": True, "access_unlocked": False}] if self.locked else []
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        raise AssertionError(f"Unexpected rpc {name}")


def test_tool_policy_assessment_defaults_and_class_settings_patch(monkeypatch):
    defaults = main.ToolPolicy()
    assert defaults.default_test_guidance_mode == "independent"
    assert defaults.default_test_submission_mode == "whole_question"
    assert defaults.default_test_reveal_after_exhausted is False

    db = FakeDB()
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)

    client = TestClient(main.app)
    res = client.patch(
        "/api/teacher/classes/cls-1/settings",
        headers={"Authorization": "Bearer tok"},
        json={
            "tool_policy": {
                "default_test_guidance_mode": "walkthrough",
                "default_test_submission_mode": "step_by_step",
                "default_test_reveal_after_exhausted": True,
            }
        },
    )
    assert res.status_code == 200, res.text
    policy = res.json()["tool_policy"]
    assert policy["default_test_guidance_mode"] == "walkthrough"
    assert policy["default_test_submission_mode"] == "step_by_step"
    assert policy["default_test_reveal_after_exhausted"] is True


def test_server_assessment_draft_lifecycle_and_security(monkeypatch):
    db = FakeDB(reset_version="rev-1")
    user = SimpleNamespace(id="student-1")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, user))
    client = TestClient(main.app)
    headers = {"Authorization": "Bearer tok"}

    # Empty initially
    res = client.get("/api/student/assessments/assess-1/draft", headers=headers)
    assert res.status_code == 200
    assert res.json() == {"draft": None, "server_drafts_available": True}

    # Save draft from device A
    state = {"taskType": "test", "taskId": "assess-1", "currentIndex": 2, "responses": [{"q": 1}]}
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=headers,
        json={"state": state, "reset_version": "rev-1"},
    )
    assert put_res.status_code == 200
    assert put_res.json()["status"] == "saved"
    assert put_res.json()["server_drafts_available"] is True

    # Resume draft on device B
    get_res = client.get("/api/student/assessments/assess-1/draft", headers=headers)
    assert get_res.status_code == 200
    body = get_res.json()
    assert body["server_drafts_available"] is True
    assert body["draft"]["state"]["currentIndex"] == 2

    # Stale reset_version rejected on PUT (409) and discarded on GET
    stale_put = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=headers,
        json={"state": state, "reset_version": "old-rev"},
    )
    assert stale_put.status_code == 409
    db.reset_version = "rev-2"
    after_reset = client.get("/api/student/assessments/assess-1/draft", headers=headers)
    assert after_reset.status_code == 200
    assert after_reset.json()["draft"] is None
    assert db.drafts == []

    # Unenrolled student rejected with 403
    db.enrolled = False
    assert client.get("/api/student/assessments/assess-1/draft", headers=headers).status_code == 403

    # PIN-locked assessment rejected with 403
    db.enrolled = True
    db.locked = True
    assert client.get("/api/student/assessments/assess-1/draft", headers=headers).status_code == 403

    # Graceful fallback before migration is applied
    db_missing = FakeDB(missing_draft_table=True)
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db_missing, user))
    fb_get = client.get("/api/student/assessments/assess-1/draft", headers=headers)
    assert fb_get.status_code == 200
    assert fb_get.json() == {"draft": None, "server_drafts_available": False}
    fb_put = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=headers,
        json={"state": state, "reset_version": None},
    )
    assert fb_put.status_code == 200
    assert fb_put.json() == {"status": "local_only", "server_drafts_available": False}


def test_assessment_renaming_and_frontend_grading_behavior():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to test app.js Assessment behavior")

    client = TestClient(main.app)
    builder_html = client.get("/teacher/assignments/new").text
    builder_js = client.get("/static/create_assessment.js").text
    assert '<option value="test">Assessment</option>' in builder_html
    assert "Timed Test" not in builder_html
    assert "Timed Test" not in builder_js
    assert "Check Mode:" in builder_js
    assert "After Tries Exhausted:" in builder_js

    teacher_html = client.get("/teacher").text
    assert "Default Assessment Blueprint Guidance:" not in teacher_html
    assert "Default Multi-Step Check Mode:" in teacher_html
    assert "When Attempts Run Out on a Step:" in teacher_html

    app_js = client.get("/static/app.js").text
    assert "← Exit Assessment" in app_js
    assert "Test response recorded." not in app_js

    # Execute extracted helpers & submitTestQuestion / submitStage in Node to verify
    # step-level grading without sub-part disclosure, full credit on retry, chip statuses,
    # teacher-configured guidance, and draft timestamp resolution.
    script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');

function sliceFn(name, nextMarker) {
    const start = src.indexOf(name);
    assert(start >= 0, `Missing ${name}`);
    const end = src.indexOf(nextMarker, start + name.length);
    assert(end > start, `Missing end ${nextMarker} after ${name}`);
    return src.slice(start, end);
}

// 1. Guidance & chip status & draft timestamp picker
const guidanceCode = sliceFn('function getActiveGuidanceMode()', 'function updateGuidanceControls()');
const chipCode = sliceFn('function getAssessmentChipStatus(', 'function renderTaskNavigationChips()');
const pickCode = sliceFn('function pickNewerTestDraft(', 'function incompleteTestStorageKey(');

let activeTaskState = {
    active: true, taskType: 'test', allowHints: false, currentIndex: 1,
    currentBlock: { guidance_mode: 'independent' },
    questionQueue: [{ guidance_mode: 'independent', qInBlock: 0, test_submission_mode: 'whole_question', test_reveal_after_exhausted: false }]
};
const helpers = new Function('activeTaskState', 'localStorage', 'GUIDED_BLUEPRINTS_KEY',
    `${guidanceCode}\n${chipCode}\n${pickCode}\nreturn { getActiveGuidanceMode, getActiveTestSubmissionMode, shouldRevealExhaustedTestStep, getAssessmentChipStatus, pickNewerTestDraft };`
)(activeTaskState, { getItem: () => null }, 'g');

assert.equal(helpers.getActiveGuidanceMode(), 'independent');
activeTaskState.questionQueue[0].guidance_mode = 'walkthrough';
assert.equal(helpers.getActiveGuidanceMode(), 'walkthrough');
activeTaskState.questionQueue[0].guidance_mode = 'fading';
assert.equal(helpers.getActiveGuidanceMode(), 'walkthrough');
activeTaskState.questionQueue[0].qInBlock = 1;
assert.equal(helpers.getActiveGuidanceMode(), 'independent');

assert.deepEqual(helpers.getAssessmentChipStatus([null]), { status: 'unattempted', mark: '' });
assert.deepEqual(helpers.getAssessmentChipStatus([{ attempted: true, completed: false }]), { status: 'in-progress', mark: '…' });
assert.deepEqual(helpers.getAssessmentChipStatus([{ completed: true, score: 1, correct: true }]), { status: 'completed', mark: '✔' });
assert.deepEqual(helpers.getAssessmentChipStatus([{ completed: true, score: 0.5, correct: false }]), { status: 'partial', mark: '◐' });
assert.deepEqual(helpers.getAssessmentChipStatus([{ completed: true, score: 0, correct: false }]), { status: 'incorrect', mark: '✘' });

assert.equal(
    helpers.pickNewerTestDraft(
        { draftUpdatedAt: '2026-12-10T10:00:00Z', from: 'local' },
        { draftUpdatedAt: '2026-12-10T10:05:00Z', from: 'server' }
    ).from,
    'server'
);

// 2. Whole-Question multi-attempt grading without sub-part disclosure
const submitTestCode = sliceFn('async function submitTestQuestion()', 'async function submitStage(idx)');

class FakeEl {
    constructor(id = '', value = '') {
        this.id = id;
        this.value = value;
        this.disabled = false;
        this.textContent = '';
        this.innerHTML = '';
        this.className = '';
        this.style = {};
    }
    matches() { return false; }
}

const dom = new Map();
const makeEl = (id, value = '') => { const el = new FakeEl(id, value); dom.set(id, el); return el; };

// Step 0: single numeric (expected 20, max 2 tries)
// Step 1: multi-entry numeric (Median=20, IQR=8, max 2 tries)
const currentProblem = {
    steps: [
        { step_num: 1, label: 'Step 1', tolerance: 0, inputs: [{ id: 's1', expected: [20] }] },
        { step_num: 2, label: 'Step 2', tolerance: 0, inputs: [{ id: 'med', expected: [20] }, { id: 'iqr', expected: [8] }] },
    ]
};
makeEl('s0-s1', '20');
makeEl('s1-med', '2');   // WRONG
makeEl('s1-iqr', '8');   // RIGHT — must NOT be disclosed as green!
for (const i of [0, 1]) {
    makeEl(`stage-attempts-${i}`);
    makeEl(`stage-status-${i}`);
    makeEl(`stage-box-${i}`);
    makeEl(`stage-reveal-${i}`);
    makeEl(`stage-input-warning-${i}`);
}
const submitBtn = makeEl('test-submit-answer');
const banner = makeEl('feedback-banner');

let finalized = null;
let serverSaves = 0;
let currentStepAttemptStates = [
    { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false },
    { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false },
];
const taskState = {
    active: true, taskType: 'test', isVerifying: false, currentIndex: 1,
    questionsState: [{ attempted: false, completed: false }]
};
let revealFlag = false;

const runner = new Function(
    'activeTaskState', 'currentProblem', 'currentStepAttemptStates', 'document',
    'validateProbabilityTreeInputs', 'getStageInputDefinitions', 'getStageControlId',
    'trackAnswerControl', 'isUnansweredRequiredControl', 'showMissingAnswerWarning',
    'showStageInputWarning', 'isSelectDefinition', 'getStageControlValue', 'evaluateMathInput',
    'shouldRevealExhaustedTestStep', 'getAllowedStepAttempts', 'updateAttemptsBadge',
    'setStageControlDisabled', 'captureTaskQuestionState', 'renderTaskNavigationChips',
    'persistActiveSession', 'saveTestDraftToServer', 'updateCurrentTopicName', 'finalizeProblem',
    `let currentStageIdx = 0; let hadStageMistake = false;
     ${submitTestCode}
     return { submitTestQuestion, getStates: () => currentStepAttemptStates };`
)(
    taskState,
    currentProblem,
    currentStepAttemptStates,
    { getElementById: id => dom.get(id) || null },
    () => true,
    step => step.inputs,
    (stepIdx, def) => `s${stepIdx}-${def.id}`,
    () => {},
    el => !el.value.trim(),
    () => {},
    (idx, msg) => { dom.get(`stage-input-warning-${idx}`).textContent = msg; },
    () => false,
    el => el.value,
    v => Number(v),
    () => revealFlag,
    () => 2,
    (el, used, max) => { el.textContent = `Attempts remaining: ${max - used} of ${max}`; },
    (el, disabled) => { el.disabled = disabled; },
    () => {},
    () => {},
    () => {},
    () => { serverSaves += 1; },
    () => {},
    async (ok, answers, score) => { finalized = { ok, answers, score }; taskState.questionsState[0].completed = true; }
);

(async () => {
    // Attempt 1: Step 1 right, Step 2 has 1 wrong + 1 right
    await runner.submitTestQuestion();
    assert.equal(finalized, null, 'Question should stay open while Step 2 has 1 attempt remaining');
    assert.equal(serverSaves, 1);
    assert(dom.get('stage-status-0').innerHTML.includes('Correct'));
    assert.equal(dom.get('s0-s1').disabled, true, 'Correct Step 1 should be locked');
    assert(dom.get('stage-status-1').innerHTML.includes('Incorrect'));
    assert.equal(dom.get('stage-attempts-1').textContent, 'Attempts remaining: 1 of 2');
    // Crucial: NEITHER input in Step 2 is green (#16a34a) — both have uniform amber (#d97706)
    assert.equal(dom.get('s1-med').style.borderColor, '#d97706');
    assert.equal(dom.get('s1-iqr').style.borderColor, '#d97706');
    assert.equal(dom.get('s1-med').disabled, false);
    assert.equal(dom.get('s1-iqr').disabled, false);
    assert.equal(submitBtn.textContent, 'Resubmit Incorrect Steps');
    assert.equal(dom.get('stage-reveal-1').textContent, '');

    // Attempt 2: Fix Median to 20 -> full credit (1.0) awarded, Step 2 locked, submit hidden
    dom.get('s1-med').value = '20';
    await runner.submitTestQuestion();
    assert(finalized, 'Question should finalize once all steps are resolved');
    assert.equal(finalized.ok, true);
    assert.equal(finalized.score, 1, 'Full credit should be awarded for Step 2 solved on attempt 2');
    assert.equal(dom.get('s1-med').disabled, true);
    assert.equal(dom.get('s1-iqr').disabled, true);
    assert.equal(submitBtn.disabled, true);
    assert.equal(submitBtn.style.display, 'none');

    // Subsequent edit + submit click is ignored once finalized
    dom.get('s1-med').value = '2';
    const prevFinalized = finalized;
    await runner.submitTestQuestion();
    assert.strictEqual(finalized, prevFinalized);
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


def test_assessment_topic_display_not_clobbered_by_saved_state_or_auth_refresh():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for app.js unit tests")

    with open("app/static/app.js", encoding="utf-8") as fh:
        app_js = fh.read()

    # Verify auth callback guards exist in source
    assert "if (event === 'INITIAL_SESSION') return;" in app_js
    assert "if (sameUser && event === 'TOKEN_REFRESHED')" in app_js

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

const getActiveTopicCode = sliceFn('function getActiveTopicId()', 'function syncFreePracticeDifficulty()');
const updateTopicNameCode = sliceFn('function updateCurrentTopicName()', 'function renderTopicCatalog()');
const loadSavedCode = sliceFn('function loadSavedState()', 'function saveState()');

const topicNameEl = { textContent: '' };
const levelBadgeEl = {
    textContent: '',
    hidden: true,
    classes: new Set(),
    classList: {
        toggle(cls, on) { if (on) levelBadgeEl.classes.add(cls); else levelBadgeEl.classes.delete(cls); }
    }
};
const dom = {
    'current-skill-name': topicNameEl,
    'active-level-badge': levelBadgeEl
};

const state = { selectedTopic: 'eda_graph_single', readingDifficulty: 'standard' };
const activeTaskState = {
    active: true,
    taskType: 'test',
    currentIndex: 1,
    currentBlockIndex: 0,
    selectedTopic: 'eda_graph_single',
    blocks: [{ id: 'b1', topic: 'eda_graph_single', reading_difficulty: 'advanced' }],
    currentBlock: { id: 'b1', topic: 'eda_graph_single', reading_difficulty: 'advanced' },
    questionQueue: [{ topic: 'eda_graph_single', reading_difficulty: 'advanced' }]
};
const currentProblem = {
    type: 'eda_graph_single',
    title: 'Describing a Single Distribution (Graphs)',
    steps: [{ label: 'Shape, Outliers and Summary Choice:' }]
};
const currentStepAttemptStates = [{ resolved: false }];
const localStorageData = {
    qederam_stats_state: JSON.stringify({
        selectedTopic: 'step__reg_raw_data__1',
        readingDifficulty: 'advanced'
    })
};
const topicMap = {
    eda_graph_single: { id: 'eda_graph_single', title: 'Describing a Single Distribution (Graphs)' },
    step__reg_raw_data__1: { id: 'step__reg_raw_data__1', title: 'Regression from Raw Data Table: Correlation and R-squared' }
};
let saveStateCalls = 0;

const helpers = new Function(
    'state', 'activeTaskState', 'currentProblem', 'currentStepAttemptStates',
    'document', 'localStorage', 'STORAGE_KEY', 'LEGACY_TOPIC_TITLES',
    'getTopicEntry', 'supportsAdvancedReading', 'getActiveReadingDifficulty',
    'syncFreePracticeDifficulty', 'saveState',
    `${getActiveTopicCode}\n${updateTopicNameCode}\n${loadSavedCode}
     return { getActiveTopicId, updateCurrentTopicName, updateActiveLevelBadge, loadSavedState };`
)(
    state,
    activeTaskState,
    currentProblem,
    currentStepAttemptStates,
    { getElementById: id => dom[id] || null },
    { getItem: k => localStorageData[k] ?? null },
    'qederam_stats_state',
    { eda_graphs: 'Comparing Two Distributions (Graphs)' },
    id => topicMap[id] || null,
    () => true,
    () => activeTaskState.active
        ? activeTaskState.questionQueue[activeTaskState.currentIndex - 1].reading_difficulty
        : state.readingDifficulty,
    () => {},
    () => { saveStateCalls += 1; }
);

// 1. Background loadSavedState() during an active assessment must NOT clobber topic or state
helpers.loadSavedState();
assert.equal(state.selectedTopic, 'eda_graph_single');
assert.equal(topicNameEl.textContent, 'Describing a Single Distribution (Graphs)');
assert.equal(levelBadgeEl.textContent, 'Apply');
assert.equal(levelBadgeEl.hidden, false);
assert.equal(saveStateCalls, 0);

// 2. Even if state.selectedTopic were stale, updateCurrentTopicName() prioritizes active task question
state.selectedTopic = 'step__reg_raw_data__1';
helpers.updateCurrentTopicName();
assert.equal(topicNameEl.textContent, 'Describing a Single Distribution (Graphs)');

// 3. Outside an active task, loadSavedState() restores the saved free-practice topic normally
activeTaskState.active = false;
helpers.loadSavedState();
assert.equal(state.selectedTopic, 'step__reg_raw_data__1');
assert.equal(topicNameEl.textContent, 'Regression from Raw Data Table: Correlation and R-squared');
assert.equal(saveStateCalls, 1);
"""
    result = subprocess.run(
        [node, "-e", script],
        input=app_js,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_locked_assessment_questions_and_teacher_live_overrides(monkeypatch):
    config = {
        "blocks": [
            {"id": "b1", "topic": "eda_graph_single", "count": 1, "mode": "no_hints", "reading_difficulty": "standard"},
            {"id": "b2", "topic": "ci_prop_z", "count": 1, "mode": "no_hints", "reading_difficulty": "standard"},
        ]
    }
    db = FakeDB(reset_version="rev-1", config=config)
    student = SimpleNamespace(id="student-1")
    teacher = SimpleNamespace(id="teacher-1")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, student))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": teacher})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)

    client = TestClient(main.app)
    headers = {"Authorization": "Bearer tok"}

    # 1. Student starts assessment -> server generates and permanently locks Q1 and Q2
    lock_res_1 = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=headers,
        json={"reset_version": "rev-1"},
    )
    assert lock_res_1.status_code == 200, lock_res_1.text
    locked_1 = lock_res_1.json()["locked_problems"]
    assert set(locked_1.keys()) == {"1", "2"}
    q1_orig_prompt = locked_1["1"]["problem"]["prompt"]
    q2_orig_prompt = locked_1["2"]["problem"]["prompt"]

    # 2. Calling lock-questions again (e.g. after clearing localStorage or changing device)
    # MUST return the exact same locked questions
    lock_res_2 = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=headers,
        json={"reset_version": "rev-1"},
    )
    assert lock_res_2.status_code == 200
    locked_2 = lock_res_2.json()["locked_problems"]
    assert locked_2["1"]["problem"]["prompt"] == q1_orig_prompt
    assert locked_2["2"]["problem"]["prompt"] == q2_orig_prompt

    # 3. Student cannot delete active unsubmitted draft to fish for new questions
    del_before = client.delete("/api/student/assessments/assess-1/draft", headers=headers)
    assert del_before.status_code == 403

    # 4. Student PUT /draft attempting to tamper with Q1's problem is blocked (server keeps locked Q1)
    tampered_state = dict(db.drafts[0]["state"])
    tampered_state["questionsState"][0]["problem"] = {"prompt": "TAMPERED QUESTION", "title": "Spoof"}
    tampered_state["questionsState"][0]["completed"] = True
    tampered_state["questionsState"][0]["attempted"] = True
    tampered_state["questionsState"][0]["score"] = 0.0
    tampered_state["questionsState"][1]["completed"] = True
    tampered_state["questionsState"][1]["attempted"] = True
    tampered_state["questionsState"][1]["score"] = 0.5
    tampered_state["questionsState"][1]["stepAttemptStates"] = [
        {"attemptsUsed": 1, "maxAttempts": 2, "resolved": True, "earnedCredit": True},
        {"attemptsUsed": 2, "maxAttempts": 2, "resolved": True, "earnedCredit": False},
    ]
    tampered_state["questionsState"][1]["stageStates"] = [
        {"disabled": True, "disabledStates": [True], "buttonDisabled": True, "className": "stage-box completed"},
        {"disabled": True, "disabledStates": [True], "buttonDisabled": True, "className": "stage-box revealed", "status": "Incorrect — No attempts remaining"},
    ]
    tampered_state["responses"] = [
        {"questionIndex": 1, "correct": False, "score": 0.0},
        {"questionIndex": 2, "correct": False, "score": 0.5},
    ]
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=headers,
        json={"state": tampered_state, "reset_version": "rev-1"},
    )
    assert put_res.status_code == 200, put_res.text
    # Server preserved the original locked Q1 problem despite client tampering!
    assert db.drafts[0]["state"]["questionsState"][0]["problem"]["prompt"] == q1_orig_prompt
    assert db.drafts[0]["state"]["locked_problems"]["1"]["problem"]["prompt"] == q1_orig_prompt

    # 5. Teacher views in-progress students & question statuses
    live_res = client.get("/api/teacher/assessments/assess-1/in-progress", headers=headers)
    assert live_res.status_code == 200, live_res.text
    live_data = live_res.json()
    assert live_data["server_drafts_available"] is True
    assert len(live_data["drafts"]) == 1
    assert live_data["drafts"][0]["student_name"] == "Ada Lovelace"
    assert live_data["drafts"][0]["completed_count"] == 2
    assert live_data["drafts"][0]["questions"][0]["status"] == "completed_incorrect"
    assert live_data["drafts"][0]["questions"][1]["status"] == "completed_partial"

    # 6. Teacher resets Q1 -> fresh locked problem for Q1, Q1 cleared, Q2 untouched, revision bumped
    reset_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/reset-question",
        headers=headers,
        json={"question_index": 1},
    )
    assert reset_res.status_code == 200, reset_res.text
    assert reset_res.json()["teacher_revision"] == 1
    assert reset_res.json()["question"]["reset_count"] == 1
    assert reset_res.json()["question"]["completed"] is False
    # Q1 response removed; Q2 response & locked problem preserved!
    assert db.drafts[0]["state"]["questionsState"][0]["completed"] is False
    assert db.drafts[0]["state"]["questionsState"][1]["problem"]["prompt"] == q2_orig_prompt
    assert [r["questionIndex"] for r in db.drafts[0]["state"]["responses"]] == [2]

    # 7. Stale student PUT (with teacher_revision=0) returns 409 teacher_updated and does NOT clobber reset
    stale_put = client.put(
        "/api/student/assessments/assess-1/draft",
        headers=headers,
        json={"state": {**tampered_state, "teacher_revision": 0}, "reset_version": "rev-1"},
    )
    assert stale_put.status_code == 409
    assert stale_put.json()["code"] == "teacher_updated"
    assert stale_put.json()["teacher_revision"] == 1

    # 8. Teacher grants +1 extra attempt on Q2 -> Q2 stays SAME problem, Step 1 stays credited/locked,
    #    Step 2 gets maxAttempts=3 & unlocked, Q2 reopened!
    extra_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/extra-attempt",
        headers=headers,
        json={"question_index": 2, "extra_attempts": 1},
    )
    assert extra_res.status_code == 200, extra_res.text
    assert extra_res.json()["teacher_revision"] == 2
    assert extra_res.json()["extra_attempts"] == 1
    q2_after = db.drafts[0]["state"]["questionsState"][1]
    assert q2_after["problem"]["prompt"] == q2_orig_prompt
    assert q2_after["completed"] is False
    assert q2_after["stepAttemptStates"][0]["earnedCredit"] is True
    assert q2_after["stepAttemptStates"][0]["resolved"] is True
    assert q2_after["stepAttemptStates"][1]["maxAttempts"] == 3
    assert q2_after["stepAttemptStates"][1]["resolved"] is False
    assert q2_after["stageStates"][1]["disabled"] is False
    assert q2_after["stageStates"][1]["disabledStates"] == [False]
    assert db.drafts[0]["state"]["responses"] == []

    # 9. After submission exists, student draft deletion is allowed
    db.submissions.append({"id": "sub-1", "assessment_id": "assess-1", "student_id": "student-1"})
    del_after = client.delete("/api/student/assessments/assess-1/draft", headers=headers)
    assert del_after.status_code == 200
    assert del_after.json()["status"] == "deleted"


def test_frontend_locked_draft_reconciliation_and_extra_attempts():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for app.js unit tests")

    with open("app/static/app.js", encoding="utf-8") as fh:
        app_js = fh.read()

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

const lockHelpersCode = sliceFn('function applyLockedProblemsToTaskState(', 'function incompleteTestStorageKey(');
const attemptsHelpersCode = sliceFn('function getTeacherExtraAttemptsForCurrentQuestion()', 'function isSelectDefinition(');

const activeTaskState = {
    active: true,
    taskType: 'test',
    currentIndex: 2,
    frqRetryMode: 'one_shot',
    currentBlock: { max_step_attempts: 2 },
    teacher_question_overrides: { '2': { extra_attempts: 1 } }
};

const api = new Function(
    'activeTaskState', 'getTaskProblemContext', 'getStageInputDefinitions', 'isSelectDefinition',
    `${lockHelpersCode}\n${attemptsHelpersCode}
     return { applyLockedProblemsToTaskState, pickNewerTestDraft, getTeacherExtraAttemptsForCurrentQuestion, getFrqMaxAttempts, getAllowedStepAttempts };`
)(
    activeTaskState,
    (ts, qIdx) => ({ taskId: ts.taskId || 'a1', questionIndex: qIdx, topic: 'eda_graph_single', blockId: null, blockIndex: null }),
    () => [{ id: 'x', type: 'number' }],
    () => false
);

// 1. Server draft with higher teacher_revision wins even if local draft timestamp is newer
const localNewer = {
    taskId: 'a1',
    teacher_revision: 0,
    draftUpdatedAt: '2026-12-10T12:10:00Z',
    questionsState: [{ problem: { prompt: 'OLD Q1' } }]
};
const serverReset = {
    taskId: 'a1',
    teacher_revision: 1,
    draftUpdatedAt: '2026-12-10T12:05:00Z',
    locked_problems: { '1': { problem: { prompt: 'FRESH TEACHER RESET Q1' } } },
    questionsState: [{ problem: { prompt: 'FRESH TEACHER RESET Q1' } }]
};
const chosen1 = api.pickNewerTestDraft(localNewer, serverReset);
assert.equal(chosen1.teacher_revision, 1);
assert.equal(chosen1.questionsState[0].problem.prompt, 'FRESH TEACHER RESET Q1');

// 2. When local answers are newer at SAME teacher_revision, server locked_problems still win
const localTampered = {
    taskId: 'a1',
    teacher_revision: 1,
    draftUpdatedAt: '2026-12-10T12:15:00Z',
    questionsState: [{ problem: { prompt: 'LOCAL SPOOF Q1' }, answer: '42' }]
};
const chosen2 = api.pickNewerTestDraft(localTampered, serverReset);
assert.equal(chosen2.questionsState[0].problem.prompt, 'FRESH TEACHER RESET Q1');
assert.equal(chosen2.questionsState[0].answer, '42');

// 3. Teacher extra attempts add cleanly to step and FRQ attempt limits
assert.equal(api.getTeacherExtraAttemptsForCurrentQuestion(), 1);
assert.equal(api.getAllowedStepAttempts({}), 3); // 2 configured + 1 teacher extra
assert.equal(api.getFrqMaxAttempts(), 2);        // 1 one_shot + 1 teacher extra
"""
    result = subprocess.run(
        [node, "-e", script],
        input=app_js,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_reset_question_with_empty_step_states_submits_cleanly():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for app.js unit tests")

    with open("app/static/app.js", encoding="utf-8") as fh:
        app_js = fh.read()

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

const restoreCode = sliceFn('function restoreTaskQuestionState(questionState)', 'function showTaskAdvanceButton()');
const submitTestCode = sliceFn('async function submitTestQuestion()', 'async function submitStage(idx)');

class FakeEl {
    constructor(id = '', value = '') {
        this.id = id;
        this.value = value;
        this.disabled = false;
        this.textContent = '';
        this.innerHTML = '';
        this.className = '';
        this.style = {};
    }
    matches() { return false; }
}

const dom = new Map();
const makeEl = (id, value = '') => { const el = new FakeEl(id, value); dom.set(id, el); return el; };

const currentProblem = {
    steps: [
        { step_num: 1, label: 'Step 1', tolerance: 0, inputs: [{ id: 's1', expected: [15] }] },
        { step_num: 2, label: 'Step 2', tolerance: 0, inputs: [{ id: 's2', expected: [30] }] },
    ]
};
makeEl('s0-s1', '15');
makeEl('s1-s2', '30');
for (const i of [0, 1]) {
    makeEl(`stage-attempts-${i}`);
    makeEl(`stage-status-${i}`);
    makeEl(`stage-box-${i}`);
    makeEl(`stage-reveal-${i}`);
    makeEl(`stage-input-warning-${i}`);
}
const submitBtn = makeEl('test-submit-answer');
makeEl('feedback-banner');
makeEl('solution-card');
makeEl('solution-content');

let finalized = null;
const resetQuestionState = {
    problem: currentProblem,
    attempted: false,
    completed: false,
    correct: null,
    stageInputs: [],
    stepAttemptStates: [], // Exactly what teacher_reset_student_question & lock-questions write!
    stageStates: [],
    feedbackHtml: '',
    feedbackClass: 'banner',
    feedbackDisplay: 'none',
    solutionHtml: '',
    solutionDisplay: 'none'
};
const activeTaskState = {
    active: true,
    taskType: 'test',
    isVerifying: false,
    currentIndex: 1,
    questionsState: [resetQuestionState]
};

const runner = new Function(
    'activeTaskState', 'currentProblem', 'document',
    'getStageControlElements', 'updateLongSelectText', 'updateAttemptsBadge', 'showFrqResult',
    'bindOptionalStepButtons', 'showTaskAdvanceButton', 'hideTaskAdvanceButton',
    'validateProbabilityTreeInputs', 'getStageInputDefinitions', 'getStageControlId',
    'trackAnswerControl', 'isUnansweredRequiredControl', 'showMissingAnswerWarning',
    'showStageInputWarning', 'isSelectDefinition', 'getStageControlValue', 'evaluateMathInput',
    'shouldRevealExhaustedTestStep', 'getAllowedStepAttempts',
    'setStageControlDisabled', 'captureTaskQuestionState', 'renderTaskNavigationChips',
    'persistActiveSession', 'saveTestDraftToServer', 'updateCurrentTopicName', 'finalizeProblem',
    `let currentQuestionAnswers = [];
     let currentStageIdx = 0;
     let hadStageMistake = false;
     // Initialized by renderMultiStageUI before restoreTaskQuestionState runs
     let currentStepAttemptStates = [
         { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false },
         { attemptsUsed: 0, maxAttempts: 2, firstAttemptCorrect: null, resolved: false, earnedCredit: false, frqEnabled: false }
     ];
     ${restoreCode}
     ${submitTestCode}
     return { restoreTaskQuestionState, submitTestQuestion, getStates: () => currentStepAttemptStates };`
)(
    activeTaskState,
    currentProblem,
    { getElementById: id => dom.get(id) || null },
    () => [],
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    () => true,
    step => step.inputs,
    (stepIdx, def) => `s${stepIdx}-${def.id}`,
    () => {},
    el => !el.value.trim(),
    () => {},
    () => {},
    () => false,
    el => el.value,
    v => Number(v),
    () => false,
    () => 2,
    (el, disabled) => { el.disabled = disabled; },
    () => {},
    () => {},
    () => {},
    () => {},
    () => {},
    async (ok, answers, score) => { finalized = { ok, answers, score }; resetQuestionState.completed = true; }
);

(async () => {
    runner.restoreTaskQuestionState(resetQuestionState);
    assert.equal(runner.getStates().length, 2, 'Empty stepAttemptStates on reset question must NOT wipe initialized step states');
    assert.equal(submitBtn.disabled, false);
    assert.equal(submitBtn.style.display, 'inline-block');

    await runner.submitTestQuestion();
    assert(finalized, 'Reset question should submit and finalize cleanly');
    assert.equal(finalized.ok, true);
    assert.equal(finalized.score, 1);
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


def test_teacher_question_preview_and_per_student_reopen(monkeypatch):
    config = {
        "blocks": [
            {"id": "b1", "topic": "eda_graph_single", "count": 1, "mode": "no_hints", "reading_difficulty": "standard"},
            {"id": "b2", "topic": "ci_prop_z", "count": 1, "mode": "no_hints", "reading_difficulty": "standard"},
        ]
    }
    db = FakeDB(reset_version="rev-1", config=config)
    student = SimpleNamespace(id="student-1")
    teacher = SimpleNamespace(id="teacher-1")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, student))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": teacher})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: db.class_row)

    client = TestClient(main.app)
    headers = {"Authorization": "Bearer tok"}

    # Lock questions for student-1 and simulate student entering values on Q1 Step 1
    lock_res = client.post(
        "/api/student/assessments/assess-1/lock-questions",
        headers=headers,
        json={"reset_version": "rev-1"},
    )
    assert lock_res.status_code == 200
    state = db.drafts[0]["state"]
    state["questionsState"][0]["attempted"] = True
    state["questionsState"][0]["stepAttemptStates"] = [
        {"attemptsUsed": 1, "maxAttempts": 2, "resolved": True, "earnedCredit": True}
    ]
    state["questionsState"][0]["stageStates"] = [
        {"values": ["Skewed right", "An isolated outlier and gap", "Median & IQR"]}
    ]

    # 1. Teacher previews student-1's locked Q1
    prev_res = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/1",
        headers=headers,
    )
    assert prev_res.status_code == 200, prev_res.text
    preview = prev_res.json()
    assert preview["q_num"] == 1
    assert preview["prompt"] == state["questionsState"][0]["problem"]["prompt"]
    assert preview["steps"][0]["student_values"] == ["Skewed right", "An isolated outlier and gap", "Median & IQR"]
    assert preview["steps"][0]["earned_credit"] is True

    # Out-of-range question returns 400
    bad_prev = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/99",
        headers=headers,
    )
    assert bad_prev.status_code == 400

    # 2. Per-student reopen removes ONLY student-1's submission and leaves student-2 untouched
    db.submissions.extend([
        {"id": "sub-1", "assessment_id": "assess-1", "student_id": "student-1", "score": 45},
        {"id": "sub-2", "assessment_id": "assess-1", "student_id": "student-2", "score": 92},
    ])
    reopen_res = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/reopen",
        headers=headers,
    )
    assert reopen_res.status_code == 200, reopen_res.text
    assert reopen_res.json()["status"] == "reopened"
    assert [s["student_id"] for s in db.submissions] == ["student-2"]
    assert db.drafts == []

    # Reopening again when no submission exists returns 404
    reopen_again = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/reopen",
        headers=headers,
    )
    assert reopen_again.status_code == 404


def test_frontend_submit_confirm_modal_and_polling():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for app.js unit tests")

    with open("app/static/app.js", encoding="utf-8") as fh:
        app_js = fh.read()

    # Verify background polling lifecycle hooks exist
    assert "ASSESSMENT_POLL_INTERVAL_MS = 15000" in app_js
    assert "startAssessmentUpdatePolling();" in app_js
    assert "stopAssessmentUpdatePolling();" in app_js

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

const modalCode = sliceFn('function getIncompleteAssessmentQuestions(', 'function saveTestDraftLocally()');

class FakeEl {
    constructor(id = '') {
        this.id = id;
        this.textContent = '';
        this.style = {};
        this.children = [];
        this.listeners = {};
    }
    replaceChildren(...nodes) { this.children = [...nodes]; }
    appendChild(node) { this.children.push(node); }
    addEventListener(ev, fn) { this.listeners[ev] = fn; }
}

const dom = new Map();
for (const id of [
    'assessment-submit-confirm-modal',
    'submit-confirm-summary',
    'submit-confirm-warning',
    'submit-confirm-warning-text',
    'submit-confirm-jump-chips',
    'btn-confirm-assessment-submit'
]) {
    dom.set(id, new FakeEl(id));
}

let jumpedTo = null;
let completedCalled = 0;
const activeTaskState = {
    active: true,
    taskType: 'test',
    isSubmitting: false,
    submitted: false,
    totalQuestions: 4,
    blocks: [{ id: 'b0' }, { id: 'b1' }, { id: 'b2' }, { id: 'b3' }],
    questionQueue: [
        { blockIndex: 0 }, { blockIndex: 1 }, { blockIndex: 2 }, { blockIndex: 3 }
    ],
    questionsState: [
        { completed: true, attempted: true },
        { completed: false, attempted: true },   // Q2 in progress
        { completed: true, attempted: true },
        { completed: false, attempted: false },  // Q4 unanswered
    ]
};

const api = new Function(
    'activeTaskState', 'document', 'window', 'captureTaskQuestionState', 'jumpToTaskQuestion', 'completeStudentTask',
    `${modalCode}
     return { getIncompleteAssessmentQuestions, openAssessmentSubmitConfirmModal, closeAssessmentSubmitConfirmModal, confirmAssessmentSubmit };`
)(
    activeTaskState,
    {
        getElementById: id => dom.get(id) || null,
        createElement: () => new FakeEl()
    },
    {},
    () => {},
    target => { jumpedTo = target; },
    async () => { completedCalled += 1; }
);

// 1. Detects 1 unanswered (Q4) and 1 in-progress (Q2)
const st = api.getIncompleteAssessmentQuestions(activeTaskState);
assert.deepEqual(st, { total: 4, completedCount: 2, unanswered: [4], inProgress: [2] });

api.openAssessmentSubmitConfirmModal();
assert.equal(dom.get('assessment-submit-confirm-modal').style.display, 'flex');
assert.equal(dom.get('submit-confirm-warning').style.display, 'block');
assert(dom.get('submit-confirm-warning-text').textContent.includes('Q4'));
assert(dom.get('submit-confirm-warning-text').textContent.includes('Q2'));
assert.equal(dom.get('btn-confirm-assessment-submit').textContent, 'Submit Assessment Anyway');
assert.equal(dom.get('submit-confirm-jump-chips').children.length, 2);

// Clicking 'Go to Q2' closes modal and jumps to block index 1
dom.get('submit-confirm-jump-chips').children[0].listeners.click();
assert.equal(dom.get('assessment-submit-confirm-modal').style.display, 'none');
assert.equal(jumpedTo, 1);

// 2. When all questions are completed, hides warning and uses clean confirm label
activeTaskState.questionsState[1].completed = true;
activeTaskState.questionsState[3].completed = true;
api.openAssessmentSubmitConfirmModal();
assert.equal(dom.get('submit-confirm-warning').style.display, 'none');
assert.equal(dom.get('btn-confirm-assessment-submit').textContent, 'Confirm & Submit Assessment');

// Confirming triggers completeStudentTask
(async () => {
    await api.confirmAssessmentSubmit();
    assert.equal(completedCalled, 1);
    assert.equal(dom.get('assessment-submit-confirm-modal').style.display, 'none');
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


def test_live_assignment_feed_and_remote_help(monkeypatch):
    config = {
        "blocks": [
            {"id": "b1", "topic": "ci_prop_z", "count": 2, "mode": "mastery", "reading_difficulty": "standard"},
        ]
    }
    db = FakeDB(reset_version="rev-a", config=config, assessment_type="assignment")
    student = SimpleNamespace(id="student-1")
    teacher = SimpleNamespace(id="teacher-1")
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, student))
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": teacher})
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda _db, _cid, _tid: None)

    client = TestClient(main.app)

    # 1. Student starts an assignment and saves live progress on Q2 (including a dynamic 3rd remediation slot)
    q1_problem = {
        "title": "1-Prop Z-Interval",
        "topic_id": "ci_prop_z",
        "prompt": "<p>First problem prompt</p>",
        "solution": "<p>Step-by-step worked solution 1</p>",
        "steps": [
            {"step_num": 1, "label": "Find p-hat", "expected": ["0.42"]},
        ],
    }
    q2_problem = {
        "title": "1-Prop Z-Interval (Q2)",
        "topic_id": "ci_prop_z",
        "prompt": "<p>Second problem prompt with $n = 200$</p>",
        "solution": "<p>Worked solution: $\\hat{p} = 0.55$</p>",
        "steps": [
            {"step_num": 1, "label": "Sample proportion", "inputs": [{"label": "p-hat", "expected": ["0.55"]}]},
            {"step_num": 2, "label": "Critical value", "expected": ["1.96"]},
        ],
    }
    state_v1 = {
        "active": True,
        "taskId": "assess-1",
        "taskType": "assignment",
        "currentIndex": 2,
        "totalQuestions": 3,
        "teacher_revision": 0,
        "questionQueue": [
            {"topic": "ci_prop_z", "blockId": "b1", "blockIndex": 0},
            {"topic": "ci_prop_z", "blockId": "b1", "blockIndex": 0},
            {"topic": "ci_prop_z", "blockId": "b1", "blockIndex": 0, "phase": "remediation"},
        ],
        "questionsState": [
            {
                "problem": q1_problem,
                "attempted": True,
                "completed": True,
                "correct": True,
                "score": 1.0,
                "stepAttemptStates": [{"attemptsUsed": 1, "maxAttempts": 2, "earnedCredit": True, "resolved": True}],
                "stageStates": [{"values": ["0.42"]}],
            },
            {
                "problem": q2_problem,
                "attempted": True,
                "completed": False,
                "stepAttemptStates": [
                    {"attemptsUsed": 1, "maxAttempts": 2, "earnedCredit": False, "resolved": False},
                    {"attemptsUsed": 0, "maxAttempts": 2, "earnedCredit": False, "resolved": False},
                ],
                "stageStates": [{"values": ["0.51"]}, {"values": [""]}],
            },
            None,
        ],
    }
    put_res = client.put(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
        json={"state": state_v1, "reset_version": "rev-a"},
    )
    assert put_res.status_code == 200, put_res.text

    # 2. Assignment drafts allow dynamic problem replacement (e.g. mastery/remediation) rather than locking old problems
    q2_updated = dict(q2_problem, prompt="<p>Updated remediation prompt</p>")
    state_v2 = json.loads(json.dumps(state_v1))
    state_v2["questionsState"][1]["problem"] = q2_updated
    put_res2 = client.put(
        "/api/student/assessments/assess-1/draft",
        headers={"Authorization": "Bearer student-tok"},
        json={"state": state_v2, "reset_version": "rev-a"},
    )
    assert put_res2.status_code == 200, put_res2.text

    # 3. Teacher Live Feed shows assignment task_type, current_index=2, dynamic 3-question count, and is_current flag
    in_prog = client.get(
        "/api/teacher/assessments/assess-1/in-progress",
        headers={"Authorization": "Bearer teacher-tok"},
    )
    assert in_prog.status_code == 200, in_prog.text
    in_prog_body = in_prog.json()
    assert in_prog_body["task_type"] == "assignment"
    assert len(in_prog_body["drafts"]) == 1
    draft = in_prog_body["drafts"][0]
    assert draft["current_index"] == 2
    assert draft["total_questions"] == 3
    assert draft["completed_count"] == 1
    assert [q["is_current"] for q in draft["questions"]] == [False, True, False]

    # 4. Teacher remote-help preview returns updated prompt, student values, expected answer key, and solution
    preview = client.get(
        "/api/teacher/assessments/assess-1/students/student-1/questions/2",
        headers={"Authorization": "Bearer teacher-tok"},
    )
    assert preview.status_code == 200, preview.text
    p_body = preview.json()
    assert p_body["task_type"] == "assignment"
    assert p_body["is_current"] is True
    assert "Updated remediation prompt" in p_body["prompt"]
    assert "Worked solution" in p_body["solution"]
    assert p_body["steps"][0]["student_values"] == ["0.51"]
    assert p_body["steps"][0]["expected"] == ["p-hat: 0.55"]
    assert p_body["steps"][1]["expected"] == ["1.96"]

    # 5. Teacher can also grant +1 attempt on an assignment question and bump teacher_revision
    extra = client.post(
        "/api/teacher/assessments/assess-1/students/student-1/extra-attempt",
        headers={"Authorization": "Bearer teacher-tok"},
        json={"question_index": 2, "extra_attempts": 1},
    )
    assert extra.status_code == 200, extra.text
    assert extra.json()["teacher_revision"] == 1

    # 6. Standalone Live & Results full-page route and Teacher UI wiring checks
    assert in_prog_body["assessment_title"] == "Unit 4 Practice Assignment"
    live_page = client.get("/teacher/assessments/assess-1/live")
    assert live_page.status_code == 200
    assert "assess-1" in live_page.text
    assert "live-student-filter" in live_page.text
    assert "/static/teacher_live.js" in live_page.text
    with open("app/static/teacher_live.js", encoding="utf-8") as fh:
        teacher_live_js = fh.read()
    assert "🔑 Teacher Answer Key & Worked Solution" in teacher_live_js

    with open("app/templates/teacher.html", encoding="utf-8") as fh:
        teacher_html = fh.read()
    with open("app/static/teacher.js", encoding="utf-8") as fh:
        teacher_js = fh.read()
    with open("app/static/app.js", encoding="utf-8") as fh:
        app_js = fh.read()
    assert "liveLink.target = '_blank';" in teacher_js
    assert "/teacher/assessments/${encodeURIComponent(item.id)}/live" in teacher_js
    assert "In-Progress Students (Live Feed & Remote Help)" in teacher_js
    assert "In-Progress Students (Live Feed &amp; Remote Help)" in teacher_html
    assert "🔑 Teacher Answer Key & Worked Solution" in teacher_js
    assert "👁 View Q${currentQNum}" in teacher_js
    assert "function supportsLiveTaskDraft(" in app_js
    assert "saved.taskType !== expectedTaskState.taskType" in app_js


def test_chromebook_tablet_responsive_layout():
    """Verify dock_manager.js reflow at 768px/1024px and key responsive layout rules."""
    with open("app/static/style.css", encoding="utf-8-sig") as fh:
        css = fh.read()
    with open("app/templates/index.html", encoding="utf-8-sig") as fh:
        index_html = fh.read()
    with open("app/templates/teacher.html", encoding="utf-8-sig") as fh:
        teacher_html = fh.read()
    with open("app/templates/teacher_live.html", encoding="utf-8-sig") as fh:
        live_html = fh.read()
    with open("app/templates/create_assessment.html", encoding="utf-8-sig") as fh:
        create_html = fh.read()

    # Practice & dock responsive guards
    assert "container-type: inline-size;" in css
    assert "@container (max-width: 520px)" in css
    assert "@container (max-width: 400px)" in css
    assert "@media (max-width: 960px)" in css
    assert "@media (max-width: 1024px)" in css
    assert "@media (max-width: 768px)" in css
    assert ".problem-report-btn" in css
    assert ".app-slim-footer" in css
    assert 'class="task-nav-actions"' in index_html

    # Teacher dashboard, Live & Results, and Assessment Builder responsive guards
    assert "#gradebook-table th:first-child" in teacher_html
    assert "position: sticky;" in teacher_html
    assert 'class="panel-toolbar"' in teacher_html
    assert ".live-nested-table-wrap" in live_html
    assert "@media (max-width: 860px)" in live_html
    assert "#assessment-tool-policy {" in create_html
    assert "@media (max-width: 960px)" in create_html

    # Execute dock_manager.js in Node at 768x640 (tablet / short Chromebook) and 1024x768
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not available")

    script = r"""
const assert = require('assert');
const fs = require('fs');

const rootProps = {};
const listeners = {};
const nodes = {};
const makeNode = id => {
    const props = {};
    const node = {
        id,
        style: {
            setProperty: (k, v) => { props[k] = v; },
            removeProperty: k => { delete props[k]; },
            _props: props,
        },
    };
    nodes[id] = node;
    return node;
};
makeNode('floating-stats-window');
makeNode('floating-tables-window');
makeNode('calc-dock');

global.window = {
    innerWidth: 768,
    innerHeight: 640,
    addEventListener: (ev, fn) => { (listeners[ev] ||= []).push(fn); },
    dispatchEvent: () => {},
};
global.Event = function(name) { this.type = name; };
global.ResizeObserver = class { observe() {} };
global.document = {
    body: { classList: { contains: () => false } },
    documentElement: {
        clientWidth: 768,
        style: { setProperty: (k, v) => { rootProps[k] = v; } },
    },
    getElementById: id => nodes[id] || null,
    addEventListener: (ev, fn) => { (listeners[ev] ||= []).push(fn); },
};

eval(fs.readFileSync('app/static/dock_manager.js', 'utf8'));
window.dockManager.register('stats', () => {});
window.dockManager.register('tables', () => {});
window.dockManager.register('calc', () => {});

// Initial DOMContentLoaded reflow clears unused dock widths to 0px (fixes Coach Drawer phantom offset)
(listeners['DOMContentLoaded'] || []).forEach(fn => fn());
assert.strictEqual(rootProps['--left-dock-w'], '0px');
assert.strictEqual(rootProps['--right-dock-w'], '0px');
assert.strictEqual(rootProps['--bottom-dock-h'], '0px');

// 768px viewport with BOTH left and right docks keeps >= 395px for center problem card
window.dockManager.set('tables', 'left');
window.dockManager.set('stats', 'right');
const leftW = parseFloat(rootProps['--left-dock-w']);
const rightW = parseFloat(rootProps['--right-dock-w']);
assert(768 - leftW - rightW >= 395, `Center width too narrow on 768px: ${768 - leftW - rightW}`);

// Bottom calculator on a 640px-tall Chromebook stays capped at <= 60% of viewport height
window.dockManager.set('calc', 'bottom');
const bottomH = parseFloat(rootProps['--bottom-dock-h']);
assert(bottomH >= 250 && bottomH <= 640 * 0.6 + 1, `Unexpected bottom dock height: ${bottomH}`);

// 1024px Chromebook with single right dock gives full 340px dock and 684px for problem card
window.dockManager.release('tables');
window.dockManager.release('calc');
window.innerWidth = 1024;
window.innerHeight = 768;
document.documentElement.clientWidth = 1024;
window.dockManager.reflow();
assert.strictEqual(parseFloat(rootProps['--right-dock-w']), 340);
assert.strictEqual(parseFloat(rootProps['--left-dock-w']), 0);
console.log('dock_manager responsive assertions passed');
"""
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Node dock_manager test failed:\n{res.stdout}\n{res.stderr}"
