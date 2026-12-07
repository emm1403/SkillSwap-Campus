"""SkillSwap Campus Fase 4 - extensión segura del servidor existente.
Arranque: python fase4_server.py (conservando intacto server.py).
Necesita que `server.py` contenga una aplicación FastAPI llamada `app`, y
que la API de la Fase 3 ofrezca /login y /me.
"""
from __future__ import annotations
import asyncio
import csv
import json
import threading
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from contextlib import contextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from server import app  # reutilizar endpoints existentes, incl. login y /me

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("SKILLSWAP_DATA_DIR") or ROOT)
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE = DATA_DIR / "skillswap.db"
ADDON_DB = DATA_DIR / "skillswap_fase4.db"
ESCO_CSV = ROOT / "esco_catalogo.csv"

if not ESCO_CSV.exists():
    raise RuntimeError("Falta esco_catalogo.csv junto a fase4_server.py")

skills = {}
with ESCO_CSV.open(encoding="utf-8-sig", newline="") as infile:
    for row in csv.DictReader(infile):
        uri = row.get("uri", "").strip()
        if uri:
            skills[uri] = {"uri": uri, "label": row.get("label", "").strip(),
                           "category": row.get("category", "").strip()}


def ensure_database():
    with sqlite3.connect(ADDON_DB) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS skill_choices (
            user_id INTEGER NOT NULL,
            skill_uri TEXT NOT NULL,
            direction TEXT NOT NULL CHECK(direction IN ('teach','learn')),
            PRIMARY KEY(user_id,skill_uri,direction)
        );
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            learner_id INTEGER NOT NULL,
            tutor_id INTEGER NOT NULL,
            skill_uri TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            learner_confirmed INTEGER NOT NULL DEFAULT 0,
            tutor_confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS session_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_session_messages_id
        ON session_messages(session_id, id);
        """)
        # Migración automática no destructiva: no borra tutorías existentes.
        columns = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
        updates = {
            "meeting_datetime": "TEXT NOT NULL DEFAULT ''",
            "meeting_mode": "TEXT NOT NULL DEFAULT ''",
            "meeting_url": "TEXT NOT NULL DEFAULT ''",
            "meeting_place": "TEXT NOT NULL DEFAULT ''",
            "meeting_proposed_by": "INTEGER",
            "meeting_confirmed": "INTEGER NOT NULL DEFAULT 0",
            "meeting_updated_at": "TEXT",
        }
        for key, sql_type in updates.items():
            if key not in columns:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {key} {sql_type}")
ensure_database()


# Eventos en vivo: los datos de los mensajes NO viajan por el canal de avisos.
# Cada ventana recibe la señal y consulta el historial mediante su token HTTP.
# Se utiliza un solo proceso Uvicorn; para varios workers sería necesario Redis.
class SessionLiveHub:
    def __init__(self):
        self._lock = threading.RLock()
        self._rooms = {}  # session_id -> set[(websocket, loop)]

    def join(self, sid, socket):
        entry = (socket, asyncio.get_running_loop())
        with self._lock:
            self._rooms.setdefault(sid, set()).add(entry)
        return entry

    def leave(self, sid, entry):
        with self._lock:
            members = self._rooms.get(sid)
            if members is not None:
                members.discard(entry)
                if not members:
                    self._rooms.pop(sid, None)

    def notify(self, sid, event):
        with self._lock:
            members = tuple(self._rooms.get(sid, ()))
        for socket, loop in members:
            if loop.is_closed():
                continue
            try:
                task = asyncio.run_coroutine_threadsafe(
                    socket.send_json({"type": event, "session_id": sid}), loop
                )
                # Consumir excepciones de una conexión que ya se haya cerrado.
                def done(future):
                    try:
                        future.result()
                    except Exception:
                        pass
                task.add_done_callback(done)
            except RuntimeError:
                pass


live_hub = SessionLiveHub()


def notify_live(session_id: int, event: str):
    live_hub.notify(session_id, event)


def attach_connection():
    if not DATABASE.exists():
        raise HTTPException(status_code=503, detail="No se encuentra skillswap.db de las fases anteriores")
    conn = sqlite3.connect(DATABASE, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("ATTACH DATABASE ? AS phase4", (str(ADDON_DB),))
    return conn


@contextmanager
def tx():
    conn = attach_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


async def get_user(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Inicia sesión para continuar")
    # Autentica utilizando exactamente el endpoint /me que ya funciona.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        response = await client.get("/me", headers={"Authorization": authorization})
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Sesión inválida o vencida")
    user = response.json()
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise HTTPException(status_code=500, detail="Respuesta inesperada de /me")
    return user


class SkillSelection(BaseModel):
    uri: str
    direction: str


class RequestSession(BaseModel):
    tutor_id: int
    skill_uri: str
    note: str = ""


router = APIRouter(prefix="/f4", tags=["Fase 4 · Tutorías"])


@router.get("/skills")
def catalog(search: str = "", limit: int = Query(30, ge=1, le=100)):
    q = search.casefold().strip()
    items = [row for row in skills.values() if q in row["label"].casefold() or q in row["category"].casefold()]
    return items[:limit]


@router.get("/my-skills")
def my_skills(user=Depends(get_user)):
    with attach_connection() as c:
        rows = c.execute("SELECT skill_uri,direction FROM phase4.skill_choices WHERE user_id=? ORDER BY direction,skill_uri", (user["id"],)).fetchall()
    return [{**skills[r["skill_uri"]],"direction":r["direction"]} for r in rows if r["skill_uri"] in skills]


@router.post("/my-skills", status_code=201)
def add_skill(body: SkillSelection, user=Depends(get_user)):
    if body.uri not in skills or body.direction not in ("teach", "learn"):
        raise HTTPException(400, "Habilidad o tipo de registro no válido")
    with tx() as c:
        c.execute("INSERT OR IGNORE INTO phase4.skill_choices(user_id,skill_uri,direction) VALUES(?,?,?)", (user["id"],body.uri,body.direction))
    return {"ok":True}


@router.delete("/my-skills")
def remove_skill(uri: str, direction: str, user=Depends(get_user)):
    if direction not in ("teach", "learn"):
        raise HTTPException(400,"Tipo no válido")
    with tx() as c:
        c.execute("DELETE FROM phase4.skill_choices WHERE user_id=? AND skill_uri=? AND direction=?", (user["id"],uri,direction))
    return {"ok":True}


def users_table(conn):
    # En las primeras fases se utilizó una tabla usuarios con id/name/email/credits.
    for table in ("users", "usuarios", "students", "estudiantes"):
        matches = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if matches:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if {"id", "credits"}.issubset(cols):
                return table, cols
    raise HTTPException(503, "No se encontró tabla de usuarios compatible en skillswap.db. Comparte tu server.py para adaptar la actualización.")


@router.get("/matches")
def matches(user=Depends(get_user)):
    with attach_connection() as c:
        table, cols = users_table(c)
        name_column = "name" if "name" in cols else ("nombre" if "nombre" in cols else None)
        if not name_column:
            raise HTTPException(503,"No se encuentra la columna de nombres")
        # Solo candidatos que enseñan aquello que el usuario ya señaló como deseado.
        sql = f"""SELECT DISTINCT s.user_id AS tutor_id, u.{name_column} AS name,s.skill_uri
            FROM phase4.skill_choices s
            JOIN phase4.skill_choices my ON my.skill_uri=s.skill_uri AND my.user_id=? AND my.direction='learn'
            JOIN {table} u ON u.id=s.user_id
            WHERE s.direction='teach' AND s.user_id != ? ORDER BY name"""
        rows = c.execute(sql, (user["id"], user["id"])).fetchall()
    return [{"tutor_id":r["tutor_id"],"name":r["name"], **skills[r["skill_uri"]]} for r in rows if r["skill_uri"] in skills]


@router.post("/sessions", status_code=201)
def request_session(body: RequestSession, user=Depends(get_user)):
    uid = user["id"]
    if uid == body.tutor_id or body.skill_uri not in skills:
        raise HTTPException(400,"Solicitud no válida")
    with tx() as c:
        table, _ = users_table(c)
        owns_interest = c.execute("SELECT 1 FROM phase4.skill_choices WHERE user_id=? AND skill_uri=? AND direction='learn'",(uid,body.skill_uri)).fetchone()
        can_teach = c.execute("SELECT 1 FROM phase4.skill_choices WHERE user_id=? AND skill_uri=? AND direction='teach'",(body.tutor_id,body.skill_uri)).fetchone()
        if not owns_interest or not can_teach:
            raise HTTPException(400,"No existe una coincidencia válida")
        learner = c.execute(f"SELECT credits FROM {table} WHERE id=?",(uid,)).fetchone()
        if not learner or learner["credits"] < 1:
            raise HTTPException(400,"No tienes créditos disponibles")
        c.execute(f"UPDATE {table} SET credits=credits-1 WHERE id=? AND credits>=1",(uid,))
        cursor=c.execute("INSERT INTO phase4.sessions(learner_id,tutor_id,skill_uri,note) VALUES(?,?,?,?)",(uid,body.tutor_id,body.skill_uri,body.note[:300]))
        sid=cursor.lastrowid
    return {"id":sid,"status":"pending","message":"Solicitud enviada; 1 crédito reservado"}


@router.get("/sessions")
def list_sessions(user=Depends(get_user)):
    with attach_connection() as c:
        table, cols = users_table(c)
        name_column = "name" if "name" in cols else "nombre"
        rows=c.execute(f"""SELECT s.*,l.{name_column} AS learner_name,t.{name_column} AS tutor_name
            FROM phase4.sessions s
            JOIN {table} l ON l.id=s.learner_id
            JOIN {table} t ON t.id=s.tutor_id
            WHERE learner_id=? OR tutor_id=? ORDER BY s.id DESC""",(user["id"],user["id"])).fetchall()
    return [{"id":r["id"],"learner_id":r["learner_id"],"tutor_id":r["tutor_id"],
             "learner_name":r["learner_name"],"tutor_name":r["tutor_name"],
             "skill":skills.get(r["skill_uri"],{}).get("label",r["skill_uri"]),
             "status":r["status"],"note":r["note"],"learner_confirmed":bool(r["learner_confirmed"]),
             "tutor_confirmed":bool(r["tutor_confirmed"]),
             "meeting_datetime":r["meeting_datetime"],
             "meeting_mode":r["meeting_mode"],
             "meeting_confirmed":bool(r["meeting_confirmed"])} for r in rows]


@router.post("/sessions/{session_id}/{action}")
def update_session(session_id:int, action:str, user=Depends(get_user)):
    if action not in ("accept","reject","cancel","confirm"):
        raise HTTPException(400,"Acción no válida")
    with tx() as c:
        table, _ = users_table(c)
        r=c.execute("SELECT * FROM phase4.sessions WHERE id=?",(session_id,)).fetchone()
        if not r or user["id"] not in (r["learner_id"],r["tutor_id"]):
            raise HTTPException(404,"Tutoría no encontrada")
        role="tutor" if user["id"]==r["tutor_id"] else "learner"
        status=r["status"]
        if action=="accept" and status=="pending" and role=="tutor":
            c.execute("UPDATE phase4.sessions SET status='accepted' WHERE id=?",(session_id,))
        elif action in ("cancel","reject") and status in ("pending","accepted") and ((action=="cancel" and role=="learner") or (action=="reject" and role=="tutor")):
            c.execute("UPDATE phase4.sessions SET status=? WHERE id=?",("cancelled" if action=="cancel" else "rejected",session_id))
            c.execute(f"UPDATE {table} SET credits=credits+1 WHERE id=?",(r["learner_id"],))
        elif action=="confirm" and status=="accepted":
            flag = "tutor_confirmed" if role=="tutor" else "learner_confirmed"
            if not r[flag]:
                c.execute(f"UPDATE phase4.sessions SET {flag}=1 WHERE id=?",(session_id,))
            other = "learner_confirmed" if role=="tutor" else "tutor_confirmed"
            if r[other]:
                c.execute("UPDATE phase4.sessions SET status='completed' WHERE id=? AND status='accepted'",(session_id,))
                c.execute(f"UPDATE {table} SET credits=credits+1 WHERE id=?",(r["tutor_id"],))
        else:
            raise HTTPException(400,"Acción incompatible con el estado actual")
    notify_live(session_id, "status")
    return {"ok":True}


# ---- Coordinación privada por tutoría (mensajes + propuesta de reunión) ----
# Hora local del piloto Ecuador. Ambos usuarios ven el mismo huso horario.
MEETING_TZ = timezone(timedelta(hours=-5), name="America/Guayaquil")
ACTIVE_STATUSES = ("pending", "accepted")


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=1000)


class ScheduleInput(BaseModel):
    meeting_datetime: str = Field(min_length=16, max_length=16)
    meeting_mode: str = Field(pattern="^(virtual|presencial)$")
    meeting_url: str = Field(default="", max_length=500)
    meeting_place: str = Field(default="", max_length=200)


def _authorized_session(c, sid: int, uid: int):
    record = c.execute("SELECT * FROM phase4.sessions WHERE id=?", (sid,)).fetchone()
    if record is None or uid not in (record["learner_id"], record["tutor_id"]):
        raise HTTPException(404, "Tutoría no encontrada")
    return record


def _active_session(record):
    if record["status"] not in ACTIVE_STATUSES:
        raise HTTPException(409, "Esta tutoría está cerrada. La coordinación es de solo lectura")


@router.get("/sessions/{session_id}/coordination")
def read_coordination(session_id: int, user=Depends(get_user)):
    with attach_connection() as c:
        rec = _authorized_session(c, session_id, user["id"])
        latest = c.execute("""SELECT id, author_id, content, created_at
            FROM phase4.session_messages WHERE session_id=?
            ORDER BY id DESC LIMIT 100""", (session_id,)).fetchall()
        table, cols = users_table(c)
        names = {r["id"]: r["name"] for r in c.execute(
            f"SELECT id, {'name' if 'name' in cols else 'nombre'} AS name FROM {table} "
            "WHERE id IN (?, ?)", (rec["learner_id"], rec["tutor_id"])).fetchall()}
        return {
            "session_id": session_id,
            "status": rec["status"],
            "skill": skills.get(rec["skill_uri"], {}).get("label", rec["skill_uri"]),
            "learner_id": rec["learner_id"],
            "tutor_id": rec["tutor_id"],
            "learner_name": names.get(rec["learner_id"], "Estudiante"),
            "tutor_name": names.get(rec["tutor_id"], "Tutor"),
            "meeting_datetime": rec["meeting_datetime"],
            "meeting_mode": rec["meeting_mode"],
            "meeting_url": rec["meeting_url"],
            "meeting_place": rec["meeting_place"],
            "meeting_proposed_by": rec["meeting_proposed_by"],
            "meeting_confirmed": bool(rec["meeting_confirmed"]),
            "timezone": "America/Guayaquil",
            "messages": [dict(r) | {"author_name": names.get(r["author_id"], "Participante")}
                         for r in reversed(latest)],
        }


@router.post("/sessions/{session_id}/coordination/messages", status_code=201)
def send_message(session_id: int, body: MessageInput, user=Depends(get_user)):
    content = body.content.strip()
    if not content:
        raise HTTPException(422, "Escribe un mensaje")
    with tx() as c:
        rec = _authorized_session(c, session_id, user["id"])
        _active_session(rec)
        count = c.execute("SELECT COUNT(*) FROM phase4.session_messages WHERE session_id=?", (session_id,)).fetchone()[0]
        if count >= 500:
            raise HTTPException(429, "Se alcanzó el máximo de mensajes de esta tutoría")
        cursor = c.execute("INSERT INTO phase4.session_messages(session_id,author_id,content) "
                           "VALUES(?,?,?)", (session_id, user["id"], content))
    notify_live(session_id, "message")
    return {"ok": True, "id": cursor.lastrowid}


@router.post("/sessions/{session_id}/coordination/schedule")
def propose_schedule(session_id: int, body: ScheduleInput, user=Depends(get_user)):
    try:
        when = datetime.strptime(body.meeting_datetime, "%Y-%m-%d %H:%M")
    except ValueError:
        raise HTTPException(422, "Usa fecha y hora AAAA-MM-DD HH:MM") from None
    if when.replace(tzinfo=MEETING_TZ) <= datetime.now(MEETING_TZ):
        raise HTTPException(422, "La reunión debe programarse para una fecha futura")
    url = body.meeting_url.strip()
    place = body.meeting_place.strip()
    if body.meeting_mode == "virtual":
        if place:
            raise HTTPException(422, "La modalidad virtual no necesita lugar físico")
        if url:
            parsed = urlparse(url)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                    or parsed.password or any(ch.isspace() for ch in url)):
                raise HTTPException(422, "El enlace de videollamada debe utilizar HTTPS")
        place = ""
    else:
        if not place:
            raise HTTPException(422, "Indica el lugar de la reunión presencial")
        if url:
            raise HTTPException(422, "Una reunión presencial no necesita enlace de videollamada")
        url = ""
    with tx() as c:
        rec = _authorized_session(c, session_id, user["id"])
        _active_session(rec)
        if rec["learner_confirmed"] or rec["tutor_confirmed"]:
            raise HTTPException(409, "La tutoría ya fue confirmada como realizada")
        c.execute("""UPDATE phase4.sessions SET meeting_datetime=?, meeting_mode=?,
              meeting_url=?, meeting_place=?, meeting_proposed_by=?, meeting_confirmed=0,
              meeting_updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                  (body.meeting_datetime, body.meeting_mode, url, place, user["id"], session_id))
    notify_live(session_id, "schedule")
    return {"ok": True, "message": "Propuesta guardada. Esperando confirmación de la otra persona"}


