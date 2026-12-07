"""Servidor unificado SkillSwap Campus: fases 2, 3, 4 y 5.

Ejecutar desde la raíz del proyecto: python fase5_server.py
No crea ni modifica tablas existentes de tutorías, cuentas o créditos.
"""
import os
import uvicorn
from dotenv import load_dotenv
from fase4_server import app
from studysprint_api import router

load_dotenv()
app.include_router(router)

if __name__ == "__main__":
    # No exponer el servidor a la red pública sin HTTPS y controles adicionales.
    uvicorn.run(app, host=os.getenv("SKILLSWAP_HOST", "127.0.0.1"), port=8000)
