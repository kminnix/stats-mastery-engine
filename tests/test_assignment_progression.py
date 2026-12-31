"""Focused regression tests for unified Guided -> Independent progression,
persistent Practice, live gradebook sync, clickable student drill-down,
and global defaults + per-problem Customize drawer.
"""

from pathlib import Path
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
from app.engine.assignment_progress import (
    compute_block_score_fraction,
    compute_draft_live_progress,
    compute_guided_credit_pct,
    resolve_assignment_defaults,
)


class _Query:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *_a, **_kw):
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if r.get(col) == val]
        return self

    def in_(self, col, vals):
        allowed = set(vals)
        self._rows = [r for r in self._rows if r.get(col) in allowed]
        return self

    def order(self, col, desc=False):
        self._rows = sorted(self._rows, key=lambda r: str(r.get(col) or ""), reverse=desc)
        return self

    def execute(self):
        return SimpleNamespace(data=list(self._rows))


class _FakeDB:
    def __init__(self, tables, rpc_assessments=None):
        self.tables = tables
        self.rpc_assessments = rpc_assessments or []

    def table(self, name):
        return _Query(self.tables.get(name, []))

    def rpc(self, name, _params):
        if name == "student_assessment_list":
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=list(self.rpc_assessments)))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=None))


def test_unified_guided_independent_scoring_python_engine():
    # 1. Guided Practice preset: X=1, 50% guided, Safety Net 2
    b_miss_guided = {
        "mode": "scaffold",
        "firstGuidedPassed": False,
        "cleanPassesCount": 0,
        "requiredSoloSolves": 1,
        "guidedCreditMode": "percent",
        "guidedCreditPct": 50,
        "completed": False,
    }
    assert compute_block_score_fraction(b_miss_guided) == 0.0

    b_pass_guided = {**b_miss_guided, "firstGuidedPassed": True}
    assert compute_block_score_fraction(b_pass_guided) == 0.5

    b_safety_complete = {**b_pass_guided, "soloAttemptsCount": 2, "completed": True, "maxAttemptsReached": False}
    assert compute_block_score_fraction(b_safety_complete) == 1.0

    # 2. Mastery preset: X=2, equal_share (1/3), cumulative solo passes
    m_guided = {
        "mode": "scaffold",
        "firstGuidedPassed": True,
        "cleanPassesCount": 0,
        "requiredSoloSolves": 2,
        "guidedCreditMode": "equal_share",
        "completed": False,
    }
    assert round(compute_guided_credit_pct(m_guided), 2) == 33.33
    assert round(compute_block_score_fraction(m_guided), 4) == round(1 / 3, 4)

    m_one_solo = {**m_guided, "cleanPassesCount": 1}
    assert round(compute_block_score_fraction(m_one_solo), 4) == round(2 / 3, 4)

    m_two_solo = {**m_guided, "cleanPassesCount": 2, "completed": True}
    assert compute_block_score_fraction(m_two_solo) == 1.0

    # 3. Mastery with 0% guided credit and hard max_attempts reached after 1/2 solo passes -> stays 50%
    m_capped = {
        "mode": "scaffold",
        "firstGuidedPassed": True,
        "cleanPassesCount": 1,
        "requiredSoloSolves": 2,
        "guidedCreditMode": "none",
        "completed": True,
        "maxAttemptsReached": True,
    }
    assert compute_block_score_fraction(m_capped) == 0.5

    # 4. Practice (all_hints): persistent until count solved
    p_half = {"mode": "all_hints", "count": 2, "correctCount": 1, "completed": False}
    assert compute_block_score_fraction(p_half) == 0.5
    p_done = {"mode": "all_hints", "count": 2, "correctCount": 2, "completed": True}
    assert compute_block_score_fraction(p_done) == 1.0

    # 5. Live draft aggregation across 2 blocks (50% + 100% -> 75%)
    prog = compute_draft_live_progress(
        {"config": {"blocks": [{"id": "b1", "title": "1-Prop Z-Test"}, {"id": "b2", "title": "1-Prop Z-CI"}]}},
        {"blockStates": [b_pass_guided, b_safety_complete]},
    )
    assert prog["live_score"] == 75
    assert prog["completed_blocks"] == 1
    assert prog["total_blocks"] == 2
    assert [b["score_pct"] for b in prog["block_summaries"]] == [50, 100]


