import llm
from test_api import course_id, get, login, material_id, talk


def fake_gemini(replies):
    calls = []

    def call(system, contents, tools):
        calls.append(contents)
        return {"candidates": [{"content": {"role": "model", "parts": [replies.pop(0)]}}]}
    return call, calls


def test_rag_finds_text_in_attached_files(client):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    slides = client.post(f"/api/courses/{cid}/ask", headers=student, json={"question": "Що таке амортизована складність?"}).json()
    assert slides["found"] and any(s["title"] == "Лекція 1 — слайди.pptx, слайд 3" for s in slides["sources"])
    assert "середня вартість" in slides["answer"]
    handout = client.post(f"/api/courses/{cid}/ask", headers=student, json={"question": "Як працює алгоритм Дейкстри?"}).json()
    assert handout["found"] and handout["sources"][0]["title"] == "Дейкстра — роздатка.docx"


def test_teacher_questions_in_demo_mode(client):
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, teacher, "Алгоритми та структури даних")
    assert talk(client, teacher, cid, "Хто з групи відстає?")["text"].startswith("Відстають")
    unchecked = talk(client, teacher, cid, "Які роботи ще не перевірені?")
    assert "quiz" not in unchecked["extra"] and ("Чекають на оцінку" in unchecked["text"] or "оцінено" in unchecked["text"])
    assert talk(client, teacher, cid, "Яка середня оцінка за лаби?")["text"].startswith("Студентів у групі")


def test_model_calls_tools(client, monkeypatch):
    teacher = login(client, "olena@vns.demo")
    cid = course_id(client, teacher, "Алгоритми та структури даних")
    call, calls = fake_gemini([
        {"functionCall": {"name": "students_at_risk", "args": {}}},
        {"functionCall": {"name": "draft_announcement", "args": {"title": "Консультація", "body": "У п'ятницю о 10:00."}}},
        {"text": "Відстає Іван. Чернетку оголошення підготував."},
    ])
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "gemini_call", call)
    reply = talk(client, teacher, cid, "Хто відстає? Напиши оголошення про консультацію")
    assert reply["text"].startswith("Відстає Іван") and reply["extra"]["demo"] is False
    assert reply["extra"]["tools"] == ["хто відстає", "чернетка оголошення"]
    assert reply["extra"]["draft"] == {"title": "Консультація", "body": "У п'ятницю о 10:00."}
    assert "functionResponse" in calls[1][-1]["parts"][0]


def test_student_gets_sources_from_model_search(client, monkeypatch):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    call, _ = fake_gemini([
        {"functionCall": {"name": "search_materials", "args": {"query": "пошук у ширину"}}},
        {"text": "BFS обходить граф рівнями за допомогою черги [1]."},
    ])
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "gemini_call", call)
    reply = talk(client, student, cid, "Що таке BFS?")
    assert "[1]" in reply["text"] and reply["sources"] and reply["extra"]["tools"] == ["пошук у матеріалах"]


def test_model_unavailable(client, monkeypatch):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")

    def broken(*args):
        raise llm.Unavailable("timeout")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "post_json", broken)
    used = get(client, student, "/api/ai/usage")["used"]
    reply = talk(client, student, cid, "Що таке BFS?")
    assert reply["text"].startswith("AI-помічник зараз недоступний") and reply["extra"]["unavailable"] is True
    asked = client.post(f"/api/courses/{cid}/ask", headers=student, json={"question": "Що таке BFS?"})
    assert asked.status_code == 503
    assert get(client, student, "/api/ai/usage")["used"] == used


def test_quiz_and_admin_ai(client):
    student = login(client, "andrii@vns.demo")
    admin = login(client, "admin@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    lecture = material_id(client, student, cid, "Лекція 3. Графи: BFS і DFS")
    quiz = client.post(f"/api/materials/{lecture}/quiz", headers=student).json()
    assert len(quiz["quiz"]) >= 2 and all(0 <= item["answer"] < len(item["options"]) for item in quiz["quiz"])
    assert client.get("/api/admin/ai", headers=student).status_code == 403
    overview = get(client, admin, "/api/admin/ai")
    assert overview["provider"] == "demo" and overview["total"] >= 1 and overview["log"][0]["action"] == "quiz"
    assert client.put("/api/admin/ai", headers=admin, json={"daily_limit": 0}).status_code == 400
    assert client.put("/api/admin/ai", headers=admin, json={"daily_limit": 5}).json()["daily_limit"] == 5
    assert get(client, student, "/api/ai/usage")["limit"] == 5


def test_openrouter_tool_loop(client, monkeypatch):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    replies = [
        {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_grades", "arguments": "{}"}}]},
        {"content": "У вас **8 балів** із 30."},
    ]
    seen = []

    def call(messages, tools):
        seen.append(list(messages))
        return replies.pop(0)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(llm, "openrouter_call", call)
    reply = talk(client, student, cid, "Скільки в мене балів?")
    assert reply["text"] == "У вас **8 балів** із 30." and reply["extra"]["tools"] == ["оцінки"]
    assert seen[1][-1]["role"] == "tool" and '"earned": 8' in seen[1][-1]["content"]


def test_save_answer_to_notes(client):
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    lecture = material_id(client, student, cid, "Лекція 3. Графи: BFS і DFS")
    first = client.post(f"/api/materials/{lecture}/note/append", headers=student, json={"text": "Перший конспект"}).json()
    assert first == {"ok": True, "material": "Лекція 3. Графи: BFS і DFS"}
    client.post(f"/api/materials/{lecture}/note/append", headers=student, json={"text": "Друга відповідь"})
    assert get(client, student, f"/api/materials/{lecture}")["note"].endswith("\n\nПерший конспект\n\nДруга відповідь")
    other = login(client, "yulia@vns.demo")
    assert client.post(f"/api/materials/{lecture}/note/append", headers=other, json={"text": "x"}).status_code == 403


def test_search_same_with_and_without_pgvector(client, monkeypatch):
    import db
    import rag
    student = login(client, "andrii@vns.demo")
    cid = course_id(client, student, "Алгоритми та структури даних")
    assert db.pgvector is True
    with_index = [row["id"] for row in rag.search(cid, "Що таке амортизована складність?")]
    monkeypatch.setattr(db, "pgvector", False)
    in_python = [row["id"] for row in rag.search(cid, "Що таке амортизована складність?")]
    assert with_index and with_index[0] == in_python[0]
    plan = db.select("explain select id from ai_chunks order by embedding_v <=> (select embedding_v from ai_chunks limit 1) limit 5")
    assert db.one("select count(*) as n from ai_chunks where embedding_v is null")["n"] == 0
    assert db.one("select indexname from pg_indexes where indexname = 'ai_chunks_hnsw'") and plan
