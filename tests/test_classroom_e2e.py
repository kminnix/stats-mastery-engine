"""Offline API lifecycle tests; browser-side scoring is simulated in the client."""

import csv
import io
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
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
            "classes", "enrollments", "assessments", "assessment_submissions", "student_progress", "profiles",
            "feedback_reports",
            "test_access_unlocks",
        )}
        self.rows["class_enrollments"] = self.rows["enrollments"]
        self.rows["profiles"] = [
            {"id": "teacher", "role": "teacher", "full_name": "Teacher", "email": "teacher@example.edu"},
            {"id": "student", "role": "student", "full_name": "Student One", "email": "student@example.edu"},
        ]
        self.auth = SimpleNamespace(get_user=self.get_user)
        self.token = None
        self.counter = 0
        self.unlocked = set()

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
            if name == "student_assessment_list":
                class_ids = {row["class_id"] for row in self.rows["enrollments"] if row["student_id"] == self.token}
                result = []
                for assessment in self.rows["assessments"]:
                    if not assessment.get("is_active") or assessment["class_id"] not in class_ids:
                        continue
                    config = assessment.get("config") or {}
                    protected = assessment["type"] == "test" and bool(config.get("access_code"))
                    unlocked = (assessment["id"], self.token) in self.unlocked
                    already_submitted = any(
                        row["assessment_id"] == assessment["id"]
                        and row["student_id"] == self.token
                        and row.get("status") == "submitted"
                        for row in self.rows["assessment_submissions"]
                    )
                    safe_config = {key: value for key, value in config.items() if key != "access_code"}
                    result.append({**deepcopy(assessment), "config": safe_config if not protected or unlocked else {},
                                   "requires_access_code": protected, "access_unlocked": protected and unlocked,
                                   "already_submitted": already_submitted})
                return SimpleNamespace(data=result)
            if name == "unlock_test_access":
                task = next((row for row in self.rows["assessments"]
                             if row["id"] == params["p_assessment_id"] and row.get("is_active")
                             and any(e["class_id"] == row["class_id"] and e["student_id"] == self.token
                                     for e in self.rows["enrollments"])), None)
                if task is None:
                    return SimpleNamespace(data="not_found")
                if any(row["assessment_id"] == task["id"] and row["student_id"] == self.token
                       and row.get("status") == "submitted"
                       for row in self.rows["assessment_submissions"]):
                    return SimpleNamespace(data={"status": "already_submitted"})
                code = (task.get("config") or {}).get("access_code")
                if task["type"] == "test" and code:
                    if code.strip().upper() != params["p_access_code"].strip().upper():
                        return SimpleNamespace(data="incorrect")
                    self.unlocked.add((task["id"], self.token))
                    token = f"launch-{len(self.rows['test_access_unlocks']) + 1}"
                    self.rows["test_access_unlocks"] = [
                        row for row in self.rows["test_access_unlocks"]
                        if not (row["assessment_id"] == task["id"] and row["student_id"] == self.token)
                    ]
                    self.rows["test_access_unlocks"].append({
                        "assessment_id": task["id"],
                        "student_id": self.token,
                        "session_id": "fake-session",
                        "active_launch_token": token,
                    })
                    return SimpleNamespace(data={"status": "unlocked", "launch_token": token})
                return SimpleNamespace(data="unlocked")
            if name == "reset_student_assessment_attempt":
                self.rows["assessment_submissions"] = [
                    row for row in self.rows["assessment_submissions"]
                    if not (row["assessment_id"] == params["p_assessment_id"]
                            and row["student_id"] == params["p_student_id"])
                ]
                self.rows["test_access_unlocks"] = [
                    row for row in self.rows["test_access_unlocks"]
                    if not (row["assessment_id"] == params["p_assessment_id"]
                            and row["student_id"] == params["p_student_id"])
                ]
                return SimpleNamespace(data={"status": "reset"})
            if name == "regenerate_student_unanswered_questions":
                self.rows["test_access_unlocks"] = [
                    row for row in self.rows["test_access_unlocks"]
                    if not (row["assessment_id"] == params["p_assessment_id"]
                            and row["student_id"] == params["p_student_id"])
                ]
                return SimpleNamespace(data={"status": "regenerated", "regen_nonce": 1})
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
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "classroom-test-key")
    monkeypatch.setattr(main, "SUPABASE_URL", "https://example.invalid")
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
    monkeypatch.setattr(main, "get_service_supabase", lambda: db)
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