def test_resolve_assignment_defaults_and_tool_policy_validation():
    defaults = main.ToolPolicy()
    assert defaults.default_assignment_preset == "guided_practice"
    assert defaults.default_assignment_mode == "scaffold"
    assert defaults.default_guided_required_solo == 1
    assert defaults.default_guided_credit_mode == "percent"
    assert defaults.default_guided_credit_pct == 50
    assert defaults.default_guided_on_solo_miss == "auto_hints"
    assert defaults.default_guided_safety_net == 2
    assert defaults.default_guided_max_attempts is None

    custom_policy = main.ToolPolicy(
        default_assignment_preset="mastery",
        default_assignment_guidance_mode="error_blueprint",
        default_guided_required_solo=10,
        default_guided_safety_net=12,
        default_guided_max_attempts=30,
        assignment_presets={
            "mastery": {
                "mode": "scaffold",
                "guidance_mode": "error_blueprint",
                "required_solo_solves": 10,
                "safety_net_solo_attempts": 12,
                "max_attempts": 30,
            }
        },
    )
    assert custom_policy.default_assignment_preset == "mastery"
    assert custom_policy.default_guided_required_solo == 10
    assert custom_policy.default_guided_safety_net == 12
    assert custom_policy.default_guided_max_attempts == 30
    assert custom_policy.assignment_presets["mastery"]["required_solo_solves"] == 10

    resolved = resolve_assignment_defaults(
        tool_policy={"default_assignment_mode": "mastery"},
        assignment_defaults={},
    )
    assert resolved["mode"] == "scaffold"
    assert resolved["required_solo_solves"] == 2
    assert resolved["guided_credit_mode"] == "equal_share"
    assert resolved["on_solo_miss"] == "student_choice"
    assert resolved["safety_net_solo_attempts"] is None
    assert resolved["max_attempts"] is None

    resolved_numeric = resolve_assignment_defaults(
        tool_policy={},
        assignment_defaults={
            "mode": "scaffold",
            "required_solo_solves": 10,
            "safety_net_solo_attempts": 12,
            "max_attempts": 30,
        },
    )
    assert resolved_numeric["required_solo_solves"] == 10
    assert resolved_numeric["safety_net_solo_attempts"] == 12
    assert resolved_numeric["max_attempts"] == 30


