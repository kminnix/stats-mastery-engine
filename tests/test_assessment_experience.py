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
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def eq(self, key, value):
        self._filters.append((key, value))
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = dict(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def _matches(self, row):
        return all(str(row.get(k)) == str(v) for k, v in self._filters)

    def execute(self):
        if self.missing_table:
            raise RuntimeError('relation "public.assessment_drafts" does not exist')
        if self._op == "select":
            return SimpleNamespace(data=[dict(r) for r in self.rows if self._matches(r)])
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
    def __init__(self, *, enrolled=True, locked=False, reset_version=None, missing_draft_table=False):
        self.enrolled = enrolled
        self.locked = locked
        self.reset_version = reset_version
        self.missing_draft_table = missing_draft_table
        self.drafts = []
        self.class_row = {
            "id": "cls-1",
            "teacher_id": "teacher-1",
            "default_notation": "ab",
            "tool_policy": {},
        }

    def table(self, name):
        if name == "assessment_drafts":
            return FakeDraftTable(self.drafts, missing_table=self.missing_draft_table)
        if name == "assessments":
            rows = [] if self.locked else [{
                "id": "assess-1",
                "class_id": "cls-1",
                "is_active": True,
                "config": {"_submission_reset_version": self.reset_version} if self.reset_version else {},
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
    assert '<option value="test">Assessment</option>' in builder_html
    assert "Timed Test" not in builder_html
    assert "Check Mode:" in builder_html
    assert "After Tries Exhausted:" in builder_html

    teacher_html = client.get("/teacher").text
    assert "Default Assessment Blueprint Guidance:" in teacher_html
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

