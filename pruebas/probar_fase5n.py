"""Prueba Fase 5N sin Groq. Ejecutar desde raíz del proyecto.
.\\.venv\\Scripts\\python.exe pruebas\\probar_fase5n.py
"""
import ast
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
ast.parse((BASE/'src/main.py').read_text(encoding='utf-8'))
print('INTERFAZ: editor de borradores sintácticamente válido.')

# El ensayo de prueba usa el PDF que se ha utilizado durante el desarrollo.
PDF=BASE/'apuntes_VPH.pdf'
assert PDF.exists(), ('Para la prueba local coloca apuntes_VPH.pdf en la carpeta principal '
                      'de SkillSwap_Fase1. No se modificará.')
blob=PDF.read_bytes()

with tempfile.TemporaryDirectory(prefix='skillswap_5n_') as d:
    t=Path(d)
    for file in ('server.py','fase4_server.py','fase5_server.py','studysprint_calidad.py',
                 'studysprint_validado.py','studysprint_examen.py'):
        shutil.copy2(BASE/'pruebas'/'soporte_api'/file,t/file)
    for file in ('studysprint_api.py','studysprint_quiz.py','studysprint_historial.py',
                 'studysprint_recuperacion.py'):
        shutil.copy2(BASE/file,t/file)
    shutil.copy2(BASE/'pruebas'/'soporte_api'/'esco_catalogo.csv',t/'esco_catalogo.csv')
    (t/'src'/'recursos').mkdir(parents=True)
    # Un registro de ejemplo de demo de Fase 5J2 existe en pruebas o recursos.
    origen=BASE/'pruebas'/'examen_vph_demostracion.json'
    if not origen.is_file(): origen=BASE/'src'/'recursos'/'examen_vph_demostracion.json'
    assert origen.is_file(), 'No se encontró examen_vph_demostracion.json.'
    shutil.copy2(origen,t/'src'/'recursos'/'examen_vph_demostracion.json')
    os.environ['GROQ_API_KEY']='CLAVE_SIMULADA_NO_REAL_NO_ENVIAR'
    # Los módulos deben proceder de la copia temporal aislada.
    sys.path.insert(0,str(t))
    for module in ('server','fase4_server','fase5_server','studysprint_api','studysprint_recuperacion',
                   'studysprint_examen','studysprint_calidad','studysprint_validado','studysprint_quiz','studysprint_historial'):
        sys.modules.pop(module,None)
    from fastapi.testclient import TestClient
    from fase5_server import app
    from fase4_server import get_user
    import studysprint_api as api
    from studysprint_examen import ESTADO_ACADEMICO, ESTADO_APROBADO
    demo=json.loads(origen.read_text(encoding='utf-8'))
    u={'id':71,'premium':True}
    app.dependency_overrides[get_user]=lambda: u
    client=TestClient(app)
    jid='e'*24
    ruta=api.OUT/'u71'/jid
    ruta.mkdir(parents=True)
    q=json.loads(json.dumps(demo['preguntas'],ensure_ascii=False))
    for x in q:
        x['estado_revision']=ESTADO_ACADEMICO
        x['revision_motivo']='Pregunta original ambigua o respuesta sin segunda verificación.'
    registro={'owner':71,'source_name':PDF.name,'source_sha256':hashlib.sha256(blob).hexdigest(),
              'files':{'simulacro':'02_simulacro.pdf','solucionario':'03_solucionario.pdf'},
              'data':{'titulo':'Tamizaje VPH','preguntas':q},
              'public_data':{'titulo':'Tamizaje VPH','preguntas':[]},'warnings':[]}
    (ruta/'registro.json').write_text(json.dumps(registro,ensure_ascii=False),encoding='utf-8')

    def mock_proponer(anterior,todas,paginas,key,modelo):
        return {'tipo':'opcion_multiple','nivel':'intermedio',
                'enunciado':'¿Qué tipo de sondas se utiliza en el mecanismo de Captura de Híbridos 2?',
                'opciones':['A. Sondas de ARN','B. Anticuerpos contra p16',
                           'C. Tiras de proteína E6','D. Cebadores de ADN de genotipo único'],
                'respuesta':'A',
                'explicacion':'Las sondas de ARN se unen al ADN viral y forman híbridos detectables.',
                'pagina':3,'evidencia':'mediante el uso de un cóctel de sondas de ARN'}
    api.recuperar.proponer=mock_proponer
    status=client.get(f'/plus/quiz/{jid}/repair/status')
    assert status.status_code==200 and len(status.json()['preguntas'])==10, status.text
    assert '"respuesta"' not in status.text
    r=client.post(f'/plus/quiz/{jid}/repair/propose',data={'numero':'1','consent':'true'},
                  files={'file':(PDF.name,blob,'application/pdf')})
    assert r.status_code==200, r.text
    assert r.json()['estado']=='PENDIENTE_REVISION',r.text
    saved=json.loads((ruta/'registro.json').read_text(encoding='utf-8'))
    assert saved['data']['preguntas'][0]['version_editorial']==1
    assert saved['data']['preguntas'][0]['evidencia_comprobada']
    assert len(saved['historial_editorial'])==1
    assert not saved['public_data']['preguntas'], 'Propuesta no se puede publicar sin segunda revisión.'
    print('REPARACIÓN: pregunta reformulada, cita literal comprobada y borrador original archivado.')

    # No sustituir preguntas cuando se selecciona otro documento o se omite consentimiento.
    otro=client.post(f'/plus/quiz/{jid}/repair/propose',data={'numero':'2','consent':'true'},
                  files={'file':('otro.pdf',blob,'application/pdf')})
    assert otro.status_code==422
    sin=client.post(f'/plus/quiz/{jid}/repair/propose',data={'numero':'2','consent':'false'},
                  files={'file':(PDF.name,blob,'application/pdf')})
    assert sin.status_code==422

    def simulacion_verificador(lote,todas,paginas,key,modelo):
        idx,_=lote[0]
        return ({idx:{'respaldada':True,'explicacion_correcta':True,'duplicada':False,
                      'ambiguedad_global':False,'opciones_validas':['A'],
                      'texto_opcion_elegida':'Sondas de ARN',
                      'respuesta_corta_correcta':False,'respuesta_abierta':'',
                      'motivo':'Verificación simulada de fuente y alternativas.'}},[],False)
    api.exam.evaluar_lote=simulacion_verificador
    r=client.post(f'/plus/quiz/{jid}/repair/verify',data={'numero':'1','consent':'true'},
                  files={'file':(PDF.name,blob,'application/pdf')})
    assert r.status_code==200, r.text
    assert r.json()['estado']==ESTADO_APROBADO, r.text
    saved=json.loads((ruta/'registro.json').read_text(encoding='utf-8'))
    assert len(saved['public_data']['preguntas'])==1
    assert (ruta/saved['files']['simulacro']).is_file()
    assert (ruta/saved['files']['solucionario']).is_file()
    visible=client.get(f'/plus/quiz/{jid}')
    assert visible.status_code==200 and len(visible.json()['preguntas'])==1
    assert '"respuesta"' not in visible.text and '"explicacion"' not in visible.text
    intento=client.post(f'/plus/quiz/{jid}/submit',json={'respuestas':{'1':'A'}})
    assert intento.status_code==200 and intento.json()['aciertos']==1, intento.text
    assert client.get('/plus/quiz-history').json()['intentos']
    print('VALIDACIÓN SIMULADA: solo la pregunta aprobada entra al examen y al historial.')

    # El sistema no reemplaza una pregunta ya aprobada ni la da por válida solo por la propuesta.
    respuesta_prohibida=client.post(f'/plus/quiz/{jid}/repair/propose',
            data={'numero':'1','consent':'true'},files={'file':(PDF.name,blob,'application/pdf')})
    assert respuesta_prohibida.status_code==409

    # Si el verificador sufre un límite técnico, la propuesta recién creada sigue pendiente.
    def mock_segunda_propuesta(anterior,todas,paginas,key,modelo):
        return {'tipo':'opcion_multiple','nivel':'intermedio',
                'enunciado':'¿Qué estructura forman sondas de ARN con el ADN viral en CH2?',
                'opciones':['A. Híbridos de ácidos nucleicos','B. Cultivos virales',
                           'C. Proteínas E6 marcadas','D. Genotipos por secuenciación'],
                'respuesta':'A','explicacion':'El método utiliza hibridación de sondas de ARN con ADN viral.',
                'pagina':3,'evidencia':'mediante el uso de un cóctel de sondas de ARN'}
    api.recuperar.proponer=mock_segunda_propuesta
    r=client.post(f'/plus/quiz/{jid}/repair/propose',data={'numero':'2','consent':'true'},
                  files={'file':(PDF.name,blob,'application/pdf')})
    assert r.status_code==200, r.text
    def fallo_de_cuota(lote,todas,paginas,key,modelo):
        return {},['Revisión detenida (429) por cuota de Groq'],True
    api.exam.evaluar_lote=fallo_de_cuota
    retry=client.post(f'/plus/quiz/{jid}/repair/verify',data={'numero':'2','consent':'true'},
                  files={'file':(PDF.name,blob,'application/pdf')})
    assert retry.status_code==200 and retry.json()['estado']=='PENDIENTE_REVISION',retry.text
    guardado=json.loads((ruta/'registro.json').read_text(encoding='utf-8'))
    assert guardado['data']['preguntas'][1]['estado_revision']=='PENDIENTE_REVISION'
    assert len(guardado['public_data']['preguntas'])==1
    print('LÍMITE DE API: error técnico no promueve ni borra preguntas aprobadas.')

    # La siguiente cuenta no puede entrar ni repararlo (aislamiento por usuario).
    u['id']=72
    assert client.get(f'/plus/quiz/{jid}/repair/status').status_code==404
    assert client.post(f'/plus/quiz/{jid}/repair/propose',data={'numero':'2','consent':'true'},
             files={'file':(PDF.name,blob,'application/pdf')}).status_code==404
    u['id']=71; u['premium']=False
    assert client.get(f'/plus/quiz/{jid}/repair/status').status_code==403
    app.dependency_overrides.clear()
    client.close()
    print('ACCESO: sesión ajena bloqueada; Plus obligatorio salvo modo piloto.')
print('PRUEBA FASE 5N COMPLETADA. Sin consultas a Groq ni cambios en bases reales.')
