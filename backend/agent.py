import json
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import ai
import db
import llm
import rag
from access import can_manage, get_course, get_material
from auth import current_user
from courses import course_progress, gradebook

router = APIRouter(prefix="/api")

TOOL_NAMES = {
    "search_materials": "пошук у матеріалах", "list_materials": "список матеріалів", "get_deadlines": "дедлайни",
    "get_grades": "оцінки", "make_quiz": "тест", "make_flashcards": "картки", "summarize_lecture": "конспект",
    "students_at_risk": "хто відстає", "ungraded_submissions": "неперевірені роботи", "lab_stats": "статистика лаб",
    "common_questions": "питання групи", "draft_announcement": "чернетка оголошення",
}


class AgentIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    material_id: Optional[int] = None


def tool(name, description, **properties):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": [key for key, value in properties.items() if not value.pop("optional", False)]}}


MATERIAL_ID = {"type": "integer", "description": "id лекції з list_materials; якщо не задано — поточна лекція",
               "optional": True}

COMMON_TOOLS = [
    tool("search_materials", "Пошук за змістом у лекціях, лабах, прикріплених файлах (PDF, DOCX, PPTX) і записах "
         "лекцій курсу. Використовуй для будь-якого питання про зміст курсу.",
         query={"type": "string", "description": "що шукати, своїми словами"}),
    tool("list_materials", "Список тем, лекцій і лаб курсу з id, дедлайнами й балами."),
    tool("get_deadlines", "Дедлайни лабораторних курсу (для студента — лише ще не здані)."),
    tool("make_quiz", "Скласти тест із вибором відповіді за лекцією; тест покажеться користувачу.", material_id=MATERIAL_ID),
    tool("summarize_lecture", "Короткий конспект лекції.", material_id=MATERIAL_ID),
]
STUDENT_TOOLS = COMMON_TOOLS + [
    tool("get_grades", "Оцінки студента в цьому курсі: зароблено, максимум, по кожній лабі."),
    tool("make_flashcards", "Додати картки для запам'ятовування за лекцією в колоду студента.", material_id=MATERIAL_ID),
]
TEACHER_TOOLS = COMMON_TOOLS + [
    tool("students_at_risk", "Студенти, що відстають, і причини (прострочені роботи, низький результат)."),
    tool("ungraded_submissions", "Здані, але ще не оцінені роботи."),
    tool("lab_stats", "Статистика по кожній лабі: скільки здали, вчасно, оцінено, середній бал."),
    tool("common_questions", "Питання студентів у каналі «Питання» курсу за останні 30 днів, з кількістю відповідей."),
    tool("draft_announcement", "Підготувати чернетку оголошення; викладач сам перевірить і опублікує її.",
         title={"type": "string"}, body={"type": "string"}),
]


