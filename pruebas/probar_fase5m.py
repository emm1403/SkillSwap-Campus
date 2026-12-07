"""Prueba Fase 5M sin Groq y con SQLite/archivos exclusivamente temporales.
Ejecutar desde raíz: .\\.venv\\Scripts\\python.exe pruebas\\probar_fase5m.py
"""
import ast
import json
import shutil
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ast.parse((BASE / 'src/main.py').read_text(encoding='utf-8'))
print('INTERFAZ: código Flet con biblioteca de simulacros sintácticamente válido.')

with tempfile.TemporaryDirectory(prefix='skillswap_5m_') as carpeta:
    tmp = Path(carpeta)
    for name in ('server.py','fase4_server.py','fase5_server.py',
                 'studysprint_calidad.py','studysprint_validado.py','studysprint_examen.py'):
        src = BASE/'pruebas'/'soporte_api'/name
        assert src.is_file(), f'Falta soporte para prueba: {src}'
        shutil.copy2(src, tmp/name)
    for name in ('studysprint_api.py','studysprint_quiz.py','studysprint_historial.py'):
        shutil.copy2(BASE/name, tmp/name)
    shutil.copy2(BASE/'pruebas'/'soporte_api'/'esco_catalogo.csv', tmp/'esco_catalogo.csv')
    (tmp/'src'/'recursos').mkdir(parents=True)
    shutil.copy2(BASE/'src'/'recursos'/'examen_vph_demostracion.json', tmp/'src'/'recursos'/'examen_vph_demostracion.json')
    for mod in ('server','fase4_server','fase5_server','studysprint_api','studysprint_quiz',
                'studysprint_historial','studysprint_calidad','studysprint_validado','studysprint_examen'):
        sys.modules.pop(mod, None)
    sys.path.insert(0, str(tmp))
    from fastapi.testclient import TestClient
    from fase4_server import get_user
    from fase5_server import app
    import studysprint_api as api

    usuario = {'id':71,'premium':True}
    app.dependency_overrides[get_user] = lambda: usuario
    client=TestClient(app)
    demo = json.loads((tmp/'src'/'recursos'/'examen_vph_demostracion.json').read_text(encoding='utf-8'))

    def crear_trabajo(owner, job_id, nombre, estados):
        destino = api.OUT / f'u{owner}' / job_id
        destino.mkdir(parents=True)
        preguntas = json.loads(json.dumps(demo['preguntas'], ensure_ascii=False))
        for i, q in enumerate(preguntas):
            q['estado_revision'] = estados[i] if i < len(estados) else 'PENDIENTE_REVISION'
        registro = {'owner':owner,'source_name':nombre,
                    'files':{'simulacro':'02_simulacro.pdf','solucionario':'03_solucionario.pdf'},
                    'data':{'titulo':f'Examen de {nombre}','preguntas': preguntas}}
        (destino/'registro.json').write_text(json.dumps(registro, ensure_ascii=False),encoding='utf-8')

    listo = 'APROBACION_AUTOMATICA'
    pendiente = 'PENDIENTE_REVISION'
    crear_trabajo(71, 'a'*24, 'biologia.pdf', [listo,listo]+[pendiente]*8)
    crear_trabajo(71, 'b'*24, 'calculo.pdf', [pendiente]*10)
    crear_trabajo(72, 'c'*24, 'privado.pdf', [listo]*10)
    # El usuario solo ve sus propios trabajos y sin soluciones.
    catalogo = client.get('/plus/quiz/catalog')
    assert catalogo.status_code == 200, catalogo.text
    lista = catalogo.json()['examenes']
    assert len(lista)==2, lista
    jobs = {x['job_id']: x for x in lista}
    assert set(jobs)=={'a'*24,'b'*24}
    assert jobs['a'*24]['puede_practicar'] and jobs['a'*24]['preguntas_aprobadas']==2
    assert jobs['a'*24]['preguntas_pendientes']==8
    assert not jobs['b'*24]['puede_practicar'] and jobs['b'*24]['puede_revisar']
    assert 'respuesta' not in catalogo.text.lower() or 'respuesta_referencia' not in catalogo.text
    assert not any(word in catalogo.text for word in ('"explicacion"','"respuesta"','privado.pdf'))
    print('CATÁLOGO: 2 trabajos propios, borrador bloqueado y sin respuestas expuestas.')

    # Las preguntas aprobadas sí se pueden responder: 2 de opción múltiple.
    q = client.get('/plus/quiz/'+'a'*24)
    assert q.status_code == 200, q.text
    assert len(q.json()['preguntas'])==2
    assert '"respuesta"' not in q.text and '"explicacion"' not in q.text
    correct = demo['preguntas'][0]['respuesta']
    submit = client.post('/plus/quiz/'+'a'*24+'/submit', json={'respuestas':{'1':correct}})
    assert submit.status_code==200 and submit.json()['aciertos']==1, submit.text
    assert submit.json()['guardado_historial']
    intentos = client.get('/plus/quiz-history').json()['intentos']
    assert len(intentos)==1 and intentos[0]['trabajo_id']=='a'*24
    print('PRÁCTICA: 2 preguntas aprobadas, calificación e historial recuperables.')

    # Owner 72 no puede acceder al examen del usuario 71.
    usuario['id']=72
    mis_examenes=client.get('/plus/quiz/catalog').json()['examenes']
    assert len(mis_examenes)==1 and mis_examenes[0]['job_id']=='c'*24
    assert client.get('/plus/quiz/'+'a'*24).status_code==404
    assert client.post('/plus/quiz/'+'a'*24+'/submit', json={'respuestas':{}}).status_code==404
    assert client.get('/plus/quiz-history').json()['intentos']==[]
    usuario['id']=71; usuario['premium']=False
    assert client.get('/plus/quiz/catalog').status_code==403
    app.dependency_overrides.clear()
    client.close()
    print('PRIVACIDAD: acceso entre usuarios bloqueado y permiso Plus respetado.')

print('PRUEBA FASE 5M COMPLETADA. Sin Groq ni modificaciones a las bases reales.')