@router.post("/sessions/{session_id}/coordination/schedule/confirm")
def confirm_schedule(session_id: int, user=Depends(get_user)):
    with tx() as c:
        rec = _authorized_session(c, session_id, user["id"])
        _active_session(rec)
        if not rec["meeting_datetime"]:
            raise HTTPException(409, "Aún no se ha propuesto una reunión")
        if rec["meeting_proposed_by"] == user["id"]:
            raise HTTPException(409, "La propuesta debe confirmarla la otra persona")
        if rec["meeting_confirmed"]:
            return {"ok": True, "message": "Reunión ya confirmada"}
        if datetime.strptime(rec["meeting_datetime"], "%Y-%m-%d %H:%M").replace(tzinfo=MEETING_TZ) <= datetime.now(MEETING_TZ):
            raise HTTPException(409, "La fecha ya pasó. Propongan otra reunión")
        c.execute("UPDATE phase4.sessions SET meeting_confirmed=1 WHERE id=?", (session_id,))
    notify_live(session_id, "schedule")
    return {"ok": True, "message": "Fecha y modalidad confirmadas por ambos participantes"}


app.include_router(router)


@app.websocket("/f4/sessions/{session_id}/live")
async def coordination_live(websocket: WebSocket, session_id: int):
    """Notificaciones autenticadas para una tutoría; sin exponer tokens en URLs."""
    await websocket.accept()
    entry = None
    try:
        try:
            auth_msg = await asyncio.wait_for(websocket.receive_json(), timeout=12)
            key = auth_msg.get("token") if isinstance(auth_msg, dict) else None
            if not isinstance(key, str) or not (16 <= len(key) <= 1024):
                await websocket.close(code=4401, reason="Sesión no válida")
                return
            # Reusar exactamente la verificación de sesiones de /me.
            user = await get_user(authorization="Bearer " + key)
            uid = user["id"]
            # Comprobar de nuevo en la API para cada lectura y escritura.
            with attach_connection() as conn:
                _authorized_session(conn, session_id, uid)
        except (HTTPException, ValueError, TypeError):
            await websocket.close(code=4403, reason="Acceso denegado")
            return
        except asyncio.TimeoutError:
            await websocket.close(code=4401, reason="Autenticación requerida")
            return
        entry = live_hub.join(session_id, websocket)
        await websocket.send_json({"type": "connected", "session_id": session_id})
        while True:
            # WebSocket queda abierto. El cliente no necesita hacer polling.
            incoming = await websocket.receive_text()
            if incoming == "ping":
                await websocket.send_json({"type": "pong"})
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        if entry is not None:
            live_hub.leave(session_id, entry)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