class Session:
    def __init__(self, user, course, material):
        self.user, self.course, self.material = user, course, material
        self.teacher = can_manage(course, user)
        self.sources, self.found, self.extra = [], [], {}

    def lecture(self, material_id):
        if material_id:
            material, _ = get_material(int(material_id), self.user)
            if material["course_id"] != self.course["id"]:
                return None
        else:
            material = self.material
        return material if material and material["kind"] == "lecture" else None

    def run(self, name, args):
        try:
            return getattr(self, name)(**args)
        except HTTPException as error:
            return {"error": error.detail}

    def search_materials(self, query):
        chunks = rag.search(self.course["id"], query, 5, self.material and self.material["id"])
        self.found = chunks
        if self.user["role"] == "student" and chunks and chunks[0]["graded"]:
            self.extra["graded"] = True
        return [{"n": n, "source": rag.source_list([chunk])[0]["title"], "graded_lab": chunk["graded"], "text": chunk["text"]}
                for n, chunk in enumerate(chunks, start=1)] or "Нічого не знайдено в матеріалах курсу"

    def list_materials(self):
        rows = db.select(
            "select m.id, m.title, m.kind, m.deadline, m.max_points, t.title as topic from materials m "
            "join topics t on t.id = m.topic_id where t.course_id = %s order by t.position, m.id", (self.course["id"],))
        return [{key: row[key] for key in ("id", "title", "kind", "deadline", "max_points", "topic")} for row in rows]

    def get_deadlines(self):
        rows = db.select(
            "select m.id, m.title, m.deadline, m.max_points, "
            "(select count(*) from submissions s where s.material_id = m.id) as submitted, "
            "exists(select 1 from submissions s where s.material_id = m.id and s.student_id = %s) as mine "
            "from materials m join topics t on t.id = m.topic_id "
            "where t.course_id = %s and m.kind = 'lab' and m.deadline is not null order by m.deadline",
            (self.user["id"], self.course["id"]))
        now = datetime.now()
        if not self.teacher:
            rows = [row for row in rows if not row["mine"]]
        return [{"title": row["title"], "deadline": row["deadline"], "overdue": row["deadline"] < now,
                 "max_points": row["max_points"], **({"submitted_by": row["submitted"]} if self.teacher else {})}
                for row in rows] or "Немає незданих лабораторних з дедлайнами"

    def get_grades(self):
        return course_progress(self.user["id"], self.course["id"])

    def make_quiz(self, material_id=None):
        material = self.lecture(material_id)
        if not material:
            return {"error": "Відкрийте лекцію або вкажіть її id зі списку матеріалів"}
        quiz, _ = ai.make_quiz(self.user, self.course["id"], material)
        self.extra["quiz"] = quiz
        self.sources.append({"id": material["id"], "title": material["title"]})
        return {"questions": len(quiz), "lecture": material["title"], "shown_to_user": True}

    def make_flashcards(self, material_id=None):
        material = self.lecture(material_id)
        if not material:
            return {"error": "Відкрийте лекцію або вкажіть її id зі списку матеріалів"}
        if not ai.get_settings(self.course["id"])["flashcards_on"]:
            return {"error": "Викладач вимкнув AI-картки для цього курсу"}
        cards, _ = ai.make_cards(self.user, self.course["id"], material)
        self.extra["link"] = "/flashcards"
        return {"added_cards": len(cards), "lecture": material["title"]}

    def summarize_lecture(self, material_id=None):
        material = self.lecture(material_id)
        if not material:
            return {"error": "Відкрийте лекцію або вкажіть її id зі списку матеріалів"}
        if not self.teacher and not ai.get_settings(self.course["id"])["summaries_on"]:
            return {"error": "Викладач вимкнув AI-конспекти для цього курсу"}
        self.sources.append({"id": material["id"], "title": material["title"]})
        return f"Ключові думки «{material['title']}»:\n" + ai.lecture_summary(self.user, material, self.course["id"])["summary"]

    def students_at_risk(self):
        book = gradebook(self.course["id"], self.user)
        return [{"name": s["name"], "reasons": s["risk_reasons"], "earned": s["earned"], "max": book["total_max"]}
                for s in book["students"] if s["at_risk"]] or "Ніхто не відстає"

    def ungraded_submissions(self):
        return db.select(
            "select u.name as student, m.title as lab, s.submitted_at from submissions s "
            "join users u on u.id = s.student_id join materials m on m.id = s.material_id "
            "join topics t on t.id = m.topic_id where t.course_id = %s and s.grade is null order by s.submitted_at",
            (self.course["id"],)) or "Усі здані роботи оцінено"

    def lab_stats(self):
        book = gradebook(self.course["id"], self.user)
        return {"students": len(book["students"]),
                "labs": [{key: lab[key] for key in ("title", "deadline", "max_points", "submitted", "on_time", "graded", "average")}
                         for lab in book["labs"]]}

    def common_questions(self):
        return db.select(
            "select q.text, u.name as author, q.created_at, "
            "(select count(*) from messages a where a.parent_id = q.id) as answers, "
            "exists(select 1 from messages a where a.parent_id = q.id and a.accepted) as solved "
            "from messages q join users u on u.id = q.user_id where q.course_id = %s and q.channel = 'qa' "
            "and q.parent_id is null and q.created_at > %s order by q.created_at desc limit 30",
            (self.course["id"], datetime.now() - timedelta(days=30))) or "Питань за 30 днів не було"

    def draft_announcement(self, title, body):
        self.extra["draft"] = {"title": title[:200], "body": body[:5000]}
        return {"ok": True, "note": "Чернетку показано викладачу з кнопкою «Опублікувати»"}


