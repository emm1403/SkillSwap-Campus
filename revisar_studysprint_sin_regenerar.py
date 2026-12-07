"""StudySprint AI: reintenta SOLO la revisión de un borrador ya generado.

Ubicar junto a studysprint_validado.py, .env y apuntes_VPH.pdf.

Ejecutar:
  .\\.venv\\Scripts\\python.exe revisar_studysprint_sin_regenerar.py
  .\\.venv\\Scripts\\python.exe revisar_studysprint_sin_regenerar.py --solo-local
  .\\.venv\\Scripts\\python.exe revisar_studysprint_sin_regenerar.py --borrador "ruta/resultados_borrador.json" --pdf "ruta/apuntes.pdf"

No toca servidores, cuentas, créditos ni bases de datos.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

try:
    import studysprint_validado as ss
except ImportError as exc:
    raise SystemExit("Falta studysprint_validado.py en esta misma carpeta. "
                     "No se modificó ningún archivo.") from exc

RAIZ = Path(__file__).resolve().parent


def encontrar_borrador() -> Path:
    candidatos = list((RAIZ / "estudios_generados").glob("*/resultados_borrador.json"))
    if not candidatos:
        raise FileNotFoundError(
            "No encontré resultados_borrador.json dentro de estudios_generados. "
            "Utiliza --borrador con la ruta al archivo generado en la Fase 5D."
        )
    # Usar archivos _validado, no borradores de auditorías locales previas.
    elegibles = [p for p in candidatos if p.parent.name.endswith("_validado")]
    return max(elegibles or candidatos, key=lambda p: p.stat().st_mtime)


def detectar_error(exc: Exception) -> str:
    codigo = getattr(exc, "status_code", None)
    nombre = type(exc).__name__
    if codigo == 429:
        return f"{nombre} (HTTP 429): límite/cuota de Groq. Reintenta cuando se restablezca tu cuota."
    if codigo == 401:
        return f"{nombre} (HTTP 401): revisa GROQ_API_KEY dentro de .env (NO compartas la clave)."
    if codigo == 404:
        return f"{nombre} (HTTP 404): verifica el nombre del modelo configurado en GROQ_MODEL."
    if codigo == 413:
        return f"{nombre} (HTTP 413): la solicitud es demasiado grande para el servicio."
    if codigo == 400:
        return f"{nombre} (HTTP 400): la solicitud no fue aceptada; revisa los límites/formato del modelo."
    if codigo is not None:
        return f"{nombre} (HTTP {codigo}): falló la segunda revisión."
    if isinstance(exc, json.JSONDecodeError):
        return "JSONDecodeError: el revisor devolvió una respuesta JSON inválida o incompleta."
    return f"{nombre}: no se completó la revisión independiente."


def main():
    ap = argparse.ArgumentParser(description="Revisar un borrador sin generar contenido otra vez")
    ap.add_argument("--borrador", type=Path, help="Ruta de resultados_borrador.json")
    ap.add_argument("--pdf", type=Path, default=RAIZ / "apuntes_VPH.pdf",
                    help="PDF original utilizado para generar el borrador")
    ap.add_argument("--solo-local", action="store_true", help="Probar lectura y auditoría sin API")
    args = ap.parse_args()

    borrador = (args.borrador or encontrar_borrador()).resolve()
    fuente = args.pdf.resolve()
    if not borrador.is_file():
        raise FileNotFoundError(f"No existe el borrador: {borrador}")
    if not fuente.is_file():
        raise FileNotFoundError(f"No existe el PDF original: {fuente}")

    print("\nBORRADOR ENCONTRADO:", borrador)
    print("PDF ORIGINAL:", fuente)
    material, paginas, avisos_pdf = ss.leer_pdf(fuente)
    original = json.loads(borrador.read_text(encoding="utf-8"))
    datos = original.get("datos", original)
    if not isinstance(datos, dict) or not isinstance(datos.get("preguntas"), list):
        raise ValueError("El archivo no contiene una lista de preguntas reconocible")
    print("Páginas:", len(paginas), "| Preguntas conservadas:", len(datos["preguntas"]))
    print("No se volverá a generar contenido. Solo se revisará el borrador existente.")

    revision = None
    fallo = ""
    if args.solo_local:
        print("MODO LOCAL: no se enviará contenido ni se usará Groq.")
    else:
        permiso = input("¿Autorizas enviar el texto del PDF y el borrador a Groq para revisarlos? (si/no): ").strip().lower()
        if permiso not in {"si", "sí", "s"}:
            print("Cancelado: no se hizo ninguna llamada a la API.")
            return
        print("Consultando SOLO al revisor de StudySprint AI...")
        try:
            revision = ss.revisar_con_groq(material, datos, len(paginas))
            recibidas = {x.get("id") for x in revision.get("preguntas", []) if isinstance(x, dict)}
            esperadas = set(range(1, len(datos.get("preguntas", [])) + 1))
            if not esperadas.issubset(recibidas):
                raise ValueError(f"La revisión devolvió {len(recibidas)}/{len(esperadas)} identificadores de preguntas. No se considerará completa.")
            print("Segunda revisión recibida correctamente.")
        except Exception as exc:
            fallo = detectar_error(exc)
            print("\nNO SE COMPLETÓ LA REVISIÓN:", fallo)
            print("Se conservará el borrador y se generará un diagnóstico, sin publicar respuestas no verificadas.")
            revision = None

    auditoria = ss.auditar_resultados(datos, paginas, revision)
    salida = (RAIZ / "estudios_generados" /
              f"{fuente.stem}_revision_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "auditoria_revisada.json").write_text(json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")
    ss.escribir_reporte(salida / "informe_revision.txt", auditoria)
    (salida / "diagnostico.txt").write_text(
        "REINTENTO DE VALIDACION (sin regenerar contenido)\n"
        f"PDF original: {fuente.name}\nBorrador: {borrador}\n"
        f"Segunda revisión ejecutada: {revision is not None}\n"
        f"Detalle: {fallo or 'Sin error de revisión' if not args.solo_local else 'Prueba local sin Groq'}\n"
        + "\n".join("AVISO PDF: " + s for s in avisos_pdf), encoding="utf-8")

    if revision is not None:
        filtrados = ss.filtrar_aprobados(datos, auditoria)
        if filtrados.get("conceptos"):
            ss.crear_pdf(salida / "01_guia_validada.pdf", "guia", filtrados, fuente.name, avisos_pdf)
        if filtrados.get("preguntas"):
            for nom, modo in (("02_simulacro_validado.pdf", "simulacro"), ("03_solucionario_validado.pdf", "soluciones")):
                ss.crear_pdf(salida / nom, modo, filtrados, fuente.name, avisos_pdf)
        if not filtrados.get("preguntas") and not filtrados.get("conceptos"):
            print("No hay elementos aprobados: se conservan el informe y los datos, sin crear PDF vacíos.")

    print("\nRESUMEN:")
    for k in ("conceptos_aprobados", "preguntas_aprobadas", "preguntas_rechazadas", "preguntas_por_revisar", "segunda_revision_ejecutada"):
        print(" -", k + ":", auditoria["resumen"].get(k))
    print("Carpeta:", salida)
    print("No se modificaron cuentas, tutorías, créditos ni bases de datos.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("\nERROR:", type(error).__name__, str(error))
        sys.exit(1)
