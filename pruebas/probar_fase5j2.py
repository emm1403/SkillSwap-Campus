"""Test local sin API ni cambios de bases: ejecutar desde raíz SkillSwap_Fase1."""
from pathlib import Path
import sys
import json
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studysprint_examen as m

def revisar_ok(letter, label):
    return {'respaldada':True, 'explicacion_correcta':True, 'duplicada':False,
            'ambiguedad_global':False,'opciones_validas':[letter],
            'texto_opcion_elegida':label,'respuesta_abierta':'',
            'respuesta_corta_correcta':False,'motivo':'Revisión de prueba local'}

def main():
    q={'tipo':'opcion_multiple','respuesta':'B','opciones':['A. CareHPV','B. Xpert HPV','C. Aptima HPV','D. Cervista HPV 16/18']}
    assert m.respuesta_independiente(revisar_ok('B','Xpert HPV'),q)[0]
    ok,msg=m.respuesta_independiente(revisar_ok('D','Xpert HPV'),q)
    assert not ok and 'contradictorio' in msg.lower(),msg
    ok,msg=m.respuesta_independiente(revisar_ok('B','Aptima HPV'),q)
    assert not ok and 'contradictorio' in msg.lower(),msg
    qa={'tipo':'respuesta_corta','respuesta':'Captura de Híbridos 2'}
    revisar={'respaldada':True,'explicacion_correcta':True,'duplicada':False,
            'ambiguedad_global':False, 'opciones_validas':['B'],
            'respuesta_abierta':'', 'respuesta_corta_correcta':True}
    assert not m.respuesta_independiente(revisar,qa)[0]
    revisar['opciones_validas']=[]
    revisar['respuesta_abierta']='Captura de Híbridos 2'
    assert m.respuesta_independiente(revisar,qa)[0]
    fixture=json.loads((ROOT/'pruebas'/'examen_vph_demostracion.json').read_text(encoding='utf-8'))
    assert len(fixture['preguntas']) == 10
    assert len([q for q in fixture['preguntas'] if q['tipo']=='opcion_multiple']) == 6
    assert len([q for q in fixture['preguntas'] if q['tipo']=='respuesta_corta']) == 4
    assert [q['respuesta'] for q in fixture['preguntas'][:6]] == list('ACBDBA')
    pdf=ROOT/'apuntes_VPH.pdf'
    if pdf.exists():
        from hashlib import sha256
        assert sha256(pdf.read_bytes()).hexdigest() == fixture['source_sha256'], 'PDF distinto al verificado: NO usar el ejemplo como si fuese del PDF actual.'
        from pypdf import PdfReader
        paginas=[p.extract_text() or '' for p in PdfReader(str(pdf)).pages]
        q=fixture['preguntas'][5]
        fuente=m.extraer_fuente({'pagina':8,'evidencia':'Tabla 2. Rendimiento de las pruebas de VPH utilizadas para tamizaje primario','enunciado':'¿Cuál presenta mayor especificidad?','opciones':q['opciones']},paginas)
        assert 'TABLA COMPARATIVA' in fuente and '90,2' in fuente and '81,5' in fuente, 'Tabla 2 no está accesible al comienzo del contexto'
        print('Fuente original y tabla 2 verificadas.')
    else:
        print('AVISO: falta apuntes_VPH.pdf; se comprobaron solo las reglas estructurales.')
    print('PRUEBA FASE 5J2 COMPLETADA')
    print('Letras, texto, respuestas abiertas y muestra corregida comprobadas.')
    print('No se utilizó Groq ni se modificaron cuentas, tutorías, créditos o bases de datos.')

if __name__ == '__main__': main()
