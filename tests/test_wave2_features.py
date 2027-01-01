"""Tests for Wave 2 features: capstone mixed drill, Study Design & Probability FRQs,
One-Way ANOVA in stats_grapher.js, GET /api/student/progress, and app/routes/classes.py."""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import scipy.stats as scipy_stats
from fastapi.testclient import TestClient

import main
from app.engine.catalog import ADVANCED_SUPPORTED_TOPICS, FRQ_TOPIC_TITLES, TOPIC_CATALOG
from app.engine.frq_inference import (
    FRQ_TOPICS,
    _evaluate_study_design_frq,
    _study_design_frq_scenarios,
    evaluate_full_frq,
    generate_frq_problem,
)
from app.engine.inference_drills import generate_procedure_name_drill
from app.routes import classes as classes_routes

ROOT = Path(__file__).resolve().parents[1]
GRAPHER = ROOT / "app" / "static" / "stats_grapher.js"


# ---------------------------------------------------------------------------
# 1. Mixed "Choose the Procedure" Capstone Drill (Item 4A)
# ---------------------------------------------------------------------------

def test_drill_proc_mixed_registered_and_covers_all_15_families():
    catalog_ids = {entry["id"] for entry in TOPIC_CATALOG}
    assert "drill_proc_mixed" in catalog_ids
    assert "drill_proc_mixed" in ADVANCED_SUPPORTED_TOPICS

    client = TestClient(main.app)
    resp = client.get("/api/problem/drill?topic=drill_proc_mixed&reading_difficulty=standard&problem_seed=7&number_seed=11")
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Capstone: Choose the Inference Procedure (All 15 Families)"
    assert body["steps"][0]["input_type"] == "select"

    random.seed(12345)
    seen_expected = set()
    for _ in range(450):
        prob = main._generate_problem_for_topic("drill_proc_mixed")
        assert prob["title"] == "Capstone: Choose the Inference Procedure (All 15 Families)"
        exp = prob["steps"][0]["expected"]
        seen_expected.add(exp[0] if isinstance(exp, list) else exp)

    assert len(seen_expected) == 15, f"Expected all 15 procedure families, got {len(seen_expected)}: {sorted(seen_expected)}"

    # Seeded determinism via generate_procedure_name_drill
    random.seed(99)
    a = generate_procedure_name_drill("mixed")
    random.seed(99)
    b = generate_procedure_name_drill("mixed")
    assert a == b


# ---------------------------------------------------------------------------
# 2. Study Design FRQ & Probability FRQ (Item 4B)
# ---------------------------------------------------------------------------

def test_wave2_frqs_registered_and_strip_exemplars_on_api():
    catalog_ids = {entry["id"] for entry in TOPIC_CATALOG}
    for topic in ("frq_study_design", "frq_probability"):
        assert topic in catalog_ids
        assert topic in FRQ_TOPICS
        assert topic in FRQ_TOPIC_TITLES

    client = TestClient(main.app)
    for topic in ("frq_study_design", "frq_probability"):
        for diff in ("standard", "advanced", "challenge"):
            resp = client.get(
                f"/api/problem/frq?topic={topic}&reading_difficulty={diff}&variation_mode=same_prompt_same_numbers&problem_seed=42&number_seed=17"
            )
            assert resp.status_code == 200, f"{topic}/{diff}: {resp.text}"
            data = resp.json()
            assert data["type"] == topic
            assert "exemplar" not in data
            assert "solution" not in data
            assert data["prompt"]

        # Seeded determinism check
        r1 = client.get(
            f"/api/problem/frq?topic={topic}&variation_mode=same_prompt_same_numbers&problem_seed=101&number_seed=202"
        ).json()
        r2 = client.get(
            f"/api/problem/frq?topic={topic}&variation_mode=same_prompt_same_numbers&problem_seed=101&number_seed=202"
        ).json()
        assert r1 == r2