def test_gradebook_live_assignment_sync_csv_and_student_tasks(monkeypatch):
    draft_state = {
        "currentIndex": 2,
        "blocks": [
            {"id": "b1", "topic": "z_score", "title": "Z-Scores", "mode": "scaffold"},
            {"id": "b2", "topic": "ci_prop_z", "title": "1-Prop Z-Interval", "mode": "scaffold"},
        ],
        "blockStates": [
            {
                "id": "b1", "mode": "scaffold", "phase": "independent",
                "firstGuidedPassed": True, "cleanPassesCount": 1, "requiredSoloSolves": 1,
                "guidedCreditMode": "percent", "guidedCreditPct": 50,
                "soloAttemptsCount": 1, "completed": True, "maxAttemptsReached": False,
            },
            {
                "id": "b2", "mode": "scaffold", "phase": "independent",
                "firstGuidedPassed": True, "cleanPassesCount": 0, "requiredSoloSolves": 1,
                "guidedCreditMode": "percent", "guidedCreditPct": 50,
                "soloAttemptsCount": 0, "completed": False, "maxAttemptsReached": False,
            },
        ],
        "questionQueue": [
            {"topic": "z_score", "blockId": "b1", "blockIndex": 0, "phase": "independent"},
            {"topic": "ci_prop_z", "blockId": "b2", "blockIndex": 1, "phase": "independent"},
        ],
        "questionsState": [
            {"completed": True, "correct": True, "score": 1.0},
            {"completed": False, "attempted": False},
        ],
    }

    db = _FakeDB(
        tables={
            "enrollments": [
                {"class_id": "cls-1", "student_id": "stu-1", "profiles": {"id": "stu-1", "full_name": "Alex Rivera", "email": "alex@school.edu"}},
            ],
            "classes": [
                {"id": "cls-1", "name": "AP Stats", "default_notation": "ab", "tool_policy": {}},
            ],
            "assessments": [
                {"id": "hw-1", "class_id": "cls-1", "title": "Unit 5 HW", "type": "assignment", "is_active": True, "created_at": "2026-12-01", "config": {"blocks": draft_state["blocks"]}},
                {"id": "exam-1", "class_id": "cls-1", "title": "Unit 5 Exam", "type": "test", "is_active": True, "created_at": "2026-12-02", "config": {"blocks": [{"id": "t1", "topic": "z_score", "count": 1}]}},
            ],
            "assessment_submissions": [],
            "assessment_drafts": [
                {"assessment_id": "hw-1", "student_id": "stu-1", "reset_version": None, "state": draft_state, "updated_at": "2026-12-12T10:00:00Z"},
                {"assessment_id": "exam-1", "student_id": "stu-1", "reset_version": None, "state": {"currentIndex": 1, "questionQueue": [{"topic": "z_score"}]}, "updated_at": "2026-12-12T10:05:00Z"},
            ],
            "profiles": [
                {"id": "stu-1", "full_name": "Alex Rivera", "email": "alex@school.edu"},
            ],
        },
        rpc_assessments=[
            {"id": "hw-1", "class_id": "cls-1", "title": "Unit 5 HW", "type": "assignment", "due_date": None, "config": {"blocks": draft_state["blocks"]}, "requires_access_code": False, "access_unlocked": True},
        ],
    )

    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="stu-1")))
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: None)

    client = TestClient(main.app)

    # 1. Gradebook includes live 75% assignment score AND shows exam-1 as in_progress with score=None
    gb_res = client.get("/api/teacher/gradebook/cls-1", headers={"Authorization": "Bearer t"})
    assert gb_res.status_code == 200, gb_res.text
    gb = gb_res.json()
    hw_grade = gb["grades"]["stu-1"]["hw-1"]
    assert hw_grade["score"] == 75.0
    assert hw_grade["status"] == "in_progress"
    assert hw_grade["in_progress"] is True
    assert hw_grade["completed_blocks"] == 1
    assert hw_grade["total_blocks"] == 2

    exam_grade = gb["grades"]["stu-1"]["exam-1"]
    assert exam_grade["score"] is None
    assert exam_grade["status"] == "in_progress"
    assert exam_grade["in_progress"] is True

    # 2. CSV export includes the live 75% assignment score
    csv_res = client.get("/api/teacher/gradebook/cls-1/export-csv", headers={"Authorization": "Bearer t"})
    assert csv_res.status_code == 200
    assert "75" in csv_res.text

    # 3. Student tasks list reflects In Progress + 75% across devices
    tasks_res = client.get("/api/student/tasks/stu-1", headers={"Authorization": "Bearer s"})
    assert tasks_res.status_code == 200, tasks_res.text
    tasks = tasks_res.json()
    assert len(tasks) == 1
    assert tasks[0]["status"] == "in_progress"
    assert tasks[0]["score"] == 75
    assert tasks[0]["in_progress"] is True

    # 4. Teacher in-progress live feed returns live_score & block_summaries
    live_res = client.get("/api/teacher/assessments/hw-1/in-progress", headers={"Authorization": "Bearer t"})
    assert live_res.status_code == 200, live_res.text
    live = live_res.json()
    assert len(live["drafts"]) == 1
    assert live["drafts"][0]["live_score"] == 75
    assert live["drafts"][0]["completed_blocks"] == 1
    assert len(live["drafts"][0]["block_summaries"]) == 2


