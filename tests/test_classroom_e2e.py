"""Offline API lifecycle tests; browser-side scoring is simulated in the client."""

import csv
import io
import math
import os
import random
import re
import socket
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

with patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_KEY": "", "SUPABASE_PUBLISHABLE_KEY": ""}):
    import main


class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table_name = table
        self.filters = []
        self.operation = "select"
        self.payload = None
        self.conflict = None
        self.projection = "*"
        self.sort = None
        self.single_row = False

    def select(self, columns="*", **_kwargs):
        self.projection = columns
        return self

    def insert(self, payload):
        self.operation, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.operation, self.payload = "update", payload
        return self

    def upsert(self, payload, on_conflict=None):
        self.operation, self.payload, self.conflict = "upsert", payload, on_conflict
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def eq(self, key, value):
        self.filters.append(lambda row: row.get(key) == value)
        return self

    def in_(self, key, values):
        self.filters.append(lambda row: row.get(key) in values)
        return self

    def order(self, key, desc=False):
        self.sort = (key, desc)
        return self

    def single(self):
        self.single_row = True
        return self

    def execute(self):
        rows = self.db.rows[self.table_name]
        selected = [row for row in rows if all(check(row) for check in self.filters)]
        if self.operation in ("insert", "upsert"):
            result = []
            for item in self.payload if isinstance(self.payload, list) else [self.payload]:
                row = None
                if self.operation == "upsert" and self.conflict:
                    keys = self.conflict.split(",")
                    row = next((existing for existing in rows
                                if all(existing.get(key) == item.get(key) for key in keys)), None)
                if row is None:
                    row = self.db.new_row(self.table_name, item)
                    rows.append(row)
                else:
                    row.update(deepcopy(item))
                result.append(row)
        elif self.operation == "update":
            for row in selected:
                row.update(deepcopy(self.payload))
            result = selected
        elif self.operation == "delete":
            for row in selected:
                rows.remove(row)
            result = selected
        else:
            result = selected
        if self.sort:
            key, descending = self.sort
            result = sorted(result, key=lambda row: row.get(key) or "", reverse=descending)
        result = deepcopy(result)
        if self.table_name == "enrollments":
            for row in result:
                if "classes(" in self.projection:
                    row["classes"] = deepcopy(next(
                        (item for item in self.db.rows["classes"] if item["id"] == row["class_id"]), None
                    ))
                if "profiles(" in self.projection:
                    row["profiles"] = deepcopy(next(
                        (item for item in self.db.rows["profiles"] if item["id"] == row["student_id"]), None
                    ))
        return SimpleNamespace(data=(result[0] if result else None) if self.single_row else result)