def test_study_design_frq_all_scenarios_score_full_credit_on_exemplar_and_low_on_weak():
    scenarios = _study_design_frq_scenarios()
    assert len(scenarios) == 6
    for scenario in scenarios:
        data = dict(scenario)
        data["exemplar_text"] = scenario["exemplar"]
        strong = _evaluate_study_design_frq({"response_text": scenario["exemplar"]}, data)
        assert strong["score"] == 1.0, f"{scenario['id']} exemplar failed: {strong}"
        assert strong["score_code"] == "E"

        weak = _evaluate_study_design_frq({"response_text": "This looks like a good study."}, data)
        assert weak["score"] < 0.5
        assert weak["score_code"] == "I"

        # Opposite generalization/causation claim should not earn full credit
        wrong_dir = (
            f"This is an {'observational study' if scenario['study_type'] == 'observational' else 'experiment'}. "
            + ("Results cannot be generalized. " if scenario["can_generalize"] else "Results can be generalized to all people because of random sampling. ")
            + ("We cannot establish cause-and-effect." if scenario["can_cause"] else "We can establish cause-and-effect because of random assignment.")
        )
        wrong_res = _evaluate_study_design_frq({"response_text": wrong_dir}, data)
        assert wrong_res["sections"]["generalization"]["score_code"] == "I"
        assert wrong_res["sections"]["causation"]["score_code"] == "I"


def test_probability_frq_scoring_and_api_evaluation():
    client = TestClient(main.app)
    random.seed(2026)
    seen_indep = set()
    for _ in range(30):
        prob = generate_frq_problem("frq_probability", "standard")
        assert '<table class="data-table"' in prob["prompt"]
        seen_indep.add(bool(prob["data"]["is_independent"]))
        ev = client.post(
            "/api/evaluate/frq",
            json={"problem": prob, "response_text": prob["exemplar"]["response"]},
        )
        assert ev.status_code == 200
        result = ev.json()
        assert result["score"] == 1.0, f"Exemplar failed: {result}"
        assert result["score_code"] == "E"
    assert seen_indep == {True, False}

    # Weak / wrong-direction answer scores I
    prob = generate_frq_problem("frq_probability", "challenge")
    weak = evaluate_full_frq({
        "problem": prob,
        "response_text": "P(A) = 0.99 and P(A and B) = 0.88. P(A|B) = 0.77.",
    })
    assert weak["score"] == 0.0
    assert weak["score_code"] == "I"


# ---------------------------------------------------------------------------
# 3. One-Way ANOVA in stats_grapher.js (Item 4C)
# ---------------------------------------------------------------------------

