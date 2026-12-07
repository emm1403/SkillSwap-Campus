"""Prueba de extremo a extremo del chat WebSocket con datos TEMPORALES.

Ejecutar desde la raíz: .\\.venv\\Scripts\\python.exe pruebas\\probar_chat_tiempo_real.py
No toca .env, tus usuarios ni las bases reales, y no usa Groq.
"""
from __future__ import annotations
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
for name in ("fase4_server.py", "src/main.py"):
    ast.parse((BASE / name).read_text(encoding="utf-8"))
ui = (BASE / "src/main.py").read_text(encoding="utf-8")
assert "websockets.connect(_live_endpoint(session_id)" in ui
assert "asyncio.to_thread(request, \"GET\"" in ui
assert "def _stop_live():" in ui
assert "Mensajes privados entre tutor y estudiante. Llegan automáticamente." in ui
print("INTERFAZ: sintaxis, reconexión y actualización automática verificadas.")

with tempfile.TemporaryDirectory(prefix="skillswap_chat_rt_") as work:
    dest = Path(work)
    for name in ("server.py", "fase4_server.py", "esco_catalogo.csv"):
        (dest / name).write_bytes((BASE / name).read_bytes())
    (dest / "probar_ws_aislado.py").write_text(r'''
import sqlite3
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from server import app, WELCOME_CREDITS
import fase4_server  # registra rutas y WebSockets

with TestClient(app) as c:
    def call(method, url, token=None, json=None):
        return c.request(method,url,headers={"Authorization":f"Bearer {token}"} if token else {},json=json)

    tokens=[]
    for name in ("Ana", "Carlos", "Intruso"):
        mail=name.lower()+"@ejemplo.test"
        r=call("POST","/register",json={"name":name,"email":mail,"password":"Pass_12345678"})
        assert r.status_code==201, r.text
        r=call("POST","/login",json={"email":mail,"password":"Pass_12345678"})
        assert r.status_code==200, r.text
        tokens.append(r.json()["access_token"])
    ana, carlos, intruso=tokens
    uri=call("GET","/f4/skills",ana).json()[0]["uri"]
    assert call("POST","/f4/my-skills",ana,{"uri":uri,"direction":"learn"}).status_code==201
    assert call("POST","/f4/my-skills",carlos,{"uri":uri,"direction":"teach"}).status_code==201
    tutor=call("GET","/f4/matches",ana).json()[0]["tutor_id"]
    r=call("POST","/f4/sessions",ana,{"tutor_id":tutor,"skill_uri":uri,"note":"Prueba real-time"})
    assert r.status_code==201, r.text
    sid=r.json()["id"]
    ws_url=f"/f4/sessions/{sid}/live"
    base=f"/f4/sessions/{sid}/coordination"

    with c.websocket_connect(ws_url) as w_bad:
        w_bad.send_json({"token": intruso})
        try:
            w_bad.receive_json()
        except WebSocketDisconnect as e:
            assert e.code in (4401,4403),e.code
        else:
            raise AssertionError("Un usuario tercero pudo abrir el socket privado")
    with c.websocket_connect(ws_url) as wa:
        wa.send_json({"token":ana})
        assert wa.receive_json()["type"]=="connected"
        with c.websocket_connect(ws_url) as wb:
            wb.send_json({"token":carlos})
            assert wb.receive_json()["type"]=="connected"
            msg=call("POST",base+"/messages",ana,{"content":"¡Hola Carlos! ¿Podemos conversar ahora?"})
            assert msg.status_code==201,msg.text
            assert wa.receive_json()["type"]=="message"
            assert wb.receive_json()["type"]=="message"
            conversation=call("GET",base,carlos).json()
            assert conversation["messages"][-1]["content"]=="¡Hola Carlos! ¿Podemos conversar ahora?"

            msg=call("POST",base+"/messages",carlos,{"content":"Sí, Ana. Podemos usar Google Meet."})
            assert msg.status_code==201,msg.text
            assert wa.receive_json()["type"]=="message"
            assert wb.receive_json()["type"]=="message"
            assert call("GET",base,intruso).status_code==404

            future=(datetime.now(timezone(timedelta(hours=-5)))+timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
            r=call("POST",base+"/schedule",ana,{"meeting_datetime":future,"meeting_mode":"virtual",
                "meeting_url":"https://meet.google.com/demo-test","meeting_place":""})
            assert r.status_code==200,r.text
            assert wa.receive_json()["type"]=="schedule"
            assert wb.receive_json()["type"]=="schedule"
            assert call("POST",base+"/schedule/confirm",carlos).status_code==200
            assert wa.receive_json()["type"]=="schedule"
            assert wb.receive_json()["type"]=="schedule"
            assert call("POST",f"/f4/sessions/{sid}/accept",carlos).status_code==200
            assert wa.receive_json()["type"]=="status"
            assert wb.receive_json()["type"]=="status"
            assert call("POST",f"/f4/sessions/{sid}/confirm",ana).status_code==200
            assert wa.receive_json()["type"]=="status"
            assert wb.receive_json()["type"]=="status"
            assert call("POST",f"/f4/sessions/{sid}/confirm",carlos).status_code==200
            assert wa.receive_json()["type"]=="status"
            assert wb.receive_json()["type"]=="status"
            assert call("POST",base+"/messages",ana,{"content":"Después de cerrar"}).status_code==409
    # Reconectar después del cierre: el historial debe permanecer en SQLite.
    with c.websocket_connect(ws_url) as restored:
        restored.send_json({"token":ana})
        assert restored.receive_json()["type"]=="connected"
        assert len(call("GET",base,ana).json()["messages"]) == 2
    c1=call("GET","/me",ana).json()["credits"]
    c2=call("GET","/me",carlos).json()["credits"]
    assert (c1,c2)==(WELCOME_CREDITS-1,WELCOME_CREDITS+1),(c1,c2)
    print("CHAT EN VIVO: dos conexiones reciben mensajes, horarios y cambios sin actualizar manualmente.")
    print("SEGURIDAD: tercer usuario bloqueado; reconexión, historial archivado y créditos intactos.")
    print("PRUEBA REALTIME COMPLETADA. Sin Groq ni cambios en datos reales.")
''', encoding='utf-8')
    env=os.environ.copy()
    env["SKILLSWAP_DATA_DIR"]=str(dest)
    # Nunca importar secretos ni servicios externos durante la prueba.
    env.pop("GROQ_API_KEY",None)
    outcome = subprocess.run([sys.executable,str(dest / "probar_ws_aislado.py")],cwd=dest,env=env,
                             capture_output=True,text=True,timeout=90)
    print(outcome.stdout)
    if outcome.returncode:
        print(outcome.stderr)
        raise SystemExit(outcome.returncode)
