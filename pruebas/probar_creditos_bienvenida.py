"""Prueba aislada: 3 créditos al registrarse y reglas de la tutoría.

Ejecutar desde la raíz: .\\.venv\\Scripts\\python.exe pruebas\\probar_creditos_bienvenida.py
Nunca modifica la base real ni lee .env.
"""
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
for item in ("server.py", "src/main.py"):
    ast.parse((BASE/item).read_text(encoding="utf-8"))
ui = (BASE/"src/main.py").read_text(encoding="utf-8")
assert "Comienzas con 3 créditos gratuitos" in ui
assert "solicitar.disabled = saldo <= 0" in ui
assert "Cada solicitud reserva 1 crédito" in ui
print("INTERFAZ: avisos de créditos y bloqueo de solicitudes sin saldo verificados.")

with tempfile.TemporaryDirectory(prefix="skillswap_creditos_aislados_") as tmp:
    dest=Path(tmp)
    for filename in ("server.py", "fase4_server.py", "esco_catalogo.csv"):
        (dest/filename).write_bytes((BASE/filename).read_bytes())
    (dest/"_aislado.py").write_text('''
from fastapi.testclient import TestClient
from server import app, WELCOME_CREDITS, connect
import fase4_server
assert WELCOME_CREDITS == 3
with TestClient(app) as client:
    def reg(nombre):
        mail = nombre.lower() + "@ejemplo.test"
        r = client.post("/register", json={"name":nombre,"email":mail,"password":"Prueba12345678!"})
        assert r.status_code == 201, r.text
        assert r.json()["credits"] == 3, r.json()
        token = client.post("/login", json={"email":mail,"password":"Prueba12345678!"}).json()["access_token"]
        return mail, token
    mail1, old = reg("EstudianteInicial")
    with connect() as db:
        db.execute("UPDATE users SET credits=1 WHERE email=?",(mail1,))
        db.commit()
    mail2, new = reg("EstudianteNuevo")
    assert client.get("/me", headers={"Authorization":f"Bearer {old}"}).json()["credits"]==1
    assert client.get("/me", headers={"Authorization":f"Bearer {new}"}).json()["credits"]==3
    dupe=client.post("/register", json={"name":"Duplicado","email":mail2,"password":"Prueba12345678!"})
    assert dupe.status_code==409,dupe.text
    uri=client.get("/f4/skills",headers={"Authorization":f"Bearer {new}"}).json()[0]["uri"]
    assert client.post("/f4/my-skills", headers={"Authorization":f"Bearer {new}"},json={"uri":uri,"direction":"learn"}).status_code==201
    assert client.post("/f4/my-skills", headers={"Authorization":f"Bearer {old}"},json={"uri":uri,"direction":"teach"}).status_code==201
    tutors=client.get("/f4/matches",headers={"Authorization":f"Bearer {new}"}).json()
    r=client.post("/f4/sessions",headers={"Authorization":f"Bearer {new}"},json={"tutor_id":tutors[0]["tutor_id"],"skill_uri":uri,"note":"Prueba saldo"})
    assert r.status_code==201,r.text
    sid=r.json()["id"]
    assert client.get("/me", headers={"Authorization":f"Bearer {new}"}).json()["credits"]==2
    assert client.post(f"/f4/sessions/{sid}/cancel",headers={"Authorization":f"Bearer {new}"}).status_code==200
    assert client.get("/me", headers={"Authorization":f"Bearer {new}"}).json()["credits"]==3
    print("PRUEBA CREDITOS COMPLETADA: nuevos=3, cuenta previa intacta, reserva/devolución correctas.")
''', encoding="utf-8")
    env=os.environ.copy(); env["SKILLSWAP_DATA_DIR"]=str(dest); env.pop("GROQ_API_KEY",None)
    r=subprocess.run([sys.executable,"_aislado.py"],cwd=dest,env=env,capture_output=True,text=True,timeout=90)
    print(r.stdout)
    if r.returncode:
        print(r.stderr)
        raise SystemExit(r.returncode)
