import hashlib
import io
import os
import re
import threading

import numpy as np

import db

MODEL_NAME = os.environ.get("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
MODEL_DIR = os.environ.get("FASTEMBED_CACHE_PATH", str(db.BASE / ".models"))
CHUNK_CHARS = 700
MIN_SCORE = 0.32

_model = None
_model_lock = threading.Lock()
_index_lock = threading.Lock()


def model():
    global _model
    with _model_lock:
        if _model is None:
            from fastembed import TextEmbedding
            _model = TextEmbedding(MODEL_NAME, cache_dir=MODEL_DIR)
        return _model


def embed(texts):
    vectors = np.array(list(model().embed(texts)), dtype=np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


def pdf_pages(data):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return [(f"с. {number}", page.extract_text() or "") for number, page in enumerate(reader.pages, start=1)]


def docx_pages(data):
    from docx import Document
    document = Document(io.BytesIO(data))
    texts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            texts.append(" | ".join(cell.text for cell in row.cells))
    return [("", "\n".join(texts))]


def pptx_pages(data):
    from pptx import Presentation
    deck = Presentation(io.BytesIO(data))
    pages = []
    for number, slide in enumerate(deck.slides, start=1):
        texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]
        if slide.has_notes_slide:
            texts.append(slide.notes_slide.notes_text_frame.text)
        pages.append((f"слайд {number}", "\n".join(texts)))
    return pages


READERS = {".pdf": pdf_pages, ".docx": docx_pages, ".pptx": pptx_pages}


def file_pages(filename, stored_name):
    path = db.UPLOADS / stored_name
    extension = os.path.splitext(filename.lower())[1]
    if not path.exists():
        return []
    data = path.read_bytes()
    if extension in (".txt", ".md"):
        return [("", data.decode("utf-8", errors="ignore"))]
    reader = READERS.get(extension)
    if not reader:
        return []
    try:
        return reader(data)
    except Exception:
        return []


def split(text):
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n|\n(?=[-•*\d])", text) if part.strip()]
    chunks, current = [], ""
    for paragraph in paragraphs:
        pieces = [paragraph] if len(paragraph) <= CHUNK_CHARS else re.split(r"(?<=[.!?])\s+", paragraph)
        for piece in pieces:
            if current and len(current) + len(piece) > CHUNK_CHARS:
                chunks.append(current)
                current = ""
            current = (current + "\n" + piece).strip()
    if current:
        chunks.append(current)
    return [chunk for chunk in chunks if len(chunk) > 30]


def course_sources(course_id):
    sources = []
    materials = db.select(
        "select m.id, m.title, m.kind, m.content, m.max_points from materials m join topics t on t.id = m.topic_id "
        "where t.course_id = %s and m.ai_on", (course_id,))
    by_id = {material["id"]: material for material in materials}
    for material in materials:
        sources.append({
            "key": f"m{material['id']}", "material": material, "title": material["title"],
            "fingerprint": hashlib.sha1((material["title"] + material["content"]).encode()).hexdigest(),
            "pages": lambda material=material: [("", material["content"])],
        })
    if by_id:
        attachments = db.select(
            "select id, material_id, filename, stored_name, size from attachments where material_id = any(%s)",
            (list(by_id),))
        for attachment in attachments:
            sources.append({
                "key": f"a{attachment['id']}", "material": by_id[attachment["material_id"]],
                "title": attachment["filename"], "fingerprint": f"{attachment['stored_name']}:{attachment['size']}",
                "pages": lambda attachment=attachment: file_pages(attachment["filename"], attachment["stored_name"]),
            })
        recordings = db.select(
            "select id, material_id, title, segments from recordings where material_id = any(%s) and shared",
            (list(by_id),))
        for recording in recordings:
            text = " ".join(item["text"] for item in recording["segments"])
            sources.append({
                "key": f"r{recording['id']}", "material": by_id[recording["material_id"]],
                "title": "Запис: " + recording["title"],
                "fingerprint": hashlib.sha1(text.encode()).hexdigest(),
                "pages": lambda text=text: [("", text)],
            })
    return sources


def ensure_index(course_id):
    # The advisory lock keeps app instances from indexing the same course at once
    with _index_lock, db.connect() as conn:
        conn.execute("select pg_advisory_lock(2, %s)", (course_id,))
        sources = course_sources(course_id)
        indexed = {row["source_key"]: row["fingerprint"] for row in db.select(
            "select source_key, fingerprint from ai_sources where course_id = %s", (course_id,))}
        keys = {source["key"] for source in sources}
        for key in set(indexed) - keys:
            db.execute("delete from ai_chunks where course_id = %s and source_key = %s", (course_id, key))
            db.execute("delete from ai_sources where course_id = %s and source_key = %s", (course_id, key))
        for source in sources:
            if indexed.get(source["key"]) == source["fingerprint"]:
                continue
            rows = [(locator, chunk) for locator, text in source["pages"]() for chunk in split(text)]
            vectors = embed([source["title"] + "\n" + chunk for _, chunk in rows]) if rows else []
            db.execute("delete from ai_chunks where course_id = %s and source_key = %s", (course_id, source["key"]))
            for (locator, chunk), vector in zip(rows, vectors):
                chunk_id = db.insert(
                    "insert into ai_chunks (course_id, source_key, material_id, title, locator, text, embedding) "
                    "values (%s, %s, %s, %s, %s, %s, %s)",
                    (course_id, source["key"], source["material"]["id"], source["title"], locator, chunk,
                     vector.tolist()))
                if db.pgvector:
                    db.execute("update ai_chunks set embedding_v = %s::vector where id = %s", (as_vector(vector), chunk_id))
            db.execute(
                "insert into ai_sources (course_id, source_key, fingerprint) values (%s, %s, %s) "
                "on conflict (course_id, source_key) do update set fingerprint = excluded.fingerprint",
                (course_id, source["key"], source["fingerprint"]))


STOP_WORDS = {"що", "таке", "як", "чому", "коли", "для", "про", "або", "які", "який", "яка", "мені", "розкажи",
              "поясни", "the", "and", "what", "how", "why", "does", "this", "that", "with", "about", "explain"}


def keywords(text):
    return {word for word in re.findall(r"\w+", text.lower()) if len(word) >= 3 and word not in STOP_WORDS}


def as_vector(vector):
    return "[" + ",".join(f"{value:.6f}" for value in vector) + "]"


COLUMNS = ("c.id, c.material_id, c.title, c.locator, c.text, m.title as material_title, m.kind, m.max_points "
           "from ai_chunks c join materials m on m.id = c.material_id where c.course_id = %s")


def candidates(course_id, question_vector):
    if db.pgvector:
        rows = db.select(f"select 1 - (c.embedding_v <=> %s::vector) as similarity, {COLUMNS} "
                         "order by c.embedding_v <=> %s::vector limit 30",
                         (as_vector(question_vector), course_id, as_vector(question_vector)))
        return rows, np.array([row["similarity"] for row in rows], dtype=np.float32)
    rows = db.select(f"select c.embedding, {COLUMNS}", (course_id,))
    return rows, np.array([row["embedding"] for row in rows], dtype=np.float32).reshape(len(rows), -1) @ question_vector


def search(course_id, query, limit=5, material_id=None):
    ensure_index(course_id)
    rows, scores = candidates(course_id, embed([query])[0])
    if not rows:
        return []
    asked = keywords(query)
    scores += np.array([min(0.2, 0.1 * len(asked & keywords(row["title"] + " " + row["text"]))) for row in rows],
                       dtype=np.float32)
    if material_id:
        scores += np.array([0.05 if row["material_id"] == material_id else 0 for row in rows], dtype=np.float32)
    found = []
    for index in np.argsort(-scores)[:limit]:
        if scores[index] < MIN_SCORE:
            break
        row = dict(rows[index])
        row.pop("embedding", None)
        row.pop("similarity", None)
        row["score"] = round(float(scores[index]), 3)
        row["graded"] = row["kind"] == "lab" and row["max_points"] > 0
        found.append(row)
    return found


def source_list(chunks):
    seen, sources = set(), []
    for chunk in chunks:
        label = chunk["title"] + (f", {chunk['locator']}" if chunk["locator"] else "")
        if label not in seen:
            seen.add(label)
            sources.append({"id": chunk["material_id"], "title": label})
    return sources


def warm_up():
    try:
        model()
        for course in db.select("select id from courses"):
            ensure_index(course["id"])
    except Exception as error:
        print("RAG warm-up failed:", error)


def cited_sources(chunks, answer):
    numbers = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer or "") if 0 < int(n) <= len(chunks)})
    return source_list([chunks[n - 1] for n in numbers] if numbers else chunks[:1])


def best_sentences(text, query, count=3):
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if len(part.strip()) > 15]
    if len(parts) <= count:
        return " ".join(parts)
    scores = embed(parts) @ embed([query])[0]
    top = set(np.argsort(-scores)[:count])
    return " ".join(part for index, part in enumerate(parts) if index in top)
