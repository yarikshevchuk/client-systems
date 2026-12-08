"""Крайні випадки, виправлені вади й доповнення до основних сценаріїв (test_api.py)."""
import io
import zipfile

import db
from test_api import course_id, get, login, material_id


def lab_in(client, teacher, title="Edge lab", deadline="2030-01-01T12:00", points=10):
    cid = course_id(client, teacher, "Чисельні методи")
    topic = client.post(f"/api/courses/{cid}/topics", headers=teacher, json={"title": "Edge topic"}).json()
    lab = client.post(f"/api/topics/{topic['id']}/materials", headers=teacher, json={
        "title": title, "kind": "lab", "content": "Task", "deadline": deadline, "max_points": points}).json()
    return cid, topic, lab


# --- Авторизація ---------------------------------------------------------------------------

def test_auth_edge_cases(client):
    assert client.get("/api/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer "}).status_code == 401
    assert client.post("/api/login", json={"email": "  ANDRII@vns.demo ", "password": "demo"}).status_code == 200
    assert client.post("/api/login", json={"email": "nobody@vns.demo", "password": "demo"}).status_code == 401
    assert client.post("/api/register", json={"name": "A", "email": "a@b.c", "password": "1234"}).status_code == 422
    assert client.post("/api/register", json={"name": "Ok Name", "email": "a@b.c", "password": "123"}).status_code == 422
    assert client.post("/api/register", json={"name": "Ok Name", "email": "a@b.c", "password": "1234", "role": "admin"}).status_code == 422
    teacher = client.post("/api/register", json={"name": "New Teacher", "email": "nt@b.c", "password": "1234", "role": "teacher", "grp": "КН-21"})
    assert teacher.status_code == 403
    assert client.post("/api/login", json={"email": "nt@b.c", "password": "1234"}).status_code == 401


def test_old_token_dies_after_password_change(client):
    new = client.post("/api/register", json={"name": "Token User", "email": "tok@b.c", "password": "1234", "grp": "КН-21"}).json()
    old = {"Authorization": "Bearer " + new["token"]}
    changed = client.put("/api/me/password", headers=old, json={"old": "1234", "new": "5678"})
    assert changed.status_code == 200
    assert client.get("/api/me", headers=old).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer " + changed.json()["token"]}).status_code == 200
    admin = login(client, "admin@vns.demo")
    student = login(client, "andrii@vns.demo")
    andrii = next(u for u in get(client, admin, "/api/admin/users") if u["email"] == "andrii@vns.demo")
    client.post(f"/api/admin/users/{andrii['id']}/password", headers=admin)
    assert client.get("/api/me", headers=student).status_code == 401


def test_whitespace_only_name_is_rejected(client):
    response = client.post("/api/register", json={"name": "   ", "email": "spaces@b.c", "password": "1234", "role": "student", "grp": "КН-21"})
    assert response.status_code == 422
    ok = client.post("/api/register", json={"name": "  Іра  ", "email": "ira@b.c", "password": " pass ", "role": "student", "grp": " КН-21 "})
    assert ok.json()["user"]["name"] == "Іра"
    assert client.post("/api/login", json={"email": "ira@b.c", "password": " pass "}).status_code == 200
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, teacher, "Чисельні методи")
    assert client.post("/api/courses", headers=teacher, json={"title": "   ", "grp": "КН-21"}).status_code == 422
    assert client.post(f"/api/courses/{cid}/topics", headers=teacher, json={"title": "  "}).status_code == 422
    assert client.post(f"/api/courses/{cid}/announcements", headers=teacher, json={"title": " ", "body": "x"}).status_code == 422
    assert client.post("/api/spaces", headers=teacher, json={"title": "     "}).status_code == 422
    assert client.post("/api/flashcards", headers=teacher, json={"front": " ", "back": "x"}).status_code == 422