class FakeSupabase:
    def __init__(self):
        self.rows = {name: [] for name in (
            "classes", "enrollments", "assessments", "assessment_submissions", "student_progress", "profiles"
        )}
        self.rows["class_enrollments"] = self.rows["enrollments"]
        self.rows["profiles"] = [
            {"id": "teacher", "role": "teacher", "full_name": "Teacher", "email": "teacher@example.edu"},
            {"id": "student", "role": "student", "full_name": "Student One", "email": "student@example.edu"},
        ]
        self.auth = SimpleNamespace(get_user=self.get_user)
        self.token = None
        self.counter = 0

    def get_user(self, token):
        if token not in ("teacher", "student"):
            raise ValueError("Invalid fake token")
        return SimpleNamespace(user=SimpleNamespace(id=token))

    def new_row(self, table, item):
        self.counter += 1
        defaults = {"id": f"{table}-{self.counter}", "created_at": f"{self.counter:06d}"}
        if table == "classes":
            defaults.update({"default_notation": None, "tool_policy": {}})
        elif table == "assessments":
            defaults.update({"due_date": None, "parent_assessment_id": None})
        return {**defaults, **deepcopy(item)}

    def table(self, name):
        if name not in self.rows:
            raise AssertionError(f"Unexpected table: {name}")
        return FakeQuery(self, name)

    def rpc(self, name, params):
        def execute():
            if name == "submit_assessment_with_details":
                details = deepcopy(params["p_details"])
                details["question_breakdown"] = [
                    {**item, "missed_steps": item.get("missed_steps", [])}
                    for item in details["question_breakdown"]
                ]
                row = {
                    "assessment_id": params["p_assessment_id"], "student_id": self.token,
                    "score": params["p_score"], "responses": params["p_responses"],
                    "details": details, "status": "submitted", "submitted_at": "2026-01-01",
                }
                return self.table("assessment_submissions").upsert(
                    row, on_conflict="assessment_id,student_id"
                ).execute()
            if name == "update_assessment_with_submission_action":
                return self.table("assessments").update(params["p_values"]).eq(
                    "id", params["p_assessment_id"]
                ).execute()
            if name == "auto_exempt_correction":
                correction = self.table("assessments").select("*").eq(
                    "id", params["p_assessment_id"]
                ).single().execute().data
                assert self.token == params["p_student_id"]
                parent = self.table("assessment_submissions").select("*").eq(
                    "assessment_id", correction["parent_assessment_id"]
                ).eq("student_id", params["p_student_id"]).single().execute().data
                assert parent and parent["status"] in ("submitted", "completed")
                questions = parent.get("details", {}).get("question_breakdown", [])
                assert questions and all(
                    question.get("points_earned", 0) >= question.get("max_points", 1)
                    and not question.get("missed_steps") for question in questions
                )
                existing = self.table("assessment_submissions").select("*").eq(
                    "assessment_id", params["p_assessment_id"]
                ).eq("student_id", params["p_student_id"]).execute().data
                if not existing:
                    self.table("assessment_submissions").insert({
                        "assessment_id": params["p_assessment_id"], "student_id": params["p_student_id"],
                        "status": "submitted", "score": 100, "details": {"auto_exempt": True},
                    }).execute()
                return SimpleNamespace(data=True)
            raise AssertionError(f"Unexpected RPC: {name}")
        return SimpleNamespace(execute=execute)