def test_one_way_anova_matches_scipy():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to execute stats_grapher.js")

    groups = [
        {"name": "Control", "n": "10", "mean": "75", "sd": "6"},
        {"name": "Method A", "n": "10", "mean": "81", "sd": "5.5"},
        {"name": "Method B", "n": "10", "mean": "78", "sd": "6.2"},
    ]
    k = len(groups)
    ns = [int(g["n"]) for g in groups]
    means = [float(g["mean"]) for g in groups]
    sds = [float(g["sd"]) for g in groups]
    total_n = sum(ns)
    grand = sum(n * m for n, m in zip(ns, means)) / total_n
    ss_between = sum(n * (m - grand) ** 2 for n, m in zip(ns, means))
    ss_within = sum((n - 1) * (s ** 2) for n, s in zip(ns, sds))
    df1 = k - 1
    df2 = total_n - k
    ms_between = ss_between / df1
    ms_within = ss_within / df2
    expected_f = ms_between / ms_within
    expected_p = float(1 - scipy_stats.f.cdf(expected_f, df1, df2))

    script = r"""
const fs = require('fs');
const fields = {};
const field = id => fields[id] || (fields[id] = {
    value: '',
    hidden: false,
    textContent: '',
    innerHTML: '',
    replaceChildren() { this.innerHTML = ''; this.textContent = ''; },
});
['stats-var-x-1var', 'stats-var-x-2var'].forEach(id => { field(id).value = 'X'; });
field('stats-var-y-2var').value = 'Y';
field('inf-procedure').value = 'anova_one_way';
field('inf-error');
field('inf-results-container');
const store = {};
global.localStorage = { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); } };
global.window = { dockManager: { register() {} }, innerWidth: 800, innerHeight: 600 };
global.document = { getElementById: field, addEventListener() {}, createElement: () => ({}), createElementNS: () => ({}) };
console.error = () => {};
const anchor = "    document.addEventListener('DOMContentLoaded', () => {";
const source = fs.readFileSync(process.argv[process.argv.length - 2], 'utf8');
if (!source.includes(anchor)) throw new Error('anchor missing');
eval(source.replace(anchor, `
    window.t = { inference, calculateInference, fields };
${anchor}`));
const groups = JSON.parse(process.argv[process.argv.length - 1]);
window.t.inference.anovaGroups = groups;
window.t.calculateInference();
process.stdout.write(JSON.stringify({
    error: window.t.fields['inf-error'].textContent,
    html: window.t.fields['inf-results-container'].innerHTML,
}));
"""
    proc = subprocess.run(
        [node, "-e", script, "--", str(GRAPHER), json.dumps(groups)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["error"] == ""
    html = payload["html"]

    def card_val(label: str) -> float:
        m = re.search(rf">{re.escape(label)}</span><strong>([^<]+)</strong>", html)
        assert m, f"Missing card '{label}' in HTML: {html}"
        return float(m.group(1))

    assert card_val("df₁ (Between)") == pytest.approx(df1)
    assert card_val("df₂ (Within)") == pytest.approx(df2)
    assert card_val("MS (Between)") == pytest.approx(ms_between, abs=1e-3)
    assert card_val("MS (Within)") == pytest.approx(ms_within, abs=1e-3)
    assert card_val("F") == pytest.approx(expected_f, abs=1e-3)
    assert card_val("P-value") == pytest.approx(expected_p, abs=1e-3)
    assert "ANOVA Summary Table" in html


# ---------------------------------------------------------------------------
# 4. Student Progress & Mastery Endpoint (Item 5)
# ---------------------------------------------------------------------------

class _FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key, value):
        self._rows = [r for r in self._rows if r.get(key) == value]
        return self

    def in_(self, key, values):
        allowed = set(values)
        self._rows = [r for r in self._rows if r.get(key) in allowed]
        return self

    def execute(self):
        return SimpleNamespace(data=list(self._rows))


class _FakeStudentDb:
    def __init__(self, tables, rpc_rows):
        self._tables = tables
        self._rpc_rows = rpc_rows

    def table(self, name):
        return _FakeQuery(self._tables.get(name, []))

    def rpc(self, name, _params):
        assert name == "student_assessment_list"
        return _FakeQuery(self._rpc_rows)


def test_student_progress_requires_auth_and_aggregates_accurately(monkeypatch):
    client = TestClient(main.app)

    # Unauthenticated -> 401
    unauth = client.get("/api/student/progress")
    assert unauth.status_code == 401

    user = SimpleNamespace(id="stu-1")
    tables = {
        "enrollments": [
            {"student_id": "stu-1", "class_id": "cls-active"},
            {"student_id": "stu-1", "class_id": "cls-arch"},
        ],
        "classes": [
            {"id": "cls-active", "name": "AP Stats P2", "is_archived": False},
            {"id": "cls-arch", "name": "Old Stats", "is_archived": True},
        ],
        "assessment_submissions": [
            {
                "id": "sub-1",
                "assessment_id": "a-1",
                "student_id": "stu-1",
                "status": "submitted",
                "score": 80,
                "submitted_at": "2026-12-20T15:00:00Z",
                "responses": [],
                "details": {
                    "question_snapshots": {
                        "1": {"q_num": 1, "topic": "prop_z_1samp", "score": 1.0, "correct": True},
                        "2": {"q_num": 2, "topic": "ht_mean_t", "score": 0.25, "correct": False, "teacher_comment": "Check df."},
                        "3": {"q_num": 3, "topic": "custom_abc123", "score": 0.0, "correct": False},
                    }
                },
            },
            {
                "id": "sub-2",
                "assessment_id": "a-2",
                "student_id": "stu-1",
                "status": "completed",
                "score": 60,
                "submitted_at": "2026-12-25T15:00:00Z",
                "responses": [],
                "details": {
                    "question_snapshots": {
                        "1": {"q_num": 1, "topic": "ht_mean_t", "score": 0.5, "correct": False},
                        "2": {"q_num": 2, "topic": "chi_gof", "score": 0.7, "correct": True},
                    }
                },
            },
            {
                # Auto-exempt correction should be excluded completely
                "id": "sub-exempt",
                "assessment_id": "a-3",
                "student_id": "stu-1",
                "status": "submitted",
                "score": 100,
                "submitted_at": "2026-12-26T15:00:00Z",
                "responses": [],
                "details": {"auto_exempt": True},
            },
            {
                # Archived class submission should be excluded
                "id": "sub-arch",
                "assessment_id": "a-arch",
                "student_id": "stu-1",
                "status": "submitted",
                "score": 10,
                "submitted_at": "2026-11-01T15:00:00Z",
                "responses": [],
                "details": {},
            },
        ],
    }
    rpc_rows = [
        {"id": "a-1", "class_id": "cls-active", "title": "Unit 6 Quiz", "type": "test", "results_release_mode": "full_review"},
        {"id": "a-2", "class_id": "cls-active", "title": "Unit 7 Practice", "type": "assignment", "results_release_mode": "hidden"},
        {"id": "a-3", "class_id": "cls-active", "title": "Unit 6 Corrections", "type": "test_correction", "results_release_mode": "hidden"},
        {"id": "a-arch", "class_id": "cls-arch", "title": "Old Quiz", "type": "test", "results_release_mode": "hidden"},
    ]
    fake_db = _FakeStudentDb(tables, rpc_rows)
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (fake_db, user))

    resp = client.get("/api/student/progress", headers={"Authorization": "Bearer fake"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["summary"] == {
        "submitted_count": 2,
        "average_score": 70,
        "topics_practiced": 4,
        "mastered_topics_count": 1,   # prop_z_1samp (100%)
        "needs_practice_count": 2,    # ht_mean_t (38%), custom_abc123 (0%)
    }

    # Recent submissions sorted newest-first with comment & release indicators
    recent = data["recent_submissions"]
    assert [r["assessment_id"] for r in recent] == ["a-2", "a-1"]
    assert recent[0]["has_teacher_comments"] is False
    assert recent[1]["has_teacher_comments"] is True
    assert recent[1]["results_released"] is True

    # Missed skills exclude custom topics and are sorted ascending by accuracy_pct
    missed = data["missed_skills"]
    assert all(not m["topic_id"].startswith("custom_") for m in missed)
    assert [m["topic_id"] for m in missed] == ["ht_mean_t", "chi_gof"]
    assert missed[0]["accuracy_pct"] == 38
    assert missed[1]["accuracy_pct"] == 70


# ---------------------------------------------------------------------------
# 5. Modularization: app/routes/classes.py & no duplicate FastAPI routes (Item 6B)
# ---------------------------------------------------------------------------

def test_classes_router_extracted_with_reexports_and_no_duplicate_routes():
    expected_exports = [
        "ClassSettingsPayload",
        "CreateClassPayload",
        "JoinClassPayload",
        "RenameClassPayload",
        "ToolPolicy",
        "_class_archived_at",
        "_is_class_archived",
        "_is_missing_class_archive_column_error",
        "_normalize_class_row",
        "_set_class_archive_state",
        "archive_teacher_class",
        "create_class",
        "delete_teacher_class",
        "get_class_roster",
        "get_teacher_class_tasks",
        "join_class",
        "list_teacher_classes",
        "regenerate_teacher_class_join_code",
        "remove_student_from_class",
        "rename_teacher_class",
        "restore_teacher_class",
        "update_teacher_class_settings",
    ]
    for name in expected_exports:
        assert hasattr(classes_routes, name), f"Missing {name} in app.routes.classes"
        assert getattr(main, name) is getattr(classes_routes, name), f"main.{name} is not re-exported from app.routes.classes"

    seen = set()
    duplicates = []
    for route in main.app.routes:
        methods = getattr(route, "methods", None) or set()
        path = getattr(route, "path", None)
        if not path:
            continue
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            key = (method, path)
            if key in seen:
                duplicates.append(key)
            seen.add(key)
    assert not duplicates, f"Duplicate FastAPI routes registered: {duplicates}"
