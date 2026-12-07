"""Fase 5J: prueba local, SIN Groq ni cambios en cuentas/SQLite.

Incluye el caso VPH con preguntas ambiguas y prueba del servidor protegido.
"""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pypdf import PdfReader
import studysprint_examen as qa


def run():
    pdf=ROOT/'apuntes_VPH.pdf'
    if pdf.exists():
        paginas=[page.extract_text() or '' for page in PdfReader(str(pdf)).pages]
        original=json.loads((ROOT/'pruebas'/'registro_vph_muestra.json').read_text(encoding='utf-8'))
        original_qs=original['data']['preguntas']
        qcopy=copy.deepcopy(original_qs)
        warnings=qa.limpiar_preguntas(qcopy,paginas)
        assert 'empate' in qcopy[4]['revision_motivo'].lower(),warnings
        assert 'Cervista' in qcopy[4]['revision_motivo']
        assert 'Xpert' in qcopy[4]['revision_motivo']
        q2_source=qa.extraer_fuente(qcopy[1],paginas)
        assert 'Cervista HPV HR' in q2_source and 'APTIMA' in q2_source.upper(), 'Faltan alternativas contextualizadas'
        print('VERIFICACIÓN: empate de sensibilidad y alternativas de varias páginas detectados.')
    else:
        # Permite verificar estructura incluso cuando no se copia el PDF original.
        paginas=['Captura de Híbridos 2 es prueba antigua. ' * 30]
        qcopy=[]
        print('AVISO: Sin apuntes_VPH.pdf; se omite la prueba académica específica.')

    q=[{'tipo':'opcion_multiple','enunciado':f'Pregunta {i}',
        'opciones':['A. Alfa','B. Beta','C. Gamma','D. Delta'],
        'respuesta':'B'} for i in range(6)]
    qa.equilibrar_letras(q)
    assert ''.join(p['respuesta'] for p in q)=='ACBDAC'
    assert all(qa.separar_opcion(p['opciones']['ABCD'.index(p['respuesta'])])=='Beta' for p in q)
    print('VERIFICACIÓN: letras equilibradas sin cambiar respuesta ni contenido.')

    from_test={'respaldada':True,'explicacion_correcta':True,'duplicada':False,
               'opciones_validas':['A','B'],'ambiguedad_global':False}
    ok,_=qa.respuesta_independiente(from_test,{'tipo':'opcion_multiple','respuesta':'B'})
    assert ok is False
    from_test['opciones_validas']=['B']
    ok,_=qa.respuesta_independiente(from_test,{'tipo':'opcion_multiple','respuesta':'B'})
    assert ok is True
    assert qa.respuesta_independiente({'respaldada':True},{'tipo':'opcion_multiple','respuesta':'B'})[0] is False
    print('VERIFICACIÓN: múltiples respuestas o respuesta parcial NO se aprueban.')

    if not pdf.exists():
        print('PRUEBA FASE 5J COMPLETADA (sin PDF, controles mínimos).')
        return

    # Prueba simulada de revisión, sin servidor ni claves.
    count={"consultas":0}
    def revisar_sin_red(params):
        count["consultas"] += 1
        assert "API" not in str(params)
        ids=[1,2]
        return json.dumps({"preguntas":[
            {"id":1,"respaldada":False,"explicacion_correcta":False,
             "duplicada":False,"opciones_validas":["A","B"],
             "ambiguedad_global":False,"respuesta_corta_correcta":False,
             "motivo":"CareHPV y HC2 comparten principio de captura"},
            {"id":2,"respaldada":False,"explicacion_correcta":False,
             "duplicada":False,"opciones_validas":["A","B","D"],
             "ambiguedad_global":False,"respuesta_corta_correcta":False,
             "motivo":"Varias opciones detectan cualitativamente 14 tipos"}]})
    datos={"preguntas":copy.deepcopy(original_qs)}
    info,mensajes=qa.evaluar_siguiente_lote(datos,paginas,"CLAVE_FICTICIA","modelo_simulado",
                                             consulta=revisar_sin_red)
    assert count["consultas"]==1
    assert info["preguntas_revision_academica"]>=3,info
    assert datos["preguntas"][0]["estado_revision"]=="REVISAR_ACADEMICA"
    assert datos["preguntas"][1]["estado_revision"]=="REVISAR_ACADEMICA"
    assert datos["preguntas"][4]["estado_revision"]=="REVISAR_ACADEMICA"
    assert not qa.publicar(datos)["preguntas"]
    assert len(datos["preguntas"])==10
    print('VERIFICACIÓN: preguntas ambiguas separadas; borrador y respuestas originales conservados.')
    class Error400(Exception):
        status_code=400
    llamada={'total':0}
    def consulta_reduccion(params):
        llamada['total']+=1
        if params.get('response_format'):
            raise Error400('JSON estructurado rechazado')
        # El modo texto individual conserva los IDs de las preguntas.
        msg=params['messages'][1]['content']
        d=json.loads(msg.split('\n[EVIDENCIAS PREGUNTA')[0])
        idx=d['preguntas_a_revisar'][0]['id']
        return {'preguntas':[{'id':idx,'respaldada':False,
            'explicacion_correcta':False,'duplicada':False,
            'ambiguedad_global':False,'opciones_validas':['A','B'],
            'respuesta_corta_correcta':False,'motivo':'Prueba de recuperación sin red'}]}
    current=[(1,copy.deepcopy(original_qs[0])),(2,copy.deepcopy(original_qs[1]))]
    resultado,aviso,error=qa.evaluar_lote(current,original_qs,paginas,
                                          'FICTICIA','modelo_simulado',consulta_reduccion)
    assert not error and set(resultado)=={1,2},(resultado,aviso)
    assert llamada['total']==3,llamada
    print('VERIFICACIÓN: HTTP 400 simulado -> dos consultas individuales, sin Groq.')
    print('PRUEBA FASE 5J COMPLETADA')
    print('No se consultó Groq ni se modificaron cuentas, créditos, tutorías o bases de datos.')


if __name__=='__main__': run()
