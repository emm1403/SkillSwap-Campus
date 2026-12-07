"""SkillSwap Campus - Fase 5E: auditoria LOCAL de un borrador ya revisado.

No conecta a Groq, no usa .env y no modifica ninguna base de datos.
Requiere studysprint_validado.py, apuntes_VPH.pdf y la carpeta
estudios_generados/.../revision_por_lotes/progreso_revision.json.

Ejecutar:
    .\\.venv\\Scripts\\python.exe auditar_studysprint_local.py
Opcional:
    ... auditar_studysprint_local.py --borrador ruta\\resultados_borrador.json --pdf ruta\\apuntes.pdf
    ... auditar_studysprint_local.py --autoprueba
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

BASE = Path(__file__).resolve().parent


def normalizar(texto: str) -> str:
    value = unicodedata.normalize("NFKD", str(texto).casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def limpiar_opcion(texto: str) -> str:
    return re.sub(r"^\s*[A-D]\s*[.)\-:]\s*", "", str(texto), flags=re.I).strip()


def traducir_a_letra(respuesta: str, opciones: list) -> str | None:
    """Solo reconoce letra literal o coincidencia COMPLETA con UNA sola opcion.

    No usa parecidos de palabras: una coincidencia parcial podría aprobar
    equivocadamente opciones similares (p. ej. Cervista HR y Cervista 16/18).
    """
    if len(opciones) != 4:
        return None
    valor = str(respuesta or "").strip()
    if re.fullmatch(r"[A-D]", valor, flags=re.I):
        return valor.upper()
    valor = normalizar(limpiar_opcion(valor))
    if not valor:
        return None
    letras = [letra for letra, opcion in zip("ABCD", opciones)
              if normalizar(limpiar_opcion(opcion)) == valor]
    return letras[0] if len(letras) == 1 else None


def testear():
    opciones = ["APTIMA HPV", "Xpert HPV", "Cobas 4800", "CareHPV"]
    assert traducir_a_letra("A", opciones) == "A"
    assert traducir_a_letra("APTIMA HPV", opciones) == "A"
    assert traducir_a_letra("A. APTIMA HPV", opciones) == "A"
    assert traducir_a_letra("Cobas 4800", opciones) == "C"
    assert traducir_a_letra("HPV", opciones) is None
    assert traducir_a_letra("Cervista HPV HR", ["Cervista HPV HR", "Cervista HPV 16/18", "CareHPV", "Xpert HPV"]) == "A"
    assert traducir_a_letra("Aptima", ["Aptima", "Aptima", "CareHPV", "Xpert HPV"]) is None
    print("AUTOPRUEBA EXITOSA: equivalencia letra-texto exacta y deteccion de respuestas ambiguas.")


def localizar_borrador(raiz: Path):
    rutas = list((raiz / "estudios_generados").glob("*/resultados_borrador.json"))
    rutas = [ruta for ruta in rutas if (ruta.parent / "revision_por_lotes" / "progreso_revision.json").is_file()]
    if not rutas:
        raise FileNotFoundError("No se encontró el borrador con progreso de revisión. Indica --borrador.")
    return max(rutas, key=lambda p: (p.parent / "revision_por_lotes" / "progreso_revision.json").stat().st_mtime)


def localizar_reglas(pdf: Path, datos: dict):
    """Anotaciones manuales EXCLUSIVAS para el ensayo VPH evaluado en el proyecto.

    No se transfieren a ningún otro documento. No equivalen a una revisión
    automática ni corrigen textos de respuestas sin autorización docente.
    """
    if pdf.name.casefold() != "apuntes_vph.pdf":
        return {}
    enunciados = [normalizar(x.get("enunciado", "")) for x in datos.get("preguntas", [])]
    if not enunciados or "vph" not in enunciados[0]:
        return {}
    return {
        1: "La referencia original apunta a página 3; la afirmación sobre la prueba más antigua está en página 2.",
        2: "Enunciado ambiguo: Cervista HPV 16/18 y Cobas 4800 permiten identificar/reportar VPH 16 y 18. Reformular.",
        3: "En la tabla 2 completa hay empate: Cervista HPV 16/18 y Xpert HPV tienen 100 % de sensibilidad NIC3.",
        9: "La fuente dice 'se ha postulado' y 'podría': evitar conclusiones absolutas sobre superioridad del ARNm.",
        10: "La evidencia propuesta es paráfrasis; sustituir por cita literal de la sección de selección, página 8."
    }


def main():
    p = argparse.ArgumentParser(description="Auditoría local StudySprint AI sin llamadas API")
    p.add_argument("--autoprueba", action="store_true")
    p.add_argument("--borrador", type=Path, help="Ruta al archivo resultados_borrador.json")
    p.add_argument("--pdf", type=Path, help="Ruta al PDF de origen (default: apuntes_VPH.pdf)")
    args = p.parse_args()
    if args.autoprueba:
        testear()
        return

    try:
        import studysprint_validado as ss
    except ImportError as err:
        raise RuntimeError("Coloca este script junto a studysprint_validado.py (Fase 5D).") from err

    borrador = args.borrador or localizar_borrador(BASE)
    pdf = args.pdf or BASE / "apuntes_VPH.pdf"
    if not borrador.is_file() or not pdf.is_file():
        raise FileNotFoundError("No se encuentra el borrador o PDF; comprueba las rutas.")
    progreso_path = borrador.parent / "revision_por_lotes" / "progreso_revision.json"
    if not progreso_path.is_file():
        raise FileNotFoundError("No se encontró progreso_revision.json en revision_por_lotes.")

    _, paginas, _ = ss.leer_pdf(pdf)
    datos = json.loads(borrador.read_text(encoding="utf-8"))
    datos = datos.get("datos", datos)
    progreso = json.loads(progreso_path.read_text(encoding="utf-8"))
    preguntas = datos.get("preguntas", [])
    revisiones = []
    equivalencias = []
    incompletos = []

    for numero, q in enumerate(preguntas, 1):
        evaluacion = progreso.get("preguntas", {}).get(str(numero))
        if not isinstance(evaluacion, dict):
            incompletos.append(numero)
            continue
        evaluacion = copy.deepcopy(evaluacion)
        evaluacion["id"] = numero
        if q.get("tipo") == "opcion_multiple":
            respuesta_original = str(evaluacion.get("respuesta_independiente", ""))
            letra = traducir_a_letra(respuesta_original, q.get("opciones", []))
            if letra:
                evaluacion["respuesta_independiente"] = letra
                if normalizar(respuesta_original) != normalizar(letra):
                    equivalencias.append(f"Pregunta {numero}: '{respuesta_original}' -> letra {letra}")
            # Si no hay equivalencia UNICA, no inventamos una letra.
        revisiones.append(evaluacion)

    revision = {"preguntas": revisiones, "conceptos": []}
    auditoria = ss.auditar_resultados(datos, paginas, revision=revision)
    reglas = localizar_reglas(pdf, datos)
    for numero, razon in reglas.items():
        if numero > len(auditoria["preguntas"]):
            continue
        item = auditoria["preguntas"][numero-1]
        item["observaciones"].append("REVISIÓN ACADÉMICA PENDIENTE: " + razon)
        # Bloqueo preventivo, aunque la comparación automática hubiera coincidido.
        item["estado"] = "REVISAR"

    resumen = auditoria["resumen"]
    resumen["preguntas_aprobadas"] = sum(q["estado"] == "APROBADA" for q in auditoria["preguntas"])
    resumen["preguntas_rechazadas"] = sum(q["estado"] == "RECHAZADA" for q in auditoria["preguntas"])
    resumen["preguntas_por_revisar"] = sum(q["estado"] == "REVISAR" for q in auditoria["preguntas"])
    resumen["segunda_revision_ejecutada"] = len(revisiones) == len(preguntas)
    resumen["conceptos_revisados"] = 0
    resumen["aviso"] = "El revisor es automático; los conceptos y las preguntas no están validados por un docente."
    resumen["respuestas_texto_convertidas"] = len(equivalencias)

    salida = borrador.parent / "revision_local_5E"
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "auditoria_corregida.json").write_text(json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")
    lineas = ["STUDYSPRINT AI - AUDITORIA LOCAL SIN GROQ", "",
              "Las etiquetas son automáticas y NO certifican validez académica.",
              "No se revisaron los conceptos de la guía.", "",
              f"Preguntas: {len(preguntas)} | Con revisión guardada: {len(revisiones)}",
              f"Aprobadas por controles: {resumen['preguntas_aprobadas']}",
              f"Por revisar: {resumen['preguntas_por_revisar']}",
              f"Rechazadas: {resumen['preguntas_rechazadas']}", "",
              "CONVERSIONES LETRA/TEXTO:", *(equivalencias or ["Ninguna"]), "",
              "DETALLE:"]
    for i, x in enumerate(auditoria["preguntas"], 1):
        lineas.append(f"\n{i}. [{x['estado']}] {x.get('enunciado','')}")
        lineas += [f"   - {w}" for w in x.get("observaciones", [])]
    if incompletos:
        lineas += ["", "REVISIONES NO ENCONTRADAS: " + ", ".join(map(str,incompletos))]
    (salida / "informe_corregido.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    # No sobrescribimos los PDF originales: esta auditoría se entrega por separado.
    print("\nAUDITORIA LOCAL COMPLETADA (sin usar Groq)")
    print(f"  Revisiones guardadas: {len(revisiones)}/{len(preguntas)}")
    print(f"  Respuestas texto->letra resueltas: {len(equivalencias)}")
    print(f"  Aprobadas por reglas automaticas: {resumen['preguntas_aprobadas']}")
    print(f"  Por revisar: {resumen['preguntas_por_revisar']}")
    print(f"  Rechazadas: {resumen['preguntas_rechazadas']}")
    print("  Conceptos: NO revisados (ninguno certificado)")
    print("  Informe:", salida / "informe_corregido.txt")
    print("  Datos:", salida / "auditoria_corregida.json")
    print("Sin cambios en main.py, servidor, cuentas, créditos ni bases de datos.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc)
        sys.exit(1)
