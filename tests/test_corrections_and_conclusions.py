import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from app.engine.inference_drills import generate_conclusion_drill


class Query:
    def __init__(self, database, table):
        self.database = database
        self.table_name = table
        self.filters = []
        self.payload = None
        self.update_payload = None
        self.deleting = False

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key, value):
        if key == "details->>auto_exempt":
            self.filters.append(lambda row: str((row.get("details") or {}).get("auto_exempt", "")).lower() == value)
        else:
            self.filters.append(lambda row: row.get(key) == value)
        return self

    def in_(self, key, values):
        self.filters.append(lambda row: row.get(key) in values)
        return self

    def order(self, *_args, **_kwargs):
        return self

    def insert(self, payload):
        self.payload = payload
        return self

    def update(self, payload):
        self.update_payload = payload
        return self

    def delete(self):
        self.deleting = True
        return self

    def execute(self):
        rows = self.database.rows[self.table_name]
        if self.payload is not None:
            row = {"id": "correction", "due_date": None, **self.payload}
            rows.append(row)
            return SimpleNamespace(data=[row])
        selected = [row for row in rows if all(check(row) for check in self.filters)]
        if self.update_payload is not None:
            for row in selected:
                row.update(self.update_payload)
        if self.deleting:
            for row in selected:
                rows.remove(row)
        return SimpleNamespace(data=selected)


class Database:
    def __init__(self):
        self.rows = {
            "classes": [{"id": "class", "teacher_id": "teacher", "tool_policy": {}}],
            "enrollments": [{"student_id": "student", "class_id": "class", "classes": {"name": "Statistics"}}],
            "assessments": [{
                "id": "parent", "title": "Original", "class_id": "class",
                "type": "test", "is_active": False, "due_date": None,
                "config": {"blocks": [{"topic": "ht_prop_z", "count": 2}]},
            }],
            "assessment_submissions": [],
            "feedback_reports": [],
        }

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params):
        if name == "student_assessment_list":
            rows = [
                {**row, "config": {key: value for key, value in (row.get("config") or {}).items() if key != "access_code"},
                 "requires_access_code": False, "access_unlocked": False}
                for row in self.rows["assessments"] if row.get("is_active")
            ]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))
        if name != "auto_exempt_correction":
            raise AssertionError(name)
        database = self

        class Exemption:
            def execute(self):
                if not any(row["assessment_id"] == params["p_assessment_id"] and
                           row["student_id"] == params["p_student_id"]
                           for row in database.rows["assessment_submissions"]):
                    database.rows["assessment_submissions"].append({
                        "assessment_id": params["p_assessment_id"],
                        "student_id": params["p_student_id"], "status": "submitted", "score": 100,
                        "details": {"auto_exempt": True, "reason": "100% on parent exam"},
                    })
                return SimpleNamespace(data=True)
        return Exemption()


class CorrectionsTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.checked = []
        patches = [
            patch.object(main, "get_scoped_supabase", lambda _authorization=None: self.db),
            patch.object(main, "get_service_supabase", lambda: self.db),
            patch.object(main, "verify_student_session", lambda _authorization=None: (self.db, SimpleNamespace(id="student"))),
            patch.object(main, "verify_teacher_access", lambda _authorization=None: {"user": SimpleNamespace(id="teacher")}),
            patch.object(main, "verify_teacher_class_access", lambda _db, class_id, _teacher: self.checked.append(class_id)),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.client = TestClient(main.app)

    def create_correction(self):
        response = self.client.post("/api/teacher/assessments/parent/corrections")
        self.assertEqual(response.status_code, 200)
        return response.json()["correction_assessment"]

    def test_create_and_personalize_from_archived_parent(self):
        correction = self.create_correction()
        self.assertEqual(self.checked, ["class"])
        self.assertEqual(correction["title"], "Original — Test Corrections")
        self.assertEqual(correction["config"]["fallback_questions"], [
            {"topic": "ht_prop_z", "allow_hints": True},
            {"topic": "ht_prop_z", "allow_hints": True},
        ])
        self.assertEqual(correction["config"]["blocks"][0]["required_passes"], 2)
        self.assertEqual(correction["config"]["blocks"][0]["mode"], "mastery")
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [
                {"topic": "ht_prop_z", "points_earned": 0.5, "max_points": 1},
                {"topic": "ht_mean_t", "points_earned": 1, "max_points": 1},
            ]},
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual(task["missed_questions"][0]["topic"], "ht_prop_z")
        self.assertTrue(task["missed_questions"][0]["fallback_guided"])
        self.assertFalse(task["perfect_on_parent"])

    def test_missing_perfect_and_legacy_submissions(self):
        self.create_correction()
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertTrue(task["parent_submission_missing"])
        self.assertTrue(task["awaiting_parent_submission"])
        self.assertFalse(task["perfect_on_parent"])
        self.assertEqual(task["missed_questions"], [])
        self.assertEqual(self.db.rows["assessment_submissions"], [])
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student",
            "status": "submitted",
            "responses": [{"correct": True, "breakdown": {"topic": "ht_mean_t", "points_earned": 1, "max_points": 1}}],
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertTrue(task["perfect_on_parent"])
        self.db.rows["assessment_submissions"][0]["responses"][0]["correct"] = False
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual(task["missed_questions"][0]["topic"], "ht_mean_t")
        self.db.rows["assessment_submissions"][0]["responses"] = [{"correct": False}]
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertIn("correction_error", task)
        self.assertFalse(task["perfect_on_parent"])

    def test_final_outcomes_target_only_unresolved_and_unanswered_questions(self):
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [
                {"q_num": 1, "topic": "ht_prop_z", "points_earned": 0.5, "max_points": 1,
                 "attempts_used": 2, "final_correct": True, "exhausted_incorrect_steps": [],
                 "missed_steps": [{"step_index": 1}]},
                {"q_num": 2, "topic": "ht_prop_z", "points_earned": 0, "max_points": 1,
                 "attempts_used": 3, "final_correct": False,
                 "exhausted_incorrect_steps": [{"step_index": 6, "step_label": "P-value"}],
                 "missed_steps": [{"step_index": 1}]},
                {"q_num": 3, "topic": "ht_mean_t", "points_earned": 0, "max_points": 1,
                 "attempts_used": 0, "final_correct": False, "exhausted_incorrect_steps": [],
                 "missed_steps": []},
                {"q_num": 4, "topic": "ht_mean_t", "points_earned": 0, "max_points": 1,
                 "attempts_used": 1, "final_correct": False, "correction_eligible": False,
                 "exhausted_incorrect_steps": [], "missed_steps": []},
            ]},
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual([(item["source_q"], item["topic"]) for item in task["missed_questions"]],
                         [(2, "step__ht_prop_z__6"), (3, "ht_mean_t")])
        self.db.rows["assessments"][-1]["config"]["corrections_scope"] = "full_questions"
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual([item["source_q"] for item in task["missed_questions"]], [2, 3])

    def test_teacher_override_sync_and_exemption(self):
        self.create_correction()
        question = {"q_num": 2, "topic": "ht_prop_z", "points_earned": 0, "max_points": 1,
                    "final_correct": False, "exhausted_incorrect_steps": [{"step_index": 6}],
                    "missed_steps": [{"step_index": 6}]}
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [question]},
        })
        for report_id, score in (("partial", 2), ("full", 4), ("partial-again", 2)):
            self.db.rows["feedback_reports"].append({
                "id": report_id, "teacher_id": "teacher", "user_id": "student", "class_id": "class",
                "status": "pending_teacher", "context": {
                    "assessment_id": "parent", "question_index": 2,
                    "frq_review": {"topic": "ht_prop_z"},
                },
            })
            response = self.client.post(f"/api/teacher/feedback/{report_id}/reply",
                                        json={"teacher_response": "Reviewed", "score_override": score})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(question["teacher_override_score"], score / 4)
            self.assertEqual(question["teacher_override_full_credit"], score == 4)
            self.assertEqual(question["final_correct"], score == 4)
            task = self.client.get("/api/student/tasks/student").json()[0]
            self.assertEqual(task["perfect_on_parent"], score == 4)
            self.assertEqual(len(task["missed_questions"]), 0 if score == 4 else 1)
            self.assertEqual(self.db.rows["feedback_reports"][-1]["context"]["frq_review"]["score_override"], score)

    def test_legacy_correct_response_takes_precedence_over_first_try_misses(self):
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [{
                "q_num": 1, "topic": "ht_prop_z", "points_earned": 0.5, "max_points": 1,
                "missed_steps": [{"step_index": 6}],
            }]},
            "responses": [{"questionIndex": 1, "correct": True}],
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertTrue(task["perfect_on_parent"])
        self.assertEqual(task["missed_questions"], [])

    def test_legacy_unanswered_zero_score_remains_eligible(self):
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [{
                "q_num": 1, "topic": "ht_prop_z", "points_earned": 0, "max_points": 1,
                "attempts_used": 0,
            }]},
            "responses": [{"questionIndex": 1, "correct": True}],
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertFalse(task["perfect_on_parent"])
        self.assertEqual([item["source_q"] for item in task["missed_questions"]], [1])

    def test_reviewed_legacy_feedback_is_matched_to_a_unique_parent_prompt(self):
        self.create_correction()
        question = {"q_num": 2, "topic": "ht_prop_z", "points_earned": 0, "max_points": 1,
                    "final_correct": False, "exhausted_incorrect_steps": [], "missed_steps": []}
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "responses": [{"questionIndex": 2, "prompt": "Unique FRQ prompt"}],
            "details": {"question_breakdown": [question]},
        })
        self.db.rows["feedback_reports"].append({
            "teacher_id": "teacher", "user_id": "student", "class_id": "class", "status": "reviewed",
            "context": {"question_index": 2, "frq_review": {
                "topic": "ht_prop_z", "question": "Unique FRQ prompt",
                "score_override": 4, "reviewed_at": "2026-12-15T00:00:00+00:00",
            }},
        })
        with patch.object(main, "SUPABASE_URL", "https://example.invalid"), \
             patch.dict("os.environ", {"SUPABASE_SERVICE_ROLE_KEY": "test-key"}):
            task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertTrue(question["teacher_override_full_credit"])
        self.assertTrue(task["perfect_on_parent"])
        self.assertEqual(task["missed_questions"], [])

    def test_override_reviewed_before_submission_is_applied_when_tasks_load(self):
        self.create_correction()
        self.db.rows["feedback_reports"].append({
            "id": "early", "teacher_id": "teacher", "user_id": "student", "class_id": "class",
            "status": "pending_teacher", "context": {
                "assessment_id": "parent", "question_index": 1, "frq_review": {"topic": "ht_prop_z"},
            },
        })
        response = self.client.post("/api/teacher/feedback/early/reply",
                                    json={"teacher_response": "Reviewed", "score_override": 4})
        self.assertEqual(response.status_code, 200, response.text)
        question = {"q_num": 1, "topic": "ht_prop_z", "points_earned": 0, "max_points": 1,
                    "final_correct": False, "exhausted_incorrect_steps": [], "missed_steps": []}
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [question]},
        })
        with patch.object(main, "SUPABASE_URL", "https://example.invalid"), \
             patch.dict("os.environ", {"SUPABASE_SERVICE_ROLE_KEY": "test-key"}):
            task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertTrue(question["teacher_override_full_credit"])
        self.assertTrue(task["perfect_on_parent"])

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for frontend behavior")
    def test_frontend_breakdown_tracks_final_step_outcomes(self):
        source = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.js").read_text(encoding="utf-8")
        script = r"""
const source = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const build = source.split('function buildQuestionBreakdown(', 2)[1]
    .split('\nasync function completeStudentTask()', 1)[0];
const activeTaskState = {
    questionQueue: [{topic: 'ht_prop_z', blockIndex: 0}],
    blocks: [{}], currentIndex: 1,
    questionsState: [{problem: {steps: [{label: 'A'}, {label: 'B'}, {label: 'C'}]}}]
};
const currentProblem = null;
const getTopicEntry = () => null;
const LEGACY_TOPIC_TITLES = {};
eval('function buildQuestionBreakdown(' + build);
const solved = {attemptsUsed: 2, maxAttempts: 3, firstAttemptCorrect: false, earnedCredit: true};
const failed = {attemptsUsed: 3, maxAttempts: 3, firstAttemptCorrect: false, earnedCredit: false};
const pending = {attemptsUsed: 1, maxAttempts: 3, firstAttemptCorrect: false, earnedCredit: false};
const result = buildQuestionBreakdown(1, 0.5, [solved, failed], 3);
const allSolved = buildQuestionBreakdown(1, 1, [solved, solved, solved], 3);
const inProgress = buildQuestionBreakdown(1, 0, [pending, pending, pending], 3);
process.stdout.write(JSON.stringify({result, allSolved, inProgress}));
"""
        result = subprocess.run([shutil.which("node"), "-e", script], input=json.dumps(source),
                                text=True, capture_output=True, check=True)
        output = json.loads(result.stdout)
        self.assertFalse(output["result"]["final_correct"])
        self.assertEqual([step["step_topic"] for step in output["result"]["exhausted_incorrect_steps"]],
                         ["step__ht_prop_z__2", "step__ht_prop_z__3"])
        self.assertEqual(output["result"]["missed_steps"], output["result"]["exhausted_incorrect_steps"])
        self.assertTrue(output["allSolved"]["final_correct"])
        self.assertEqual(output["allSolved"]["exhausted_incorrect_steps"], [])
        self.assertFalse(output["inProgress"]["final_correct"])
        self.assertFalse(output["inProgress"]["correction_eligible"])
        self.assertEqual(output["inProgress"]["exhausted_incorrect_steps"], [])

    def test_targeted_and_full_question_scopes(self):
        self.create_correction()
        self.db.rows["assessments"][-1]["config"]["blocks"][0]["allow_frq_conclusion"] = True
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [{
                "q_num": 2, "topic": "ht_prop_z", "points_earned": 0.5, "max_points": 1,
                "missed_steps": [{"step_index": 6, "step_label": "P-Value & Interpretation:"},
                                 {"step_index": 7, "step_label": "Conclusion:"}],
            }]},
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual([item["topic"] for item in task["missed_questions"]],
                         ["step__ht_prop_z__6", "step__ht_prop_z__7"])
        self.assertEqual(task["missed_questions"][0]["source_q"], 2)
        self.assertTrue(all(item["required_passes"] == 2 for item in task["missed_questions"]))
        self.assertTrue(task["missed_questions"][1]["allow_frq_conclusion"])
        self.db.rows["assessments"][-1]["config"]["corrections_scope"] = "full_questions"
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual([item["topic"] for item in task["missed_questions"]], ["ht_prop_z"])

    def test_correction_inherits_difficulty_from_the_matching_source_block(self):
        self.db.rows["assessments"][0]["config"]["blocks"] = [
            {"id": "first", "topic": "ht_prop_z", "count": 1, "reading_difficulty": "standard"},
            {"id": "second", "topic": "ht_prop_z", "count": 1, "reading_difficulty": "advanced"},
        ]
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "details": {"question_breakdown": [{
                "q_num": 2, "topic": "ht_prop_z", "block_id": "second",
                "points_earned": 0, "max_points": 1,
            }]},
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertEqual(task["missed_questions"][0]["reading_difficulty"], "advanced")

    def test_canonical_step_ids_stay_with_their_parent(self):
        self.assertEqual(main.correction_step_topic("ht_prop_z", "step__ht_prop_z__6"), "step__ht_prop_z__6")
        self.assertEqual(main.correction_step_topic("ht_prop_z", {"step_topic": "step__ht_prop_z__7"}), "step__ht_prop_z__7")
        self.assertIsNone(main.correction_step_topic("ht_prop_z", "step__ht_mean_t__6"))
        self.assertIsNone(main.correction_step_topic("ht_prop_z", "step__ht_prop_z__999"))

    def test_perfect_exemption_is_idempotent_and_preserves_existing_submission(self):
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted",
            "score": 100, "details": {"question_breakdown": [
                {"topic": "ht_prop_z", "points_earned": 1, "max_points": 1, "missed_steps": []},
            ]},
        })
        for _ in range(2):
            task = self.client.get("/api/student/tasks/student").json()[0]
            self.assertTrue(task["perfect_on_parent"])
            self.assertEqual((task["status"], task["score"]), ("submitted", 100))
        submissions = [row for row in self.db.rows["assessment_submissions"] if row["assessment_id"] == "correction"]
        self.assertEqual(len(submissions), 1)
        self.assertTrue(submissions[0]["details"]["auto_exempt"])
        submissions[0]["score"] = 73
        self.assertEqual(self.client.get("/api/student/tasks/student").json()[0]["score"], 73)

    def test_score_100_with_missed_steps_is_not_exempt(self):
        self.create_correction()
        self.db.rows["assessment_submissions"].append({
            "assessment_id": "parent", "student_id": "student", "status": "submitted", "score": 100,
            "details": {"question_breakdown": [{
                "topic": "ht_prop_z", "points_earned": 1, "max_points": 1,
                "missed_steps": [{"step_index": 6, "step_label": "P-value"}],
            }]},
        })
        task = self.client.get("/api/student/tasks/student").json()[0]
        self.assertFalse(task["perfect_on_parent"])
        self.assertEqual(task["missed_questions"][0]["topic"], "step__ht_prop_z__6")
        self.assertEqual(len(self.db.rows["assessment_submissions"]), 1)

    def test_all_targeted_topics_generate_one_fresh_step(self):
        for topic, labels in main.TARGETED_STEP_LABELS.items():
            for index in range(1, len(labels) + 1):
                with self.subTest(topic=topic, index=index):
                    problem = main.generate_single_step(f"step__{topic}__{index}")
                    self.assertEqual(len(problem["steps"]), 1)

    def test_class_mastery_policy_round_trip_and_validation(self):
        response = self.client.patch("/api/teacher/classes/class/settings", json={
            "tool_policy": {"allow_calc": False, "mastery_required_passes": 4, "corrections_scope": "full_questions"}
        })
        self.assertEqual(response.status_code, 200)
        policy = response.json()["tool_policy"]
        self.assertFalse(policy["allow_calc"])
        self.assertEqual(policy["mastery_required_passes"], 4)
        self.assertEqual(policy["corrections_scope"], "full_questions")
        for policy in ({"mastery_required_passes": 5}, {"corrections_scope": "invalid"}):
            with self.subTest(policy=policy):
                self.assertEqual(self.client.patch("/api/teacher/classes/class/settings", json={
                    "tool_policy": policy
                }).status_code, 422)


class GradebookTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.rows["assessments"][0].update({"is_active": True, "created_at": "1"})
        self.db.rows["enrollments"][0]["profiles"] = {
            "id": "student", "full_name": "A Student", "email": "a@example.edu",
        }
        self.db.rows["assessments"].extend([
            {"id": "overwrite", "class_id": "class", "is_active": True, "title": "Retry",
             "type": "test_correction", "parent_assessment_id": "parent",
             "config": {"correction_policy": "overwrite", "recovery_pct": 50}},
            {"id": "partial", "class_id": "class", "is_active": True, "title": "Recovery",
             "type": "test_correction", "parent_assessment_id": "parent",
             "config": {"correction_policy": "partial_recovery", "recovery_pct": 50}},
            {"id": "separate", "class_id": "class", "is_active": True, "title": "Separate",
             "type": "test_correction", "parent_assessment_id": "parent", "config": {}},
        ])
        self.db.rows["assessment_submissions"] = [
            {"student_id": "student", "assessment_id": key, "status": "submitted", "score": score}
            for key, score in (("parent", 60), ("overwrite", 75), ("partial", 80), ("separate", 90))
        ]
        patches = [
            patch.object(main, "get_scoped_supabase", lambda _authorization=None: self.db),
            patch.object(main, "verify_teacher_access", lambda _authorization=None: {"user": SimpleNamespace(id="teacher")}),
            patch.object(main, "verify_teacher_class_access", lambda *_args: None),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.client = TestClient(main.app)

    def test_policies_use_best_result_and_exclude_recovery_from_average(self):
        response = self.client.get("/api/teacher/gradebook/class")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        grades = data["grades"]["student"]
        self.assertEqual(grades["parent"]["score"], 76)
        self.assertEqual(grades["parent"]["original_score"], 60)
        self.assertEqual(grades["partial"]["score"], 80)
        self.assertEqual([item["counts_towards_average"] for item in data["assessments"]],
                         [True, False, False, True])
        rows = list(csv.reader(io.StringIO(self.client.get("/api/teacher/gradebook/class/export-csv").text)))
        self.assertEqual(rows[1], ["A Student", "a@example.edu", "76%", "75%", "80%", "90%", "83.00%"])
        self.db.rows["assessments"][1:3] = reversed(self.db.rows["assessments"][1:3])
        self.assertEqual(self.client.get("/api/teacher/gradebook/class").json()["grades"]["student"]["parent"]["score"], 76)

    def test_only_completed_corrections_apply_and_never_lower_the_original(self):
        self.db.rows["assessment_submissions"][1]["score"] = 40
        self.db.rows["assessment_submissions"][2]["status"] = "in_progress"
        data = self.client.get("/api/teacher/gradebook/class").json()
        self.assertEqual(data["grades"]["student"]["parent"]["score"], 60)
        self.assertIsNone(data["grades"]["student"]["partial"]["score"])
        self.db.rows["assessment_submissions"][0]["status"] = "in_progress"
        self.assertIsNone(self.client.get("/api/teacher/gradebook/class").json()["grades"]["student"]["parent"]["score"])

    def test_archived_parent_is_not_adjusted_in_active_gradebook(self):
        self.db.rows["assessments"][0]["is_active"] = False
        data = self.client.get("/api/teacher/gradebook/class").json()
        self.assertNotIn("parent", data["grades"]["student"])
        self.assertEqual([item["counts_towards_average"] for item in data["assessments"]],
                         [False, False, True])

    def test_partial_recovery_boundaries_and_precision(self):
        partial = self.db.rows["assessments"][2]
        self.db.rows["assessment_submissions"][1]["score"] = 0
        self.db.rows["assessment_submissions"][0]["score"] = 30.123456
        self.db.rows["assessment_submissions"][2]["score"] = 37.5
        partial["config"]["recovery_pct"] = 12.5
        data = self.client.get("/api/teacher/gradebook/class").json()
        self.assertAlmostEqual(data["grades"]["student"]["parent"]["score"], 33.398919, places=6)
        csv_rows = list(csv.reader(io.StringIO(self.client.get("/api/teacher/gradebook/class/export-csv").text)))
        self.assertEqual(csv_rows[1][2], "33.398919%")
        partial["config"]["recovery_pct"] = 0
        self.assertEqual(self.client.get("/api/teacher/gradebook/class").json()["grades"]["student"]["parent"]["score"], 30.123456)
        partial["config"]["recovery_pct"] = 100
        self.db.rows["assessment_submissions"][2]["score"] = 100
        self.assertEqual(self.client.get("/api/teacher/gradebook/class").json()["grades"]["student"]["parent"]["score"], 100)

    def test_policy_configuration_validates_parent_and_percentage(self):
        payload = {"class_id": "class", "title": "Correction", "type": "test_correction",
                   "parent_assessment_id": "parent", "config": {}}
        created = self.client.post("/api/teacher/assessments/create", json=payload)
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["assessment"]["config"]["correction_policy"], "separate")
        self.assertEqual(created.json()["assessment"]["config"]["recovery_pct"], 50)
        for config in ({"correction_policy": "other"}, {"recovery_pct": -1},
                       {"recovery_pct": 101}, {"recovery_pct": True}):
            with self.subTest(config=config):
                self.assertEqual(self.client.post("/api/teacher/assessments/create",
                                                  json={**payload, "config": config}).status_code, 422)
        self.assertEqual(self.client.post("/api/teacher/assessments/create",
                                          json={**payload, "parent_assessment_id": "missing"}).status_code, 422)

    def test_edit_correction_persists_policy_and_requires_same_class_parent(self):
        with patch.object(self.db, "rpc", return_value=Query(self.db, "assessments")) as rpc:
            response = self.client.put("/api/teacher/assessments/partial", json={
                "class_id": "class", "title": "Recovery", "type": "test_correction",
                "parent_assessment_id": "parent",
                "config": {"correction_policy": "partial_recovery", "recovery_pct": 35},
            })
        self.assertEqual(response.status_code, 200, response.text)
        config = rpc.call_args.args[1]["p_values"]["config"]
        self.assertEqual((config["correction_policy"], config["recovery_pct"]), ("partial_recovery", 35))
        response = self.client.put("/api/teacher/assessments/partial", json={
            "class_id": "class", "title": "Recovery", "type": "test_correction",
            "parent_assessment_id": "separate", "config": {"correction_policy": "overwrite"},
        })
        self.assertEqual(response.status_code, 422)

    def test_canvas_template_mapping_export_and_missing_grade_preservation(self):
        self.db.rows["assessment_submissions"] = [
            row for row in self.db.rows["assessment_submissions"] if row["assessment_id"] != "separate"
        ]
        template = (
            'Student,ID,SIS Login ID,Section,"Original (101)",Retry (102),Recovery (103),Separate (104)\r\n'
            'Points Possible,,,,100,100,100,100\r\n'
            '"Student, A",500,a@example.edu,Period 1,62,70,80,87\r\n'
        )
        preview = self.client.post("/api/teacher/gradebook/class/canvas-preview", json={"canvas_csv": template})
        self.assertEqual(preview.status_code, 200, preview.text)
        suggestions = preview.json()
        self.assertEqual(suggestions["student_suggestions"], {"student": 2})
        self.assertEqual(suggestions["assignment_suggestions"]["parent"], 4)
        body = {"canvas_csv": template, "student_matches": {"student": 2},
                "assignment_matches": {"parent": 4, "overwrite": 5, "partial": 6, "separate": 7}}
        exported = self.client.post("/api/teacher/gradebook/class/export-canvas", json=body)
        self.assertEqual(exported.status_code, 200, exported.text)
        rows = list(csv.reader(io.StringIO(exported.text)))
        self.assertEqual(rows[0], ["Student", "ID", "SIS Login ID", "Section", "Original (101)", "Retry (102)", "Recovery (103)", "Separate (104)"])
        self.assertEqual(rows[1], ["Points Possible", "", "", "", "100", "100", "100", "100"])
        self.assertEqual(rows[2], ["Student, A", "500", "a@example.edu", "Period 1", "76", "75", "80", "87"])
        self.assertEqual(self.client.post("/api/teacher/gradebook/class/export-canvas",
                                          json={**body, "assignment_matches": {}}).status_code, 422)
        invalid_points = template.replace("100,100,100,100", "20,100,100,100")
        self.assertEqual(self.client.post("/api/teacher/gradebook/class/export-canvas",
                                          json={**body, "canvas_csv": invalid_points}).status_code, 422)
        duplicate = {**body["assignment_matches"], "overwrite": 4}
        self.assertEqual(self.client.post("/api/teacher/gradebook/class/export-canvas",
                                          json={**body, "assignment_matches": duplicate}).status_code, 422)

    def test_canvas_ambiguous_names_require_manual_mapping(self):
        template = (
            "Student,ID,SIS Login ID,Section,Original (101),Original (105),Retry (102),Recovery (103),Separate (104)\r\n"
            "Points Possible,,,,100,100,100,100,100\r\n"
            "Student,500,school-login,Section A,11,12,13,14,15\r\n"
        )
        preview = self.client.post("/api/teacher/gradebook/class/canvas-preview", json={"canvas_csv": template})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["student_suggestions"], {})
        self.assertNotIn("parent", preview.json()["assignment_suggestions"])
        payload = {"canvas_csv": template, "student_matches": {"student": 2},
                   "assignment_matches": {"parent": 5, "overwrite": 6, "partial": 7, "separate": 8}}
        response = self.client.post("/api/teacher/gradebook/class/export-canvas", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        rows = list(csv.reader(io.StringIO(response.text)))
        self.assertEqual(rows[0][4], "Original (105)")
        self.assertEqual(rows[2][1:5], ["500", "school-login", "Section A", "76"])


class ConclusionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.payload = {
            "p_val": 0.02, "alpha": 0.05, "decision": "reject H0",
            "direction": "greater", "context_keywords": ["voters"],
        }

    def evaluate(self, text, **changes):
        response = self.client.post("/api/evaluate/conclusion", json={**self.payload, **changes, "student_text": text})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_full_partial_and_incorrect(self):
        good = "The P-value 0.02 is less than alpha 0.05, so we reject H0. There is convincing evidence that the proportion of voters is greater than 0.5."
        self.assertEqual(self.evaluate(good)["score_code"], "E")
        self.assertEqual(self.evaluate(good.replace("voters", "people"))["score_code"], "P")
        self.assertEqual(self.evaluate("We accept H0.")["score_code"], "I")
        self.assertEqual(self.evaluate(good.replace("reject H0", "reject H0 and accept H0"))["score_code"], "P")
        self.assertEqual(self.evaluate(good.replace("greater than 0.5", "less than 0.5"))["score_code"], "P")

    def test_failure_to_reject_and_equal_boundary(self):
        text = "The P-value 0.2 is greater than alpha 0.05, so we fail to reject H0. There is insufficient evidence that voters differ from the null value."
        self.assertTrue(self.evaluate(text, p_val=0.2, decision="fail to reject H0", direction="different")["passed"])
        boundary = "The P-value 0.05 is equal to alpha 0.05, so we reject H0. There is convincing evidence that voters differ from the null value."
        self.assertTrue(self.evaluate(boundary, p_val=0.05, direction="different")["passed"])
        self.assertEqual(self.evaluate(boundary.replace("equal to", "less than"), p_val=0.05, direction="different")["score_code"], "P")

    def test_expanded_rejection_phrases(self):
        for comparison in ("less than", "smaller than", "lower than", "below", "<=", "<", "at most"):
            for evidence in ("convincing", "sufficient", "strong", "enough", "statistical"):
                with self.subTest(comparison=comparison, evidence=evidence):
                    text = f"The PVAL is {comparison} α, so reject null. There is {evidence} evidence that voters are greater than 0.5."
                    self.assertTrue(self.evaluate(text)["passed"])
        for comparison in ("0.02 < 0.05", "0.05 > 0.02", "p value 0.02 <= 0.05"):
            text = f"{comparison}, so reject the null hypothesis. There is enough evidence that voters are greater than 0.5."
            with self.subTest(comparison=comparison):
                self.assertTrue(self.evaluate(text)["passed"])

    def test_expanded_failure_to_reject_phrases(self):
        decisions = ("fail to reject", "fail reject", "failed to reject", "do not reject",
                     "don't reject", "cannot reject", "can't reject", "not reject")
        comparisons = ("greater than", "larger than", "bigger than", "higher than", "above", ">=", ">", "exceeds")
        evidence = ("do not have convincing evidence", "don't have convincing evidence", "no convincing evidence",
                    "not convincing evidence", "insufficient evidence", "not enough evidence",
                    "do not have enough evidence", "don't have enough evidence", "lack convincing evidence",
                    "lack sufficient evidence", "no sufficient evidence", "not sufficient evidence")
        changes = {"p_val": 0.2, "decision": "fail to reject H0"}
        for decision in decisions:
            with self.subTest(decision=decision):
                text = f"The p-value is bigger than alpha, so {decision} H₀. There is insufficient evidence that voters are greater than 0.5."
                self.assertTrue(self.evaluate(text, **changes)["passed"])
        for comparison in comparisons:
            with self.subTest(comparison=comparison):
                text = f"The p value is {comparison} alpha, so fail to reject the null. There is insufficient evidence that voters are greater than 0.5."
                self.assertTrue(self.evaluate(text, **changes)["passed"])
        for wording in evidence:
            with self.subTest(evidence=wording):
                text = f"Pval > alpha, so fail to reject H0. We {wording} that voters are greater than 0.5."
                self.assertTrue(self.evaluate(text, **changes)["passed"])
        for wording in ("is not convincing", "isn't convincing"):
            text = f"Pval > alpha, so fail to reject H0. The evidence {wording} that voters are greater than 0.5."
            with self.subTest(evidence=wording):
                self.assertTrue(self.evaluate(text, **changes)["passed"])

    def test_negations_misconceptions_and_numeric_comparisons(self):
        good = "Pval < alpha, so reject H0. There is strong evidence that voters are greater than 0.5."
        for negation in ("not", "no", "insufficient", "lack of", "don't have", "do not have"):
            with self.subTest(negation=negation):
                self.assertFalse(self.evaluate(good.replace("strong evidence", f"{negation} strong evidence"))["passed"])
        for decision in ("fail to reject", "fail reject", "don't reject", "cannot reject", "can't reject"):
            with self.subTest(decision=decision):
                self.assertFalse(self.evaluate(good.replace("reject H0", f"{decision} H0"))["passed"])
        for claim in ("accept null", "prove the null", "H0 is proven", "H0 is true"):
            with self.subTest(claim=claim):
                self.assertFalse(self.evaluate(good.replace("reject H0", f"reject H0 and {claim}"))["passed"])
        for comparison in ("0.02 > 0.05", "0.2 < 0.05", "pval is not less than alpha"):
            with self.subTest(comparison=comparison):
                self.assertFalse(self.evaluate(good.replace("Pval < alpha", comparison))["passed"])
        self.assertTrue(self.evaluate(
            "Pval < alpha, so reject H0. There is strong evidence that the proportion of voters 0.6 > 0.5."
        )["passed"])

    def test_carry_through_with_numeric_and_word_comparisons(self):
        changes = {"p_val": 0.2, "student_p_val": 0.001, "alpha": 0.1, "decision": "fail to reject H0"}
        for comparison in ("Since .001 < .1", "Since .1 > .001", "The p-value is less than alpha",
                           "The p-value .001 < alpha .1"):
            for null in ("ho", "h0", "h₀", "the h0"):
                with self.subTest(comparison=comparison, null=null):
                    result = self.evaluate(
                        f"{comparison}, we reject {null}. There is convincing evidence that voters are greater than 0.5.",
                        **changes,
                    )
                    self.assertTrue(result["passed"])
                    self.assertTrue(result["decision_ok"])
                    self.assertTrue(result["evidence_ok"])
                    self.assertTrue(result["context_ok"])
                    self.assertIn("0.001", result["model_conclusion"])

        result = self.evaluate(
            "Since .2 > .05, we fail to reject the h0. There is insufficient evidence that voters are greater than 0.5.",
            student_p_val=0.2,
        )
        self.assertTrue(result["passed"])
        self.assertTrue(self.evaluate(
            "Since .001 < .1, reject ho. There is convincing evidence that voters are greater than 0.5.",
            **{**changes, "decision": "reject H0"},
        )["passed"])

    def test_carry_through_numeric_matching_and_fallback(self):
        changes = {"p_val": 0.2, "student_p_val": 0.001, "alpha": 0.1, "decision": "fail to reject H0"}
        template = "{}; reject ho. There is convincing evidence that voters are greater than 0.5."
        for comparison in (".011 <= .105", ".101 >= .002"):
            with self.subTest(comparison=comparison):
                self.assertTrue(self.evaluate(template.format(comparison), **changes)["decision_ok"])
        for comparison in (".012 < .1", ".001 < .106", ".001 > .1", "pvalue .001 < .106 alpha",
                           "pvalue 0.2 is less than alpha 0.1"):
            with self.subTest(comparison=comparison):
                self.assertFalse(self.evaluate(template.format(comparison), **changes)["decision_ok"])
        text = "P-value < alpha, so reject h0. There is convincing evidence that voters are greater than 0.5."
        for student_value in (None, "invalid", [], {}):
            with self.subTest(student_value=student_value):
                self.assertTrue(self.evaluate(text, student_p_val=student_value)["passed"])

    def test_conclusion_drill_has_evaluable_context(self):
        problem = generate_conclusion_drill()
        metadata = problem["metadata"]
        response = self.client.post("/api/evaluate/conclusion", json={
            "student_text": "",
            "p_val": metadata["expected_pval"],
            "alpha": metadata["expected_alpha"],
            "decision": metadata["expected_decision"],
            "direction": metadata["alternative"],
            "context_keywords": [metadata["parameter_description"]],
            "alternative_statement": metadata["alternative_statement"],
        })
        self.assertEqual(response.status_code, 200)
        model = response.json()["model_conclusion"]
        payload = {
            "student_text": model, "p_val": metadata["expected_pval"],
            "alpha": metadata["expected_alpha"], "decision": metadata["expected_decision"],
            "direction": metadata["alternative"], "context_keywords": [metadata["parameter_description"]],
            "alternative_statement": metadata["alternative_statement"],
        }
        self.assertTrue(self.client.post("/api/evaluate/conclusion", json=payload).json()["passed"])


if __name__ == "__main__":
    unittest.main()