def test_deleted_user_token_is_rejected(client):
    new = client.post("/api/register", json={"name": "Temp User", "email": "temp@b.c", "password": "1234", "role": "student", "grp": "КН-21"}).json()
    headers = {"Authorization": "Bearer " + new["token"]}
    assert client.get("/api/me", headers=headers).status_code == 200
    db.execute("delete from users where email = %s", ("temp@b.c",))
    assert client.get("/api/me", headers=headers).status_code == 401


# --- Курси, теми, матеріали -----------------------------------------------------------------

def test_missing_and_foreign_objects(client):
    teacher = login(client, "olena@vns.demo")
    other = login(client, "taras@vns.demo")
    for path in ("/api/courses/999999", "/api/materials/999999", "/api/spaces/999999"):
        assert client.get(path, headers=teacher).status_code == 404
    assert client.put("/api/topics/999999", headers=teacher, json={"title": "x"}).status_code == 404
    assert client.post("/api/topics/999999/materials", headers=teacher, json={"title": "x", "kind": "lecture"}).status_code == 404
    _, topic, lab = lab_in(client, teacher)
    assert client.put(f"/api/topics/{topic['id']}", headers=other, json={"title": "Hack"}).status_code == 403
    assert client.delete(f"/api/materials/{lab['id']}", headers=other).status_code == 403
    assert client.get(f"/api/materials/{lab['id']}/submissions", headers=other).status_code == 403


def test_topic_move_at_edges_is_noop(client):
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, teacher, "Чисельні методи")
    before = [t["id"] for t in get(client, teacher, f"/api/courses/{cid}")["topics"]]
    assert client.post(f"/api/topics/{before[0]}/move", headers=teacher, json={"direction": "up"}).status_code == 200
    assert client.post(f"/api/topics/{before[-1]}/move", headers=teacher, json={"direction": "down"}).status_code == 200
    assert [t["id"] for t in get(client, teacher, f"/api/courses/{cid}")["topics"]] == before
    assert client.post(f"/api/topics/{before[0]}/move", headers=teacher, json={"direction": "left"}).status_code == 422


def test_lecture_ignores_lab_fields(client):
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, teacher, "Чисельні методи")
    topic = get(client, teacher, f"/api/courses/{cid}")["topics"][0]
    lecture = client.post(f"/api/topics/{topic['id']}/materials", headers=teacher, json={
        "title": "Plain lecture", "kind": "lecture", "deadline": "2030-01-01T10:00", "max_points": 50}).json()
    assert lecture["deadline"] is None and lecture["max_points"] == 0
    assert client.post(f"/api/topics/{topic['id']}/materials", headers=teacher, json={
        "title": "Too many points", "kind": "lab", "deadline": "2030-01-01T10:00", "max_points": 1001}).status_code == 422
    assert client.post(f"/api/topics/{topic['id']}/materials", headers=teacher, json={
        "title": "Quiz", "kind": "quiz"}).status_code == 422


