"""SkillSwap Campus: FastAPI + Flet bajo un solo dominio.

Despliegue: uvicorn deploy_web:app --host 0.0.0.0 --port $PORT
El cliente Flet ejecuta las peticiones HTTP en el servidor y se conecta
internamente al backend /api, sin exponer GROQ_API_KEY al navegador.
"""
import os

import flet.fastapi as flet_fastapi

# Leer configuración ANTES de importar la interfaz principal.
# En despliegue, Render proporciona PORT. En Windows se puede definir
# SKILLSWAP_API_URL=http://127.0.0.1:8000/api para prueba unificada.
port = os.getenv("PORT", "8000")
os.environ.setdefault("SKILLSWAP_API_URL", f"http://127.0.0.1:{port}/api")

from fase5_server import app as backend  # noqa: E402
from src.main import main as flet_main  # noqa: E402

app = flet_fastapi.FastAPI(title="SkillSwap Campus", docs_url=None, redoc_url=None)

# El navegador envia el PDF a FastAPI directamente, sin depender de FilePicker web.
from pdf_upload_bridge import upload_router  # noqa: E402
app.include_router(upload_router)

@app.get("/health")
def health():
    return {"status": "ok", "app": "SkillSwap Campus", "service": "web"}

# Montar /api ANTES que /, ya que Flet maneja rutas de la SPA.
app.mount("/api", backend)
app.mount(
    "/",
    flet_fastapi.app(
        flet_main,
        app_name="SkillSwap Campus",
        app_short_name="SkillSwap",
        app_description="Enseña. Aprende. Comparte.",
    ),
)
