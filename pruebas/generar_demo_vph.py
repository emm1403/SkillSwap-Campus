"""Genera dos PDF de DEMOSTRACIÓN editorial con preguntas basadas en el PDF VPH.

No usa Groq, no modifica Flet/FastAPI/SQLite. NO convierte las preguntas en
'APROBACIÓN_AUTOMÁTICA' y NO está destinado a calificación oficial.
"""
from pathlib import Path
import sys, json, hashlib, html
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, KeepTogether, HRFlowable, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'apuntes_VPH.pdf'
FIX=ROOT/'pruebas'/'examen_vph_demostracion.json'
DEST=ROOT/'demo_vph_resultados'

FONT='Helvetica'
fontpath=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
if fontpath.exists():
    pdfmetrics.registerFont(TTFont('DV','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    pdfmetrics.registerFont(TTFont('DV-Bold','/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'))
    FONT='DV'

styles={
 'title':ParagraphStyle('title',fontName='DV-Bold' if FONT=='DV' else 'Helvetica-Bold',fontSize=18,leading=24,textColor=colors.HexColor('#154A8B'),spaceAfter=7),
 'sub':ParagraphStyle('sub',fontName=FONT,fontSize=9,leading=14,textColor=colors.HexColor('#62728A'),spaceAfter=9),
 'body':ParagraphStyle('body',fontName=FONT,fontSize=10,leading=16,textColor=colors.HexColor('#222B39'),spaceAfter=6),
 'q':ParagraphStyle('q',fontName='DV-Bold' if FONT=='DV' else 'Helvetica-Bold',fontSize=10.5,leading=16,textColor=colors.HexColor('#154A8B'),spaceAfter=7),
 'option':ParagraphStyle('opt',fontName=FONT,fontSize=9.6,leading=14,textColor=colors.HexColor('#232D38'),leftIndent=13,spaceAfter=4),
 'small':ParagraphStyle('small',fontName=FONT,fontSize=8.5,leading=12,textColor=colors.HexColor('#606C7D'),spaceAfter=7),
 'answer':ParagraphStyle('answer',fontName='DV-Bold' if FONT=='DV' else 'Helvetica-Bold',fontSize=10,leading=15,textColor=colors.HexColor('#067C6A'),spaceAfter=6)
}

def para(t,style='body'):
    return Paragraph(html.escape(str(t)),styles[style])

def footer(canvas,doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor('#D9E5F4'));canvas.line(42,42,A4[0]-42,42)
    canvas.setFont('DV' if FONT=='DV' else 'Helvetica',7.5)
    canvas.setFillColor(colors.HexColor('#607184'))
    canvas.drawString(42,30,'SkillSwap Campus · StudySprint AI · Demostración educativa, no certificada')
    canvas.drawRightString(A4[0]-42,30,f'Página {doc.page}')
    canvas.restoreState()

def crear(nombre,titulo,fixture,soluciones):
    doc=SimpleDocTemplate(str(DEST/nombre),pagesize=A4,leftMargin=44,rightMargin=44,topMargin=45,bottomMargin=52)
    story=[para(titulo,'title'),para('Basado en apuntes_VPH.pdf · Material corregido editorialmente para pruebas, no generado ni validado por Groq.','sub'),
           para('Este documento es una muestra de desarrollo y requiere revisión del docente antes de emplearse para evaluaciones.','small'),
           HRFlowable(width='100%',thickness=1,color=colors.HexColor('#D9E5F4'),spaceAfter=13)]
    for i,q in enumerate(fixture['preguntas'],1):
        block=[para(f'{i}. {q["enunciado"]}','q')]
        if soluciones:
            block.append(para('Respuesta: '+q['respuesta'],'answer'))
            block.append(para(q['explicacion'],'body'))
        else:
            if q['tipo']=='opcion_multiple':
                for op in q['opciones']:block.append(para(op,'option'))
            else:
                block.extend([para('Respuesta: __________________________________________________________','small'),Spacer(1,11)])
        block.append(para('Páginas del PDF: '+', '.join(map(str,q['paginas'])),'small'))
        block.append(Spacer(1,13))
        story.append(KeepTogether(block))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)

def main():
    fixture=json.loads(FIX.read_text(encoding='utf-8'))
    if not SRC.exists() or hashlib.sha256(SRC.read_bytes()).hexdigest()!=fixture['source_sha256']:
        raise SystemExit('ERROR: falta apuntes_VPH.pdf original o el archivo no coincide con la fuente revisada. No generé PDFs.')
    DEST.mkdir(exist_ok=True)
    crear('02_simulacro_demostracion.pdf','Simulacro VPH · muestra revisada',fixture,False)
    crear('03_solucionario_demostracion.pdf','Solucionario VPH · muestra revisada',fixture,True)
    print('MUESTRA EDITORIAL GENERADA (sin Groq):',DEST)
    print('10 preguntas para probar futuras pantallas. NO calificar usuarios reales ni certificar.')

if __name__=='__main__': main()
