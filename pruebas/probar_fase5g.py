"""Prueba local Fase 5G: no usa API, no toca bases de datos ni lee .env.
Se ejecuta desde la raíz SkillSwap_Fase1.
"""
from __future__ import annotations
from pathlib import Path
import sys
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studysprint_calidad import (localizar_tabla_rendimiento, fragmentos_equilibrados,
    fragmentos_para_revision, ubicar_evidencias)


def probar():
    fuente = ROOT / 'apuntes_VPH.pdf'
    if not fuente.is_file():
        raise SystemExit('Coloca apuntes_VPH.pdf en la carpeta principal para esta prueba local.')
    reader = PdfReader(str(fuente))
    paginas = [p.extract_text() or '' for p in reader.pages]
    if len(paginas) != 9:
        raise SystemExit('Esta prueba específica espera los apuntes de VPH de nueve páginas.')
    tabla = localizar_tabla_rendimiento(paginas, 1200)
    assert '[TABLA DE COMPARACIÓN · PÁGINA PDF 8]' in tabla, 'No se encontró la tabla 2 en página 8'
    assert 'RealTime 95,0 87,2' in tabla
    assert 'Aptima HPV 97,6 90,2' in tabla
    assert 'Cervista HPV 16/18 100' in tabla
    assert 'Cervista HPV HR 100' not in tabla
    contexto = fragmentos_equilibrados(paginas, presupuesto=10100) + '\n' + tabla
    assert len(contexto) < 15000
    conceptos = [
        {'titulo': 'Captura de Híbridos 2', 'pagina': 2, 'explicacion': 'Sensibilidad 97,5 %; especificidad 84,3 %',
         'evidencia': 'La prueba de Captura de Híbridos 2 (CH2) es la prueba más antigua utilizada en tamizaje'},
        {'titulo': 'Abbott RealTime', 'pagina': 5, 'explicacion': 'Sensibilidad 95,0 %, especificidad 87,2 %'},
        {'titulo': 'APTIMA HPV Assay', 'pagina': 6, 'explicacion': 'Sensibilidad 97,6 % y especificidad 90,2 %'},
        {'titulo': 'Cervista HPV HR', 'pagina': 4, 'explicacion': 'Prueba Cervista HPV HR'},
    ]
    for i, c in enumerate(conceptos, 1):
        fragmento = fragmentos_para_revision(c, paginas)
        assert fragmento and len(fragmento) < 7500, (i, len(fragmento))
        if i in (1, 2, 3):
            assert '[TABLA DE COMPARACIÓN · PÁGINA PDF 8]' in fragmento
        if i == 1:
            assert '13 VPH-AR' in fragmento
        if i == 2:
            assert 'RealTime 95,0 87,2' in fragmento
        if i == 3:
            assert 'Aptima HPV 97,6 90,2' in fragmento
        if i == 4:
            assert 'Cervista HPV 16/18' in fragmento
    print('PRUEBA FASE 5G COMPLETADA')
    print('Fuentes de pruebas y tabla 2 disponibles para el revisor.')
    print('No se utilizó Groq ni se modificaron cuentas, créditos o bases de datos.')


if __name__ == '__main__':
    probar()