def test_frontend_progression_helpers_and_ui_wiring():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not available")

    app_js = Path("app/static/app.js").read_text(encoding="utf-8")
    teacher_js = Path("app/static/teacher.js").read_text(encoding="utf-8")
    teacher_html = Path("app/templates/teacher.html").read_text(encoding="utf-8")
    teacher_live_html = Path("app/templates/teacher_live.html").read_text(encoding="utf-8")
    teacher_live_js = Path("app/static/teacher_live.js").read_text(encoding="utf-8")
    assert "/static/teacher_live.js" in teacher_live_html
    teacher_live = teacher_live_html + "\n" + teacher_live_js
    builder_html = Path("app/templates/create_assessment.html").read_text(encoding="utf-8")
    builder_js = Path("app/static/create_assessment.js").read_text(encoding="utf-8")

    # Verify clickable gradebook deep-link & focused student view wiring
    assert "gradebook-score-btn" in teacher_js
    assert "/teacher/assessments/${encodeURIComponent(assessment.id)}/live?student_id=${encodeURIComponent(student.id)}" in teacher_js
    assert "focusedStudentId = new URLSearchParams(window.location.search).get('student_id')" in teacher_live
    assert "focused-student-banner" in teacher_live

    # Class Settings spacious 4-preset editor with numeric Solo Solves & Safety Net inputs and zero Hint Style clutter
    assert "Assignment Quick Presets &amp; Defaults" in teacher_html
    assert "preset-tab-guided_practice" in teacher_html
    assert "preset-tab-mastery" in teacher_html
    assert "preset-tab-practice" in teacher_html
    assert "preset-tab-practice_no_hints" in teacher_html
    assert 'id="policy-guided-solo-count" type="number"' in teacher_html
    assert 'id="policy-guided-safety-net" type="number"' in teacher_html
    assert 'id="policy-assignment-guidance"' not in teacher_html
    assert 'id="policy-test-guidance"' not in teacher_html
    assert "selectPresetToEdit" in teacher_js

    # Decluttered builder top bar: 4 Quick Presets + link to Class Settings + dismissible warning modal
    assert "assignment-progression-defaults" in builder_html
    assert "preset-btn-guided_practice" in builder_html
    assert "preset-btn-practice_no_hints" in builder_html
    assert "edit-presets-link" in builder_html
    assert "credit-limit-warning-dialog" in builder_html
    assert "credit-limit-warning-dont-show" in builder_html
    assert 'id="default-solo-solves"' not in builder_html
    assert 'id="default-safety-net"' not in builder_html
    assert 'id="default-max-attempts"' not in builder_html

    # Per-block Customize drawer: numeric Solo Solves & Safety Net, no Hint Style dropdown, opt-out warning
    assert "⚙ Customize" in builder_js
    assert "Guided → Independent" in builder_js
    assert "soloInput.type = 'number'" in builder_js
    assert "soloInput.max = '50'" in builder_js
    assert "safetyInput.type = 'number'" in builder_js
    assert "safetyInput.max = '50'" in builder_js
    assert "Hint Style:" not in builder_js
    assert "qederam_hide_credit_limit_warning" in builder_js
    assert "maybeShowCreditLimitWarning" in builder_js
    assert "solo-miss-choice-hints" in app_js
    assert "solo-miss-choice-solo" in app_js

    # Execute extracted JS progression scoring helpers in Node and verify exact parity with Python
    script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');
const start = src.indexOf('function computeGuidedCreditPct(');
const end = src.indexOf('async function startStudentTask(', start);
assert(start > 0 && end > start, 'Could not locate progression scoring helpers in app.js');
const helpers = new Function(`${src.slice(start, end)}\nreturn { computeGuidedCreditPct, computeBlockScoreFraction, computeAssignmentProgress };`)();

// Guided Practice user example: 0% -> 50% -> 50% -> 100%
const b1 = { mode: 'scaffold', firstGuidedPassed: false, cleanPassesCount: 0, requiredSoloSolves: 1, guidedCreditMode: 'percent', guidedCreditPct: 50, completed: false };
assert.equal(helpers.computeBlockScoreFraction(b1), 0);
b1.firstGuidedPassed = true;
assert.equal(helpers.computeBlockScoreFraction(b1), 0.5);
b1.completed = true;
assert.equal(helpers.computeBlockScoreFraction(b1), 1);

// Mastery: X=2, equal_share (1/3) -> 33%, 67%, 100%
const m = { mode: 'scaffold', firstGuidedPassed: true, cleanPassesCount: 0, requiredSoloSolves: 2, guidedCreditMode: 'equal_share', completed: false };
assert.equal(Math.round(helpers.computeBlockScoreFraction(m) * 100), 33);
m.cleanPassesCount = 1;
assert.equal(Math.round(helpers.computeBlockScoreFraction(m) * 100), 67);
m.cleanPassesCount = 2;
m.completed = true;
assert.equal(Math.round(helpers.computeBlockScoreFraction(m) * 100), 100);