def test_student_tasks_loads_classes_without_embedding(classroom, monkeypatch):
    classroom.create_parent()
    classroom.db.rows["enrollments"].append({"student_id": "student", "class_id": None})
    classroom.db.rows["assessment_submissions"].append({
        "assessment_id": classroom.parent["id"], "student_id": "student", "status": None,
    })
    classroom.db.rows["assessments"][0]["config"] = None
    classroom.db.rows["classes"][0]["tool_policy"] = {"allow_calc": False}
    original_select = FakeQuery.select
    projections = []

    def select_without_embedding(query, columns="*", **kwargs):
        if query.table_name in ("enrollments", "classes"):
            projections.append((query.table_name, columns))
            assert "classes(" not in columns
        return original_select(query, columns, **kwargs)

    monkeypatch.setattr(FakeQuery, "select", select_without_embedding)
    task = classroom.tasks()[0]
    assert ("enrollments", "class_id") in projections
    assert any(table == "classes" for table, _ in projections)
    assert task["class_name"] == "Statistics"
    assert task["default_notation"] == "ab"
    assert task["tool_policy"] == {"allow_calc": False}
    assert task["config"] == {}
    assert task["status"] == "not_started"

    classroom.db.rows["classes"].clear()
    assert classroom.tasks()[0]["class_name"] == "Class"
    classroom.db.rows["enrollments"].clear()
    assert classroom.tasks() == []


def test_student_tasks_preserves_auth_errors_and_reports_database_failure(classroom, monkeypatch, capsys):
    url = "/api/student/tasks/student"
    assert classroom.client.get(url).status_code == 401
    assert classroom.client.get("/api/student/tasks/other", headers=classroom.student).status_code == 403

    def fail(_table):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(classroom.db, "table", fail)
    response = classroom.client.get(url, headers=classroom.student)
    assert response.status_code == 500
    assert response.json()["detail"] == "database unavailable"
    captured = capsys.readouterr()
    assert "Error in get_student_tasks: database unavailable" in captured.out
    assert "RuntimeError: database unavailable" in captured.err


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


def test_test_access_code_hides_config_until_unlock(classroom):
    classroom.create_parent()
    assessment_id = classroom.parent["id"]
    response = classroom.client.put(
        f"/api/teacher/assessments/{assessment_id}", headers=classroom.teacher,
        json={"class_id": classroom.class_id, "title": "Protected test", "type": "test",
              "config": {"blocks": classroom.blocks, "access_code": "  Final1  "}},
    )
    assert response.status_code == 200
    assert response.json()["assessment"]["config"]["access_code"] == "Final1"
    task = classroom.tasks()[0]
    assert task["requires_access_code"] is True
    assert task["access_unlocked"] is False
    assert task["config"] == {}
    url = f"/api/student/tasks/{assessment_id}/unlock"
    assert classroom.client.post(url, json={"access_code": "final1"}).status_code == 401
    assert classroom.client.post(url, headers=classroom.student, json={"access_code": "bad"}).status_code == 403
    assert classroom.tasks()[0]["config"] == {}
    assert classroom.client.post(url, headers=classroom.student, json={
        "access_code": " final1 ", "student_id": "someone-else",
    }).status_code == 403
    unlocked = classroom.client.post(url, headers=classroom.student, json={"access_code": " final1 "}).json()
    assert unlocked["unlocked"] is True
    assert unlocked["launch_token"]
    task = classroom.tasks()[0]
    assert task["access_unlocked"] is True
    assert task["config"]["blocks"] == classroom.blocks
    assert "access_code" not in task["config"]


