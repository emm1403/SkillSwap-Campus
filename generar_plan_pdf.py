"""StudySprint AI: genera un plan de estudio con Groq y lo exporta a PDF.

Uso normal (requiere GROQ_API_KEY en .env):
    python generar_plan_pdf.py

Prueba de formato sin usar la API:
    python generar_plan_pdf.py --demo

No envía contraseñas ni información personal al modelo.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from dotenv import load_dotenv
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

CARPETA = Path(__file__).resolve().parent
SALIDA = CARPETA / "planes_generados"

# En la aplicacion real estos campos vendran del formulario de StudySprint AI.
MATERIA = "Calculo I"
DIAS = 5
MINUTOS_DIARIOS = 30
TEMAS = "Limites, continuidad, derivadas y regla de la cadena"
DIFICULTADES = "Me cuesta resolver limites y aplicar la regla de la cadena"

TEXTO_DEMO = """# Plan de estudio de Calculo I

Objetivo: repasar limites y derivadas durante cinco dias, en sesiones de 30 minutos.

## Dia 1 - Limites
- 10 minutos: recordar las propiedades de los limites.
- 15 minutos: resolver cinco ejercicios sencillos.
- 5 minutos: registrar las dudas.

## Dia 2 - Continuidad
- 10 minutos: repasar continuidad y discontinuidades.
- 15 minutos: practicar con funciones por partes.
- 5 minutos: revisar errores.

## Dia 3 - Derivadas
- 10 minutos: repasar la definicion de derivada.
- 15 minutos: practicar derivadas de polinomios.
- 5 minutos: autoevaluacion.

## Dia 4 - Regla de la cadena
- 10 minutos: comprender la regla de la cadena.
- 15 minutos: resolver ejercicios combinados.
- 5 minutos: anotar los pasos que generan dudas.

## Dia 5 - Repaso final
- 20 minutos: resolver un simulacro breve.
- 10 minutos: corregir ejercicios y priorizar temas pendientes.

