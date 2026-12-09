import json
import os
import random
import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import db
import llm
import rag
from access import get_course, get_material, manage_course
from auth import current_user

router = APIRouter(prefix="/api")

NOT_FOUND = "Немає в матеріалах курсу"
UNAVAILABLE = "AI-помічник зараз недоступний: модель не відповіла. Спробуйте ще раз за хвилину."
DAILY_LIMIT = int(os.environ.get("AI_DAILY_LIMIT", "30"))

STOP_WORDS = {
    "the", "and", "for", "what", "how", "why", "when", "does", "this", "that", "with", "from", "are", "was",
    "що", "таке", "як", "чому", "коли", "це", "для", "про", "або", "чи", "які", "який", "яка", "мені",
}


class SettingsIn(BaseModel):
    summaries_on: bool
    ask_on: bool
    flashcards_on: bool


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if len(part.strip()) > 20]


def daily_limit():
    row = db.one("select value from app_settings where key = 'ai_daily_limit'")
    return int(row["value"]) if row else DAILY_LIMIT


def usage_today(user_id):
    row = db.one("select count from ai_usage where user_id = %s and day = %s", (user_id, date.today()))
    return row["count"] if row else 0


def check_limit(user):
    limit = daily_limit()
    if usage_today(user["id"]) >= limit:
        raise HTTPException(429, f"Денний ліміт AI ({limit} запитів) вичерпано. Спробуйте завтра")


def spend(user):
    db.execute(
        "insert into ai_usage (user_id, day, count) values (%s, %s, 1) "
        "on conflict (user_id, day) do update set count = ai_usage.count + 1", (user["id"], date.today()))


def log(user, course_id, action, ok=True):
    db.execute("insert into ai_log (user_id, course_id, action, ok, demo, created_at) values (%s, %s, %s, %s, %s, %s)",
               (user["id"], course_id, action, ok, llm.provider() is None, datetime.now()))


def ask_model(user, course_id, action, system, prompt):
    try:
        return llm.complete(system, prompt)
    except llm.Unavailable:
        log(user, course_id, action, ok=False)
        raise HTTPException(503, UNAVAILABLE)


def get_settings(course_id):
    row = db.one("select * from ai_settings where course_id = %s", (course_id,))
    return {key: bool(row[key]) for key in ("summaries_on", "ask_on", "flashcards_on")}


def parse_json_list(text):
    try:
        return json.loads(text[text.index("["):text.rindex("]") + 1])
    except (ValueError, TypeError):
        return None


def cloze_items(content):
    items = []
    for sentence in sentences(content):
        candidates = [w for w in re.findall(r"[^\W\d_]{6,}", sentence) if w.lower() not in STOP_WORDS]
        if candidates:
            target = max(candidates, key=len)
            items.append((sentence.replace(target, "_____", 1), target))
    return items


def make_summary(user, course_id, title, content):
    text = ask_model(user, course_id, "summary",
                     "You summarize university lectures. Reply with 4 to 6 short bullet key points, one per line, "
                     "each starting with '- '. Use only the given lecture text. Reply in Ukrainian.",
                     title + "\n\n" + content)
    demo = text is None
    if demo:
        text = "\n".join("- " + s for s in sentences(content)[:5]) or "- Текст порожній."
    return text, demo


def make_quiz(user, course_id, material, count=4):
    items = parse_json_list(ask_model(
        user, course_id, "quiz",
        f"Make a multiple-choice quiz of {count} questions from the lecture. Reply with JSON only: a list of objects "
        "with keys question (string), options (list of 4 strings), answer (index of the right option, 0-3). "
        "Use only the given lecture text. Write in Ukrainian.",
        material["title"] + "\n\n" + material["content"]) or "")
    quiz = []
    for item in items or []:
        try:
            options = [str(option) for option in item["options"]][:4]
            if len(options) >= 2 and 0 <= int(item["answer"]) < len(options):
                quiz.append({"question": str(item["question"]), "options": options, "answer": int(item["answer"])})
        except (KeyError, TypeError, ValueError):
            continue
    demo = not quiz
    if demo:
        quiz = demo_quiz(material["content"], count)
    return quiz, demo


def demo_quiz(content, count):
    rng = random.Random(len(content))
    pool = sorted({word for word in re.findall(r"[^\W\d_]{6,}", content) if word.lower() not in STOP_WORDS})
    quiz = []
    for question, target in cloze_items(content)[:count]:
        distractors = [word for word in pool if word.lower() != target.lower()]
        rng.shuffle(distractors)
        options = [target] + distractors[:3]
        rng.shuffle(options)
        quiz.append({"question": question, "options": options, "answer": options.index(target)})
    return quiz


def make_cards(user, course_id, material):
    cards = parse_json_list(ask_model(
        user, course_id, "cards",
        "Make 4 to 6 study flashcards from the lecture. Reply with JSON only: a list of objects with keys "
        "front and back. Use only the given lecture text. Write in Ukrainian.",
        material["title"] + "\n\n" + material["content"]) or "")
    try:
        cards = [{"front": str(c["front"]), "back": str(c["back"])} for c in cards] if cards else None
    except (KeyError, TypeError):
        cards = None
    demo = not cards
    if demo:
        cards = [{"front": question, "back": answer} for question, answer in cloze_items(material["content"])[:6]]
    now = datetime.now()
    created = []
    for card in cards:
        card_id = db.insert(
            "insert into flashcards (user_id, material_id, front, back, due, created_at) values (%s, %s, %s, %s, %s, %s)",
            (user["id"], material["id"], card["front"], card["back"], now, now))
        created.append(db.one("select * from flashcards where id = %s", (card_id,)))
    return created, demo


