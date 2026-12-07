"""Prueba sin red: reanudar guía Fase 5H con PDF y cuenta de ensayo."""
from pathlib import Path
import json
import os
import sys
import tempfile
from fastapi.testclient import TestClient

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import studysprint_api as api
from fase5_server import app
from fase4_server import get_user


def run():
    original_out = api.OUT
    original_review = api.evaluar_conceptos_groq
    original_gen = api.generar_con_ia
    old_key = os.environ.get('GROQ_API_KEY')
    app.dependency_overrides[get_user] = lambda: {'id': 99, 'name': 'ensayo', 'premium': True}
    os.environ['GROQ_API_KEY'] = 'SIMULACION_SIN_RED'
    count = {'rev': 0, 'gen': 0}
    def no_generar(*args, **kwargs):
        count['gen'] += 1
        raise AssertionError('No debía regenerar el documento')
    def revision_simulada(conceptos, paginas, key, model):
        count['rev'] += 1
        assert len(conceptos) == 2, 'Se deben revisar exactamente los dos pendientes'
        assert 'Cobas' in conceptos[0]['titulo']
        assert 'Aptima' in conceptos[1]['titulo']
        return ({1: {'respaldado': True, 'pagina': 5, 'motivo': 'Comprobación simulada de la fuente'},
                 2: {'respaldado': True, 'pagina': 6, 'motivo': 'Comprobación simulada de la fuente'}}, [])
    try:
        api.evaluar_conceptos_groq = revision_simulada
        api.generar_con_ia = no_generar
        with tempfile.TemporaryDirectory() as tmp:
            api.OUT = Path(tmp)
            source = (BASE / 'apuntes_VPH.pdf').read_bytes()
            record = json.loads((BASE / 'pruebas' / 'registro_prueba_5i.json').read_text(encoding='utf8'))
            record['owner'] = 99
            jid = '0123456789abcdef01234567'
            dest = api.OUT / 'u99' / jid
            dest.mkdir(parents=True)
            (dest / 'registro.json').write_text(json.dumps(record, ensure_ascii=False),encoding='utf8')
            # PDF anterior de la cuenta: será sustituido cuando terminen las revisiones.
            api.ss.crear_pdf(dest / '01_guia_explicativa.pdf', 'guia', record['public_data'], 'apuntes_VPH.pdf', record.get('warnings', []))
            client = TestClient(app)
            status = client.get('/plus/latest')
            assert status.status_code == 200, status.text
            assert status.json()['revision']['reintentos_disponibles'] == 2
            wrong = client.post(f'/plus/review/{jid}', data={'consent': 'true'},
                                files={'file': ('otro.pdf', source, 'application/pdf')})
            assert wrong.status_code == 422, wrong.text
            assert count['rev'] == 0
            ok = client.post(f'/plus/review/{jid}', data={'consent': 'true'},
                             files={'file': ('apuntes_VPH.pdf', source, 'application/pdf')})
            assert ok.status_code == 200, ok.text
            result = ok.json()
            assert len(result['conceptos']) == 4, result['revision']
            assert result['revision']['conceptos_aprobados_automaticamente'] == 4
            assert result['revision']['reintentos_disponibles'] == 0
            assert count == {'rev': 1, 'gen': 0}, count
            updated=json.loads((dest / 'registro.json').read_text(encoding='utf8'))
            assert updated['source_sha256']
            assert len(updated['public_data']['conceptos']) == 4
            assert client.get(f'/plus/download/{jid}/guia').status_code==200
            assert client.get('/plus/latest').json()['available'] is False
            already = client.post(f'/plus/review/{jid}', data={'consent':'true'},
                                  files={'file':('apuntes_VPH.pdf',source,'application/pdf')})
            assert already.status_code == 409
            app.dependency_overrides[get_user]=lambda:{'id':98, 'name':'otra cuenta','premium':True}
            foreign=client.post(f'/plus/review/{jid}',data={'consent':'true'},
                                files={'file':('apuntes_VPH.pdf',source,'application/pdf')})
            assert foreign.status_code == 404
        print('PRUEBA FASE 5I COMPLETADA')
        print('Se reanudaron únicamente 2/4 conceptos sin generar contenido nuevo.')
        print('Se conservaron los 2 aprobados y se regeneró el PDF de forma simulada.')
        print('Cuentas y bases reales intactas. No se consultó Groq.')
    finally:
        api.OUT=original_out
        api.evaluar_conceptos_groq=original_review
        api.generar_con_ia=original_gen
        app.dependency_overrides.pop(get_user,None)
        if old_key is None:os.environ.pop('GROQ_API_KEY',None)
        else:os.environ['GROQ_API_KEY']=old_key

if __name__ == '__main__': run()
