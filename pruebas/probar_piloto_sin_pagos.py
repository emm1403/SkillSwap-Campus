"""Verifica el formato de horas de Ecuador y el contador sin abrir Flet."""
from pathlib import Path
import ast
base=Path(__file__).resolve().parents[1]
source=(base/'src'/'main.py').read_text(encoding='utf-8')
tree=ast.parse(source)
fns=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in ('fecha_ecuador','contar_solicitudes_pendientes')]
ns={}
from datetime import datetime, timezone, timedelta
ns.update(datetime=datetime,timezone=timezone,timedelta=timedelta)
ns['ECUADOR_TZ']=timezone(timedelta(hours=-5))
exec(compile(ast.Module(body=fns,type_ignores=[]),'<prueba>', 'exec'),ns)
convert=ns['fecha_ecuador']
assert convert('2026-12-06 23:56:09') == '06/12/2026 18:56'
assert convert('2026-12-07T00:00:35Z') == '06/12/2026 19:00'
assert convert('2026-12-06T18:00:00-05:00') == '06/12/2026 18:00'
assert convert('fecha invalida') == 'fecha invalida'
count=ns['contar_solicitudes_pendientes']
assert count([{'tutor_id':9,'status':'pending'},{'tutor_id':9,'status':'accepted'},{'tutor_id':7,'status':'pending'}],9)==1
assert 'STUDYSPRINT_PILOT_DEMO=1' in source
print('PILOTO SIN PAGOS VALIDADO: fechas Ecuador, contador y acceso Plus de demostración conservado.')