def test_timezone_deadline_is_accepted(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid, _, lab = lab_in(client, teacher, deadline="2030-01-01T12:00:00+02:00")
    assert lab["deadline"].startswith("2030-01-01")
    assert any(l["id"] == lab["id"] for l in get(client, teacher, f"/api/courses/{cid}/gradebook")["labs"])
    assert any(e["id"] == lab["id"] for e in get(client, student, "/api/calendar"))


def test_lab_requires_deadline(client):
    teacher = login(client, "olena@vns.demo")
    cid, topic, lab = lab_in(client, teacher)
    for deadline in (None, ""):
        body = {"title": "No deadline", "kind": "lab", "deadline": deadline, "max_points": 5}
        assert client.post(f"/api/topics/{topic['id']}/materials", headers=teacher, json=body).status_code == 422
        assert client.put(f"/api/materials/{lab['id']}", headers=teacher, json=body).status_code == 422
    lecture = {"title": "Now a lecture", "kind": "lecture", "deadline": None}
    assert client.put(f"/api/materials/{lab['id']}", headers=teacher, json=lecture).json()["deadline"] is None


def test_course_with_no_labs_has_zero_progress(client):
    teacher = login(client, "olena@vns.demo")
    created = client.post("/api/courses", headers=teacher, json={"title": "Empty course", "grp": "КН-21"}).json()
    student = login(client, "andrii@vns.demo")
    grades = get(client, student, f"/api/courses/{created['id']}/grades")
    assert grades == {"labs": [], "earned": 0, "graded_max": 0, "total_max": 0, "percent_graded": None}
    assert get(client, teacher, f"/api/courses/{created['id']}/gradebook")["total_max"] == 0


# --- Здачі й оцінки --------------------------------------------------------------------------

def test_grade_bounds_and_late_submission(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid, _, lab = lab_in(client, teacher, title="Late lab", deadline="2020-01-01T00:00", points=5)
    sent = client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("late.pdf", b"late")})
    assert sent.status_code == 200
    sid = sent.json()["id"]
    assert client.put(f"/api/submissions/{sid}/grade", headers=teacher, json={"grade": -1}).status_code == 422
    assert client.put(f"/api/submissions/{sid}/grade", headers=teacher, json={"grade": 6}).status_code == 400
    assert client.put(f"/api/submissions/{sid}/grade", headers=teacher, json={"grade": 5}).status_code == 200
    assert client.put(f"/api/submissions/{sid}/grade", headers=teacher, json={"grade": 0, "feedback": "Changed"}).json()["grade"] == 0
    late = next(l for l in get(client, teacher, f"/api/courses/{cid}/gradebook")["labs"] if l["id"] == lab["id"])
    assert late["submitted"] == 1 and late["on_time"] == 0 and late["average"] == 0
    assert client.put("/api/submissions/999999/grade", headers=teacher, json={"grade": 1}).status_code == 404


def test_upload_size_limit(client, monkeypatch):
    import submissions
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    _, _, lab = lab_in(client, teacher)
    monkeypatch.setattr(submissions, "MAX_UPLOAD", 10)
    assert client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("big.pdf", b"x" * 11)}).status_code == 413
    assert client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("ok.pdf", b"x" * 10)}).status_code == 200


def test_unsafe_filename_is_sanitized(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    _, _, lab = lab_in(client, teacher)
    sent = client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("../../etc/pa<ss>wd.pdf", b"x")}).json()
    assert "/" not in sent["filename"] and "<" not in sent["filename"] and sent["filename"].endswith(".pdf")


def test_empty_submission_is_rejected(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    _, _, lab = lab_in(client, teacher)
    assert client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("empty.pdf", b"")}).status_code == 422
    assert client.post(f"/api/materials/{lab['id']}/attachments", headers=teacher, files={"file": ("empty.txt", b"")}).status_code == 422


def files_on_disk(template):
    return {path.name for path in template.iterdir()}


def test_deleted_records_remove_files(client, template):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid, topic, lab = lab_in(client, teacher, title="Files lab")
    before = files_on_disk(template)
    first = client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("v1.pdf", b"one")}).json()
    client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("v2.pdf", b"two")})
    assert len(files_on_disk(template) - before) == 1 and first["stored_name"] not in files_on_disk(template)
    client.post(f"/api/materials/{lab['id']}/attachments", headers=teacher, files={"file": ("task.txt", b"task")})
    message = client.post(f"/api/courses/{cid}/messages/file", headers=student, data={"channel": "general", "text": "f"},
                          files={"file": ("m.txt", b"m")}).json()
    assert len(files_on_disk(template) - before) == 3
    client.delete(f"/api/messages/{message['id']}", headers=student)
    assert len(files_on_disk(template) - before) == 2
    assert client.delete(f"/api/topics/{topic['id']}", headers=teacher).status_code == 200
    assert files_on_disk(template) - before == set()
    space = client.post("/api/spaces", headers=student, json={"title": "Files space"}).json()
    client.post(f"/api/spaces/{space['id']}/files", headers=student, files={"file": ("s.txt", b"s")})
    assert len(files_on_disk(template) - before) == 1
    client.delete(f"/api/spaces/{space['id']}", headers=student)
    assert files_on_disk(template) - before == set()


