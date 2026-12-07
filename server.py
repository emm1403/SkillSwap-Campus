"""SkillSwap Campus — fase 2A: registro local, inicio de sesión y SQLite."""
import os
import csv
import unicodedata
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

DATA_DIR = Path(os.getenv("SKILLSWAP_DATA_DIR") or Path(__file__).resolve().parent)
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB = DATA_DIR / "skillswap.db"
ITERATIONS = 600_000
# Bonificación fija de bienvenida para nuevas cuentas del piloto.
WELCOME_CREDITS = 3
app = FastAPI(title="SkillSwap Campus API", version="0.3.0")
bearer = HTTPBearer(auto_error=False)


def connect():
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with closing(connect()) as conn, conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            credits INTEGER NOT NULL DEFAULT 3 CHECK(credits >= 0),
            premium INTEGER NOT NULL DEFAULT 0 CHECK(premium IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS skills (
            uri TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            category TEXT NOT NULL,
            skill_type TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_skills (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            skill_uri TEXT NOT NULL REFERENCES skills(uri),
            direction TEXT NOT NULL CHECK(direction IN ('teach','learn')),
            PRIMARY KEY(user_id, skill_uri, direction)
        );
        """)
        catalog = Path(__file__).resolve().parent / "esco_catalogo.csv"
        with catalog.open(encoding="utf-8-sig", newline="") as f:
            conn.executemany(
                "INSERT INTO skills(uri,label,category,skill_type) VALUES(?,?,?,?) "
                "ON CONFLICT(uri) DO UPDATE SET label=excluded.label, category=excluded.category, skill_type=excluded.skill_type",
                [(r["uri"],r["label"],r["category"],r["skill_type"]) for r in csv.DictReader(f)]
            )


@app.get("/health")
def health():
    return {"status": "ok", "app": "SkillSwap Campus", "phase": 3}


class RegisterInput(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginInput(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


def normalize_email(value):
    email = value.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Correo no válido.")
    return email


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()


def public_profile(row):
    return {"id": row["id"], "name": row["name"], "email": row["email"],
            "credits": row["credits"], "premium": bool(row["premium"])}


@app.post("/register", status_code=201)
def register(data: RegisterInput):
    name = data.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Escribe un nombre válido.")
    email = normalize_email(data.email)
    salt = secrets.token_hex(16)
    password_hash = hash_password(data.password, salt)
    try:
        with closing(connect()) as conn, conn:
            cursor = conn.execute("INSERT INTO users(name,email,salt,password_hash,credits) VALUES(?,?,?,?,?)",
                                  (name, email, salt, password_hash, WELCOME_CREDITS))
            row = conn.execute("SELECT * FROM users WHERE id=?", (cursor.lastrowid,)).fetchone()
            return public_profile(row)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Este correo ya está registrado.") from None


@app.post("/login")
def login(data: LoginInput):
    email = normalize_email(data.email)
    with closing(connect()) as conn, conn:
        row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        salt = row["salt"] if row else "0" * 32
        calculated = hash_password(data.password, salt)
        if row is None or not hmac.compare_digest(calculated, row["password_hash"]):
            raise HTTPException(401, "Credenciales incorrectas.")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO sessions VALUES(?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), row["id"], now + 86400))
        return {"access_token": token, "token_type": "bearer", "user": public_profile(row)}


@app.get("/me")
def me(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is None:
        raise HTTPException(401, "Inicia sesión primero.")
    token_hash = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    with closing(connect()) as conn:
        row = conn.execute("SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id "
                           "WHERE sessions.token_hash=? AND sessions.expires_at>?",
                           (token_hash, int(time.time()))).fetchone()
    if row is None:
        raise HTTPException(401, "Sesión inválida o vencida.")
    return public_profile(row)


def normalize_search(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold())
                   if unicodedata.category(c) != "Mn")


@app.get("/skills")
def skills(q: str = ""):
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM skills ORDER BY category,label").fetchall()
    needle = normalize_search(q.strip())
    return [dict(r) for r in rows if needle in normalize_search(r["label"] + " " + r["category"])]


from typing import Literal


class SkillInput(BaseModel):
    uri: str = Field(min_length=1, max_length=300)
    direction: Literal["teach", "learn"]
    action: Literal["add", "remove"] = "add"


@app.get("/my-skills")
def my_skills(user=Depends(me)):
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT skills.*, user_skills.direction FROM user_skills JOIN skills ON skills.uri=user_skills.skill_uri "
            "WHERE user_id=? ORDER BY direction,category,label", (user["id"],)
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/my-skills")
def change_skill(data: SkillInput, user=Depends(me)):
    with closing(connect()) as conn, conn:
        if conn.execute("SELECT 1 FROM skills WHERE uri=?", (data.uri,)).fetchone() is None:
            raise HTTPException(404, "Habilidad no encontrada.")
        values = (user["id"], data.uri, data.direction)
        if data.action == "add":
            conn.execute("INSERT OR IGNORE INTO user_skills(user_id,skill_uri,direction) VALUES(?,?,?)", values)
        else:
            conn.execute("DELETE FROM user_skills WHERE user_id=? AND skill_uri=? AND direction=?", values)
    return my_skills(user)


@app.post("/logout")
def logout(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is None:
        raise HTTPException(401, "Inicia sesión primero.")
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?",
                     (hashlib.sha256(credentials.credentials.encode()).hexdigest(),))
    return {"status": "ok"}


init_db()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
