"""Regression tests for non-destructive course/class archiving and unarchiving."""

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import main


class _TableQuery:
    def __init__(self, db, name):
        self.db = db
        self.name = name
        self._op = "select"
        self._payload = None
        self._filters = []
        self._in_filters = []
        self._order = None

    def select(self, *_a, **_kw):
        self._op = "select"
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def upsert(self, payload, **_kw):
        self._op = "upsert"
        self._payload = dict(payload)
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def in_(self, col, vals):
        self._in_filters.append((col, set(vals)))
        return self

    def order(self, col, desc=False):
        self._order = (col, desc)
        return self

    def _matches(self, row):
        for col, val in self._filters:
            if row.get(col) != val:
                return False
        for col, vals in self._in_filters:
            if row.get(col) not in vals:
                return False
        return True

    def execute(self):
        rows = self.db.tables.setdefault(self.name, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._order:
                col, desc = self._order
                matched.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
            return SimpleNamespace(data=matched)
        if self._op == "update":
            if self.name == "classes" and self.db.simulate_missing_archive_column:
                if "is_archived" in self._payload or "archived_at" in self._payload:
                    raise RuntimeError('column "is_archived" of relation "classes" does not exist (42703)')
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        if self._op == "upsert":
            rows.append(dict(self._payload))
            return SimpleNamespace(data=[dict(self._payload)])
        return SimpleNamespace(data=[])


class _FakeArchiveDB:
    def __init__(self, simulate_missing_archive_column=False):
        self.simulate_missing_archive_column = simulate_missing_archive_column
        self.tables = {
            "classes": [
                {
                    "id": "cls-active",
                    "teacher_id": "teacher-1",
                    "name": "AP Stats Period 1",
                    "join_code": "ACTIVE1",
                    "default_notation": "ab",
                    "tool_policy": {},
                    "created_at": "2026-09-01T00:00:00Z",
                    **({} if simulate_missing_archive_column else {"is_archived": False, "archived_at": None}),
                },
                {
                    "id": "cls-old",
                    "teacher_id": "teacher-1",
                    "name": "AP Stats Fall 2025",
                    "join_code": "OLD2025",
                    "default_notation": "ab",
                    "tool_policy": {},
                    "created_at": "2025-09-01T00:00:00Z",
                    **({} if simulate_missing_archive_column else {"is_archived": False, "archived_at": None}),
                },
            ],
            "enrollments": [
                {"class_id": "cls-active", "student_id": "stu-1"},
                {"class_id": "cls-old", "student_id": "stu-1"},
            ],
            "assessments": [
                {
                    "id": "a-active", "class_id": "cls-active", "title": "Active HW",
                    "type": "assignment", "is_active": True, "due_date": None, "config": {},
                    "created_at": "2026-10-01T00:00:00Z",
                },
                {
                    "id": "a-old", "class_id": "cls-old", "title": "Old Semester HW",
                    "type": "assignment", "is_active": True, "due_date": None, "config": {},
                    "created_at": "2025-10-01T00:00:00Z",
                },
            ],
            "assessment_submissions": [],
            "assessment_drafts": [],
        }

    def table(self, name):
        return _TableQuery(self, name)

    def rpc(self, name, _params):
        if name == "student_assessment_list":
            return SimpleNamespace(
                execute=lambda: SimpleNamespace(
                    data=[
                        {
                            **a,
                            "requires_access_code": False,
                            "access_unlocked": True,
                        }
                        for a in self.tables["assessments"]
                    ]
                )
            )
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=None))


