"""Smoke test generación desde Flet-API sin IA real: no toca bases existentes."""
from pathlib import Path
import sys, json, os, tempfile, hashlib
from fastapi.testclient import TestClient
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from fase5_server import app
from fase4_server import get_user
import studysprint_api as api


def run():
    oldout=api.OUT; oldgen=api.generar_con_ia; oldreview=api.evaluar_conceptos_groq
    key=os.environ.get('GROQ_API_KEY')
    os.environ['GROQ_API_KEY']='SIMULACION_LOCAL_SIN_GROQ'
    app.dependency_overrides[get_user]=lambda:{'id': 99,'name':'prueba temporal','premium':True}
    record=json.loads((BASE/'pruebas'/'registro_prueba_5i.json').read_text(encoding='utf-8'))
    def generar(paginas, tipo):
        assert tipo=='guia'
        return record['data']
    def review(conceptos,paginas,clave,modelo):
        assert len(conceptos)==4
        return {1:{'respaldado':True,'pagina':2,'motivo':'simulación local'},
                2:{'respaldado':True,'pagina':4,'motivo':'simulación local'}}, ['Revisión no disponible para conceptos 3-4 (HTTP 429).']
    api.generar_con_ia=generar; api.evaluar_conceptos_groq=review
    try:
        with tempfile.TemporaryDirectory() as td:
            api.OUT=Path(td)
            test=TestClient(app)
            pdf=(BASE/'apuntes_VPH.pdf').read_bytes()
            r=test.post('/plus/generate',data={'consent':'true','tipo':'guia'},
                 files={'file':('apuntes_VPH.pdf',pdf,'application/pdf')})
            assert r.status_code==200, r.text[:500]
            out=r.json()
            assert out['revision']['conceptos_aprobados_automaticamente']==2
            assert out['revision']['reintentos_disponibles']==2
            assert len(out['conceptos'])==2
            reg=json.loads((api.OUT/'u99'/out['job_id']/'registro.json').read_text(encoding='utf8'))
            assert reg['source_sha256']==hashlib.sha256(pdf).hexdigest()
            assert test.get('/plus/latest').json()['available'] is True
            assert test.get(f'/plus/download/{out["job_id"]}/guia').status_code==200
        print('GENERACION FASE 5I COMPLETADA: 2 aprobados, 2 pendientes recuperables. Sin Groq ni BD reales.')
    finally:
        api.OUT=oldout; api.generar_con_ia=oldgen; api.evaluar_conceptos_groq=oldreview
        app.dependency_overrides.pop(get_user,None)
        if key is None:os.environ.pop('GROQ_API_KEY',None)
        else:os.environ['GROQ_API_KEY']=key
if __name__=='__main__':run()