# --- Нове: усі роботи лабораторної одним ZIP --------------------------------------------------

def test_submissions_zip(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    classmate = login(client, "maryna@vns.demo")
    _, _, lab = lab_in(client, teacher, title="Zip lab")
    assert client.get(f"/api/materials/{lab['id']}/submissions.zip", headers=teacher).status_code == 404
    client.post(f"/api/materials/{lab['id']}/submit", headers=student, files={"file": ("report.pdf", b"andrii")})
    client.post(f"/api/materials/{lab['id']}/submit", headers=classmate, files={"file": ("report.pdf", b"maryna")})
    assert client.get(f"/api/materials/{lab['id']}/submissions.zip", headers=student).status_code == 403
    assert client.get(f"/api/materials/{lab['id']}/submissions.zip", headers=login(client, "taras@vns.demo")).status_code == 403
    response = client.get(f"/api/materials/{lab['id']}/submissions.zip", headers=teacher)
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == ["Андрій Мельник - report.pdf", "Марина Шевчук - report.pdf"]
    assert archive.read("Андрій Мельник - report.pdf") == b"andrii"
    assert client.get(f"/api/materials/{lab['id']}/submissions.zip", headers=login(client, "admin@vns.demo")).status_code == 200


# --- Оголошення ----------------------------------------------------------------------------

def test_announcement_edge_cases(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    first = get(client, student, f"/api/courses/{cid}/announcements")[0]
    assert client.post(f"/api/announcements/{first['id']}/read", headers=student).status_code == 200
    assert client.post(f"/api/announcements/{first['id']}/read", headers=student).status_code == 200
    assert client.post("/api/announcements/999999/read", headers=student).status_code == 404
    assert client.post(f"/api/announcements/{first['id']}/read", headers=login(client, "yulia@vns.demo")).status_code == 403
    assert client.post(f"/api/courses/{cid}/announcements", headers=teacher, json={"title": "", "body": "x"}).status_code == 422
    assert client.post(f"/api/courses/{cid}/announcements", headers=teacher, json={"title": "x", "body": "y" * 5001}).status_code == 422


def test_announcement_edit(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    created = client.post(f"/api/courses/{cid}/announcements", headers=teacher, json={"title": "Typo", "body": "Fridya"}).json()
    client.post(f"/api/announcements/{created['id']}/read", headers=student)
    body = {"title": " Fixed ", "body": " Friday ", "pinned": True}
    assert client.put(f"/api/announcements/{created['id']}", headers=student, json=body).status_code == 403
    assert client.put(f"/api/announcements/{created['id']}", headers=login(client, "taras@vns.demo"), json=body).status_code == 403
    assert client.put("/api/announcements/999999", headers=teacher, json=body).status_code == 404
    assert client.put(f"/api/announcements/{created['id']}", headers=teacher, json={"title": "  ", "body": "x"}).status_code == 422
    edited = client.put(f"/api/announcements/{created['id']}", headers=teacher, json=body).json()
    assert (edited["title"], edited["body"], edited["pinned"]) == ("Fixed", "Friday", True)
    listed = next(a for a in get(client, student, f"/api/courses/{cid}/announcements") if a["id"] == created["id"])
    assert listed["title"] == "Fixed" and listed["read"] is True


# --- Обговорення й повідомлення -----------------------------------------------------------

def test_discussion_edge_cases(client):
    student = login(client, "andrii@vns.demo")
    classmate = login(client, "maryna@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    question = client.post(f"/api/courses/{cid}/messages", headers=student, json={"channel": "qa", "text": "Q?"}).json()
    reply = client.post(f"/api/courses/{cid}/messages", headers=classmate, json={"text": "A", "parent_id": question["id"]}).json()
    assert client.post(f"/api/courses/{cid}/messages", headers=student, json={"text": "nested", "parent_id": reply["id"]}).status_code == 404
    assert client.post(f"/api/courses/{cid}/messages", headers=student, json={"text": "x", "parent_id": 999999}).status_code == 404
    other_course = course_id(client, student, "Бази даних")
    assert client.post(f"/api/courses/{other_course}/messages", headers=student, json={"text": "x", "parent_id": question["id"]}).status_code == 404
    assert client.post(f"/api/messages/{question['id']}/accept", headers=student).status_code == 404
    assert client.post(f"/api/courses/{cid}/messages", headers=student, json={"channel": "qa", "text": "x" * 3001}).status_code == 422
    assert client.get(f"/api/messages/{question['id']}/file", headers=student).status_code == 404
    client.delete(f"/api/messages/{question['id']}", headers=student)
    rows = get(client, student, f"/api/courses/{cid}/messages?channel=qa")
    assert all(m["id"] not in (question["id"], reply["id"]) for m in rows)


def test_direct_message_edge_cases(client):
    student = login(client, "andrii@vns.demo")
    me = get(client, student, "/api/me")["id"]
    assert client.post(f"/api/dm/{me}", headers=student, json={"text": "me"}).status_code == 403
    assert client.post("/api/dm/999999", headers=student, json={"text": "ghost"}).status_code == 403
    assert client.get("/api/dm/999999", headers=student).status_code == 404
    assert client.post(f"/api/dm/{me}", headers=student, json={"text": ""}).status_code == 422


# --- Простори --------------------------------------------------------------------------------

def test_space_edge_cases(client):
    owner = login(client, "andrii@vns.demo")
    other = login(client, "maryna@vns.demo")
    sid = client.post("/api/spaces", headers=owner, json={"title": "Edge space"}).json()["id"]
    assert client.post("/api/spaces", headers=owner, json={"title": "x"}).status_code == 422
    assert client.post(f"/api/spaces/{sid}/join", headers=other).status_code == 200
    assert client.post(f"/api/spaces/{sid}/join", headers=other).status_code == 200
    assert get(client, owner, f"/api/spaces/{sid}")["space"]["members"] == 2
    assert client.put("/api/space-tasks/999999", headers=owner, json={"status": "done"}).status_code == 404
    task = client.post(f"/api/spaces/{sid}/tasks", headers=owner, json={"title": "T"}).json()
    assert client.put(f"/api/space-tasks/{task['id']}", headers=owner, json={"status": "blocked"}).status_code == 422
    assert client.put(f"/api/space-tasks/{task['id']}", headers=owner, json={"status": "done"}).json()["done_at"] is not None
    assert client.put(f"/api/space-tasks/{task['id']}", headers=owner, json={"status": "doing"}).json()["done_at"] is None
    assert client.put(f"/api/space-tasks/{task['id']}", headers=owner, json={"assignee_id": 999999}).status_code == 422
    other_id = get(client, other, "/api/me")["id"]
    assert client.put(f"/api/space-tasks/{task['id']}", headers=owner, json={"assignee_id": other_id}).json()["assignee_id"] == other_id
    owner_file = client.post(f"/api/spaces/{sid}/files", headers=owner, files={"file": ("o.txt", b"o")}).json()
    other_file = client.post(f"/api/spaces/{sid}/files", headers=other, files={"file": ("x.txt", b"x")}).json()
    assert client.delete(f"/api/space-files/{owner_file['id']}", headers=other).status_code == 403
    assert client.delete(f"/api/space-files/{other_file['id']}", headers=owner).status_code == 200
    assert client.post(f"/api/spaces/{sid}/leave", headers=other).status_code == 200
    assert client.put(f"/api/space-tasks/{task['id']}", headers=other, json={"status": "done"}).status_code == 403
    assert get(client, owner, f"/api/spaces/{sid}")["tasks"][0]["assignee_id"] is None
    db.execute("update space_files set stored_name = 'missing' where id = %s", (owner_file["id"],))
    assert client.get(f"/api/space-files/{owner_file['id']}/file", headers=owner).status_code == 404
    assert client.delete(f"/api/spaces/{sid}", headers=login(client, "admin@vns.demo")).status_code == 200
    assert client.get(f"/api/spaces/{sid}", headers=owner).status_code == 404


# --- Навчання: нотатки, картки, пошук, календар ---------------------------------------------

def test_study_edge_cases(client):
    student = login(client, "andrii@vns.demo")
    yulia = login(client, "yulia@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    lecture = material_id(client, student, cid, "Лекція 1. Складність алгоритмів")
    assert client.put(f"/api/materials/{lecture}/note", headers=student, json={"text": ""}).status_code == 200
    assert client.put(f"/api/materials/{lecture}/note", headers=student, json={"text": "x" * 10001}).status_code == 422
    assert client.put(f"/api/materials/{lecture}/note", headers=yulia, json={"text": "steal"}).status_code == 403
    assert client.post("/api/flashcards", headers=yulia, json={"material_id": lecture, "front": "Q", "back": "A"}).status_code == 403
    assert client.post("/api/flashcards", headers=student, json={"front": "", "back": "A"}).status_code == 422
    card = client.post("/api/flashcards", headers=student, json={"front": "Q", "back": "A"}).json()
    assert card["material_id"] is None
    box = card["box"]
    for _ in range(6):
        box = client.post(f"/api/flashcards/{card['id']}/review", headers=student, json={"correct": True}).json()["box"]
    assert box == 4
    assert client.post(f"/api/flashcards/{card['id']}/review", headers=yulia, json={"correct": True}).status_code == 404


def test_search_edge_cases(client):
    student = login(client, "andrii@vns.demo")
    empty = {"courses": [], "materials": [], "announcements": [], "messages": [], "spaces": [], "people": []}
    assert get(client, student, "/api/search") == empty
    assert get(client, student, "/api/search?q=%20%20b%20") == empty
    assert get(client, login(client, "yulia@vns.demo"), "/api/search?q=BFS")["materials"] == []


def test_search_percent_is_literal(client):
    student = login(client, "andrii@vns.demo")
    found = get(client, student, "/api/search?q=%25%25")
    assert found["courses"] == [] and found["materials"] == []
    assert get(client, student, "/api/spaces?q=%25") == []
    assert get(client, student, "/api/search?q=O(n%5E2)")["materials"]


def test_ics_escapes_text(client):
    teacher = login(client, "olena@vns.demo")
    lab_in(client, teacher, title="Lab 9; matrices, part 1")
    ics = client.get("/api/calendar.ics", headers=login(client, "andrii@vns.demo")).text
    assert "Lab 9\\; matrices\\, part 1" in ics


# --- AI -------------------------------------------------------------------------------------

def test_ai_edge_cases(client):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    assert client.post(f"/api/courses/{cid}/ask", headers=student, json={"question": ""}).status_code == 422
    assert client.post(f"/api/courses/{cid}/ask", headers=student, json={"question": "що таке це"}).json()["found"] is False
    assert client.post(f"/api/courses/{cid}/agent", headers=student, json={"message": "x" * 1001}).status_code == 422
    assert client.post(f"/api/courses/{cid}/agent", headers=student, json={"message": "hi", "material_id": 999999}).status_code == 404
    assert client.get("/api/materials/999999/summary", headers=student).status_code == 404


def test_agent_quiz_respects_lab_ai_switch(client):
    teacher = login(client, "olena@vns.demo")
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    lab = material_id(client, student, cid, "Лабораторна 3. Графи: BFS і DFS")
    body = get(client, teacher, f"/api/materials/{lab}")
    body.update(ai_on=False, deadline=body["deadline"][:16])
    client.put(f"/api/materials/{lab}", headers=teacher, json=body)
    reply = client.post(f"/api/courses/{cid}/agent", headers=student, json={"message": "Перевір мене тестом", "material_id": lab}).json()
    assert all(source["id"] != lab for source in reply["sources"])
    assert "Реалізуйте BFS" not in str(reply["extra"])


# --- Адмінка -------------------------------------------------------------------------------

def test_import_edge_cases(client):
    admin = login(client, "admin@vns.demo")
    comma = "200300,Петро Кома,КН-21,teacher\n200301,Ольга Кома,КН-22,boss\n,Без квитка,КН-21\n\n".encode("utf-8-sig")
    result = client.post("/api/admin/import", headers=admin, files={"file": ("r.csv", comma, "text/csv")}).json()
    assert {row["name"]: row["role"] for row in result["created"]} == {"Петро Кома": "teacher", "Ольга Кома": "student"}
    assert len(result["skipped"]) == 1
    assert next(u for u in get(client, admin, "/api/admin/users") if u["name"] == "Петро Кома")["grp"] == ""


def test_import_empty_file(client):
    admin = login(client, "admin@vns.demo")
    for content in (b"", b"just one column\n"):
        response = client.post("/api/admin/import", headers=admin, files={"file": ("r.csv", content, "text/csv")})
        assert response.status_code == 200 and response.json()["created"] == []


def test_admin_password_reset(client):
    admin = login(client, "admin@vns.demo")
    student = login(client, "andrii@vns.demo")
    users = get(client, admin, "/api/admin/users")
    andrii = next(u for u in users if u["email"] == "andrii@vns.demo")
    me = next(u for u in users if u["email"] == "admin@vns.demo")
    assert client.post(f"/api/admin/users/{andrii['id']}/password", headers=student).status_code == 403
    assert client.post(f"/api/admin/users/{me['id']}/password", headers=admin).status_code == 400
    assert client.post("/api/admin/users/999999/password", headers=admin).status_code == 404
    reset = client.post(f"/api/admin/users/{andrii['id']}/password", headers=admin).json()
    assert reset["email"] == "andrii@vns.demo" and len(reset["password"]) >= 6
    assert client.post("/api/login", json={"email": "andrii@vns.demo", "password": "demo"}).status_code == 401
    assert client.post("/api/login", json={"email": "andrii@vns.demo", "password": reset["password"]}).status_code == 200


def test_summary_cache_drops_after_lecture_edit(client):
    student = login(client, "andrii@vns.demo")
    teacher = login(client, "olena@vns.demo")
    algorithms = course_id(client, student, "Алгоритми та структури даних")
    lecture = material_id(client, student, algorithms, "Лекція 3. Графи: BFS і DFS")
    assert client.post(f"/api/materials/{lecture}/summary", headers=student).json()["cached"] is False
    old = get(client, teacher, f"/api/materials/{lecture}")
    new_text = "Дерево — це зв'язний граф без циклів, у якому між будь-якими двома вершинами є рівно один шлях."
    assert client.put(f"/api/materials/{lecture}", headers=teacher, json={
        "title": old["title"], "kind": "lecture", "content": new_text}).status_code == 200
    assert get(client, student, f"/api/materials/{lecture}/summary")["summary"] is None
    fresh = client.post(f"/api/materials/{lecture}/summary", headers=student).json()
    assert fresh["cached"] is False and "Дерево" in fresh["summary"]


def test_deleting_accepted_answer_reopens_question(client):
    student = login(client, "andrii@vns.demo")
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    question = client.post(f"/api/courses/{cid}/messages", headers=student, json={"channel": "qa", "text": "Why BFS?"}).json()
    reply = client.post(f"/api/courses/{cid}/messages", headers=teacher, json={"text": "Shortest paths.", "parent_id": question["id"]}).json()
    client.post(f"/api/messages/{reply['id']}/accept", headers=student)
    assert client.delete(f"/api/messages/{reply['id']}", headers=teacher).status_code == 200
    rows = get(client, student, f"/api/courses/{cid}/messages?channel=qa")
    assert next(m for m in rows if m["id"] == question["id"])["resolved"] is False