def test_submitted_test_lockout_reset_and_launch_token_invalidation(classroom):
    classroom.create_parent()
    assessment_id = classroom.parent["id"]
    classroom.client.put(
        f"/api/teacher/assessments/{assessment_id}", headers=classroom.teacher,
        json={"class_id": classroom.class_id, "title": "Pinned test", "type": "test",
              "config": {"blocks": classroom.blocks, "access_code": "FINAL"}},
    )
    unlock = f"/api/student/tasks/{assessment_id}/unlock"
    first = classroom.client.post(unlock, headers=classroom.student, json={"access_code": "final"})
    assert first.status_code == 200
    first_token = first.json()["launch_token"]
    second = classroom.client.post(unlock, headers=classroom.student, json={"access_code": "final"})
    assert second.status_code == 200
    assert second.json()["launch_token"] != first_token
    stale_headers = {**classroom.student, "X-Exam-Launch-Token": first_token}
    stale = classroom.client.get(
        f"/api/student/assessments/{assessment_id}/draft",
        headers=stale_headers,
    )
    assert stale.status_code == 409

    submitted = classroom.client.post(
        "/api/student/submissions",
        headers={**classroom.student, "X-Exam-Launch-Token": second.json()["launch_token"]},
        json={
            "assessment_id": assessment_id,
            "score": 90,
            "responses": [],
            "details": {"question_breakdown": [{
                "q_num": 1, "topic": "eda_mean_sd", "attempts_used": 1,
                "points_earned": 0.9, "max_points": 1, "missed_steps": [],
            }]},
        },
    )
    assert submitted.status_code == 200
    blocked = classroom.client.post(unlock, headers=classroom.student, json={"access_code": "final"})
    assert blocked.status_code == 403
    reset = classroom.client.post(
        f"/api/teacher/assessments/{assessment_id}/students/student/reset",
        headers=classroom.teacher,
    )
    assert reset.status_code == 200
    allowed = classroom.client.post(unlock, headers=classroom.student, json={"access_code": "final"})
    assert allowed.status_code == 200


def test_test_answer_keys_stripped_and_unanswered_regeneration(classroom):
    classroom.create_parent()
    assessment_id = classroom.parent["id"]
    problem = {
        "prompt": "Solve",
        "expected_answers": ["42"],
        "solution": "42",
        "exemplar": "answer",
        "tolerance": 0.1,
        "steps": [{"prompt": "Step", "expected_answers": ["42"], "solution": "42"}],
    }
    safe = main.sanitize_problem_for_student_test(problem)
    assert "expected_answers" not in safe
    assert "solution" not in safe
    assert "exemplar" not in safe
    assert "tolerance" not in safe
    assert "expected_answers" not in safe["steps"][0]

    regen = classroom.client.post(
        f"/api/teacher/assessments/{assessment_id}/students/student/regenerate-unanswered",
        headers=classroom.teacher,
    )
    assert regen.status_code == 200
    assert regen.json()["status"] in ("regenerated", "reset")
    assert "regen_nonce" in regen.json()


def test_unprotected_test_unlock(classroom):
    classroom.create_parent()
    task = classroom.tasks()[0]
    assert task["requires_access_code"] is False
    response = classroom.client.post(
        f"/api/student/tasks/{task['assessment_id']}/unlock",
        headers=classroom.student, json={"access_code": ""},
    )
    assert response.json() == {"unlocked": True}


def test_item_analysis_aggregates_and_sorts_question_breakdown(classroom):
    classroom.create_parent()
    assessment_id = classroom.parent["id"]
    classroom.db.rows["assessment_submissions"].extend([
        {
            "assessment_id": assessment_id,
            "details": {"question_breakdown": [
                {"topic": "zeta", "title": "Zeta", "points_earned": 1, "max_points": 2,
                 "steps_first_try": 1, "total_steps": 4,
                 "missed_steps": [{"step_index": 2, "step_label": "Compute"}]},
                {"topic": "alpha", "title": "Alpha", "points_earned": 1, "max_points": 4,
                 "steps_first_try": 1, "total_steps": 2,
                 "missed_steps": [{"step_index": 1, "step_label": "Setup"}]},
                {"topic": "unknown", "title": "Unknown", "max_points": 0},
            ]},
        },
        {
            "assessment_id": assessment_id,
            "details": {"question_breakdown": [
                {"topic": "zeta", "points_earned": 2, "max_points": 2,
                 "steps_first_try": 2, "total_steps": 2,
                 "missed_steps": [{"step_index": 2, "step_label": "Compute"}]},
                {"topic": "alpha", "points_earned": 3, "max_points": 4,
                 "steps_first_try": 3, "total_steps": 4,
                 "missed_steps": [{"step_index": 2, "step_label": "Interpret"}]},
                None,
            ]},
        },
        {"assessment_id": assessment_id, "details": {"question_breakdown": "invalid"}},
        {"assessment_id": "unrelated", "details": {"question_breakdown": [
            {"topic": "alpha", "points_earned": 0, "max_points": 1},
        ]}},
    ])
    result = classroom.request(
        "GET", f"/api/teacher/classes/{classroom.class_id}/item-analysis", headers=classroom.teacher
    )
    assert result["topics"] == [
        {"topic": "alpha", "title": "Alpha", "total_attempts": 2,
         "avg_score_pct": 50.0, "first_try_rate": 0.6667},
        {"topic": "zeta", "title": "Zeta", "total_attempts": 2,
         "avg_score_pct": 75.0, "first_try_rate": 0.5},
        {"topic": "unknown", "title": "Unknown", "total_attempts": 1,
         "avg_score_pct": None, "first_try_rate": None},
    ]
    assert [(step["step_topic"], step["step_label"], step["miss_count"])
            for step in result["most_missed_steps"]] == [
        ("step__zeta__2", "Compute", 2),
        ("step__alpha__2", "Interpret", 1),
        ("step__alpha__1", "Setup", 1),
    ]


