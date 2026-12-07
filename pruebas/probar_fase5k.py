"""Prueba local Fase 5K: motor de quiz + API aislada en carpeta temporal.
No consulta Groq, no modifica cuentas reales ni bases reales.
"""
import json
import shutil
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import studysprint_quiz as motor

fixture = json.loads((BASE / "src" / "recursos" / "examen_vph_demostracion.json").read_text(encoding="utf-8"))
registro = {"data": {"titulo": fixture["titulo"], "preguntas": deepcopy(fixture["preguntas"])}}
visible = motor.publicar(registro, demo=True)
assert len(visible["preguntas"]) == 10
assert visible["num_calificables"] == 6 and visible["num_abiertas"] == 4
assert all("respuesta" not in q and "explicacion" not in q for q in visible["preguntas"])
respuestas = {str(i): q["respuesta"] for i, q in enumerate(fixture["preguntas"], 1) if q["tipo"] == "opcion_multiple"}
respuestas["7"] = "respuesta libre de práctica"
nota = motor.calificar(registro, respuestas, demo=True)
assert nota["aciertos"] == 6 and nota["total_calificable"] == 6
assert nota["abiertas_sin_calificar"] == 4
assert nota["porcentaje_opcion_multiple"] == 100.0
assert nota["detalles"][6]["correcta"] is None

# En producción, ningún examen sin aprobaciones se califica.
try:
    motor.calificar(registro, {})
    raise AssertionError("Se calificó un examen sin aprobar")
except ValueError:
    pass
registro['data']['preguntas'][0]['estado_revision'] = motor.APROBADA
registro['data']['preguntas'][1]['estado_revision'] = motor.APROBADA
assert len(motor.publicar(registro)["preguntas"]) == 2
assert motor.calificar(registro, {'1':'B', '2':'C'})['aciertos'] == 1
print('MOTOR: 10 preguntas de demostración, 6 de opción múltiple, 4 abiertas, nota correcta.')

# API integral: usa servidores y autenticación en una carpeta efímera.
try:
    from fastapi.testclient import TestClient
except ImportError:
    raise SystemExit("Para pruebas API instala las dependencias actuales de FastAPI.")

with tempfile.TemporaryDirectory(prefix="skillswap_quiz_test_") as d:
    tmp = Path(d)
    for name in ("server.py", "fase4_server.py", "fase5_server.py", "studysprint_calidad.py", "studysprint_validado.py", "studysprint_examen.py"):
        origen = BASE / "pruebas" / "soporte_api" / name
        if not origen.is_file():
            raise AssertionError(f"Falta archivo de prueba: {name}")
        shutil.copy2(origen, tmp / name)
    for name in ("studysprint_quiz.py", "studysprint_api.py"):
        shutil.copy2(BASE / name, tmp / name)
    shutil.copy2(BASE / "pruebas" / "soporte_api" / "esco_catalogo.csv", tmp / "esco_catalogo.csv")
    for mod in ("server", "fase4_server", "fase5_server", "studysprint_api", "studysprint_quiz", "studysprint_calidad", "studysprint_validado", "studysprint_examen"):
        sys.modules.pop(mod, None)
    sys.path.insert(0, str(tmp))
    import studysprint_api as api
    from fase4_server import get_user
    from fase5_server import app
    client = TestClient(app)
    app.dependency_overrides[get_user] = lambda: {"id": 77, "premium": True}
    job = "abcdef0123456789abcdef01"
    carpeta = api.OUT / 'u77' / job
    carpeta.mkdir(parents=True)
    registro['owner'] = 77
    registro['source_name'] = 'apuntes_VPH.pdf'
    registro['files'] = {'simulacro': '02_simulacro.pdf', 'solucionario': '03_solucionario.pdf'}
    (carpeta / 'registro.json').write_text(json.dumps(registro, ensure_ascii=False), encoding='utf-8')
    r = client.get('/plus/quiz/latest')
    assert r.status_code == 200 and r.json()['available'] is True, r.text
    r = client.get(f'/plus/quiz/{job}')
    assert r.status_code == 200 and len(r.json()['preguntas']) == 2, r.text
    assert '"respuesta"' not in r.text and '"explicacion"' not in r.text
    r = client.post(f'/plus/quiz/{job}/submit', json={'respuestas': {'1':'A','2':'C'}})
    assert r.status_code == 200 and r.json()['aciertos'] == 2, r.text
    assert all('respuesta_referencia' in q for q in r.json()['detalles'])
    app.dependency_overrides[get_user] = lambda: {"id": 88, "premium": True}
    assert client.get(f'/plus/quiz/{job}').status_code == 404
    assert client.post(f'/plus/quiz/{job}/submit', json={'respuestas': {}}).status_code == 404
    assert client.get('/plus/quiz/latest').json()['available'] is False
    app.dependency_overrides[get_user] = lambda: {"id": 77, "premium": False}
    # El modo piloto no está activado en las pruebas.
    assert client.get(f'/plus/quiz/{job}').status_code == 403
    app.dependency_overrides.clear()
print('API: examen aislado por usuario, sin revelar respuestas y sin calificar exámenes pendientes.')
print('PRUEBA FASE 5K COMPLETADA. No se utilizó Groq ni se modificaron las bases reales.')
