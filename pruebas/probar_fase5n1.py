"""Verificación Fase 5N1 — selección de citas reales, sin red ni Groq.
Ejecutar desde la raíz de SkillSwap_Fase1:
  .\\.venv\\Scripts\\python.exe pruebas\\probar_fase5n1.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# En la copia de pruebas hay módulos auxiliares bajo soporte_api.
# En la instalación real prevalecen los módulos de la carpeta raíz.
sys.path.append(str(ROOT / 'pruebas' / 'soporte_api'))

from pypdf import PdfReader
from studysprint_calidad import normalizar
import studysprint_recuperacion as reparacion
import studysprint_validado as sv

source = ROOT / 'apuntes_VPH.pdf'
if not source.is_file():
    raise RuntimeError('Coloca apuntes_VPH.pdf en la carpeta principal para esta prueba local.')
pages = []
for p in PdfReader(str(source)).pages:
    texto = p.extract_text() or ''
    pages.append(texto[:sv.MAX_PAGE_CHARS])

original = {
    'tipo': 'opcion_multiple', 'nivel': 'basico',
    'enunciado': '¿Cuál de las siguientes pruebas utiliza la técnica de captura de híbridos 2?',
    'opciones': ['A. Hybrid Capture 2', 'B. Cervista HPV HR', 'C. Xpert HPV', 'D. APTIMA HPV'],
    'pagina': 2, 'respuesta':'A', 'explicacion':'',
    'revision_motivo':'La prueba de Captura de Híbridos 2 es la más antigua utilizada en tamizaje.'
}
fuentes = reparacion.citas_numeradas(original, pages)
assert fuentes, 'No se generaron fuentes a partir de los apuntes.'
for f in fuentes:
    assert normalizar(f['evidencia']) in normalizar(pages[f['pagina'] - 1]), f
print('CITAS: identificadores y páginas tomados del PDF auténtico.')

cita = next((f for f in fuentes if 'sondas de ARN' in f['evidencia'] and
             ('Híbridos' in f['evidencia'] or 'híbridos' in f['evidencia'])), None)
assert cita, 'No se localizó una cita adecuada sobre Captura de Híbridos y ARN.'

pregunta_nueva = {
    'tipo': 'opcion_multiple', 'nivel': 'intermedio',
    'enunciado': '¿Qué tipo de sondas se emplean en la técnica de captura de híbridos?',
    'opciones': ['A. Sondas de ARN', 'B. Sondas de proteína E6',
                'C. Anticuerpos monoclonales fluorescentes', 'D. Sondas de colesterol'],
    'respuesta':'A', 'explicacion':'Utiliza sondas de ARN que se hibridan con el ADN viral.',
    'evidencia_id': cita['id'],
    # Simular que el LLM equivocó estos campos: el programa debe IGNORARLOS.
    'pagina': 9, 'evidencia':'Cita inventada que no existe'
}

def simular_groq(parametros):
    mensaje = json.loads(parametros['messages'][1]['content'])
    assert mensaje['citas_verificadas'] == fuentes
    assert 'evidencia_id' in parametros['messages'][0]['content']
    return json.dumps(pregunta_nueva, ensure_ascii=False)

salida = reparacion.proponer(original, [original], pages, 'clave_ficticia', 'modelo_mock', consulta=simular_groq)
assert salida['pagina'] == cita['pagina'] and salida['evidencia'] == cita['evidencia']
assert 'evidencia_id' not in salida
nuevo = reparacion.construir_borrador(salida, original, [], pages, sv)
assert nuevo['evidencia_comprobada'] and nuevo['estado_revision'] == 'PENDIENTE_REVISION'
print('PROPUESTA: cita literal comprobada sin permitir página o texto inventados.')

# Fuente inexistente: se detiene, conservando el borrador anterior.
mal = dict(pregunta_nueva)
mal['evidencia_id'] = 'F99'
try:
    reparacion._usar_cita_controlada(mal, fuentes)
except ValueError:
    pass
else:
    raise AssertionError('Se aceptó una fuente inventada.')

# Fuente real pero completamente ajena a la pregunta: tampoco se acepta.
mal = dict(pregunta_nueva)
mal['enunciado'] = '¿Qué planeta tiene anillos en el sistema solar?'
mal['opciones'] = ['A. Saturno', 'B. Marte', 'C. Venus', 'D. Mercurio']
try:
    reparacion._usar_cita_controlada(mal, fuentes)
except ValueError:
    pass
else:
    raise AssertionError('Se aceptó una cita sin relación temática.')
print('SEGURIDAD: no se aceptan fuentes inventadas ni totalmente ajenas.')
print('PRUEBA FASE 5N1 COMPLETADA. Sin Groq y sin cambios en bases de datos.')