@pytest.mark.parametrize(
    ("assessment_type", "config", "status"),
    [
        ("test", {"allow_hints": True}, 403),
        ("assignment", {"allow_hints": False}, 403),
        ("assignment", {"disable_coach": True}, 403),
        ("assignment", {"allow_hints": True}, 200),
        ("homework", {}, 200),
    ],
)
def test_coach_assessment_lockout(classroom, monkeypatch, assessment_type, config, status):
    classroom.create_parent()
    assessment = classroom.db.new_row("assessments", {
        "class_id": classroom.class_id, "type": assessment_type, "config": config, "is_active": True,
    })
    classroom.db.rows["assessments"].append(assessment)
    generate = AsyncMock(return_value="Which formula applies?")
    monkeypatch.setattr(main, "_generate_socratic_reply", generate)
    response = classroom.client.post("/api/coach/ask", headers=classroom.student, json={
        "message": "Help", "problem": {"steps": [{"label": "Find the statistic"}]},
        "current_step": 0, "step_index": 0, "assessment_id": assessment["id"],
    })
    assert response.status_code == status
    if status == 403:
        assert response.json()["detail"] == "QeDe Ram hints are disabled during tests and unassisted assessments."
        generate.assert_not_awaited()
    else:
        assert response.json()["reply"] == "Which formula applies?"
        generate.assert_awaited_once()


def test_coach_unknown_assessment_does_not_bypass_lockout(classroom):
    response = classroom.client.post("/api/coach/ask", headers=classroom.student, json={
        "message": "Help", "problem": {}, "current_step": 0, "assessment_id": "missing",
    })
    assert response.status_code == 404


def test_blueprint_and_coach_ui_integration(classroom):
    script = classroom.client.get("/static/app.js").text
    grapher = classroom.client.get("/static/stats_grapher.js").text
    assert "guidanceMode === 'independent'" in script
    assert "stepState.attemptsUsed > 0 && !stepState.earnedCredit" in script
    assert "activeTaskState.allowHints === false" in script
    assert "box.insertBefore(blueprint, box.querySelector('.stage-input-row'))" in script
    assert "frq-guidance-checklist" in script
    assert "mode === 'error_blueprint' && currentFrqAttemptCount > 0" in script
    assert "window.renderSamplingCurveOverlay(overlay" in script
    assert "statisticResolved ? Number(" in script
    assert "assessment_id: activeTaskState.taskId" in script
    assert "step_index: step" in script
    assert "window.renderSamplingCurveOverlay = function renderSamplingCurveOverlay" in grapher
    assert "confidence capture region" in grapher
    assert "Numeric values are not shown" in grapher


