r"""Prueba local de integración, SIN Groq y SIN tocar las bases reales.
Ejecutar desde SkillSwap_Fase1: .\.venv\Scripts\python.exe pruebas\smoke_api.py
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import io
import os
import shutil
import sys
from reportlab.pdfgen import canvas
from pypdf import PdfReader
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def pdf_ejemplo():
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer)
    for idx in range(14):
        document.drawString(45, 760 - idx * 38, "Enzimas: catalizadores biologicos. Sitio activo, sustrato, temperatura, pH. " + str(idx))
    document.save()
    return buffer.getvalue()


def check():
    with TemporaryDirectory(prefix="skillswap_smoke_") as temp:
        temp = Path(temp)
        for name in ["server.py", "fase4_server.py", "fase5_server.py", "studysprint_api.py", "studysprint_validado.py", "studysprint_calidad.py"]:
            shutil.copy2(ROOT / name, temp / name)
        (temp / "esco_catalogo.csv").write_text("uri,label,category,skill_type\nurn:test:python,Python,Programación,skill\n", encoding="utf-8")
        sys.path.insert(0, str(temp))
        os.environ["STUDYSPRINT_PILOT_DEMO"] = "0"
        import fase5_server
        import studysprint_api
        client = TestClient(fase5_server.app)
        assert client.get("/health").status_code == 200
        for name in ["ana", "carlos"]:
            created = client.post("/register", json={"name": name.title() + " Prueba",
                "email": name + "@example.test", "password": "Segura123456"})
            assert created.status_code == 201, created.text

        def logged(name):
            res = client.post("/login", json={"email": name + "@example.test", "password": "Segura123456"})
            assert res.status_code == 200, res.text
            return {"Authorization": "Bearer " + res.json()["access_token"]}

        ana, carlos = logged("ana"), logged("carlos")
        assert client.get("/plus/status", headers=ana).json()["can_generate"] is False
        pdf = pdf_ejemplo()
        blocked = client.post("/plus/generate", headers=ana,
            files={"file": ("prueba.pdf", pdf, "application/pdf")}, data={"consent": "true", "tipo": "ambos"})
        assert blocked.status_code == 403
        # Flujo Fase 4: coincidencia, aceptar tutoría, confirmar y acreditar.
        for hdr, direction in [(ana, "learn"), (carlos, "teach")]:
            response = client.post("/f4/my-skills", headers=hdr, json={"uri": "urn:test:python", "direction": direction})
            assert response.status_code == 201, response.text
        match = client.get("/f4/matches", headers=ana)
        assert match.status_code == 200 and len(match.json()) == 1
        sid = client.post("/f4/sessions", headers=ana,
            json={"tutor_id": 2, "skill_uri": "urn:test:python", "note": "Prueba"}).json()["id"]
        for hdr, action in [(carlos, "accept"), (ana, "confirm"), (carlos, "confirm")]:
            r = client.post(f"/f4/sessions/{sid}/{action}", headers=hdr)
            assert r.status_code == 200, (action, r.text)
        assert client.get("/me", headers=ana).json()["credits"] == 0
        assert client.get("/me", headers=carlos).json()["credits"] == 2
        assert client.get("/f4/sessions", headers=ana).json()[0]["status"] == "completed"
        # Piloto Plus: el módulo es independiente y no modifica saldos.
        os.environ["STUDYSPRINT_PILOT_DEMO"] = "1"
        assert client.get("/plus/status", headers=ana).json()["can_generate"] is True
        res = client.post("/plus/generate", headers=ana,
            files={"file": ("prueba.pdf", pdf, "application/pdf")}, data={"consent": "false", "tipo": "ambos"})
        assert res.status_code == 422
        # Se usa una respuesta simulada para NO llamar a Groq.
        studysprint_api.generar_con_ia = lambda paginas, tipo: studysprint_api.ss.demo_data()
        studysprint_api.evaluar_conceptos_groq = lambda conceptos, paginas, clave, modelo: (
            {i: {"respaldado": False, "pagina": 1, "motivo": "Sin cita comprobable en la demostración"}
             for i in range(1, len(conceptos)+1)}, [])
        res = client.post("/plus/generate", headers=ana,
            files={"file": ("prueba.pdf", pdf, "application/pdf")}, data={"consent": "true", "tipo": "ambos"})
        assert res.status_code == 200, res.text
        job = res.json()["job_id"]
        for tipo in ["guia", "simulacro", "solucionario"]:
            reply = client.get(f"/plus/download/{job}/{tipo}", headers=ana)
            assert reply.status_code == 200
            assert len(PdfReader(io.BytesIO(reply.content)).pages) > 0
            assert client.get(f"/plus/download/{job}/{tipo}", headers=carlos).status_code == 404
        assert client.get("/me", headers=ana).json()["credits"] == 0
        assert client.get("/me", headers=carlos).json()["credits"] == 2
        print("PRUEBA EXITOSA: acceso, tutoría, créditos, PDF y descarga protegida.")
        print("No se utilizó Groq ni se modificaron las bases de datos reales.")


if __name__ == "__main__":
    check()