def lecture_summary(user, material, course_id):
    cached = db.one("select text from ai_summaries where material_id = %s", (material["id"],))
    if cached:
        return {"summary": cached["text"], "cached": True}
    text, demo = make_summary(user, course_id, material["title"], material["content"])
    db.execute("insert into ai_summaries (material_id, text) values (%s, %s) on conflict do nothing", (material["id"], text))
    return {"summary": text, "cached": False, "demo": demo}


def answer_question(user, course_id, question, material_id=None):
    chunks = rag.search(course_id, question, 5, material_id)
    if not chunks:
        log(user, course_id, "ask")
        return {"found": False, "answer": NOT_FOUND, "sources": [], "graded": False}
    graded = user["role"] == "student" and chunks[0]["graded"]
    context = "\n\n".join(f"[{n}] {chunk['title']}{', ' + chunk['locator'] if chunk['locator'] else ''}\n{chunk['text']}"
                          for n, chunk in enumerate(chunks, start=1))
    system = ("You are a university course assistant. Answer only from the numbered course fragments. Cite them like "
              f"[1]. If the answer is not in the fragments, reply exactly: {NOT_FOUND}. "
              + ("The question touches a graded lab: never give a complete solution or code, give hints and explain "
                 "the theory. " if graded else "") + "Reply in Ukrainian, briefly and clearly.")
    text = ask_model(user, course_id, "ask", system, f"Fragments:\n{context}\n\nQuestion: {question}")
    demo = text is None
    if demo:
        text = rag.best_sentences(chunks[0]["text"], question)
        if graded:
            text = "Це оцінювана робота, тому я не даю готового розв'язку. Підказки: " + rag.best_sentences(chunks[0]["text"], question, 2)
    found = bool(text.strip()) and NOT_FOUND not in text
    spend(user)
    log(user, course_id, "ask")
    return {"found": found, "answer": text if found else NOT_FOUND, "demo": demo, "graded": graded,
            "sources": rag.cited_sources(chunks, text) if found else []}


@router.get("/ai/usage")
def usage(user=Depends(current_user)):
    return {"used": usage_today(user["id"]), "limit": daily_limit()}


@router.get("/courses/{course_id}/ai-settings")
def read_settings(course_id: int, user=Depends(current_user)):
    get_course(course_id, user)
    return get_settings(course_id)


@router.put("/courses/{course_id}/ai-settings")
def write_settings(course_id: int, body: SettingsIn, user=Depends(current_user)):
    manage_course(course_id, user)
    db.execute("update ai_settings set summaries_on = %s, ask_on = %s, flashcards_on = %s where course_id = %s",
               (body.summaries_on, body.ask_on, body.flashcards_on, course_id))
    return get_settings(course_id)


@router.get("/materials/{material_id}/summary")
def cached_summary(material_id: int, user=Depends(current_user)):
    get_material(material_id, user)
    cached = db.one("select text from ai_summaries where material_id = %s", (material_id,))
    return {"summary": cached["text"] if cached else None}


def lecture_for_ai(material_id, user, setting, message):
    material, course = get_material(material_id, user)
    if material["kind"] != "lecture":
        raise HTTPException(400, "Це доступно лише для лекцій")
    if not get_settings(course["id"])[setting]:
        raise HTTPException(403, message)
    return material, course


@router.post("/materials/{material_id}/summary")
def summary(material_id: int, user=Depends(current_user)):
    material, course = lecture_for_ai(material_id, user, "summaries_on", "Викладач вимкнув AI-конспекти для цього курсу")
    if not db.one("select 1 from ai_summaries where material_id = %s", (material_id,)):
        check_limit(user)
    result = lecture_summary(user, material, course["id"])
    if not result["cached"]:
        spend(user)
        log(user, course["id"], "summary")
    return result


@router.post("/courses/{course_id}/ask")
def ask(course_id: int, body: QuestionIn, user=Depends(current_user)):
    get_course(course_id, user)
    if not get_settings(course_id)["ask_on"]:
        raise HTTPException(403, "Викладач вимкнув AI-помічника для цього курсу")
    check_limit(user)
    return answer_question(user, course_id, body.question)


@router.post("/materials/{material_id}/quiz")
def quiz(material_id: int, user=Depends(current_user)):
    material, course = lecture_for_ai(material_id, user, "ask_on", "Викладач вимкнув AI-помічника для цього курсу")
    check_limit(user)
    items, demo = make_quiz(user, course["id"], material)
    if not items:
        raise HTTPException(400, "З цього матеріалу не вдалося скласти тест")
    spend(user)
    log(user, course["id"], "quiz")
    return {"quiz": items, "demo": demo}


@router.post("/materials/{material_id}/flashcards/generate")
def generate_cards(material_id: int, user=Depends(current_user)):
    material, course = lecture_for_ai(material_id, user, "flashcards_on", "Викладач вимкнув AI-картки для цього курсу")
    check_limit(user)
    cards, demo = make_cards(user, course["id"], material)
    spend(user)
    log(user, course["id"], "cards")
    return {"cards": cards, "demo": demo}