class Classroom:
    teacher = {"Authorization": "Bearer teacher"}
    student = {"Authorization": "Bearer student"}
    blocks = [
        {"id": "ci", "topic": "ci_prop_z", "count": 1, "mode": "all_hints", "reading_difficulty": "standard"},
        {"id": "ht", "topic": "ht_mean_t", "count": 1, "mode": "all_hints", "reading_difficulty": "advanced"},
        {"id": "drill", "topic": "eda_mean_sd", "count": 1, "mode": "all_hints", "reading_difficulty": "standard"},
        {"id": "frq", "topic": "frq_ht_prop_1samp", "count": 1, "mode": "all_hints", "reading_difficulty": "standard"},
    ]

    def __init__(self, client, db):
        self.client, self.db = client, db

    def request(self, method, url, **kwargs):
        response = self.client.request(method, url, **kwargs)
        assert response.status_code == 200, response.text
        return response.json()

    def create_parent(self):
        section = self.request("POST", "/api/classes/create", headers=self.teacher,
                               json={"teacher_id": "teacher", "name": "Statistics"})
        self.class_id = section["id"]
        self.request("PATCH", f"/api/teacher/classes/{self.class_id}/settings", headers=self.teacher,
                     json={"default_notation": "ab"})
        self.request("POST", "/api/classes/join", headers=self.student,
                     json={"student_id": "student", "join_code": section["join_code"]})
        created = self.request("POST", "/api/teacher/assessments/create", headers=self.teacher, json={
            "class_id": self.class_id, "title": "Mixed Test", "type": "test",
            "config": {"blocks": self.blocks}, "allow_hints": True,
        })
        self.parent = created["assessment"]
        return self.parent

    def tasks(self):
        return self.request("GET", "/api/student/tasks/student", headers=self.student)

    def submit(self, assessment_id, score, breakdown, responses=None):
        return self.request("POST", "/api/student/submissions", headers=self.student, json={
            "assessment_id": assessment_id, "score": score, "responses": responses or [],
            "details": {"question_breakdown": breakdown},
        })

    def complete_parent(self):
        self.create_parent()
        task = next(item for item in self.tasks() if item["assessment_id"] == self.parent["id"])
        assert task["default_notation"] == "ab"
        assert task["config"]["blocks"] == self.blocks
        requests = [
            ("/api/problem/ci", {"topic": "prop_z", "reading_difficulty": "standard"}),
            ("/api/problem/ht", {"topic": "ht_mean_t", "reading_difficulty": "advanced"}),
            ("/api/problem/foundations", {"topic": "eda_mean_sd", "reading_difficulty": "standard"}),
            ("/api/problem/frq", {"topic": "frq_ht_prop_1samp", "reading_difficulty": "standard"}),
        ]
        problems = [self.request("GET", path, params=params) for path, params in requests]
        assert re.search(r"\bn\s*=", problems[0]["prompt"])
        assert not re.search(r"(?:\bn|x̄|\bs)\s*=", problems[1]["prompt"])
        assert len(problems[2]["steps"]) == 1
        breakdown, responses = [], []
        for index, (block, problem) in enumerate(zip(self.blocks, problems), 1):
            if index == 4:
                initial = self.request("POST", "/api/evaluate/frq", json={
                    "problem": problem, "sections": {}, "retry_mode": "one_shot",
                })
                exemplar = initial["exemplar"]
                answer = "\n".join(exemplar[key] for key in ("state", "plan", "do", "conclude"))
                graded = self.request("POST", "/api/evaluate/frq", json={
                    "problem": problem, "response_text": answer, "retry_mode": "one_shot",
                })
                assert graded["score_code"] == "E", graded
                entry = {"q_num": index, "topic": block["topic"], "block_id": block["id"],
                         "attempts_used": 1, "points_earned": 1, "max_points": 1,
                         "missed_steps": [], "sections": graded["sections"]}
            else:
                answer, missed = [], []
                for step_index, step in enumerate(problem["steps"], 1):
                    slipped = False
                    fields = step.get("inputs") or step.get("components") or [step]
                    step_answers = {}
                    for field in fields:
                        expected = field["expected"][0]
                        step_answers[field.get("id", "answer")] = expected
                        if isinstance(expected, (int, float)):
                            payload = {"user_answer": expected, "expected_answers": field["expected"],
                                       "tolerance": field.get("tolerance", step.get("tolerance", 0.005))}
                            if index == 1 and not missed and not slipped:
                                wrong_answer = expected + payload["tolerance"] + 100
                                wrong = self.request("POST", "/api/verify", json={
                                    **payload, "user_answer": wrong_answer,
                                })
                                assert wrong["correct"] is False
                                step_answers[field.get("id", "answer")] = wrong_answer
                                slipped = True
                            else:
                                assert self.request("POST", "/api/verify", json=payload)["correct"] is True
                    answer.append(step_answers)
                    if slipped:
                        missed.append({"step_index": step_index, "step_label": step["label"],
                                       "step_topic": f"step__{block['topic']}__{step_index}"})
                assert (index == 1) == bool(missed)
                total_steps = len(problem["steps"])
                entry = {
                    "q_num": index, "topic": block["topic"], "block_id": block["id"],
                    "points_earned": (total_steps - len(missed)) / total_steps, "max_points": 1,
                    "attempts_used": total_steps,
                    "steps_first_try": total_steps - len(missed),
                    "total_steps": total_steps, "missed_steps": missed,
                }
            breakdown.append(entry)
            responses.append({"questionIndex": index, "correct": entry["points_earned"] == 1,
                              "answer": answer, "breakdown": entry, "blockId": block["id"]})
        score = math.floor(sum(item["points_earned"] for item in breakdown) / len(breakdown) * 100 + 0.5)
        assert 90 <= score < 99
        self.submit(self.parent["id"], score, breakdown, responses)
        self.problems, self.breakdown = problems, breakdown
        return score

    def create_correction(self, policy, title):
        correction = self.request("POST", f"/api/teacher/assessments/{self.parent['id']}/corrections",
                                  headers=self.teacher)["correction_assessment"]
        config = {**correction["config"], "correction_policy": policy, "recovery_pct": 50}
        return self.request("PUT", f"/api/teacher/assessments/{correction['id']}", headers=self.teacher, json={
            "class_id": self.class_id, "title": title, "type": "test_correction",
            "parent_assessment_id": self.parent["id"], "config": config,
        })["assessment"]


