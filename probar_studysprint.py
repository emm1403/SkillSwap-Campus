"""Prueba inicial de StudySprint AI con GroqCloud.

Ubica este archivo junto a .env en la carpeta raíz de SkillSwap_Fase1.
No modifica las bases de datos ni el servidor FastAPI.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq, GroqError


CARPETA_PROYECTO = Path(__file__).resolve().parent
load_dotenv(CARPETA_PROYECTO / ".env")
clave = os.getenv("GROQ_API_KEY", "").strip()

if not clave or clave == "PEGA_AQUI_TU_CLAVE_PRIVADA":
    print("ERROR: No encuentro una clave válida GROQ_API_KEY en el archivo .env")
    print("Comprueba que .env esté junto a probar_studysprint.py y guarda el archivo.")
    raise SystemExit(1)

print("Conectando con StudySprint AI (GroqCloud)...")

try:
    cliente = Groq(api_key=clave, timeout=30.0, max_retries=0)
    respuesta = cliente.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[
            {
                "role": "system",
                "content": (
                    "Eres un asistente educativo universitario. Responde en español, "
                    "con un plan realista, claro y específico. No inventes recursos "
                    "ni enlaces, y deja claro que el plan es orientativo."
                ),
            },
            {
                "role": "user",
                "content": (
                    "StudySprint AI: Crea un plan de estudio para un examen de Cálculo I "
                    "dentro de 5 días. Tengo 30 minutos cada día, necesito reforzar "
                    "límites y derivadas. Incluye exactamente cinco días, con "
                    "actividades y tiempos que sumen 30 minutos por día. "
                    "Cierra con una recomendación breve para autoevaluarme."
                ),
            },
        ],
        max_completion_tokens=1200,
    )
    texto = respuesta.choices[0].message.content
    if not texto:
        print("El modelo respondió, pero no devolvió texto visible. Avísame qué aparece.")
        raise SystemExit(1)
    print("\n========== PLAN GENERADO POR IA ==========\n")
    print(texto)
    print("\n==========================================\n")
    print("PRUEBA COMPLETADA: la conexión con el modelo funciona.")
except GroqError as error:
    # Evitamos imprimir la excepción completa por si incluye datos de la solicitud.
    codigo = getattr(error, "status_code", None)
    print("No fue posible completar la solicitud a GroqCloud.")
    print("Tipo de error:", type(error).__name__)
    if codigo is not None:
        print("Código HTTP:", codigo)
    if codigo == 401:
        print("Revisa si la clave de .env está copiada correctamente.")
    elif codigo == 429:
        print("Se alcanzó un límite de consultas de tu cuenta o modelo.")
    elif codigo == 404:
        print("El modelo podría no estar habilitado para tu cuenta.")
    else:
        print("Comprueba la conexión a internet y los permisos de tu cuenta.")
    raise SystemExit(1)