def _run_archive_restore_flow(monkeypatch, simulate_missing_archive_column: bool):
    db = _FakeArchiveDB(simulate_missing_archive_column=simulate_missing_archive_column)
    monkeypatch.setattr(main, "verify_teacher_access", lambda _auth: {"user": SimpleNamespace(id="teacher-1")})
    monkeypatch.setattr(main, "verify_student_session", lambda _auth: (db, SimpleNamespace(id="stu-1")))
    monkeypatch.setattr(main, "get_scoped_supabase", lambda _auth: db)
    monkeypatch.setattr(main, "verify_teacher_class_access", lambda *_args: None)

    client = TestClient(main.app)

    # 1. Archive cls-old
    arch_res = client.patch("/api/teacher/classes/cls-old/archive", headers={"Authorization": "Bearer t"})
    assert arch_res.status_code == 200, arch_res.text
    arch_body = arch_res.json()
    assert arch_body["status"] == "archived"
    assert arch_body["is_archived"] is True
    assert arch_body["archived_at"] is not None

    # 2. Default class list excludes archived; include_archived=true returns both with is_archived flags
    active_list = client.get("/api/teacher/classes/teacher-1", headers={"Authorization": "Bearer t"}).json()
    assert [c["id"] for c in active_list] == ["cls-active"]

    all_list = client.get("/api/teacher/classes/teacher-1?include_archived=true", headers={"Authorization": "Bearer t"}).json()
    by_id = {c["id"]: c for c in all_list}
    assert set(by_id.keys()) == {"cls-active", "cls-old"}
    assert by_id["cls-active"]["is_archived"] is False
    assert by_id["cls-old"]["is_archived"] is True

    # 3. Updating settings on an archived course preserves archive status even in fallback mode
    settings_res = client.patch(
        "/api/teacher/classes/cls-old/settings",
        headers={"Authorization": "Bearer t"},
        json={"tool_policy": {"allow_calc": False}},
    )
    assert settings_res.status_code == 200, settings_res.text
    assert settings_res.json()["is_archived"] is True

    # 4. Students cannot join an archived course
    join_blocked = client.post(
        "/api/classes/join",
        headers={"Authorization": "Bearer s"},
        json={"student_id": "stu-2", "join_code": "OLD2025"},
    )
    assert join_blocked.status_code == 400
    assert "archived" in join_blocked.json()["detail"].lower()

    # 5. Teacher preview tasks & Student active tasks exclude archived course
    t_tasks = client.get("/api/teacher/classes/teacher-1/tasks", headers={"Authorization": "Bearer t"}).json()
    assert [c["id"] for c in t_tasks["classes"]] == ["cls-active"]
    assert [t["assessment_id"] for t in t_tasks["tasks"]] == ["a-active"]

    s_tasks = client.get("/api/student/tasks/stu-1", headers={"Authorization": "Bearer s"}).json()
    assert [t["assessment_id"] for t in s_tasks] == ["a-active"]

    # 6. Unarchive (restore) cls-old -> reappears in active classes, tasks, and allows joining
    rest_res = client.patch("/api/teacher/classes/cls-old/restore", headers={"Authorization": "Bearer t"})
    assert rest_res.status_code == 200, rest_res.text
    assert rest_res.json()["status"] == "restored"
    assert rest_res.json()["is_archived"] is False

    active_after = client.get("/api/teacher/classes/teacher-1", headers={"Authorization": "Bearer t"}).json()
    assert {c["id"] for c in active_after} == {"cls-active", "cls-old"}

    s_tasks_after = client.get("/api/student/tasks/stu-1", headers={"Authorization": "Bearer s"}).json()
    assert {t["assessment_id"] for t in s_tasks_after} == {"a-active", "a-old"}

    join_ok = client.post(
        "/api/classes/join",
        headers={"Authorization": "Bearer s"},
        json={"student_id": "stu-2", "join_code": "OLD2025"},
    )
    assert join_ok.status_code == 200


def test_class_archive_and_restore_with_column(monkeypatch):
    _run_archive_restore_flow(monkeypatch, simulate_missing_archive_column=False)


def test_class_archive_and_restore_fallback_without_migration(monkeypatch):
    _run_archive_restore_flow(monkeypatch, simulate_missing_archive_column=True)


def test_teacher_ui_replaces_delete_with_archive_and_unarchive():
    teacher_html = Path("app/templates/teacher.html").read_text(encoding="utf-8")
    teacher_js = Path("app/static/teacher.js").read_text(encoding="utf-8")
    assert "deleteActiveClass" not in teacher_html
    assert "Delete Class Section" not in teacher_html
    assert "filter-active-classes-btn" in teacher_html
    assert "filter-archived-classes-btn" in teacher_html
    assert "archived-class-banner" in teacher_html
    assert "archived-classes-list" in teacher_html
    assert "toggleArchiveActiveClass()" in teacher_html
    assert "/api/teacher/classes/${encodeURIComponent(targetClass.id)}/archive" in teacher_js
    assert "/api/teacher/classes/${encodeURIComponent(targetClass.id)}/restore" in teacher_js
    assert "?include_archived=true" in teacher_js