@pytest.fixture
def classroom(monkeypatch):
    state = random.getstate()
    random.seed(734)
    db = FakeSupabase()
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setattr(main, "generate_join_code", lambda: "CLASS2")

    def scoped(authorization=None):
        db.token = authorization.removeprefix("Bearer ") if authorization else None
        return db

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex

    def local_only(original):
        def guarded(sock, address):
            if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
                return original(sock, address)
            raise AssertionError("Unexpected external network access in classroom test")
        return guarded

    monkeypatch.setattr(main, "get_scoped_supabase", scoped)
    monkeypatch.setattr(socket.socket, "connect", local_only(connect))
    monkeypatch.setattr(socket.socket, "connect_ex", local_only(connect_ex))
    with TestClient(main.app) as client:
        yield Classroom(client, db)
    random.setstate(state)


def test_fake_supabase_crud_and_enrollment_alias():
    db = FakeSupabase()
    db.table("class_enrollments").upsert(
        {"class_id": "class", "student_id": "student"}, on_conflict="class_id,student_id"
    ).execute()
    db.table("enrollments").upsert(
        {"class_id": "class", "student_id": "student", "status": "active"},
        on_conflict="class_id,student_id",
    ).execute()
    assert len(db.rows["enrollments"]) == 1
    db.table("student_progress").insert([{"id": "a", "score": 1}, {"id": "b", "score": 2}]).execute()
    db.table("student_progress").update({"score": 3}).eq("id", "a").execute()
    rows = db.table("student_progress").select("*").in_("id", ["a", "b"]).order(
        "score", desc=True
    ).execute().data
    assert [(row["id"], row["score"]) for row in rows] == [("a", 3), ("b", 2)]
    db.table("student_progress").delete().eq("id", "a").execute()
    assert [row["id"] for row in db.rows["student_progress"]] == ["b"]


def test_mixed_assessment_and_submission(classroom):
    denied = classroom.client.post("/api/classes/create", headers=classroom.student,
                                   json={"teacher_id": "student", "name": "Unauthorized"})
    assert denied.status_code == 403
    score = classroom.complete_parent()
    task = next(item for item in classroom.tasks() if item["assessment_id"] == classroom.parent["id"])
    assert (task["status"], task["score"]) == ("submitted", score)
    result = classroom.request("GET", f"/api/teacher/assessments/{classroom.parent['id']}/results",
                               headers=classroom.teacher)
    assert result[0]["details"]["question_breakdown"] == classroom.breakdown
    missed = result[0]["details"]["question_breakdown"][0]
    assert missed["missed_steps"][0]["step_index"] == 1
    assert 0 < missed["points_earned"] < 1
    assert missed["steps_first_try"] == missed["total_steps"] - 1


