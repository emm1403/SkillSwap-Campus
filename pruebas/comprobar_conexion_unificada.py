"""Diagnóstico sin enviar contraseñas ni realizar consultas a Groq.
Ejecutar con el servidor unificado en el puerto 8000.
"""
import ast
from pathlib import Path
import requests

raiz = Path(__file__).resolve().parents[1]
app = (raiz / 'src' / 'main.py').read_text(encoding='utf-8')
ast.parse(app)
assert 'evento_no_bloqueante(callback)' in app, 'No se instaló el main.py corregido.'
print('INTERFAZ: versión no bloqueante encontrada y sintaxis válida.')

for ruta, esperado in [('/health', 200), ('/api/health', 200), ('/api/login', 405)]:
    url = 'http://127.0.0.1:8000' + ruta
    try:
        respuesta = requests.get(url, timeout=5)
    except requests.exceptions.RequestException as exc:
        raise SystemExit('ERROR: no es posible acceder a ' + url + ': ' + str(exc)) from exc
    print(f'{ruta}: HTTP {respuesta.status_code}')
    if respuesta.status_code != esperado:
        raise SystemExit(f'ERROR: se esperaba HTTP {esperado} en {ruta}. Verifica deploy_web.py y fase5_server.py.')
print('API Y FLET PREPARADOS: puedes probar el botón Entrar sin modificar las bases de datos.')
