import sys

if sys.version_info < (3, 10):
    sys.exit("Потрібен Python 3.10 або новіший, а запущено " + sys.version.split()[0] + ". Див. README, розділ «Запуск»")

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from fastapi import FastAPI

import admin
import agent
import ai
import announcements
import auth
import courses
import db
import discussion
import dm
import live
import notifications
import rag
import recordings
import schedule
import search
import seed
import spaces
import study
import submissions


@asynccontextmanager
async def lifespan(app):
    # Several app instances may start at once: let one create the schema and seed
    with db.connect() as conn:
        conn.execute("select pg_advisory_lock(1)")
        db.init()
        if not db.one("select id from users limit 1"):
            seed.seed()
    await live.hub.start()
    if os.environ.get("RAG_WARMUP", "1") == "1":
        threading.Thread(target=rag.warm_up, daemon=True).start()
    yield
    await live.hub.stop()


app = FastAPI(title="VNS", lifespan=lifespan)


# Load balancer health check
@app.get("/api/health")
def health():
    db.one("select 1")
    return {"ok": True}


@app.get("/")
def root():
    return {"message": "Це API платформи VNS. Сайт: http://localhost:5173, документація API: /docs"}


for module in (auth, courses, submissions, announcements, discussion, dm, spaces, study, ai, agent, recordings,
               notifications, schedule, search, admin, live):
    app.include_router(module.router)