def test_final_answer_confirmation_and_venn_input_types(classroom):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the JavaScript confirmation")
    script = r"""
const assert = require('assert');
const source = require('fs').readFileSync(0, 'utf8');
class Element {
    constructor(tag) {
        this.tag = tag; this.children = []; this.listeners = {}; this.style = {};
        this.disabled = false; this.hidden = false; this.isConnected = true;
    }
    setAttribute() {}
    append(...children) { children.forEach(child => { child.parent = this; this.children.push(child); }); }
    appendChild(child) { this.append(child); }
    addEventListener(name, callback) { this.listeners[name] = callback; }
    showModal() { this.open = true; }
    close() { this.open = false; }
    remove() { this.isConnected = false; this.parent.children = this.parent.children.filter(child => child !== this); }
    focus() { document.focused = this; }
    click() { this.listeners.click?.(); }
}
const document = {
    body: new Element('body'),
    createElement: tag => new Element(tag),
    getElementById: id => document.body.children.find(child => child.id === id) || null
};
const modalStart = source.indexOf('function confirmFinalAnswer(');
const modalEnd = source.indexOf('let currentProblem =', modalStart);
const problem = {};
const { register, request } = new Function('document', 'currentProblem',
    source.slice(modalStart, modalEnd) +
    '; return {register: registerFinalAnswerButton, request: requestFinalAnswer};'
)(document, problem);
const submit = new Element('button');
const input = new Element('input');
let attempts = 0;
register(submit, () => { attempts++; });
submit.click();
let dialog = document.getElementById('final-answer-dialog');
let [yes, no] = dialog.children[1].children;
assert.equal(document.focused, yes);
no.click();
assert.equal(attempts, 0);
assert.equal(document.focused, submit);
request(submit, input);
dialog = document.getElementById('final-answer-dialog');
dialog.listeners.cancel({ preventDefault() {} });
assert.equal(attempts, 0);
assert.equal(document.focused, input);
request(submit, input);
dialog = document.getElementById('final-answer-dialog');
dialog.listeners.keydown({ key: 'Enter', code: 'Enter', preventDefault() {} });
assert.equal(attempts, 1);
assert.equal(document.getElementById('final-answer-dialog'), null);
submit.click();
dialog = document.getElementById('final-answer-dialog');
dialog.children[1].children[0].click();
assert.equal(attempts, 2);

const start = source.indexOf('function isSelectDefinition(');
const end = source.indexOf('function getStageControlId(', start);
const isSelect = new Function(source.slice(start, end) + '; return isSelectDefinition;')();
assert.equal(isSelect({type: 'select', input_type: 'select', venn_region: 'p_both'}), false);
assert.equal(isSelect({type: 'select'}), true);
"""
    result = subprocess.run(
        [node, "-e", script], input=classroom.client.get("/static/app.js").text,
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_sampling_overlay_shades_regions_without_numeric_labels(classroom):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the JavaScript overlay")
    script = r"""
const assert = require('assert');
const fs = require('fs');
class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.attributes = {}; this.textContent = ''; this.listeners = {}; }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    appendChild(child) { child.parent = this; this.children.push(child); return child; }
    append(...children) { children.forEach(child => this.appendChild(child)); }
    replaceChildren() { this.children = []; this.textContent = ''; }
    addEventListener(name, callback) { this.listeners[name] = callback; }
    querySelector(selector) { return this.children.find(child => '.' + child.className === selector) || null; }
    insertBefore(child, reference) {
        child.parent = this;
        this.children.splice(this.children.indexOf(reference), 0, child);
    }
    remove() { this.parent.children.splice(this.parent.children.indexOf(this), 1); }
}
global.window = { dockManager: { register() {} } };
global.document = {
    addEventListener() {},
    createElement: tag => new Element(tag),
    createElementNS: (_, tag) => new Element(tag)
};
const sources = JSON.parse(fs.readFileSync(0, 'utf8'));
eval(sources.grapher);
const container = new Element('div');
const draw = opts => {
    window.renderSamplingCurveOverlay(container, opts);
    const svg = container.children[0];
    assert.equal(svg.tag, 'svg');
    assert(svg.children.filter(child => child.tag === 'path')
        .every(child => !/NaN|Infinity/.test(child.attributes.d)));
    assert(svg.children.filter(child => child.tag === 'text')
        .every(child => !/\d/.test(child.textContent)));
    return svg;
};
let svg = draw({ distribution: 'normal', region: 'rejection', tail: 'two', alpha: 0.05, statistic: null });
assert.equal(svg.children.filter(child => child.tag === 'path').length, 3);
assert.equal(svg.children.filter(child => child.tag === 'text').length, 0);
assert(container.children[1].textContent.includes('after its step is resolved'));
svg = draw({ distribution: 't', region: 'capture', alpha: 0.05, df: 8 });
assert.equal(svg.children.filter(child => child.tag === 'path').length, 2);
assert.deepEqual(svg.children.filter(child => child.tag === 'text').map(child => child.textContent), ['−t*', '+t*']);
svg = draw({ distribution: 'chi2', region: 'rejection', tail: 'right', alpha: 0.05, df: 3, statistic: 2.4 });
assert.equal(svg.children.filter(child => child.tag === 'path').length, 2);
assert.deepEqual(svg.children.filter(child => child.tag === 'text').map(child => child.textContent), ['χ²']);
window.renderSamplingCurveOverlay(container, { distribution: 't', region: 'capture', alpha: 0.05, df: 0 });
assert(container.textContent.includes('unavailable'));

const box = new Element('div');
const input = new Element('div');
input.className = 'stage-input-row';
box.appendChild(input);
document.getElementById = () => box;
const overlayCalls = [];
window.renderSamplingCurveOverlay = (_, options) => overlayCalls.push(options);
const problem = {
    type: 'prop_z', metadata: { confidence: 95 },
    steps: [{ label: 'Critical Value z*:' }]
};
const attempts = [{ attemptsUsed: 0, resolved: false, earnedCredit: false }];
const task = {
    active: true, taskType: 'assignment', allowHints: true, currentIndex: 1,
    questionQueue: [{ topic: 'ci_prop_z', guidance_mode: 'walkthrough', qInBlock: 0, blockIndex: 0 }],
    blockStates: [{ consecutiveStepMisses: {} }]
};
const modeBegin = sources.app.indexOf('function getActiveGuidanceMode()');
const modeEnd = sources.app.indexOf('function updateGuidanceControls()', modeBegin);
const storage = { value: null, getItem() { return this.value; } };
const getMode = new Function('activeTaskState', 'localStorage', 'GUIDED_BLUEPRINTS_KEY',
    sources.app.slice(modeBegin, modeEnd) + '; return getActiveGuidanceMode;')(
    task, storage, 'guidance'
);
const begin = sources.app.indexOf('function updateStageBlueprint(');
const end = sources.app.indexOf('function bindOptionalStepButtons()', begin);
assert(begin >= 0 && end > begin);
const update = new Function('currentProblem', 'currentStepAttemptStates', 'activeTaskState',
    'targetedStepTopic', 'getActiveGuidanceMode', sources.app.slice(begin, end) + '; return updateStageBlueprint;')(
    problem, attempts, task, () => null, getMode
);
update(0, 'ci_prop_z');
assert.equal(box.children[0].className, 'step-blueprint');
assert.equal(box.children[1], input);
assert.equal(overlayCalls[0].region, 'capture');
const badges = box.children[0].querySelector('.step-blueprint-badges');
assert(badges.children.some(badge => badge.textContent === 'SE'));
badges.children[0].listeners.click();
assert(box.children[0].querySelector('.step-blueprint-detail').textContent.includes('Standard error'));
task.questionQueue[0].guidance_mode = 'error_blueprint';
update(0, 'ci_prop_z');
assert.equal(box.children.length, 1);
attempts[0].attemptsUsed = 1;
update(0, 'ci_prop_z');
assert.equal(box.children[0].className, 'step-blueprint');
task.allowHints = false;
update(0, 'ci_prop_z');
assert.equal(box.children.length, 1);
task.allowHints = true;
attempts[0].attemptsUsed = 1;
attempts[0].resolved = true;
update(0, 'ci_prop_z');
assert.equal(box.children[0].className, 'step-blueprint');
task.taskType = 'test';
update(0, 'ci_prop_z');
assert.equal(box.children.length, 1);
task.taskType = 'assignment';
task.allowHints = true;
task.questionQueue[0].guidance_mode = 'fading';
assert.equal(getMode(), 'walkthrough');
task.questionQueue[0].qInBlock = 1;
assert.equal(getMode(), 'independent');
update(0, 'ci_prop_z');
assert.equal(box.children.length, 1);
task.questionQueue[0].guidance_mode = 'walkthrough';
task.questionQueue[0].topic = 'ht_prop_z';
problem.type = 'ht_prop_z';
problem.metadata = { alpha: 0.05, alternative: '>', stat: 1.8 };
problem.steps[0].label = 'Test Statistic:';
attempts[0].resolved = false;
update(0, 'ht_prop_z');
assert.equal(overlayCalls[overlayCalls.length - 1].statistic, null);
attempts[0].resolved = true;
update(0, 'ht_prop_z');
assert.equal(overlayCalls[overlayCalls.length - 1].statistic, 1.8);
task.active = false;
assert.equal(getMode(), 'error_blueprint');
storage.value = 'off';
assert.equal(getMode(), 'independent');
"""
    result = subprocess.run(
        [node, "-e", script], input=json.dumps({
            "grapher": classroom.client.get("/static/stats_grapher.js").text,
            "app": classroom.client.get("/static/app.js").text,
        }),
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_stats_plot_hover_details(classroom):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise plot hover behavior")
    script = r"""
const assert = require('assert');
const fs = require('fs');
class Element {
    constructor(tag) {
        this.tag = tag; this.children = []; this.attributes = {}; this.style = {};
        this.offsetWidth = 100; this.offsetHeight = 40; this.textContent = '';
        const classes = new Set();
        this.classList = { add: value => classes.add(value), remove: value => classes.delete(value),
            contains: value => classes.has(value) };
    }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    appendChild(child) { this.children.push(child); return child; }
    replaceChildren(...children) { this.children = children; }
}
const plot = new Element('svg');
plot.getScreenCTM = () => ({ inverse: () => ({}) });
plot.createSVGPoint = () => ({ x: 0, y: 0, matrixTransform() { return this; } });
const fields = {
    'stats-plot': plot, 'stats-var-x-1var': { value: 'Measurements' },
    'stats-var-x-2var': { value: 'Hours' }, 'stats-var-y-2var': { value: 'Score' }
};
global.window = { dockManager: { register() {} }, innerWidth: 800, innerHeight: 600 };
global.document = {
    getElementById: id => fields[id], addEventListener() {},
    createElement: tag => new Element(tag), createElementNS: (_, tag) => new Element(tag)
};
const anchor = "    document.addEventListener('DOMContentLoaded', () => {";
const source = fs.readFileSync(0, 'utf8');
assert(source.includes(anchor));
eval(source.replace(anchor, `
    window.plotTest = {
        state, summary, drawOne, drawTwo, drawCategoricalBars, drawSegmentedBars,
        drawCategoricalMosaic, drawCategoricalPie, handlePlotHover, hidePlotTooltip,
        targets: () => hitTargets,
        reset: () => { hidePlotTooltip(); hitTargets = []; plot.replaceChildren(); },
        tooltip: value => { plotTooltip = value; }
    };
${anchor}`));
const t = window.plotTest, tip = new Element('div');
t.tooltip(tip);
const find = text => t.targets().find(target => target.lines.some(line => line.includes(text)));
const hover = (x, y) => t.handlePlotHover({ clientX: x, clientY: y });
const text = () => tip.children.map(child => child.textContent).join('\n');

t.state.plot.one = 'histogram';
t.drawOne(t.summary([1, 2, 2, 4]));
assert(find('Frequency f: 3').lines.includes('Relative frequency: 75%'));
assert(find('Frequency f: 1').lines[0].endsWith(']'));
t.reset();
t.state.plot.one = 'dotplot';
t.drawOne(t.summary([1, 2, 2, 4]));
assert(find('Measurements: 2').lines.includes('Stack frequency: 2'));
t.reset();
t.state.plot.one = 'boxplot';
t.drawOne(t.summary([1, 2, 3, 4, 5, 100]));
const outlier = find('Outlier: yes');
hover(outlier.x, outlier.y);
assert(text().includes('Upper fence (1.5 × IQR): 9.5'));
assert(outlier.node.classList.contains('stats-plot-hovered'));
t.hidePlotTooltip();
assert.equal(tip.style.display, 'none');
assert(!outlier.node.classList.contains('stats-plot-hovered'));
t.reset();
t.state.plot.two = 'scatterplot';
t.drawTwo([[1, 2], [2, 4], [3, 7]], { intercept: 0.5, slope: 2 });
const point = find('Hours: 2');
hover(point.x, point.y);
assert(text().includes('Score: 4'));
assert(text().includes('Predicted ŷ: 4.5'));
assert(text().includes('Residual e = y − ŷ: -0.5'));
t.reset();
t.state.plot.two = 'residual';
t.drawTwo([[1, 2], [2, 4], [3, 7]], { intercept: 0.5, slope: 2 });
assert(find('Hours: 2').lines.includes('Residual e = y − ŷ: -0.5'));
t.reset();
t.state.plot.two = 'residual-dotplot';
t.drawTwo([[1, 2], [2, 4], [3, 7]], { intercept: 0.5, slope: 2 });
assert(find('Residual e = y − ŷ: -0.5').lines.includes('Stack frequency: 2'));
const categories = { oneVariable: false, labels: ['Yes', 'No'], groupNames: ['A', 'B'],
    counts: [[4, 2], [1, 3]], groupTotals: [5, 5], total: 10 };
for (const draw of [t.drawCategoricalBars, t.drawSegmentedBars, t.drawCategoricalMosaic]) {
    t.reset(); draw(categories);
    const target = find('Group: A');
    hover(target.x + target.w / 2, target.y + target.h / 2);
    assert(text().includes('Conditional (% of group): 80%'));
    assert(text().includes('Overall: 40%'));
}
t.reset();
t.state.categories.barMode = 'percent';
t.drawCategoricalBars(categories);
assert(find('Group: A').lines.includes('Conditional (% of group): 80%'));
t.reset();
t.drawCategoricalPie(categories);
hover(200, 175);
assert(text().includes('Category: Yes'));
assert(text().includes('Count n: 6'));
hover(160, 175);
assert(text().includes('Category: No'));
assert(text().includes('Overall: 40%'));
t.reset();
const oneCategory = { oneVariable: true, labels: ['Only', 'Empty'], counts: [5, 0],
    groupNames: [], groupTotals: [], total: 5 };
t.drawCategoricalPie(oneCategory);
hover(200, 175);
assert(text().includes('Group: All observations'));
assert(text().includes('Count n: 5'));
assert(text().includes('Overall: 100%'));
"""
    result = subprocess.run(
        [node, "-e", script], input=classroom.client.get("/static/stats_grapher.js").text,
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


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
    assert "getActiveGuidanceMode() !== 'independent'" in guard
    mode = script.split("function getActiveGuidanceMode() {", 1)[1].split("\n}", 1)[0]
    assert "activeTaskState.taskType === 'test'" in mode
    assert "activeTaskState.allowHints === false" in mode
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
    classroom.request("POST", f"/api/teacher/assessments/{classroom.parent['id']}/students/student/reset",
                      headers=classroom.teacher)
    breakdown = deepcopy(classroom.breakdown)
    breakdown[3]["points_earned"] = 0.75
    classroom.submit(classroom.parent["id"], 90, breakdown)
    correction = classroom.create_correction("partial_recovery", "Recovery")
    config = deepcopy(correction["config"])
    config["blocks"][0]["guidance_mode"] = "walkthrough"
    config["blocks"][3]["guidance_mode"] = "independent"
    classroom.request("PUT", f"/api/teacher/assessments/{correction['id']}", headers=classroom.teacher, json={
        "class_id": classroom.class_id, "title": "Recovery", "type": "test_correction",
        "parent_assessment_id": classroom.parent["id"], "config": config,
    })
    task = next(item for item in classroom.tasks() if item["assessment_id"] == correction["id"])
    assert [(item["topic"], item["source_q"]) for item in task["missed_questions"]] == [
        ("step__ci_prop_z__1", 1), ("frq_ht_prop_1samp", 4),
    ]
    assert [item["guidance_mode"] for item in task["missed_questions"]] == ["walkthrough", "independent"]


def test_corrections_load_reviewed_feedback_in_memory(classroom):
    classroom.complete_parent()
    correction = classroom.create_correction("separate", "Corrections")
    classroom.db.table("feedback_reports").insert([
        {
            "user_id": "student", "class_id": classroom.class_id, "teacher_id": "teacher",
            "status": "reviewed", "updated_at": "2026-01-01",
            "context": {
                "assessment_id": classroom.parent["id"], "question_index": 1,
                "frq_review": {"topic": "ci_prop_z", "score_override": 2,
                               "reviewed_at": "2026-01-01"},
            },
        },
        {
            "user_id": "student", "class_id": classroom.class_id, "teacher_id": "teacher",
            "status": "pending_teacher", "updated_at": "2026-01-02",
            "context": {
                "assessment_id": classroom.parent["id"], "question_index": 1,
                "frq_review": {"topic": "ci_prop_z", "score_override": 4,
                               "reviewed_at": "2026-01-02"},
            },
        },
    ]).execute()

    task = next(item for item in classroom.tasks() if item["assessment_id"] == correction["id"])
    parent = next(row for row in classroom.db.rows["assessment_submissions"]
                  if row["assessment_id"] == classroom.parent["id"])
    question = parent["details"]["question_breakdown"][0]
    assert question["teacher_override_score"] == 0.5
    assert question["teacher_override_full_credit"] is False
    assert [item["source_q"] for item in task["missed_questions"]] == [1]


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
    classroom.request("POST", f"/api/teacher/assessments/{classroom.parent['id']}/students/student/reset",
                      headers=classroom.teacher)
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