def system_prompt(session):
    course, user, material = session.course, session.user, session.material
    role = "викладач курсу" if session.teacher else "студент"
    return (
        f"Ти — AI-помічник навчальної платформи VNS у курсі «{course['title']}». Користувач: {user['name']}, {role}. "
        + (f"Зараз відкрито матеріал «{material['title']}» (id {material['id']}, {material['kind']}). " if material else "")
        + f"Сьогодні {datetime.now():%d.%m.%Y %H:%M}. Правила: "
        "1) факти про курс, дедлайни, оцінки й студентів бери лише з інструментів, нічого не вигадуй; "
        "2) на питання про зміст курсу спершу виклич search_materials і відповідай лише за знайденими фрагментами, "
        "посилайся на них як [1], [2]; якщо нічого не знайдено — так і скажи й порадь спитати групу в «Питаннях» курсу; "
        "3) якщо фрагмент з оцінюваної лаби (graded_lab) і користувач студент — жодного готового розв'язку чи коду, "
        "лише підказки й теорія; "
        "4) тест і картки показуються користувачу окремо, не переписуй їх у відповідь; "
        "5) оголошення ти не публікуєш — лише чернетка через draft_announcement; "
        "6) відповідай лише на останнє повідомлення, попередня розмова — тільки контекст; "
        "7) відповідай українською, коротко й по суті, простим текстом без markdown-заголовків.")


def history_text(user, course_id):
    rows = db.select("select role, text from ai_messages where user_id = %s and course_id = %s order by id desc limit 6 offset 1",
                     (user["id"], course_id))
    return "\n".join(f"{'Користувач' if row['role'] == 'user' else 'Помічник'}: {row['text'][:500]}" for row in reversed(rows))


DEMO_INTENTS = [
    (True, ("відста", "ризик"), "students_at_risk"),
    (True, ("не перевір", "неперевір", "не оцін", "неоцін"), "ungraded_submissions"),
    (True, ("статистик", "середн"), "lab_stats"),
    (True, ("питання груп", "часті питання", "що питають", "питання студентів"), "common_questions"),
    (None, ("дедлайн", "здати", "термін", "deadline"), "get_deadlines"),
    (False, ("оцінк", "бал", "прогрес", "grade"), "get_grades"),
    (None, ("тест", "quiz", "перевір мене"), "make_quiz"),
    (None, ("картк", "flashcard"), "make_flashcards"),
    (None, ("конспект", "підсумуй", "summary"), "summarize_lecture"),
]


def when(value, pattern):
    return value.strftime(pattern) if hasattr(value, "strftime") else str(value)


def demo_text(name, result):
    if isinstance(result, str):
        return result
    if isinstance(result, dict) and "error" in result:
        return result["error"]
    if name == "get_deadlines":
        return "Дедлайни:\n" + "\n".join(
            f"• {row['title']}: до {when(row['deadline'], '%d.%m о %H:%M')}" + (" (прострочено)" if row["overdue"] else "")
            + (f", здали {row['submitted_by']}" if "submitted_by" in row else "") for row in result)
    if name == "get_grades":
        if not result["total_max"]:
            return "У цьому курсі ще немає лабораторних з оцінюванням."
        lines = [f"• {lab['title']}: {lab['grade']} / {lab['max_points']}" for lab in result["labs"] if lab["grade"] is not None]
        return (f"Зараз у вас {result['earned']} балів із {result['total_max']} можливих"
                + (f", за оціненими роботами — {result['percent_graded']}%." if result["graded_max"] else ".")
                + ("\n" + "\n".join(lines) if lines else ""))
    if name == "students_at_risk":
        return "Відстають:\n" + "\n".join(f"• {row['name']}: {', '.join(row['reasons'])}" for row in result)
    if name == "ungraded_submissions":
        return "Чекають на оцінку:\n" + "\n".join(
            f"• {row['student']} — {row['lab']} (здано {when(row['submitted_at'], '%d.%m')})" for row in result)
    if name == "lab_stats":
        return f"Студентів у групі: {result['students']}.\n" + "\n".join(
            f"• {lab['title']}: здали {lab['submitted']}, вчасно {lab['on_time']}, оцінено {lab['graded']}, "
            f"середній бал {lab['average'] if lab['average'] is not None else '—'} з {lab['max_points']}" for lab in result["labs"])
    if name == "common_questions":
        return "Останні питання групи:\n" + "\n".join(
            f"• {row['text'][:120]} — {row['author']}, відповідей: {row['answers']}" + (" ✓" if row["solved"] else "")
            for row in result)
    if name == "make_quiz":
        return f"Тест за «{result['lecture']}»: {result['questions']} питань нижче."
    if name == "make_flashcards":
        return f"Додав карток у колоду: {result['added_cards']}."
    if name == "search_materials":
        return result[0]["text"]
    return str(result)