def test_coach_guard_and_ui_restriction(classroom, monkeypatch):
    classroom.create_parent()
    problem = classroom.request("GET", "/api/problem/frq", params={"topic": "frq_ht_prop_1samp"})
    body = {"message": "Hint for this step", "problem": problem, "current_step": 0,
            "student_inputs": {"setup": "I used p-hat"}, "history": []}
    reply = classroom.request("POST", "/api/coach/ask", json=body)["reply"]
    assert reply.endswith("?")
    assert not main._coach_reply_reveals_answer(problem, reply)
    candidates = [problem["data"].get(key) for key in ("stat", "p_val", "ci_lower", "ci_upper")]
    leaked = next(str(value) for value in candidates if value is not None
                  and main._coach_reply_reveals_answer(problem, f"The result is {value}. What next?"))
    monkeypatch.setattr(main, "_generate_socratic_reply", AsyncMock(
        return_value=f"The result is {leaked}. What next?"
    ))
    guarded = classroom.request("POST", "/api/coach/ask", json=body)["reply"]
    assert not main._coach_reply_reveals_answer(problem, guarded)
    assert guarded.endswith("?")

    # TestClient cannot execute JavaScript; these are UI-only, not API authorization checks.
    script = classroom.client.get("/static/app.js").text
    guard = script.split("function coachAllowed() {", 1)[1].split("\n}", 1)[0]
    assert "activeTaskState.taskType === 'test'" in guard
    assert "activeTaskState.allowHints === false" in guard
    send = script.split("async function sendCoachMessage(", 1)[1].split("\n}", 1)[0]
    assert "if (!coachAllowed()" in send


def test_frq_runner_records_score_for_corrections(classroom):
    script = classroom.client.get("/static/app.js").text
    handler = script.split("async function submitFullFrqResponse() {", 1)[1].split(
        "\nfunction renderMultiStageUI(", 1
    )[0]
    assert "activeTaskState.earnedPoints += earned - (previousResponse?.score ?? 0)" in handler
    assert "points_earned: earned" in handler
    assert "max_points: 1" in handler
    assert "missed_steps: []" in handler
    assert "blockState.completedCount += 1" in handler

    classroom.complete_parent()
    breakdown = deepcopy(classroom.breakdown)
    breakdown[3]["points_earned"] = 0.75
    classroom.submit(classroom.parent["id"], 90, breakdown)
    correction = classroom.create_correction("partial_recovery", "Recovery")
    task = next(item for item in classroom.tasks() if item["assessment_id"] == correction["id"])
    assert [(item["topic"], item["source_q"]) for item in task["missed_questions"]] == [
        ("step__ci_prop_z__1", 1), ("frq_ht_prop_1samp", 4),
    ]


def test_corrections_and_recovery_scores(classroom):
    original = classroom.complete_parent()
    recovery = classroom.create_correction("partial_recovery", "Recovery")
    overwrite = classroom.create_correction("overwrite", "Overwrite")
    for correction in (recovery, overwrite):
        task = next(item for item in classroom.tasks() if item["assessment_id"] == correction["id"])
        assert not task["perfect_on_parent"]
        assert [item["topic"] for item in task["missed_questions"]] == ["step__ci_prop_z__1"]
        assert task["missed_questions"][0]["source_q"] == 1
    completed = [{"q_num": 1, "topic": "step__ci_prop_z__1", "points_earned": 1,
                  "max_points": 1, "missed_steps": []}]
    classroom.submit(recovery["id"], 80, completed)
    gradebook = classroom.request("GET", f"/api/teacher/gradebook/{classroom.class_id}",
                                  headers=classroom.teacher)
    assert gradebook["grades"]["student"][classroom.parent["id"]]["score"] == original + 0.4 * (100 - original)
    classroom.submit(overwrite["id"], 99, completed)
    gradebook = classroom.request("GET", f"/api/teacher/gradebook/{classroom.class_id}",
                                  headers=classroom.teacher)
    assert gradebook["grades"]["student"][classroom.parent["id"]]["score"] == 99
    assert [item["counts_towards_average"] for item in gradebook["assessments"]] == [True, False, False]
    exported = classroom.client.get(f"/api/teacher/gradebook/{classroom.class_id}/export-csv",
                                    headers=classroom.teacher)
    assert exported.status_code == 200
    assert list(csv.reader(io.StringIO(exported.text)))[1][-1] == "99.00%"


