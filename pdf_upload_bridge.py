"""Carga nativa de PDF para Flet web en SkillSwap Campus (piloto).

Los tickets aleatorios viven solo en RAM, duran 30 minutos y son de un solo uso.
No se guardan PDFs en disco ni se exponen tokens de autentificacion.
Requiere un solo proceso de servidor (Render ya usa --workers 1).
"""
from __future__ import annotations

from pathlib import PurePath
from secrets import token_urlsafe
from threading import RLock
from time import monotonic
from html import escape

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

MAX_BYTES = 8 * 1024 * 1024
TTL_SECONDS = 30 * 60
_lock = RLock()
_tickets = {}  # ticket: (deadline, payload or None)
upload_router = APIRouter()

def _cleanup(now):
    for key in [k for k, (deadline, _) in _tickets.items() if deadline < now]:
        _tickets.pop(key, None)

def create_ticket():
    with _lock:
        _cleanup(monotonic())
        ticket = token_urlsafe(32)
        _tickets[ticket] = (monotonic() + TTL_SECONDS, None)
        return ticket

def consume_ticket(ticket):
    with _lock:
        _cleanup(monotonic())
        entry = _tickets.get(ticket)
        if not entry or entry[1] is None:
            return None
        _tickets[ticket] = (entry[0], None)
        return entry[1]

def _check_ticket(ticket):
    with _lock:
        _cleanup(monotonic())
        if ticket not in _tickets:
            raise HTTPException(404, "Enlace vencido. Regresa a StudySprint y recarga la pantalla.")

def _html(body):
    return HTMLResponse("""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SkillSwap | Subir PDF</title>
<style>body{font-family:system-ui,sans-serif;background:#f4f7fc;color:#122b52;
max-width:650px;margin:7vh auto;padding:20px}main{background:white;border-radius:18px;
padding:24px;box-shadow:0 2px 18px #172b5214}h1{font-size:25px}input{display:block;
margin:25px 0;font-size:16px;max-width:100%}button{background:#174a91;color:white;
border:0;border-radius:10px;padding:14px 22px;font-size:16px;cursor:pointer}
small{color:#64758f}</style></head><body><main><h1>SkillSwap Campus</h1>"""
    + body + "</main></body></html>", headers={"Cache-Control": "no-store",
                                               "X-Content-Type-Options": "nosniff"})

@upload_router.get("/study-upload/{ticket}", response_class=HTMLResponse)
def upload_form(ticket: str):
    _check_ticket(ticket)
    return _html(
        "<p>Selecciona tus apuntes PDF para StudySprint.</p>"
        f'<form action="/study-upload/{escape(ticket, quote=True)}" method="post" enctype="multipart/form-data">'
        '<input type="file" name="file" accept=".pdf,application/pdf" required>'
        '<button type="submit">Subir PDF</button></form>'
        '<p><small>Máximo 8 MB. Utiliza documentos de prueba sin datos sensibles. '
        'El archivo permanece temporalmente en la memoria del servidor.</small></p>')

@upload_router.post("/study-upload/{ticket}", response_class=HTMLResponse)
async def upload_pdf(ticket: str, file: UploadFile = File(...)):
    _check_ticket(ticket)
    try:
        body = await file.read(MAX_BYTES + 1)
    finally:
        await file.close()
    name = str(file.filename or "").replace("\\", "/").split("/")[-1][:120]
    if not name.lower().endswith(".pdf") or not body.startswith(b"%PDF-"):
        raise HTTPException(400, "Selecciona un PDF válido.")
    if len(body) > MAX_BYTES:
        raise HTTPException(413, "El PDF excede el límite de 8 MB.")
    if not body:
        raise HTTPException(400, "El archivo está vacío.")
    with _lock:
        _cleanup(monotonic())
        entry = _tickets.get(ticket)
        if not entry:
            raise HTTPException(404, "Enlace de carga vencido")
        _tickets[ticket] = (entry[0], {"name": name, "bytes": body})
    return _html(
        f'<h2>PDF cargado: {escape(name)}</h2>'
        '<p>Regresa a la pestaña de SkillSwap y pulsa <b>Ya subí el PDF · Confirmar archivo</b>.</p>'
        '<p><small>Ya puedes cerrar esta pestaña.</small></p>')