def demo_answer(session, text, message):
    for teacher_only, words, name in DEMO_INTENTS:
        if (teacher_only is None or teacher_only == session.teacher) and any(word in text for word in words):
            if name in ("summarize_lecture", "make_quiz", "make_flashcards") and not session.lecture(None):
                continue
            return demo_text(name, session.run(name, {}))
    found = session.run("search_materials", {"query": message})
    if not isinstance(found, list):
        return ai.NOT_FOUND
    if session.extra.get("graded"):
        return "Це оцінювана робота, тому я не даю готового розв'язку. Підказки: " + rag.best_sentences(found[0]["text"], message, 2)
    return rag.best_sentences(found[0]["text"], message)


def run_agent(session, message):
    tools = TEACHER_TOOLS if session.teacher else STUDENT_TOOLS
    past = history_text(session.user, session.course["id"])
    prompt = (f"Попередня розмова:\n{past}\n\n" if past else "") + f"Повідомлення: {message}"
    answer, calls = llm.run(system_prompt(session), prompt, tools, session.run)
    demo = answer is None
    if demo:
        answer = demo_answer(session, message.lower(), message)
    return answer or ai.NOT_FOUND, calls, demo


def save(user, course_id, role, text, sources=(), extra=None):
    message_id = db.insert(
        "insert into ai_messages (user_id, course_id, role, text, sources, extra, created_at) "
        "values (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)",
        (user["id"], course_id, role, text, json.dumps(list(sources)), json.dumps(extra or {}), datetime.now()))
    return db.one("select id, role, text, sources, extra, created_at from ai_messages where id = %s", (message_id,))


@router.get("/courses/{course_id}/agent")
def history(course_id: int, user=Depends(current_user)):
    get_course(course_id, user)
    rows = db.select(
        "select id, role, text, sources, extra, created_at from ai_messages where user_id = %s and course_id = %s "
        "order by id desc limit 60", (user["id"], course_id))
    return list(reversed(rows))


@router.delete("/courses/{course_id}/agent")
def clear(course_id: int, user=Depends(current_user)):
    get_course(course_id, user)
    db.execute("delete from ai_messages where user_id = %s and course_id = %s", (user["id"], course_id))
    return {"ok": True}


@router.post("/courses/{course_id}/agent")
def agent(course_id: int, body: AgentIn, user=Depends(current_user)):
    course = get_course(course_id, user)
    material = None
    if body.material_id:
        material, _ = get_material(body.material_id, user)
        if material["course_id"] != course_id:
            raise HTTPException(400, "Матеріал з іншого курсу")
        if material["kind"] == "lab" and not material["ai_on"] and not can_manage(course, user):
            material = None
    session = Session(user, course, material)
    ai.check_limit(user)
    save(user, course_id, "user", body.message.strip())
    if not session.teacher and not ai.get_settings(course_id)["ask_on"]:
        return save(user, course_id, "assistant", "Викладач вимкнув AI-помічника для цього курсу", [], {"error": True})
    try:
        answer, calls, demo = run_agent(session, body.message.strip())
    except llm.Unavailable:
        ai.log(user, course_id, "agent", ok=False)
        return save(user, course_id, "assistant", ai.UNAVAILABLE, [], {"error": True, "unavailable": True})
    ai.spend(user)
    ai.log(user, course_id, "agent")
    found = rag.cited_sources(session.found, answer) if session.found and answer != ai.NOT_FOUND else []
    unique = list({(s["id"], s["title"]): s for s in session.sources + found}.values())
    extra = {**session.extra, "tools": [TOOL_NAMES.get(name, name) for name in dict.fromkeys(calls)], "demo": demo}
    return save(user, course_id, "assistant", answer, unique, extra)
