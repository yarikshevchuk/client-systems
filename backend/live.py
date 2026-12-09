import asyncio

import psycopg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

import auth
import db

router = APIRouter()


# Events go through Postgres (NOTIFY), so every app instance delivers them to its own sockets
class Hub:
    def __init__(self):
        self.sockets = {}
        self.task = None

    async def start(self):
        self.ready = asyncio.Event()
        self.task = asyncio.create_task(self.listen())
        await asyncio.wait_for(self.ready.wait(), 10)

    async def stop(self):
        self.task.cancel()

    async def connect(self, user_id, socket):
        await socket.accept()
        self.sockets.setdefault(user_id, set()).add(socket)

    def disconnect(self, user_id, socket):
        self.sockets.get(user_id, set()).discard(socket)

    async def send(self, user_ids, event):
        db.execute("delete from live_events where created_at < now() - interval '1 minute'")
        db.execute(
            "with e as (insert into live_events (user_ids, event) values (%s, %s) returning id) "
            "select pg_notify('live', id::text) from e",
            (sorted(set(user_ids)), Jsonb(jsonable_encoder(event))),
        )

    async def deliver(self, user_ids, event):
        for user_id in user_ids:
            for socket in list(self.sockets.get(user_id, ())):
                try:
                    await socket.send_json(event)
                except Exception:
                    self.disconnect(user_id, socket)

    async def listen(self):
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(db.url(), autocommit=True) as conn:
                    await conn.execute("listen live")
                    self.ready.set()
                    async for note in conn.notifies():
                        row = db.one("select user_ids, event from live_events where id = %s", (int(note.payload),))
                        if row:
                            await self.deliver(row["user_ids"], row["event"])
            except asyncio.CancelledError:
                raise
            except Exception:
                self.ready.clear()
                await asyncio.sleep(1)


hub = Hub()


@router.websocket("/ws")
async def live(socket: WebSocket, token: str = ""):
    user = auth.user_from_token(token) if token else None
    if not user:
        await socket.close(code=1008)
        return
    await hub.connect(user["id"], socket)
    try:
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(user["id"], socket)
