r"""Prueba integral aislada de coordinación de tutorías, sin API externa ni datos reales.
Correr: .\.venv\Scripts\python.exe pruebas\probar_coordinacion.py
"""
from __future__ import annotations

import ast
import asyncio
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
for name in ("fase4_server.py", "src/main.py"):
    ast.parse((ROOT / name).read_text(encoding="utf-8"))
print("INTERFAZ Y SERVIDOR: sintaxis válida.")
ui = (ROOT / "src/main.py").read_text(encoding="utf-8")
assert '"coordinacion":coordinacion_view' in ui
assert 'evento_no_bloqueante(callback)' in ui
assert '"/f4/sessions/{sid}/coordination' in ui
print("FLET: pantalla de conversación integrada y llamadas no bloqueantes.")

# Ejecuta las pruebas en un subproceso porque server.py inicializa SQLite al importar.
# Se copian solo archivos públicos de código y catálogo a un espacio temporal.
with tempfile.TemporaryDirectory(prefix="skillswap_coord_test_") as d:
    dest = Path(d)
    for name in ("server.py", "fase4_server.py", "esco_catalogo.csv"):
        path = ROOT / name
        if not path.is_file():
            raise SystemExit(f"FALTA {name} en la raíz del proyecto")
        (dest / name).write_bytes(path.read_bytes())
    worker = dest / "worker.py"
    worker.write_text(r'''
import asyncio
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
from server import app
import fase4_server as f4

async def test():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        async def call(method, path, token=None, json=None):
            return await client.request(method,path,headers={"Authorization":f"Bearer {token}"} if token else {},json=json)
        for name, mail in [("Ana", "ana@ejemplo.test"),("Carlos", "carlos@ejemplo.test"),("Otra", "otra@ejemplo.test")]:
            r=await call("POST","/register",json={"name":name,"email":mail,"password":"Pass_12345678"})
            assert r.status_code==201, r.text
        tokens=[]
        for mail in ("ana@ejemplo.test","carlos@ejemplo.test","otra@ejemplo.test"):
            r=await call("POST","/login",json={"email":mail,"password":"Pass_12345678"})
            assert r.status_code==200, r.text
            tokens.append(r.json()["access_token"])
        ana,carlos,otra=tokens
        cat=(await call("GET","/f4/skills",ana)).json()
        assert cat, "Catálogo sin habilidades"
        uri=cat[0]["uri"]
        assert (await call("POST","/f4/my-skills",ana,{"uri":uri,"direction":"learn"})).status_code==201
        assert (await call("POST","/f4/my-skills",carlos,{"uri":uri,"direction":"teach"})).status_code==201
        matches=(await call("GET","/f4/matches",ana)).json()
        assert len(matches)==1
        tutor_id=matches[0]["tutor_id"]
        make=await call("POST","/f4/sessions",ana,{"tutor_id":tutor_id,"skill_uri":uri,"note":"Quiero aprender juntos"})
        assert make.status_code==201,make.text
        sid=make.json()["id"]
        base=f"/f4/sessions/{sid}/coordination"
        assert (await call("GET",base)).status_code==401
        assert (await call("GET",base,otra)).status_code==404
        assert (await call("POST",base+"/messages",otra,{"content":"Intrusión"})).status_code==404
        assert (await call("POST",base+"/messages",ana,{"content":"   "})).status_code==422
        assert (await call("POST",base+"/messages",ana,{"content":"Hola, ¿qué día te conviene?"})).status_code==201
        assert (await call("POST",base+"/messages",carlos,{"content":"El jueves me sirve, a las 4"})).status_code==201
        conv=(await call("GET",base,carlos)).json()
        assert [x["author_name"] for x in conv["messages"]]==["Ana","Carlos"]
        assert not conv["meeting_confirmed"]
        assert len(conv["messages"])==2
        future=(datetime.now(timezone(timedelta(hours=-5)))+timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
        bad={"meeting_datetime":future,"meeting_mode":"virtual","meeting_url":"http://meet.example.com/abc","meeting_place":""}
        assert (await call("POST",base+"/schedule",ana,bad)).status_code==422
        proposal={**bad,"meeting_url":"https://meet.google.com/test-demo"}
        assert (await call("POST",base+"/schedule",ana,proposal)).status_code==200
        assert (await call("POST",base+"/schedule/confirm",ana)).status_code==409
        assert (await call("POST",base+"/schedule/confirm",otra)).status_code==404
        assert (await call("POST",base+"/schedule/confirm",carlos)).status_code==200
        confirmed=(await call("GET",base,ana)).json()
        assert confirmed["meeting_confirmed"] and confirmed["meeting_url"].startswith("https://")
        assert (await call("POST",base+"/schedule",carlos,{
            "meeting_datetime":future,"meeting_mode":"presencial","meeting_place":"Biblioteca universitaria","meeting_url":""
        })).status_code==200
        changed=(await call("GET",base,ana)).json()
        assert not changed["meeting_confirmed"] and changed["meeting_url"]==""
        assert (await call("POST",base+"/schedule/confirm",ana)).status_code==200
        assert (await call("POST",f"/f4/sessions/{sid}/accept",carlos)).status_code==200
        assert (await call("POST",f"/f4/sessions/{sid}/confirm",ana)).status_code==200
        assert (await call("POST",f"/f4/sessions/{sid}/confirm",carlos)).status_code==200
        assert (await call("POST",base+"/messages",ana,{"content":"Después de terminar"})).status_code==409
        assert (await call("POST",base+"/schedule",ana,proposal)).status_code==409
        assert (await call("GET",base,ana)).status_code==200
        # Créditos: reserva 1, y al cerrar se acredita 1 al tutor; nadie más recibe pagos.
        a=(await call("GET","/me",ana)).json()
        c=(await call("GET","/me",carlos)).json()
        o=(await call("GET","/me",otra)).json()
        assert (a["credits"],c["credits"],o["credits"])==(0,2,1), (a,c,o)
        print("BACKEND: conversación privada, permisos, validación HTTPS, horario confirmado, bloqueo tras completar y créditos intactos.")
        with sqlite3.connect(f4.ADDON_DB) as conn:
            cols={r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
            assert "meeting_confirmed" in cols
            assert conn.execute("SELECT count(*) FROM session_messages").fetchone()[0]==2
        f4.ensure_database()  # migración idempotente
        with sqlite3.connect(f4.ADDON_DB) as conn:
            assert conn.execute("SELECT count(*) FROM session_messages").fetchone()[0]==2
        print("MIGRACIÓN: reinicio seguro, sin borrar historial.")

asyncio.run(test())
''', encoding='utf-8')
    env = os.environ.copy()
    env["SKILLSWAP_DATA_DIR"] = str(dest / "datos_aislados")
    result = subprocess.run([sys.executable, str(worker)], cwd=dest, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=40)
    print(result.stdout)
    if result.returncode:
        raise SystemExit(f"PRUEBA FALLÓ: código de salida {result.returncode}")
print("PRUEBA DE COORDINACIÓN COMPLETADA. Sin Groq ni cambios en bases reales.")