def test_perfect_parent_is_exempt_from_corrections(classroom):
    classroom.complete_parent()
    perfect = deepcopy(classroom.breakdown)
    perfect[0].update({"points_earned": 1, "steps_first_try": perfect[0]["total_steps"], "missed_steps": []})
    classroom.submit(classroom.parent["id"], 100, perfect)
    correction = classroom.create_correction("partial_recovery", "Recovery")
    for _ in range(2):
        task = next(item for item in classroom.tasks() if item["assessment_id"] == correction["id"])
        assert task["perfect_on_parent"]
        assert task["missed_questions"] == []
        assert (task["status"], task["score"]) == ("submitted", 100)
    exemptions = [item for item in classroom.db.rows["assessment_submissions"]
                  if item["assessment_id"] == correction["id"]]
    assert len(exemptions) == 1
    assert exemptions[0]["details"]["auto_exempt"] is True


def test_canvas_mapping_and_preserves_unmatched_template_entries(classroom):
    original = classroom.complete_parent()
    recovery = classroom.create_correction("partial_recovery", "Recovery")
    classroom.submit(recovery["id"], 80, [{"q_num": 1, "topic": "step__ci_prop_z__1",
                                            "points_earned": 1, "max_points": 1, "missed_steps": []}])
    separate = classroom.request("POST", "/api/teacher/assessments/create", headers=classroom.teacher, json={
        "class_id": classroom.class_id, "title": "Unsubmitted", "type": "assignment", "config": {},
    })["assessment"]
    template = (
        "Student,ID,SIS Login ID,Section,Mixed Test (101),Other Test (102),Recovery (103),"
        "Unsubmitted (104),Canvas Only (105)\r\n"
        "Points Possible,,,,100,100,100,100,20\r\n"
        "Student One,500,student@example.edu,Period 1,20,30,40,87,12\r\n"
        "Canvas Student,501,other@example.edu,Period 1,21,31,41,88,13\r\n"
    )
    base = f"/api/teacher/gradebook/{classroom.class_id}"
    preview = classroom.request("POST", base + "/canvas-preview", headers=classroom.teacher,
                                json={"canvas_csv": template})
    assert preview["student_suggestions"] == {"student": 2}
    assert preview["assignment_suggestions"] == {
        classroom.parent["id"]: 4, recovery["id"]: 6, separate["id"]: 7,
    }
    matches = {**preview["assignment_suggestions"], classroom.parent["id"]: 5}
    response = classroom.client.post(base + "/export-canvas", headers=classroom.teacher, json={
        "canvas_csv": template, "student_matches": preview["student_suggestions"],
        "assignment_matches": matches,
    })
    assert response.status_code == 200, response.text
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == ["Student", "ID", "SIS Login ID", "Section", "Other Test (102)",
                       "Recovery (103)", "Unsubmitted (104)", "Mixed Test (101)", "Canvas Only (105)"]
    assert rows[1] == ["Points Possible", "", "", "", "100", "100", "100", "100", "20"]
    effective_score = original + 0.4 * (100 - original)
    assert rows[2] == ["Student One", "500", "student@example.edu", "Period 1",
                       str(effective_score), "80", "87", "20", "12"]
    assert rows[3] == ["Canvas Student", "501", "other@example.edu", "Period 1", "31", "41", "88", "21", "13"]
    response = classroom.client.post(base + "/export-canvas", headers=classroom.teacher, json={
        "canvas_csv": template, "student_matches": {"student": 3}, "assignment_matches": matches,
    })
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[2] == ["Canvas Student", "501", "other@example.edu", "Period 1",
                       str(effective_score), "80", "88", "21", "13"]
    assert rows[3] == ["Student One", "500", "student@example.edu", "Period 1", "30", "40", "87", "20", "12"]