Recomendacion: compara cada respuesta con el material de tu asignatura.
"""


def registrar_fuente() -> tuple[str, str]:
    """Busca una fuente con soporte para tildes en Windows y Linux."""
    fuentes = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/calibrib.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for normal, negrita in fuentes:
        if Path(normal).is_file() and Path(negrita).is_file():
            pdfmetrics.registerFont(TTFont("StudyNormal", normal))
            pdfmetrics.registerFont(TTFont("StudyBold", negrita))
            pdfmetrics.registerFontFamily("StudyNormal", normal="StudyNormal", bold="StudyBold")
            return "StudyNormal", "StudyBold"
    return "Helvetica", "Helvetica-Bold"


def generar_texto_con_ia() -> str:
    load_dotenv(CARPETA / ".env")
    clave = os.getenv("GROQ_API_KEY", "").strip()
    if not clave or clave == "PEGA_AQUI_TU_CLAVE_PRIVADA":
        raise RuntimeError("No se encontro GROQ_API_KEY en el archivo .env de la carpeta principal.")
    # Importar solo aqui permite probar el PDF sin realizar consultas a la IA.
    from groq import Groq

    cliente = Groq(api_key=clave)
    peticion = (
        f"Materia: {MATERIA}. Duracion: {DIAS} dias. "
        f"Tiempo diario: {MINUTOS_DIARIOS} minutos. "
        f"Temas del estudiante: {TEMAS}. "
        f"Dificultades declaradas: {DIFICULTADES}. "
        "Prepara un plan realista en ESPANOL con exactamente cinco dias. "
        "Para cada dia indica tema y actividades con minutos que sumen exactamente 30. "
        "Incluye una breve autoevaluacion final. "
        "Usa titulos y listas en Markdown sencillo. "
        "No agregues materias o fechas no proporcionadas. "
        "No afirmes que este plan reemplaza la orientacion del docente."
    )
    respuesta = cliente.chat.completions.create(
        model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        messages=[
            {"role": "system", "content": "Eres un asistente educativo. Crea planes claros, seguros y practicos; no inventes un temario oficial."},
            {"role": "user", "content": peticion},
        ],
        temperature=0.4,
        max_completion_tokens=2200,
    )
    texto = respuesta.choices[0].message.content
    if not texto or not texto.strip():
        raise RuntimeError("El modelo no devolvio contenido de texto. Intenta otra vez.")
    return texto.strip()


def limpiar_markdown(linea: str) -> str:
    """Convierte negritas Markdown simples a etiquetas compatibles con ReportLab."""
    linea = escape(linea)
    linea = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", linea)
    linea = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", linea)
    return linea


def crear_pdf(texto: str, destino: Path, demostracion: bool = False) -> None:
    normal, negrita = registrar_fuente()
    color_azul = colors.HexColor("#194D91")
    color_turquesa = colors.HexColor("#078B85")
    estilos = {
        "titulo": ParagraphStyle("titulo_study", fontName=negrita, fontSize=18, leading=23, textColor=color_azul, alignment=TA_CENTER, spaceAfter=12),
        "subtitulo": ParagraphStyle("subtitulo_study", fontName=normal, fontSize=9, leading=14, textColor=colors.HexColor("#4D5B70"), alignment=TA_CENTER, spaceAfter=9),
        "seccion": ParagraphStyle("seccion_study", fontName=negrita, fontSize=12, leading=16, textColor=color_turquesa, spaceBefore=10, spaceAfter=4),
        "texto": ParagraphStyle("texto_study", fontName=normal, fontSize=9.5, leading=14, spaceAfter=5, textColor=colors.HexColor("#263448")),
        "lista": ParagraphStyle("lista_study", fontName=normal, fontSize=9.5, leading=14, leftIndent=12, firstLineIndent=-8, spaceAfter=4, textColor=colors.HexColor("#263448")),
        "nota": ParagraphStyle("nota_study", fontName=normal, fontSize=8, leading=11, textColor=colors.HexColor("#526277"), spaceBefore=12),
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    documento = SimpleDocTemplate(str(destino), pagesize=(21 * cm, 29.7 * cm), rightMargin=2 * cm, leftMargin=2 * cm, topMargin=1.7 * cm, bottomMargin=1.9 * cm)
    historia = [
        Paragraph("SkillSwap Campus | StudySprint AI", estilos["titulo"]),
        Paragraph(f"{escape(MATERIA)} - {DIAS} dias - {MINUTOS_DIARIOS} minutos diarios" + (" - DEMOSTRACION" if demostracion else ""), estilos["subtitulo"]),
        HRFlowable(width="100%", thickness=1.2, color=color_turquesa, spaceAfter=12),
    ]
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            historia.append(Spacer(1, 4))
            continue
        if linea.startswith("#"):
            sin_marca = re.sub(r"^#+\s*", "", linea)
            historia.append(Paragraph(limpiar_markdown(sin_marca), estilos["seccion"]))
        elif linea.startswith(("- ", "* ", "• ")):
            historia.append(Paragraph("&#8226; " + limpiar_markdown(linea[2:]), estilos["lista"]))
        else:
            historia.append(Paragraph(limpiar_markdown(linea), estilos["texto"]))
    historia.append(Paragraph("Plan de apoyo generado automaticamente. Verifica los temas y ejercicios con el programa de tu asignatura antes de utilizarlo.", estilos["nota"]))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#CED9E4"))
        canvas.line(2 * cm, 1.45 * cm, 19 * cm, 1.45 * cm)
        canvas.setFont(normal, 7.5)
        canvas.setFillColor(colors.HexColor("#607085"))
        canvas.drawString(2 * cm, 1.15 * cm, "StudySprint AI - SkillSwap Campus")
        canvas.drawRightString(19 * cm, 1.15 * cm, f"Pagina {doc.page}")
        canvas.restoreState()

    documento.build(historia, onFirstPage=pie, onLaterPages=pie)


def main():
    parser = argparse.ArgumentParser(description="Genera un plan de estudio PDF con StudySprint AI")
    parser.add_argument("--demo", action="store_true", help="Genera un PDF de ejemplo sin llamar a Groq")
    args = parser.parse_args()
    print("StudySprint AI | Generacion de PDF")
    try:
        texto = TEXTO_DEMO if args.demo else generar_texto_con_ia()
        SALIDA.mkdir(parents=True, exist_ok=True)
        nombre = "plan_calculo_demo" if args.demo else "plan_calculo_ia"
        pdf = SALIDA / f"{nombre}.pdf"
        txt = SALIDA / f"{nombre}.txt"
        txt.write_text(texto, encoding="utf-8")
        crear_pdf(texto, pdf, demostracion=args.demo)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        sys.exit(1)
    print("PDF generado correctamente:")
    print(pdf.resolve())
    print("Texto del plan guardado en:")
    print(txt.resolve())


if __name__ == "__main__":
    main()
