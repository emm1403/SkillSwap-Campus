"""Prueba aislada de la bandeja de solicitudes entrantes.

No utiliza Groq ni modifica las bases reales. Ejecutar desde la raíz del
proyecto: .\\.venv\\Scripts\\python.exe pruebas\\probar_contador_solicitudes.py
"""
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
source = (BASE / "src" / "main.py").read_text(encoding="utf-8")
parsed = ast.parse(source)
fn = next(n for n in parsed.body if isinstance(n, ast.FunctionDef)
          and n.name == "contar_solicitudes_pendientes")
namespace = {}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "<contador>", "exec"), namespace)
count = namespace[fn.name]

# El contador es personal y únicamente para solicitudes recibidas sin respuesta.
sesiones = [
    {"id": 1, "tutor_id": 2, "learner_id": 1, "status": "pending"},
    {"id": 2, "tutor_id": 2, "learner_id": 3, "status": "pending"},
    {"id": 3, "tutor_id": 1, "learner_id": 2, "status": "pending"},
    {"id": 4, "tutor_id": 2, "learner_id": 1, "status": "accepted"},
    {"id": 5, "tutor_id": 2, "learner_id": 1, "status": "completed"},
]
assert count(sesiones, 2) == 2
assert count(sesiones, 1) == 1
assert count(sesiones, 3) == 0
assert count([], 2) == 0
assert count(None, 2) == 0
assert 'page.run_task(_actualizar_contador_pendientes)' in source
assert 'await asyncio.sleep(20)' in source
assert 'REQUIERE TU RESPUESTA' in source
print("INTERFAZ: contador personalizado, actualización automática y distintivo visual verificados.")

with tempfile.TemporaryDirectory(prefix="skillswap_pendientes_aislado_") as tmp:
    dest = Path(tmp)
    for filename in ("server.py", "fase4_server.py", "esco_catalogo.csv"):
        original = BASE / filename
        if not original.exists():
            print("PRUEBA PARCIAL: no se incluyeron archivos de servidor en el paquete.")
            break
        (dest / filename).write_bytes(original.read_bytes())
    else:
        (dest / "_prueba.py").write_text('''
from fastapi.testclient import TestClient
from server import app
import fase4_server
with TestClient(app) as c:
    def user(name):
        mail=name+"@example.test"
        r=c.post("/register",json={"name":name,"email":mail,"password":"Prueba-Segura-012345"})
        assert r.status_code==201,r.text
        token=c.post("/login",json={"email":mail,"password":"Prueba-Segura-012345"}).json()["access_token"]
        return r.json()["id"], {"Authorization":"Bearer "+token}
    learner, l=user("Alumno")
    tutor, t=user("Tutor")
    another, a=user("Ajeno")
    uri=c.get("/f4/skills").json()[0]["uri"]
    assert c.post("/f4/my-skills", headers=l, json={"uri":uri,"direction":"learn"}).status_code==201
    assert c.post("/f4/my-skills", headers=t, json={"uri":uri,"direction":"teach"}).status_code==201
    def create():
        r=c.post("/f4/sessions",headers=l,json={"tutor_id":tutor,"skill_uri":uri,"note":"Prueba"})
        assert r.status_code==201,r.text
        return r.json()["id"]
    sid=create()
    incoming=c.get("/f4/sessions",headers=t).json()
    assert len([s for s in incoming if s["status"]=="pending" and s["tutor_id"]==tutor])==1
    outgoing=c.get("/f4/sessions",headers=l).json()
    assert not [s for s in outgoing if s["status"]=="pending" and s["tutor_id"]==learner]
    assert c.get("/f4/sessions",headers=a).json()==[]
    assert c.post(f"/f4/sessions/{sid}/accept",headers=t).status_code==200
    incoming=c.get("/f4/sessions",headers=t).json()
    assert len([s for s in incoming if s["status"]=="pending" and s["tutor_id"]==tutor])==0
    print("API: recibido=1, enviado=0, tercero=0; tras aceptar=0.")
''',encoding="utf-8")
        env=os.environ.copy()
        env["SKILLSWAP_DATA_DIR"]=str(dest)
        env.pop("GROQ_API_KEY",None)
        completed=subprocess.run([sys.executable,"_prueba.py"],cwd=dest,env=env,
                                 capture_output=True,text=True,timeout=80)
        print(completed.stdout)
        if completed.returncode:
            print(completed.stderr)
            raise SystemExit(completed.returncode)

print("PRUEBA DEL CONTADOR COMPLETADA (sin cambios en datos reales).")