// Assignment across 2 blocks (50% + 100% -> 75%)
const prog = helpers.computeAssignmentProgress({
    blockStates: [
        { mode: 'scaffold', firstGuidedPassed: true, cleanPassesCount: 0, requiredSoloSolves: 1, guidedCreditMode: 'percent', guidedCreditPct: 50, completed: false },
        { mode: 'all_hints', count: 1, correctCount: 1, completed: true }
    ]
});
assert.equal(prog.liveScore, 75);
assert.equal(prog.completedBlocks, 1);
assert.equal(prog.totalBlocks, 2);
console.log('JS progression helpers OK');
"""
    res = subprocess.run([node, "-e", script], input=app_js, text=True, capture_output=True)
    assert res.returncode == 0, res.stderr or res.stdout


def test_komorebi_clue_light_show_setup_and_non_floating_feedback():
    # 1. Backend ToolPolicy defaults & per-student overrides
    default_tp = main.ToolPolicy()
    assert default_tp.default_setup_help_mode == "off"
    assert default_tp.student_setup_overrides is None

    custom_tp = main.ToolPolicy(
        default_setup_help_mode="after_miss",
        student_setup_overrides={"stu-1": "always", "stu-2": "off"},
    )
    assert custom_tp.default_setup_help_mode == "after_miss"
    assert custom_tp.student_setup_overrides == {"stu-1": "always", "stu-2": "off"}

    resolved_default = resolve_assignment_defaults(tool_policy={}, assignment_defaults={})
    assert resolved_default["setup_help_mode"] == "off"
    resolved_override = resolve_assignment_defaults(
        tool_policy={"default_setup_help_mode": "after_miss"},
        assignment_defaults={"setup_help_mode": "always"},
    )
    assert resolved_override["setup_help_mode"] == "always"

    # 2. UI wiring: Komorebi branding, teacher/roster/builder Show Setup controls, non-floating feedback
    index_html = Path("app/templates/index.html").read_text(encoding="utf-8")
    teacher_html = Path("app/templates/teacher.html").read_text(encoding="utf-8")
    builder_html = Path("app/templates/create_assessment.html").read_text(encoding="utf-8")
    style_css = Path("app/static/style.css").read_text(encoding="utf-8")
    teacher_js = Path("app/static/teacher.js").read_text(encoding="utf-8")
    builder_js = Path("app/static/create_assessment.js").read_text(encoding="utf-8")
    komorebi_js = Path("app/static/komorebi.js").read_text(encoding="utf-8")

    assert "/static/komorebi.js" in index_html
    assert "☀️ Komorebi: ON" in index_html
    assert 'data-feedback-trigger' in index_html
    assert "🚩 Report Issue" in index_html
    assert 'data-feedback-trigger' in teacher_html
    assert 'data-feedback-trigger' in builder_html
    assert "#feedback-open-btn {" not in style_css
    assert "policy-setup-help-mode" in teacher_html
    assert "Komorebi Show Setup" in teacher_html
    assert "roster-setup-select" in teacher_js
    assert "updateStudentSetupOverride" in teacher_js
    assert "setup-help-" in builder_js
    assert 'id="problem-split-layout"' in index_html
    assert 'class="problem-stem-pane"' in index_html
    assert 'class="problem-work-pane"' in index_html
    assert "togglePracticeSplitLayout()" in index_html
    assert "@container practice-workspace (max-width: 860px)" in style_css
    app_js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert "komorebi.pulseClue(promptEl, index, { scroll: false })" in app_js
    assert "komorebi.pulseClue(promptEl, index, { scroll: true })" in app_js

    # 3. Execute komorebi.js in Node and verify clue extraction + Show Setup gating + click-only scroll
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not available")
    script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');
const win = { localStorage: { getItem: () => 'on', setItem: () => {} }, innerHeight: 800 };
new Function('window', src)(win);
assert(win.Komorebi, 'Komorebi failed to attach to window');

// Verify pulseClue NEVER scrolls on hover (default / scroll:false) and ONLY scrolls on click (scroll:true) when out of view
let scrollCalls = 0;
const fakeTarget = {
    classList: { remove() {}, add() {} },
    offsetWidth: 10,
    closest() { return null; },
    getBoundingClientRect() { return { top: -200, bottom: -180 }; },
    scrollIntoView() { scrollCalls += 1; }
};
const fakePrompt = { querySelectorAll() { return [fakeTarget]; } };
win.Komorebi.pulseClue(fakePrompt, 0);
win.Komorebi.pulseClue(fakePrompt, 0, { scroll: false });
assert.equal(scrollCalls, 0, 'pulseClue must never scroll on hover');
win.Komorebi.pulseClue(fakePrompt, 0, { scroll: true });
assert.equal(scrollCalls, 1, 'pulseClue should scroll when explicitly clicked and out of view');

const ciProblem = {
    type: 'prop_z',
    prompt: 'In a random sample of n = 200 students, x = 110 agreed. Construct a 95% confidence interval.',
    metadata: { n: 200, x: 110, phat: 0.55, critical: 1.96, confidence: 95, sample_sizes: [200] }
};

// Off by default -> setupStatus must be hidden
const gOff = win.Komorebi.buildGuidance({
    problem: ciProblem,
    step: { label: 'Margin of Error (E):' },
    stepState: { attemptsUsed: 2, earnedCredit: false },
    modelTopic: 'ci_prop_z',
    label: 'Margin of Error (E):',
    stepMetadata: 'Margin of Error',
    setupHelpMode: 'off'
});
assert.equal(gOff.setupStatus, 'hidden');
assert(gOff.formulaLatex && gOff.formulaLatex.includes('z^*'));
assert(gOff.clues.some(c => c.symbol === 'x'));
assert(gOff.clues.some(c => c.symbol === 'n'));

// Always -> button available upfront with plugged-in LaTeX
const gAlways = win.Komorebi.buildGuidance({
    problem: ciProblem,
    step: { label: 'Margin of Error (E):' },
    stepState: { attemptsUsed: 0, earnedCredit: false },
    modelTopic: 'ci_prop_z',
    label: 'Margin of Error (E):',
    stepMetadata: 'Margin of Error',
    setupHelpMode: 'always'
});
assert.equal(gAlways.setupStatus, 'button');
assert(gAlways.setupLatex.includes('1.96') && gAlways.setupLatex.includes('200'));

// After 1st miss -> hidden before miss, unlocked after miss
const gBeforeMiss = win.Komorebi.buildGuidance({
    problem: ciProblem,
    step: { label: 'Margin of Error (E):' },
    stepState: { attemptsUsed: 0, earnedCredit: false },
    modelTopic: 'ci_prop_z',
    label: 'Margin of Error (E):',
    stepMetadata: 'Margin of Error',
    setupHelpMode: 'after_miss'
});
assert.equal(gBeforeMiss.setupStatus, 'hidden');

const gAfterMiss = win.Komorebi.buildGuidance({
    problem: ciProblem,
    step: { label: 'Margin of Error (E):' },
    stepState: { attemptsUsed: 1, earnedCredit: false },
    modelTopic: 'ci_prop_z',
    label: 'Margin of Error (E):',
    stepMetadata: 'Margin of Error',
    setupHelpMode: 'after_miss'
});
assert.equal(gAfterMiss.setupStatus, 'unlocked');

// Hypotheses step extracts direction & null clues
const htProblem = {
    type: 'ht_prop_z',
    prompt: 'Test whether more than 40% of students prefer online notes at alpha = 0.05.',
    metadata: { null_value: 0.4, alpha: 0.05, alternative: '>' }
};
const gHyp = win.Komorebi.buildGuidance({
    problem: htProblem,
    step: { label: 'Hypotheses:' },
    stepState: { attemptsUsed: 0, earnedCredit: false },
    modelTopic: 'ht_prop_z',
    label: 'Hypotheses:',
    stepMetadata: 'Hypotheses',
    setupHelpMode: 'off'
});
assert(gHyp.clues.some(c => c.symbol.includes('Direction')));
assert(gHyp.clues.some(c => c.symbol.includes('p₀')));
console.log('Komorebi JS tests OK');
"""
    res = subprocess.run([node, "-e", script], input=komorebi_js, text=True, capture_output=True)
    assert res.returncode == 0, res.stderr or res.stdout

