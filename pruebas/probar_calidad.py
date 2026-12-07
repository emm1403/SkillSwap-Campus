"""Pruebas sin Groq de referencias, filtro y exportación de una guía.

Si apuntes_VPH.pdf y registro.json están junto a este proyecto, también los usa.
De lo contrario ejecuta pruebas con texto de muestra construido en memoria.
"""
import io
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studysprint_calidad import (ubicar_evidencias, numero_pagina, fragmentos_equilibrados,
                                  evaluar_conceptos_groq, calificar_conceptos)
import studysprint_validado as ss


def run():
    assert numero_pagina('página 7',9)==7
    assert numero_pagina('16',9) is None
    assert numero_pagina('6',9)==6
    assert numero_pagina('algo extraño',9) is None

    páginas=[
        'Documento sobre técnica X. La prueba de captura se basa en una reacción de unión entre sustancias. '
        'Su señal final es un resultado cualitativo.' * 4,
        'Una técnica diferente Z permite cuantificar la cantidad de muestra mediante procedimientos apropiados. '*4,
    ]
    mock={'conceptos':[{'titulo':'Captura', 'explicacion':'La técnica X es cualitativa',
                        'ejemplo':'Da un resultado cualitativo','pagina':'PDF 1',
                        'evidencia':'La prueba de captura se basa en una reacción de unión entre sustancias'}],
          'preguntas':[]}
    ubicados,w=ubicar_evidencias(mock,páginas)
    assert ubicados['conceptos'][0]['pagina']==1,ubicados
    assert not w,w
    # Comprueba la evaluación independiente sin API ni archivo de claves.
    def revisar_falso(params):
        payload=json.loads(params['messages'][1]['content'])
        return json.dumps({'conceptos':[
            {'id':c['id'], 'respaldado':True, 'pagina':c['pagina_propuesta'], 'motivo':'La fuente respalda el enunciado.'}
            for c in payload['conceptos']]})
    prepared, warnings=ss.procesar_datos(ubicados,páginas)
    revisions,w=evaluar_conceptos_groq(prepared['conceptos'],páginas,'clave-no-usada','openai/gpt-oss-20b',revisar_falso)
    summary=calificar_conceptos(prepared,páginas,revisions)
    assert summary['conceptos_aprobados_automaticamente']==1,summary
    assert prepared['conceptos'][0]['estado_revision']=='APROBACION_AUTOMATICA'
    assert 'PARTE OMITIDA' in fragmentos_equilibrados(['A'*8000,'B'*8000])
    print('PRUEBA LOCAL: páginas, citas y revisión simulada funcionan. No se consultó Groq.')

if __name__=='__main__':
    run()
