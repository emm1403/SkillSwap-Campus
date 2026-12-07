"""Chequeos sin iniciar Render ni consumir cuota Groq."""
from pathlib import Path
import ast
r = Path(__file__).resolve().parents[1]
required = ["deploy_web.py","server.py","fase4_server.py","fase5_server.py", "studysprint_api.py", "src/main.py", "requirements.txt", "esco_catalogo.csv"]
for name in required:
    p = r / name
    assert p.is_file(), f"Falta archivo del proyecto: {name}"
for name in ["deploy_web.py","server.py","fase4_server.py","studysprint_api.py","studysprint_validado.py","studysprint_documentos.py","studysprint_avanzado.py","src/main.py"]:
    ast.parse((r/name).read_text(encoding="utf-8"),filename=name)
web=(r/"deploy_web.py").read_text(encoding="utf-8")
assert web.index('app.mount("/api"') < web.index('flet_fastapi.app('), "API debe montarse primero"
client=(r/"src/main.py").read_text(encoding="utf-8")
assert 'os.getenv("SKILLSWAP_API_URL"' in client
assert 'ft.run(main)' in client
for name in ["server.py","fase4_server.py","studysprint_api.py"]:
    assert 'SKILLSWAP_DATA_DIR' in (r/name).read_text(encoding="utf-8"), f"No hay almacenamiento persistente en {name}"
ignore=(r/".gitignore").read_text(encoding="utf-8")
for s in [".env", "*.db", "*.sqlite3", "estudios_generados/", ".venv/"]:
    assert s in ignore, f"Falta excluir {s}"
print("PREPARACIÓN WEB VALIDADA: código compila y la estructura de despliegue está completa.")
print("PENDIENTE: prueba real con flet[web], validación en Render y datos de demo.")
