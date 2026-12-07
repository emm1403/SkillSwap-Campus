"""Motor mínimo de cuestionarios de SkillSwap (Fase 5K).

No ejecuta IA, no modifica bases de datos ni almacena respuestas.
En producción SOLO admite preguntas con APROBACION_AUTOMATICA.
Las preguntas abiertas se muestran para autoevaluación; NO reciben nota automática.
"""
from __future__ import annotations

import re
from typing import Any

APROBADA = "APROBACION_AUTOMATICA"
LETRAS = "ABCD"


def _preguntas(registro: dict, *, demo: bool = False) -> list[dict]:
    fuente = registro.get("data", {}).get("preguntas", [])
    if not isinstance(fuente, list):
        return []
    validas = []
    for indice, pregunta in enumerate(fuente[:50], 1):
        if not isinstance(pregunta, dict):
            continue
        if not demo and pregunta.get("estado_revision") != APROBADA:
            continue
        tipo = pregunta.get("tipo")
        respuesta = str(pregunta.get("respuesta", "")).strip()
        enunciado = str(pregunta.get("enunciado", "")).strip()
        if not respuesta or not enunciado:
            continue
        if tipo == "opcion_multiple":
            opciones = pregunta.get("opciones", [])
            if not isinstance(opciones, list) or len(opciones) != 4 or respuesta not in LETRAS:
                continue
            # Evitar preguntas con alternativas idénticas o letras mal etiquetadas.
            etiquetas = [re.match(r"^\s*([A-D])[.)]\s*(.+)", str(op)) for op in opciones]
            if any(m is None for m in etiquetas):
                continue
            if [m.group(1) for m in etiquetas] != list(LETRAS):
                continue
            if len({m.group(2).strip().casefold() for m in etiquetas}) != 4:
                continue
        elif tipo == "respuesta_corta":
            opciones = []
        else:
            continue
        paginas = pregunta.get("paginas") or ([pregunta["pagina"]] if pregunta.get("pagina") else [])
        validas.append({"id": str(indice), "tipo": tipo, "nivel": str(pregunta.get("nivel", "")),
                        "enunciado": enunciado, "opciones": list(opciones),
                        "respuesta": respuesta, "explicacion": str(pregunta.get("explicacion", "")),
                        "paginas": paginas})
    return validas


def publicar(registro: dict, *, demo: bool = False) -> dict:
    """Vista SIN clave de respuestas ni explicaciones del solucionario."""
    validas = _preguntas(registro, demo=demo)
    return {
        "titulo": str(registro.get("data", {}).get("titulo", "Simulacro")),
        "modo": "DEMOSTRACION" if demo else "PREGUNTAS_CON_APROBACION_AUTOMATICA",
        "preguntas": [{k: q[k] for k in ("id", "tipo", "nivel", "enunciado", "opciones", "paginas")} for q in validas],
        "num_calificables": sum(q["tipo"] == "opcion_multiple" for q in validas),
        "num_abiertas": sum(q["tipo"] == "respuesta_corta" for q in validas),
        "advertencia": "Práctica académica; las respuestas abiertas requieren autoevaluación. No es evaluación oficial.",
    }


def calificar(registro: dict, respuestas: dict[str, Any], *, demo: bool = False) -> dict:
    """Califica SOLO opción múltiple; para respuesta corta devuelve guía de autoevaluación."""
    if not isinstance(respuestas, dict):
        raise ValueError("Las respuestas deben ser un objeto JSON.")
    validas = _preguntas(registro, demo=demo)
    if not validas:
        raise ValueError("No hay preguntas disponibles para evaluar.")
    detalles = []
    acertadas = 0
    de_opcion = 0
    abiertas = 0
    sin_responder = 0
    incorrectas = 0
    for q in validas:
        raw = respuestas.get(q["id"], "")
        respuesta_usuario = str(raw if raw is not None else "")[:2000].strip()
        if q["tipo"] == "opcion_multiple":
            de_opcion += 1
            correcta = respuesta_usuario.upper() == q["respuesta"]
            estado = "sin_responder" if not respuesta_usuario else ("correcta" if correcta else "incorrecta")
            if correcta:
                acertadas += 1
            elif estado == "sin_responder":
                sin_responder += 1
            else:
                incorrectas += 1
            detalles.append({"id": q["id"], "tipo": q["tipo"], "enunciado": q["enunciado"],
                             "respuesta_usuario": respuesta_usuario, "respuesta_referencia": q["respuesta"],
                             "estado": estado, "correcta": correcta, "explicacion": q["explicacion"], "paginas": q["paginas"]})
        else:
            abiertas += 1
            detalles.append({"id": q["id"], "tipo": q["tipo"], "enunciado": q["enunciado"],
                             "respuesta_usuario": respuesta_usuario, "respuesta_referencia": q["respuesta"],
                             "estado": "autoevaluacion" if respuesta_usuario else "abierta_sin_responder",
                             "correcta": None, "explicacion": q["explicacion"], "paginas": q["paginas"]})
    return {"aciertos": acertadas, "total_calificable": de_opcion,
            "sin_responder": sin_responder, "incorrectas": incorrectas,
            "abiertas_sin_calificar": abiertas,
            "porcentaje_opcion_multiple": round(acertadas/de_opcion*100, 1) if de_opcion else None,
            "modo": "DEMOSTRACION" if demo else "PREGUNTAS_CON_APROBACION_AUTOMATICA",
            "detalles": detalles,
            "advertencia": "La puntuación solo corresponde a opción múltiple. Las respuestas abiertas no fueron calificadas automáticamente."}
