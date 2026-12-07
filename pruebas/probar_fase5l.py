"""Fase 5L, pruebas SIN Groq y con bases de datos TEMPORALES."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import studysprint_quiz as quiz
import studysprint_historial as h

demo = json.loads((BASE / 'src' / 'recursos' / 'examen_vph_demostracion.json').read_text(encoding='utf-8'))
registro = {'data': {'titulo': demo['titulo'], 'preguntas': demo['preguntas']}}
correcta = demo['preguntas'][0]['respuesta']
resultado = quiz.calificar(registro, {'1': correcta}, demo=True)
assert resultado['aciertos'] == 1, resultado
assert resultado['total_calificable'] == 6
assert resultado['sin_responder'] == 5
assert resultado['incorrectas'] == 0
assert resultado['detalles'][0]['estado'] == 'correcta'
assert resultado['detalles'][1]['estado'] == 'sin_responder'
assert resultado['detalles'][6]['estado'] == 'abierta_sin_responder'
incorrecta = next(x for x in 'ABCD' if x != correcta)
resultado_mal = quiz.calificar(registro, {'1': incorrecta}, demo=True)
assert resultado_mal['incorrectas'] == 1 and resultado_mal['sin_responder'] == 5
assert resultado_mal['detalles'][0]['estado'] == 'incorrecta'
print('MOTOR: 1/6, 5 sin responder, incorrectas distinguidas, abiertas sin nota.')

with tempfile.TemporaryDirectory(prefix='skillswap_historial_') as d:
    tmp = Path(d)
    intento = h.guardar(tmp, 77, None, demo['titulo'], resultado)
    assert len(h.listar(tmp,77)) == 1
    assert h.obtener(tmp,77,intento)['resultado']['sin_responder'] == 5
    assert h.obtener(tmp,88,intento) is None
    assert h.listar(tmp,88) == []
    assert h.obtener(tmp,77, '../archivo') is None
    assert (tmp / 'historial_examenes.sqlite3').is_file()
print('HISTORIAL: se guarda en SQLite separado y no se mezcla entre usuarios.')

try:
    from fastapi.testclient import TestClient
except ImportError:
    raise SystemExit('Falta FastAPI/httpx: usa el entorno .venv del proyecto.')

with tempfile.TemporaryDirectory(prefix='skillswap_fase5l_api_') as d:
    tmp = Path(d)
    for name in ('server.py','fase4_server.py','fase5_server.py',
                 'studysprint_calidad.py','studysprint_validado.py','studysprint_examen.py'):
        fuente = BASE / 'pruebas' / 'soporte_api' / name
        assert fuente.is_file(), f'Falta archivo soporte {name}'
        shutil.copy2(fuente, tmp / name)
    for name in ('studysprint_api.py','studysprint_quiz.py','studysprint_historial.py'):
        shutil.copy2(BASE / name, tmp / name)
    shutil.copy2(BASE/'pruebas'/'soporte_api'/'esco_catalogo.csv', tmp/'esco_catalogo.csv')
    (tmp/'src'/'recursos').mkdir(parents=True)
    shutil.copy2(BASE/'src'/'recursos'/'examen_vph_demostracion.json', tmp/'src'/'recursos'/'examen_vph_demostracion.json')
    for mod in ('server','fase4_server','fase5_server','studysprint_api','studysprint_quiz',
                'studysprint_historial','studysprint_calidad','studysprint_validado','studysprint_examen'):
        sys.modules.pop(mod,None)
    sys.path.insert(0,str(tmp))
    import studysprint_api as api
    from fase4_server import get_user
    from fase5_server import app
    client = TestClient(app)
    app.dependency_overrides[get_user] = lambda: {'id':77,'premium':True}
    res = client.post('/plus/quiz-demo/submit', json={'respuestas':{'1':correcta}})
    assert res.status_code == 200, res.text
    obj = res.json()
    assert obj['aciertos'] == 1 and obj['sin_responder'] == 5 and obj['guardado_historial']
    jid = obj['intento_id']
    res=client.get('/plus/quiz-history')
    assert res.status_code == 200 and len(res.json()['intentos'])==1, res.text
    assert client.get('/plus/quiz-history/'+jid).json()['resultado']['aciertos']==1
    app.dependency_overrides[get_user] = lambda: {'id':88,'premium':True}
    assert client.get('/plus/quiz-history').json()['intentos']==[]
    assert client.get('/plus/quiz-history/'+jid).status_code==404
    app.dependency_overrides[get_user] = lambda: {'id':77,'premium':True}
    job='abcdef0123456789abcdef01'
    folder=api.OUT/'u77'/job
    folder.mkdir(parents=True)
    reg={'data':{'titulo':demo['titulo'],'preguntas':demo['preguntas']},
         'owner':77,'files':{'simulacro':'02_simulacro.pdf'}}
    for q in reg['data']['preguntas']:
        q['estado_revision']='APROBACION_AUTOMATICA'
    (folder/'registro.json').write_text(json.dumps(reg,ensure_ascii=False),encoding='utf-8')
    assert 'respuesta_referencia' not in client.get('/plus/quiz/'+job).text
    res=client.post('/plus/quiz/'+job+'/submit',json={'respuestas':{'1':correcta}})
    assert res.status_code==200 and res.json()['sin_responder']==5 and res.json()['guardado_historial']
    assert len(client.get('/plus/quiz-history').json()['intentos'])==2
    app.dependency_overrides[get_user] = lambda: {'id':77,'premium':False}
    assert client.get('/plus/quiz-history').status_code==403
    app.dependency_overrides.clear()
print('API: demo y exámenes aprobados se guardan; no se revelan claves y se aísla el historial.')
print('PRUEBA FASE 5L COMPLETADA. No se consultó Groq ni se modificaron las bases reales.')
