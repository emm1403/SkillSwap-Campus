"""Historial aislado de cuestionarios, independiente de cuentas y créditos.

Los intentos se almacenan en un SQLite NUEVO en estudios_generados/plus_integrado.
No usa la base de datos de SkillSwap y no contiene credenciales.
"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import contextmanager, closing
from pathlib import Path
import json
import re
import secrets
import sqlite3

HISTORY_NAME = 'historial_examenes.sqlite3'
ID_PATTERN = re.compile(r'^[0-9a-f]{24}$')


def _conectar(base: Path):
    base.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(base / HISTORY_NAME, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute('''CREATE TABLE IF NOT EXISTS intentos (
        intento_id TEXT PRIMARY KEY,
        usuario_id INTEGER NOT NULL,
        trabajo_id TEXT,
        modo TEXT NOT NULL,
        titulo TEXT NOT NULL,
        creado_utc TEXT NOT NULL,
        aciertos INTEGER NOT NULL,
        total_calificable INTEGER NOT NULL,
        sin_responder INTEGER NOT NULL,
        incorrectas INTEGER NOT NULL,
        abiertas_sin_calificar INTEGER NOT NULL,
        resultado_json TEXT NOT NULL
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_historial_usuario ON intentos(usuario_id, creado_utc DESC)')
    return c


@contextmanager
def _conexion(base: Path):
    """Commit or roll back and ALWAYS close the SQLite handle (Windows-safe)."""
    with closing(_conectar(base)) as conexion:
        with conexion:
            yield conexion


def guardar(base: Path, usuario_id: int, trabajo_id: str | None, titulo: str, resultado: dict) -> str:
    intento_id = secrets.token_hex(12)
    momento = datetime.now(timezone.utc).isoformat(timespec='seconds')
    modo = str(resultado.get('modo', ''))
    contenido = json.dumps(resultado, ensure_ascii=False, separators=(',', ':'))
    with _conexion(base) as conexion:
        conexion.execute('''INSERT INTO intentos
          (intento_id,usuario_id,trabajo_id,modo,titulo,creado_utc,aciertos,total_calificable,
            sin_responder,incorrectas,abiertas_sin_calificar,resultado_json)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
          (intento_id, int(usuario_id), trabajo_id, modo, str(titulo)[:300], momento,
           int(resultado['aciertos']), int(resultado['total_calificable']),
           int(resultado['sin_responder']), int(resultado['incorrectas']),
           int(resultado['abiertas_sin_calificar']), contenido))
    return intento_id


def listar(base: Path, usuario_id: int, limite: int = 30) -> list[dict]:
    with _conexion(base) as conexion:
        rows = conexion.execute('''SELECT intento_id,trabajo_id,modo,titulo,creado_utc,aciertos,
          total_calificable,sin_responder,incorrectas,abiertas_sin_calificar
          FROM intentos WHERE usuario_id=? ORDER BY creado_utc DESC, rowid DESC LIMIT ?''',
          (int(usuario_id), min(max(int(limite), 1), 100))).fetchall()
    return [dict(fila) for fila in rows]


def obtener(base: Path, usuario_id: int, intento_id: str) -> dict | None:
    if not ID_PATTERN.fullmatch(intento_id):
        return None
    with _conexion(base) as conexion:
        row = conexion.execute('''SELECT titulo,modo,trabajo_id,creado_utc,resultado_json
           FROM intentos WHERE usuario_id=? AND intento_id=?''',
           (int(usuario_id), intento_id)).fetchone()
    if row is None:
        return None
    try:
        result = json.loads(row['resultado_json'])
    except (ValueError, TypeError):
        return None
    return {'intento_id': intento_id, 'titulo': row['titulo'], 'modo': row['modo'],
            'trabajo_id': row['trabajo_id'], 'creado_utc': row['creado_utc'], 'resultado': result}
