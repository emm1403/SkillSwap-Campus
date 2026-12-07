"""Pruebas Fase 5H: deterministas, sin llamadas a Groq ni SQLite.
Desde la carpeta principal: python pruebas/probar_fase5h.py
"""
from __future__ import annotations
import json
from pathlib import Path
import sys
from pypdf import PdfReader

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from studysprint_calidad import evaluar_conceptos_groq, calificar_conceptos, fragmentos_para_revision, localizar_tabla_rendimiento

class Fake400(Exception):
    status_code=400
class Fake429(Exception):
    status_code=429

def run():
    fuente=BASE/'apuntes_VPH.pdf'
    if not fuente.exists():
        raise SystemExit('Coloca apuntes_VPH.pdf en la carpeta principal para esta prueba.')
    pages=[p.extract_text() or '' for p in PdfReader(str(fuente)).pages]
    assert len(pages)==9
    assert 'PÁGINA PDF 8' in localizar_tabla_rendimiento(pages)
    conceptos=[
        {'titulo':'Captura de Híbridos 2 (CH2)','pagina':2,'evidencia':'La prueba de Captura de Híbridos 2 (CH2) es la prueba más antigua utilizada en tamizaje',
         'explicacion':'Detecta 14 tipos de VPH-AR','ejemplo':'','evidencia_comprobada':True},
        {'titulo':'Cervista HPV HR','pagina':4,'evidencia':'Cervista HPV HR es una prueba de diagnóstico in vitro para la detección cualitativa de 14 tipos de VPH-AR',
         'explicacion':'Detecta 14 tipos de VPH-AR','ejemplo':'','evidencia_comprobada':True},
        {'titulo':'Cobas 4800','pagina':5,'evidencia':'El Cobas 4800 es una prueba cualitativa in vitro que detecta 14 tipos de VPH-AR',
         'explicacion':'Prueba cualitativa','ejemplo':'','evidencia_comprobada':True},
        {'titulo':'Aptima HPV Assay','pagina':6,'evidencia':'Es una prueba cualitativa que se basa en la detección directa de la expresión de ARNm de las oncoproteínas E6 y E7',
         'explicacion':'Prueba cualitativa','ejemplo':'','evidencia_comprobada':True},
    ]
    llamadas=[]
    def fake_api(params):
        payload=json.loads(params['messages'][1]['content'])
        ids=[x['id'] for x in payload['conceptos']]
        llamadas.append((ids, 'response_format' in params))
        if ids == [3,4] and 'response_format' in params:
            raise Fake400('solicitud estructurada rechazada')
        output=[]
        for x in payload['conceptos']:
            i=x['id']
            assert len(x['fuentes'])<8000
            if i==1: assert '13 VPH-AR' in x['fuentes']
            if i==3: assert 'Cobas 4800' in x['fuentes']
            if i==4: assert 'ARNm' in x['fuentes']
            output.append({'id':i,'respaldado': i in (2,3,4),'pagina':[2,4,5,6][i-1],
                           'motivo':'Afirmación discrepante' if i==1 else 'Ejemplo de respuesta simulada'})
        return json.dumps({'conceptos':output},ensure_ascii=False)
    rev,warnings=evaluar_conceptos_groq(conceptos,pages,'NO_USADO','openai/gpt-oss-20b',consulta=fake_api)
    assert set(rev)=={1,2,3,4}
    assert warnings==[]
    assert calls_include(lamadas=llamadas, ids=[3,4], has_format=True)
    assert calls_include(lamadas=llamadas, ids=[3], has_format=False)
    assert calls_include(lamadas=llamadas, ids=[4], has_format=False)
    d={'conceptos':conceptos}
    summary=calificar_conceptos(d,pages,rev)
    assert summary['conceptos_aprobados_automaticamente']==3
    assert conceptos[0]['estado_revision']=='REVISAR'
    # Los rechazos por límites de proveedor NO pasan a APROBACION_AUTOMATICA.
    def fake429(params): raise Fake429('cuota temporal')
    rev2,warns2=evaluar_conceptos_groq(conceptos,pages,'NO_USADO','openai/gpt-oss-20b',consulta=fake429)
    assert rev2=={} and any('429' in x for x in warns2)
    print('PRUEBA FASE 5H COMPLETADA')
    print('HTTP 400: reintento individual en modo texto confirmado.')
    print('HTTP 429: se conserva estado pendiente sin aprobar.')
    print('Guía VPH: error 14 vs 13 no se aprueba en revisión simulada.')
    print('No se consultó Groq ni se modificó la base de datos.')

def calls_include(lamadas,ids,has_format):
    return (ids,has_format) in lamadas

if __name__=='__main__':run()
