"""SkillSwap Campus Fase 4 - extensión segura del servidor existente.
Arranque: python fase4_server.py (conservando intacto server.py).
Necesita que `server.py` contenga una aplicación FastAPI llamada `app`, y
que la API de la Fase 3 ofrezca /login y /me.
"""
from __future__ import annotations
import csv
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

from server import app  # reutilizar endpoints existentes, incl. login y /me

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "skillswap.db"
ADDON_DB = ROOT / "skillswap_fase4.db"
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
        """)
ensure_database()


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
             "tutor_confirmed":bool(r["tutor_confirmed"])} for r in rows]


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
    return {"ok":True}


app.include_router(router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
