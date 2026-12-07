"""Guía de lectura fiel al texto extraído del PDF: SIN IA, SIN API, SIN validación semántica.

No resume ni reescribe como hechos las afirmaciones del PDF. Etiqueta los fragmentos
como extractos originales, con página PDF, y proporciona actividades de estudio.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, KeepTogether


def _normal(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def _partes(paginas):
    """Selecciona pasajes sin añadir afirmaciones; mantiene citas con su página."""
    salida = []
    for numero, pagina in enumerate(paginas, 1):
        texto = re.sub(r"\r", "", pagina or "").strip()
        if not texto:
            continue
        lineas = [x.strip() for x in texto.splitlines() if x.strip()]
        # Separar por párrafo cuando el extractor conserva saltos en blanco;
        # si no, dividir por oraciones para garantizar fragmentos legibles.
        bloques = [x.strip() for x in re.split(r"\n\s*\n+", texto) if len(_normal(x)) >= 100]
        if len(bloques) <= 1:
            uniforme = _normal(texto)
            oraciones = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ0-9])", uniforme)
            bloques, actual = [], ""
            for oracion in oraciones:
                if len(actual) + len(oracion) > 780 and len(actual) > 220:
                    bloques.append(actual.strip())
                    actual = ""
                actual += (" " if actual else "") + oracion
            if actual.strip():
                bloques.append(actual.strip())
        else:
            nuevos = []
            for bloque in bloques:
                bloque = _normal(bloque)
                if len(bloque) <= 980:
                    nuevos.append(bloque)
                else:
                    for k in range(0, len(bloque), 750):
                        nuevos.append(bloque[k:k+750])
            bloques = nuevos
        # Priorizar material conceptual frente a índices y bibliografía, sin omitir todo.
        candidatos = [b for b in bloques if len(b) >= 100 and not re.match(r"(?i)^(bibliograf[ií]a|referencias|índice)\b", b)]
        for i, bloque in enumerate(candidatos[:4], 1):
            if len(salida) >= 28:
                break
            # Encabezado documentado o denominación neutral, nunca inferir el tema.
            encabezado = next((x for x in lineas if 7 <= len(x) <= 80 and
                              x.lower() in bloque[:150].lower()), None)
            nombre = encabezado if encabezado else f"Lectura {i} de la página {numero}"
            salida.append({"titulo": nombre, "texto": bloque, "pagina": numero})
    return salida


def _p(valor, estilo):
    return Paragraph(escape(str(valor)).replace("\n", "<br/>"), estilo)


def crear_guia_local(destino: Path, paginas: list[str], nombre_pdf: str):
    """Construye un PDF autónomo de lectura y devuelve metadatos para la respuesta HTTP."""
    secciones = _partes(paginas)
    if not secciones:
        raise ValueError("No se localizaron fragmentos de texto suficientes para la guía.")
    azul = colors.HexColor("#173F70")
    verde = colors.HexColor("#167F7D")
    gris = colors.HexColor("#455568")
    styles = {
        "titulo": ParagraphStyle("local_titulo", fontName="Helvetica-Bold", fontSize=18, leading=24, textColor=azul, alignment=TA_CENTER, spaceAfter=12),
        "sub": ParagraphStyle("local_sub", fontName="Helvetica", fontSize=9, leading=14, textColor=gris, spaceAfter=10),
        "h1": ParagraphStyle("local_h1", fontName="Helvetica-Bold", fontSize=12, leading=17, textColor=verde, spaceBefore=12, spaceAfter=7),
        "h2": ParagraphStyle("local_h2", fontName="Helvetica-Bold", fontSize=10, leading=15, textColor=azul, spaceBefore=9, spaceAfter=5),
        "texto": ParagraphStyle("local_texto", fontName="Helvetica", fontSize=9.4, leading=15, spaceAfter=7),
        "meta": ParagraphStyle("local_meta", fontName="Helvetica-Oblique", fontSize=8.1, leading=12, textColor=gris, spaceAfter=8),
    }
    doc = SimpleDocTemplate(str(destino), pagesize=A4, leftMargin=2*cm, rightMargin=2*cm,
                            topMargin=1.9*cm, bottomMargin=1.85*cm,
                            title="StudySprint - Guía de lectura basada en fuente", author="SkillSwap Campus")
    cuento = [_p("SkillSwap Campus | StudySprint", styles["titulo"]),
              _p("GUÍA DE LECTURA BASADA EN EL DOCUMENTO · SIN IA · SIN VALIDACIÓN ACADÉMICA", styles["sub"]),
              _p("Fuente: " + nombre_pdf, styles["sub"]),
              HRFlowable(width="100%", thickness=1.2, color=verde, spaceAfter=12),
              _p("Cómo usar esta guía", styles["h1"]),
              _p("Los fragmentos siguientes proceden del texto extraído de las páginas indicadas del PDF enviado. No son conclusiones verificadas ni explicaciones generadas por IA. Revísalos en el original: se pueden perder tablas, columnas o símbolos al extraer el texto.", styles["texto"]),
              _p("Lecturas organizadas por página", styles["h1"])]
    for idx, s in enumerate(secciones, 1):
        fragmento = _normal(s["texto"])
        bloque = [_p(f"{idx}. {s['titulo']}", styles["h2"]),
                  _p(f"Página PDF {s['pagina']} · Extracto del documento original (no verificado)", styles["meta"]),
                  _p(fragmento, styles["texto"]),
                  _p("Para estudiar: identifica la idea principal, subraya dos datos comprobables y anota una duda sobre este fragmento.", styles["meta"])]
        cuento.append(KeepTogether(bloque))
    cuento.append(_p("Actividades específicas de repaso", styles["h1"]))
    for i, s in enumerate(secciones[:14], 1):
        f = _normal(s["texto"])
        numeros = re.findall(r"\b\d+(?:[.,]\d+)?\s*%?", f)
        consigna = ("Identifica a qué corresponde la cifra «" + numeros[0].strip() +
                    "» en el extracto y comprueba su contexto en la página original." if numeros else
                    "Selecciona dos afirmaciones del fragmento y escribe cómo se relacionan, citando el texto.")
        cuento.append(_p(f"{i}. Lectura de página {s['pagina']}: {consigna}", styles["texto"]))
    cuento += [_p("Comparación guiada", styles["h1"]),
               _p("Elige dos técnicas, conceptos o pruebas nombrados en el PDF. Haz una tabla con: qué se describe, método o criterio utilizado, cifras tal como aparecen, limitaciones mencionadas y página de respaldo. Si el texto no incluye un dato, escribe «no consta».", styles["texto"]),
               _p("Advertencia: esta modalidad es un organizador de lectura, no una síntesis verificada. No constituye asesoría clínica ni certificación académica.", styles["meta"])]
    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(gris)
        canvas.drawString(2*cm, 1.1*cm, "StudySprint · Extractos del documento aportado · comprobar en fuente")
        canvas.drawRightString(A4[0]-2*cm, 1.1*cm, str(doc.page))
        canvas.restoreState()
    doc.build(cuento, onFirstPage=pie, onLaterPages=pie)
    return {"paginas_fuente": len(paginas), "secciones": len(secciones)}
