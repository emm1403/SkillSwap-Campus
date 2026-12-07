"""SkillSwap Campus Fase 5 (Flet).
Ejecutar desde la carpeta del proyecto: Python del entorno virtual, src/main.py.
"""
import os
import requests
import asyncio
import inspect
import threading
import re
import json
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, urlunsplit
import flet as ft

# Importar el motor local tanto desde VS Code como desde la carpeta del proyecto.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from studysprint_quiz import publicar as publicar_quiz

API = os.getenv("SKILLSWAP_API_URL", "http://127.0.0.1:8000").rstrip("/")
# Identidad visual SkillSwap Campus 2026
BLUE = "#174A91"
TEAL = "#008E88"
NAVY = "#122B52"
PURPLE = "#6456C8"
INK = "#1C3152"
MUTED = "#64758F"
CANVAS = "#F4F7FC"
SURFACE = "#FFFFFF"
SOFT_BLUE = "#EAF2FF"
SOFT_TEAL = "#E7F8F5"




# SkillSwap en Ecuador continental: UTC−05:00, sin horario de verano.
ECUADOR_TZ = timezone(timedelta(hours=-5))

def fecha_ecuador(fecha_utc):
    """Convierte sellos SQLite/ISO UTC a hora de Ecuador sin cambiar los datos."""
    original = str(fecha_utc or "").strip()
    if not original:
        return "Sin fecha"
    try:
        fecha = datetime.fromisoformat(original.replace("Z", "+00:00"))
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        return fecha.astimezone(ECUADOR_TZ).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OverflowError):
        return original

def contar_solicitudes_pendientes(solicitudes, usuario_id):
    """Número de solicitudes ENTRANTES que debe aceptar/rechazar el tutor.

    Las solicitudes enviadas, las aceptadas y las archivadas no suman.
    """
    if not isinstance(solicitudes, list):
        return 0
    return sum(1 for sesion in solicitudes
               if isinstance(sesion, dict)
               and sesion.get("status") == "pending"
               and sesion.get("tutor_id") == usuario_id)


def main(page: ft.Page):
    page.title = "SkillSwap Campus | Enseña. Aprende. Comparte."
    page.bgcolor = CANVAS
    page.padding = 18
    page.scroll = ft.ScrollMode.AUTO
    page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
    page.theme_mode = ft.ThemeMode.LIGHT
    try:
        page.window.width = 760
        page.window.height = 820
    except Exception:
        pass

    token = None
    user = {}
    stage = "login"
    content = ft.Column(spacing=18, scroll=ft.ScrollMode.AUTO, expand=True,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    message = ft.Text("", color="#A42C2C")
    # Estado temporal de StudySprint: la clave Groq permanece SOLO en el servidor.
    selected_pdf = {"name": None, "bytes": None}
    plus_file_label = ft.Text("Todavía no has seleccionado un PDF.", color="#475569")
    plus_consent = ft.Checkbox(label="Autorizo enviar el TEXTO del PDF a Groq para generar materiales.", value=False)
    plus_status = ft.Text("", color=TEAL)
    plus_results = ft.Column(spacing=12)
    plus_previous = {"job_id": None, "source_name": None, "revision": {}}
    plus_exam_previous = {"job_id": None, "source_name": None, "revision": {}}
    plus_busy = False
    quiz_state = {"modo": None, "job_id": None, "titulo": "", "preguntas": [],
                  "respuestas": {}, "resultado": None, "demo_registro": None}
    historial_state = {"intentos": [], "detalle": None}
    catalogo_state = {"examenes": [], "aviso": ""}
    reparar_state = {"job_id": None, "source_name": "", "preguntas": [], "revision": {}}
    reparar_status = ft.Text("", color=TEAL)
    reparacion_busy = False
    coordinacion_state = {"session_id": None, "generation": 0, "live_task": None}
    # La tarjeta del menú se actualiza con solicitudes entrantes reales.
    pendientes_ui = {"chip": None, "cantidad": None}

    # Flet 1.x ejecuta los eventos sincrónicos en el mismo bucle asyncio
    # del servidor. Una petición requests al propio /api bloquearía ese bucle
    # y produciría un timeout, aunque /health responda normalmente.
    _ui_thread_id = threading.get_ident()

    async def _actualizar_en_bucle():
        page.update()

    def actualizar_seguro():
        # Cambiar propiedades desde un worker es válido, pero page.update()
        # debe ejecutarse en el bucle de Flet, nunca en el worker.
        if threading.get_ident() == _ui_thread_id:
            page.update()
        else:
            page.run_task(_actualizar_en_bucle)

    def evento_no_bloqueante(callback):
        async def ejecutar(e):
            if inspect.iscoroutinefunction(callback):
                await callback(e)
            else:
                resultado = await asyncio.to_thread(callback, e)
                # Algunos botones usan lambdas que devuelven una coroutine.
                if inspect.isawaitable(resultado):
                    await resultado
        return ejecutar

    def handle_file_selected(event):
        files = event.files or []
        selected_pdf["name"] = None
        selected_pdf["bytes"] = None
        if files:
            picked = files[0]
            blob = picked.bytes
            if blob is None and picked.path:
                # Compatibilidad desktop; Android obtiene bytes con with_data=True.
                try:
                    blob = Path(picked.path).read_bytes()
                except OSError:
                    blob = None
            if blob is not None and picked.name.lower().endswith(".pdf"):
                if len(blob) > 8 * 1024 * 1024:
                    plus_file_label.value = "El PDF supera el límite de 8 MB."
                else:
                    selected_pdf.update({"name": picked.name, "bytes": blob})
                    plus_file_label.value = f"PDF seleccionado: {picked.name} ({len(blob)//1024} KB)"
            else:
                plus_file_label.value = "No se pudo leer el PDF. Selecciona otro archivo con texto."
        actualizar_seguro()

    pdf_picker = ft.FilePicker(on_result=handle_file_selected)
    page.services.append(pdf_picker)

    async def pick_pdf_alternativo(e):
        """Respaldo para navegadores donde la acción PickFiles no abre el diálogo.

        En Flet Web el selector se ejecuta desde el cliente; este método
        asíncrono es un segundo camino de selección, pensado para Chromium.
        """
        plus_status.value = "Abriendo selector alternativo de PDF..."
        actualizar_seguro()
        try:
            archivos = await pdf_picker.pick_files(
                allow_multiple=False,
                with_data=True,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pdf"],
            )
            if archivos:
                from types import SimpleNamespace
                handle_file_selected(SimpleNamespace(files=archivos))
                plus_status.value = "PDF recibido; puedes elegir qué deseas generar."
            else:
                plus_status.value = (
                    "No se seleccionó un archivo. Si no apareció la ventana, "
                    "prueba en Chrome y revisa los bloqueos del navegador."
                )
        except Exception as error:
            plus_status.value = "No se pudo abrir el selector alternativo: " + str(error)
        actualizar_seguro()


    def request(method, path, data=None, params=None):
        headers = {"Authorization": "Bearer " + token} if token else {}
        try:
            r = requests.request(method, API + path, json=data, params=params,
                                 headers=headers, timeout=12)
        except requests.exceptions.RequestException as err:
            raise RuntimeError(
                "No se pudo acceder a la API de SkillSwap. Comprueba que /api/health responda "
                "y que el servidor web siga ejecutándose."
            ) from err
        if r.status_code >= 400:
            try:
                err = r.json().get("detail", r.text)
            except Exception:
                err = r.text
            raise RuntimeError(str(err))
        return r.json()

    def alert(text, is_error=False):
        message.value = text
        message.color = "#A42C2C" if is_error else TEAL
        actualizar_seguro()

    def go(to):
        nonlocal stage
        stage = to
        refresh()

    # Componentes de estilo compartidos: no modifican las rutas de negocio.
    def button(text, callback, primary=True, icon=None):
        return ft.Button(
            content=text,
            on_click=evento_no_bloqueante(callback),
            icon=icon,
            bgcolor=BLUE if primary else "#EAF1FA",
            color="#FFFFFF" if primary else BLUE,
            elevation=0,
            height=44,
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=12),
                padding=14,
            ),
        )

    def title(text):
        return ft.Text(text, size=23, weight=ft.FontWeight.BOLD, color=NAVY)

    def separator():
        return ft.Divider(color="#E5ECF5", height=14)

    def card(*components):
        return ft.Container(
            content=ft.Column(list(components), spacing=11,
                              horizontal_alignment=ft.CrossAxisAlignment.START),
            padding=20,
            bgcolor=SURFACE,
            border_radius=20,
            border=ft.Border.all(1, "#E9EFF7"),
        )

    def logo(size=46):
        return ft.Container(
            content=ft.Row([
                ft.Text("S", color="#FFFFFF", weight=ft.FontWeight.BOLD, size=17),
                ft.Icon(ft.Icons.SWAP_HORIZ, color="#FFFFFF", size=14),
                ft.Text("S", color="#FFFFFF", weight=ft.FontWeight.BOLD, size=17),
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=0),
            width=size, height=size,
            alignment=ft.Alignment.CENTER,
            border_radius=16,
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=[BLUE, PURPLE],
            ),
        )

    def badge(text, bg=SOFT_TEAL, fg=TEAL):
        return ft.Container(
            content=ft.Text(text, size=11, color=fg, weight=ft.FontWeight.BOLD),
            padding=ft.Padding.symmetric(horizontal=12, vertical=7),
            bgcolor=bg,
            border_radius=20,
        )

    def header():
        return ft.Container(
            content=ft.Row([
                logo(),
                ft.Column([
                    ft.Text("SkillSwap Campus", size=22,
                            weight=ft.FontWeight.BOLD, color=NAVY),
                    ft.Text("Enseña. Aprende. Comparte.", size=12, color=MUTED),
                ], spacing=0, expand=True),
            ], spacing=13, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=15, vertical=13),
            bgcolor=SURFACE,
            border_radius=20,
            border=ft.Border.all(1, "#E8EEF6"),
        )

    def nav_tile(icon_data, caption, description, callback, tint=BLUE, pale=SOFT_BLUE):
        """Tarjeta táctil que funciona en móvil y escritorio."""
        return ft.Container(
            content=ft.Row([
                ft.Container(
                    content=ft.Icon(icon_data, color=tint, size=25),
                    width=52, height=52, alignment=ft.Alignment.CENTER,
                    border_radius=16, bgcolor=pale),
                ft.Column([
                    ft.Text(caption, weight=ft.FontWeight.BOLD, size=16, color=NAVY),
                    ft.Text(description, size=12, color=MUTED, max_lines=2),
                ], spacing=5, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color="#91A2BB", size=22),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            on_click=evento_no_bloqueante(callback),
            ink=True,
            padding=17,
            bgcolor=SURFACE,
            border_radius=20,
            border=ft.Border.all(1, "#E7EDF6"),
        )

    def submit_login(e, email, password):
        nonlocal token,user
        try:
            result = request("POST", "/login", {"email":email.value.strip(), "password":password.value})
            token = result["access_token"]
            user = request("GET", "/me")
            go("home")
        except Exception as err:
            alert(str(err), True)

    def submit_register(e, name, email, password):
        try:
            request("POST", "/register", {"name":name.value.strip(), "email":email.value.strip(),"password":password.value})
            go("login")
            alert("¡Cuenta creada! Recibiste 3 créditos de bienvenida. Inicia sesión con tus datos.")
        except Exception as err:
            alert(str(err),True)

    def login_view():
        email = ft.TextField(label="Correo", hint_text="Ingresa tu correo electrónico")
        password = ft.TextField(label="Contraseña", password=True, can_reveal_password=True)
        return [
            header(),
            ft.Container(
                content=ft.Column([
                    ft.Row([badge("BIENVENIDA", "#33FFFFFF", "#FFFFFF")]),
                    ft.Text("Tu comunidad de aprendizaje,\nen un solo lugar.",
                            size=27, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                    ft.Text("Intercambia habilidades, encuentra tutores y estudia con IA.",
                            color="#DDEAFF", size=14),
                ], spacing=12),
                gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT,
                    end=ft.Alignment.BOTTOM_RIGHT, colors=[NAVY, BLUE, PURPLE]),
                border_radius=22, padding=24,
            ),
            card(
                title("Iniciar sesión"),
                ft.Text("Accede a tus tutorías y materiales de estudio.",
                        color=MUTED, size=13),
                email, password,
                button("Entrar a SkillSwap", lambda e: submit_login(e, email, password),
                       icon=ft.Icons.LOGIN),
                button("Crear cuenta", lambda e: go("register"), False,
                       icon=ft.Icons.PERSON_ADD),
            ),
        ]

    def register_view():
        name = ft.TextField(label="Nombre completo")
        email = ft.TextField(label="Correo electrónico")
        password = ft.TextField(label="Contraseña", password=True,
                                can_reveal_password=True)
        return [
            header(),
            card(
                ft.Row([logo(54), ft.Column([
                    title("Únete a SkillSwap"),
                    ft.Text("Aprende algo nuevo y comparte lo que sabes.",
                            color=MUTED, size=12),
                ], expand=True)]),
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.STARS, color=BLUE, size=20),
                        ft.Text("Comienzas con 3 créditos gratuitos. Cada tutoría solicitada "
                                "reserva 1 crédito; lo recuperas si la solicitud se cancela "
                                "o es rechazada.", color=INK, size=12, expand=True),
                    ], spacing=10),
                    bgcolor=SOFT_BLUE, padding=13, border_radius=12,
                ),
                name, email, password,
                button("Crear mi cuenta", lambda e: submit_register(e, name, email, password),
                       icon=ft.Icons.PERSON_ADD),
                button("Ya tengo cuenta", lambda e: go("login"), False,
                       icon=ft.Icons.ARROW_BACK),
            ),
        ]

    def dashboard():
        nonlocal user
        user = request("GET", "/me")
        # Estadísticas reales. Si el endpoint no responde no mostramos datos inventados.
        try:
            sessions = request("GET", "/f4/sessions")
            sessions = sessions if isinstance(sessions, list) else None
        except Exception:
            sessions = None
        total = len(sessions) if sessions is not None else None
        completed = (sum(s.get("status") == "completed" for s in sessions)
                     if sessions is not None else None)
        pendientes = contar_solicitudes_pendientes(sessions, user.get("id"))
        name = str(user.get("name") or "estudiante").strip()
        first_name = name.split()[0] if name else "estudiante"
        credits = user.get("credits", 0)
        is_plus = bool(user.get("premium"))

        hero = ft.Container(
            content=ft.Column([
                ft.Row([
                    badge("MI ESPACIO", "#33FFFFFF", "#FFFFFF"),
                    badge("PLUS" if is_plus else "FREE", "#33FFFFFF", "#FFFFFF"),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text("¡Hola, " + first_name + "! 👋", size=28,
                        weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                ft.Text("Tu aprendizaje comienza aquí. Comparte lo que sabes y descubre lo que puedes aprender.",
                        color="#DCEAFB", size=14),
                ft.Row([
                    ft.Icon(ft.Icons.AUTO_AWESOME, color="#B7F5E7", size=18),
                    ft.Text("Una comunidad que aprende contigo", color="#FFFFFF", size=12),
                ], spacing=8),
            ], spacing=13),
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                colors=[NAVY, BLUE, "#615ED0"]),
            border_radius=24,
            padding=24,
        )

        def metric(icon_data, value, caption, tint, pale):
            return ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(icon_data, color=tint, size=23),
                        ft.Text(str(value), size=26, weight=ft.FontWeight.BOLD, color=NAVY),
                    ], spacing=10),
                    ft.Text(caption, color=MUTED, size=12),
                ], spacing=7),
                col={"xs": 6, "md": 6},
                bgcolor=pale,
                border_radius=18,
                padding=17,
            )

        stats = ft.ResponsiveRow([
            metric(ft.Icons.STARS, credits, "Créditos disponibles", BLUE, SOFT_BLUE),
            metric(ft.Icons.CHECK_CIRCLE, completed if completed is not None else "—",
                   "Tutorías completadas", TEAL, SOFT_TEAL),
        ], spacing=12, run_spacing=12)

        if total is None:
            activity = card(
                ft.Text("Tu actividad", size=18, weight=ft.FontWeight.BOLD, color=NAVY),
                ft.Text("Las estadísticas de tutorías no están disponibles en este momento.",
                        color=MUTED, size=12),
            )
        elif total == 0:
            activity = card(
                ft.Row([ft.Icon(ft.Icons.INSIGHTS, color=PURPLE),
                        ft.Text("Tu actividad", weight=ft.FontWeight.BOLD, size=17, color=NAVY)],
                       spacing=10),
                ft.Text("Cuando completes tus primeras tutorías, aquí verás tu avance.",
                        color=MUTED, size=13),
            )
        else:
            activity = card(
                ft.Row([
                    ft.Text("Avance de tutorías", size=17, weight=ft.FontWeight.BOLD,
                            color=NAVY, expand=True),
                    badge(f"{completed} de {total}", SOFT_TEAL, TEAL),
                ]),
                ft.ProgressBar(value=completed / total, bar_height=9,
                               bgcolor="#E9EFF7", color=TEAL, border_radius=8),
                ft.Text("Proporción completada de tus tutorías registradas.",
                        color=MUTED, size=12),
            )

        def tile(icon_data, text, help_text, destination, tint=BLUE, pale=SOFT_BLUE):
            c = nav_tile(icon_data, text, help_text, lambda e: go(destination), tint, pale)
            c.col = {"xs": 12, "md": 6}
            return c

        solicitudes_tile = tile(
            ft.Icons.MARK_EMAIL_UNREAD, "Mis solicitudes",
            "Consulta y confirma tus tutorías.", "sessions", PURPLE, "#F0EDFF")
        # El número se muestra dentro del título para no desbordar en móvil.
        pendientes_chip = badge(str(pendientes), "#B4233B", "#FFFFFF")
        pendientes_chip.visible = pendientes > 0
        pendientes_ui["chip"] = pendientes_chip
        pendientes_ui["cantidad"] = pendientes
        solicitudes_tile.content.controls[1].controls[0] = ft.Row([
            ft.Text("Mis solicitudes", weight=ft.FontWeight.BOLD, size=16,
                    color=NAVY),
            pendientes_chip,
        ], spacing=7, wrap=True)
        navigation = ft.ResponsiveRow([
            tile(ft.Icons.MENU_BOOK, "Mis habilidades",
                 "Gestiona lo que enseñas y quieres aprender.", "skills"),
            tile(ft.Icons.GROUP, "Encontrar tutores",
                 "Conecta con estudiantes compatibles.", "matches", TEAL, SOFT_TEAL),
            solicitudes_tile,
            tile(ft.Icons.AUTO_AWESOME, "StudySprint AI · Plus",
                 "Apuntes PDF, guías y exámenes.", "plus", "#CB6C21", "#FFF2E3"),
        ], spacing=13, run_spacing=13)

        credit_help = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.INFO_OUTLINE, color=BLUE, size=21),
                ft.Text(
                    "Cada solicitud reserva 1 crédito. Si se cancela o es rechazada, "
                    "se devuelve. Al enseñar una tutoría y completarla, ganas 1 crédito. "
                    + ("¡Puedes solicitar una tutoría!" if credits else
                       "Ahora tienes 0: ofrece una habilidad para volver a ganar créditos."),
                    color=INK, size=12, expand=True,
                ),
            ], spacing=11, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=SOFT_BLUE, padding=14, border_radius=14,
        )

        return [
            header(),
            hero,
            ft.Text("Tu resumen", weight=ft.FontWeight.BOLD, size=19, color=NAVY),
            stats,
            credit_help,
            activity,
            ft.Text("Explora SkillSwap", weight=ft.FontWeight.BOLD, size=19, color=NAVY),
            navigation,
            # Pie de cuenta compacto para web y móvil. No usar Row con
            # wrap + Text(expand=True): puede dejar espacios anómalos en Flet web.
            ft.Container(
                content=ft.Column([
                    ft.Text("Tu cuenta", size=12, weight=ft.FontWeight.BOLD,
                            color=NAVY),
                    ft.Text(str(user.get("email", "")), size=12, color=MUTED,
                            selectable=True),
                    button("Cerrar sesión", lambda e: logout(), False,
                           icon=ft.Icons.LOGOUT),
                ], spacing=9, horizontal_alignment=ft.CrossAxisAlignment.START),
                padding=ft.Padding.symmetric(horizontal=16, vertical=14),
                bgcolor=SURFACE,
                border_radius=18,
                border=ft.Border.all(1, "#E7EDF6"),
            ),
        ]

    def logout():
        nonlocal token, user
        token=None
        user={}
        selected_pdf.update({"name": None, "bytes": None})
        plus_file_label.value = "Todavía no has seleccionado un PDF."
        plus_results.controls = []
        plus_previous.update({"job_id": None, "source_name": None, "revision": {}})
        plus_exam_previous.update({"job_id": None, "source_name": None, "revision": {}})
        quiz_state.update({"modo": None, "job_id": None, "preguntas": [], "respuestas": {}, "resultado": None, "demo_registro": None})
        historial_state.update({"intentos": [], "detalle": None})
        go("login")

    def skills_view():
        owned=request("GET", "/f4/my-skills")
        choices=[]
        for d,caption in (("teach","Puedo enseñar"),("learn","Quiero aprender")):
            subset=[r for r in owned if r["direction"]==d]
            choices.append(ft.Text(caption,weight=ft.FontWeight.BOLD,size=18,color=BLUE))
            if not subset:
                choices.append(ft.Text("Todavía no has añadido habilidades.",color="#64748B"))
            for row in subset:
                def remove(e,uri=row["uri"], direction=d):
                    try:
                        request("DELETE", "/f4/my-skills", params={"uri":uri,"direction":direction})
                        refresh()
                    except Exception as err:
                        alert(str(err),True)
                choices.append(ft.Row([ft.Text(row["label"],expand=True),button("Quitar",remove,False)]))
        field=ft.TextField(label="Buscar habilidad (por ejemplo, Python o inglés)")
        results=ft.Column(spacing=8)
        def lookup(e):
            try:
                catalog=request("GET", "/f4/skills",params={"search":field.value,"limit":20})
                rows=[]
                for skill in catalog:
                    def pick(e,uri=skill["uri"], direction="teach"):
                        try:
                            request("POST","/f4/my-skills",{"uri":uri,"direction":direction})
                            refresh()
                            alert("Habilidad guardada correctamente")
                        except Exception as err:
                            alert(str(err),True)
                    rows.append(card(ft.Text(skill["label"],weight=ft.FontWeight.BOLD),
                                     ft.Text(skill["category"],size=12,color="#64748B"),
                                     ft.Row([button("+ Enseñar",lambda e,u=skill["uri"]:pick_skill(u,"teach")),
                                             button("+ Aprender",lambda e,u=skill["uri"]:pick_skill(u,"learn"))])))
                results.controls=rows or [ft.Text("Sin resultados")]
                actualizar_seguro()
            except Exception as err:
                alert(str(err),True)
        def pick_skill(uri,direction):
            try:
                request("POST","/f4/my-skills",{"uri":uri,"direction":direction})
                refresh()
                alert("Habilidad guardada correctamente")
            except Exception as err:
                alert(str(err),True)
        return [header(),button("← Volver al inicio",lambda e:go("home"),False),
                card(title("Mis habilidades"),*choices),
                card(title("Catálogo ESCO"),field,button("Buscar",lookup),results)]

    def matches_view():
        matches=request("GET", "/f4/matches")
        current_user = request("GET", "/me")
        saldo = int(current_user.get("credits", 0))
        elements=[header(),button("← Volver al inicio",lambda e:go("home"),False),title("Tutores compatibles")]
        elements.append(card(
            ft.Row([ft.Icon(ft.Icons.STARS, color=BLUE),
                    ft.Text(f"Créditos disponibles: {saldo}", color=NAVY,
                            weight=ft.FontWeight.BOLD)], spacing=9),
            ft.Text("Solicitar una tutoría reserva 1 crédito. Si se cancela o el tutor "
                    "la rechaza, se devuelve. Al completar una tutoría como tutor, ganas 1 crédito.",
                    color=MUTED, size=12),
            *([ft.Text("Sin créditos: registra una habilidad que puedas enseñar y "
                       "gana créditos ayudando a otro estudiante.", color="#A42C2C", size=12)]
              if saldo <= 0 else []),
        ))
        if not matches:
            elements.append(card(ft.Text("Aún no hay coincidencias. Necesitas indicar qué quieres aprender y otro estudiante debe ofrecer esa habilidad.")))
        for match in matches:
            note=ft.TextField(label="Horario/lugar propuesto (opcional)")
            def ask(e, tutor=match["tutor_id"], skill=match["uri"], txt=note):
                try:
                    request("POST", "/f4/sessions", {"tutor_id":tutor,"skill_uri":skill,"note":txt.value})
                    go("sessions")
                    alert("Solicitud enviada; se reservó un crédito.")
                except Exception as err:
                    alert(str(err),True)
            solicitar = button("Solicitar tutoría de 1 hora", ask)
            solicitar.disabled = saldo <= 0
            elements.append(card(ft.Text(match["name"],size=18,weight=ft.FontWeight.BOLD),
                                 ft.Text("Enseña: "+match["label"]),note, solicitar))
        return elements

    def sessions_view():
        sessions=request("GET", "/f4/sessions")
        elements=[header(),button("← Volver al inicio",lambda e:go("home"),False),
                  title("Mis tutorías"),
                  ft.Text("En cada tutoría puedes conversar, proponer un horario y compartir "
                          "un enlace de videollamada. No necesitas dar tu teléfono.", color=MUTED)]
        status_labels={"pending":"Pendiente", "accepted":"Aceptada", "rejected":"Rechazada",
                       "cancelled":"Cancelada", "completed":"Completada"}
        cantidad_pendiente = contar_solicitudes_pendientes(sessions, user.get("id"))
        if cantidad_pendiente:
            elements.append(card(
                ft.Row([ft.Icon(ft.Icons.NOTIFICATIONS_ACTIVE, color=PURPLE),
                        ft.Text(f"Tienes {cantidad_pendiente} solicitud(es) por responder.",
                                color=NAVY, weight=ft.FontWeight.BOLD, expand=True)],
                       spacing=9),
                ft.Text("Puedes aceptarlas o rechazarlas desde esta pantalla.",
                        color=MUTED, size=12),
            ))
        if not sessions:
            elements.append(card(ft.Text("Todavía no tienes tutorías.")))
        for session in sessions:
            status=session["status"]
            controls=[ft.Text(session["skill"],weight=ft.FontWeight.BOLD,color=NAVY,size=17),
                      ft.Text("Tutor: " + session["tutor_name"]),
                      ft.Text("Estudiante: " + session["learner_name"]),
                      badge(status_labels.get(status,status)),
                      ft.Text(session.get("note") or "",color=MUTED)]
            if session.get("meeting_datetime"):
                controls.append(ft.Text(
                    f"📅 Reunión propuesta: {session['meeting_datetime']} (Ecuador) "
                    + ("· Confirmada" if session.get("meeting_confirmed") else "· Por confirmar"),
                    color=TEAL if session.get("meeting_confirmed") else MUTED))
            my_tutor = (user["id"]==session["tutor_id"])
            if status == "pending" and my_tutor:
                controls.insert(0, badge("REQUIERE TU RESPUESTA", "#FFF0F1", "#B4233B"))
            controls.append(button("Conversar y organizar reunión" if status in ("pending","accepted")
                                   else "Ver conversación", lambda e,sid=session["id"]:abrir_coordinacion(sid),
                                   False, icon=ft.Icons.CHAT_BUBBLE_OUTLINE))
            if status=="pending" and my_tutor:
                controls.extend([button("Aceptar", lambda e,sid=session["id"]:action_call(sid,"accept")),
                                 button("Rechazar",lambda e,sid=session["id"]:action_call(sid,"reject"),False)])
            if status in ("pending","accepted") and not my_tutor:
                controls.append(button("Cancelar solicitud",lambda e,sid=session["id"]:action_call(sid,"cancel"),False))
            if status=="accepted" and not (session["tutor_confirmed"] if my_tutor else session["learner_confirmed"]):
                controls.append(button("Confirmar tutoría realizada",lambda e,sid=session["id"]:action_call(sid,"confirm")))
            elements.append(card(*controls))
        return elements

    def abrir_coordinacion(session_id):
        coordinacion_state["session_id"] = session_id
        go("coordinacion")

    def _mensaje_burbuja(item):
        mine = item["author_id"] == user.get("id")
        bubble_width = min(340, max(175, (page.width or 400) - 125))
        bubble = ft.Container(
            content=ft.Column([
                ft.Text(("Tú" if mine else item["author_name"]) + " · " + fecha_ecuador(item.get("created_at")) + " (Ecuador)",
                        size=11, weight=ft.FontWeight.BOLD, color=BLUE if mine else TEAL),
                ft.Text(item["content"], selectable=True, color=NAVY, size=14),
            ], spacing=5),
            padding=12, bgcolor=SOFT_BLUE if mine else SOFT_TEAL,
            border_radius=16,
            width=bubble_width,
        )
        return ft.Row([bubble], alignment=(ft.MainAxisAlignment.END if mine else ft.MainAxisAlignment.START))

    def _vista_mensajes(items):
        if not items:
            return [ft.Text("Todavía no hay mensajes. ¡Saluda para empezar!", color=MUTED)]
        return [_mensaje_burbuja(item) for item in items]

    def _live_endpoint(session_id):
        # API apunta a /api en web unificada. Convertir HTTP/HTTPS en WS/WSS.
        u = urlsplit(API)
        scheme = "wss" if u.scheme == "https" else "ws"
        return urlunsplit((scheme, u.netloc,
                           u.path.rstrip("/") + f"/f4/sessions/{session_id}/live", "", ""))

    async def _rebuild_coordination():
        # Evitar peticiones HTTP síncronas en el loop de Flet.
        await asyncio.to_thread(refresh)

    async def _live_chat(session_id, generation, message_list, connection_label):
        """Socket real: mensajes llegan por evento, sin botón Actualizar ni polling."""
        import websockets
        backoff = 2
        while (stage == "coordinacion" and token and
               coordinacion_state["session_id"] == session_id and
               coordinacion_state["generation"] == generation):
            try:
                async with websockets.connect(_live_endpoint(session_id),
                                               ping_interval=20, ping_timeout=20,
                                               open_timeout=10, max_size=32768) as socket:
                    await socket.send(json.dumps({"token": token}))
                    async for payload in socket:
                        if not (stage == "coordinacion" and
                                coordinacion_state["session_id"] == session_id and
                                coordinacion_state["generation"] == generation):
                            return
                        event = json.loads(payload)
                        kind = event.get("type")
                        if kind == "connected":
                            connection_label.value = "🟢 Chat en tiempo real · conectado"
                            connection_label.color = TEAL
                            connection_label.update()
                            backoff = 2
                            # Recuperar mensajes recibidos durante una desconexión.
                            kind = "message"
                        if kind == "message":
                            data = await asyncio.to_thread(request, "GET",
                                                          f"/f4/sessions/{session_id}/coordination")
                            if (stage == "coordinacion" and
                                coordinacion_state["generation"] == generation):
                                message_list.controls = _vista_mensajes(data["messages"])
                                message_list.update()
                        elif kind in ("schedule", "status"):
                            # Refrescar propuestas y botones; el nuevo render vuelve a conectar.
                            page.run_task(_rebuild_coordination)
                            return
                        elif kind == "pong":
                            continue
            except asyncio.CancelledError:
                raise
            except Exception:
                if stage != "coordinacion" or coordinacion_state["generation"] != generation:
                    return
                connection_label.value = "🟠 Reconectando chat automáticamente…"
                connection_label.color = "#B56A0E"
                try:
                    connection_label.update()
                except Exception:
                    return
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 12)

    def _stop_live():
        task = coordinacion_state.get("live_task")
        coordinacion_state["live_task"] = None
        coordinacion_state["generation"] += 1
        if task is not None and not task.done():
            task.cancel()

    def coordinacion_view():
        sid = coordinacion_state["session_id"]
        if sid is None:
            return sessions_view()
        info = request("GET", f"/f4/sessions/{sid}/coordination")
        active = info["status"] in ("pending", "accepted")
        status_labels={"pending":"Solicitud pendiente", "accepted":"Solicitud aceptada",
                       "completed":"Tutoría completada", "cancelled":"Cancelada", "rejected":"Rechazada"}
        controls = [
            header(),
            button("← Mis tutorías", lambda e:go("sessions"), False, icon=ft.Icons.ARROW_BACK),
            card(ft.Text("💬 Coordinación de tutoría", size=23, weight=ft.FontWeight.BOLD, color=NAVY),
                 ft.Text(info["skill"], color=BLUE, weight=ft.FontWeight.BOLD),
                 ft.Text(f"Estudiante: {info['learner_name']}  ·  Tutor: {info['tutor_name']}", color=MUTED),
                 badge(status_labels.get(info["status"], info["status"]))),
        ]
        schedule_rows=[ft.Row([ft.Icon(ft.Icons.EVENT_AVAILABLE, color=TEAL),
                               ft.Text("Fecha, modalidad y lugar",size=17,
                                       weight=ft.FontWeight.BOLD,color=NAVY)]),
                       ft.Text("Hora acordada: Ecuador (America/Guayaquil). "
                               "Ambas personas deben confirmar antes de reunirse.",color=MUTED)]
        if info.get("meeting_datetime"):
            schedule_rows.append(ft.Text("📅 " + info["meeting_datetime"],
                                         color=NAVY,weight=ft.FontWeight.BOLD,size=16))
            schedule_rows.append(ft.Text("Modalidad: " + ("Virtual" if info["meeting_mode"]=="virtual"
                                else "Presencial"), color=MUTED))
            if info.get("meeting_place"):
                schedule_rows.append(ft.Text("Lugar: " + info["meeting_place"],color=MUTED, selectable=True))
            if info.get("meeting_url"):
                schedule_rows.append(ft.TextField(label="Enlace de reunión (copia y abre en tu navegador)",
                                                  value=info["meeting_url"], read_only=True))
            if info.get("meeting_confirmed"):
                schedule_rows.append(badge("✅ Horario confirmado por ambos"))
            else:
                schedule_rows.append(badge("⏳ Esperando confirmación", "#FFF3DF", "#965009"))
                if active and info.get("meeting_proposed_by") != user.get("id"):
                    def confirm_schedule(e):
                        try:
                            request("POST", f"/f4/sessions/{sid}/coordination/schedule/confirm")
                            refresh()
                            alert("¡Horario confirmado! Ya pueden reunirse cuando llegue el momento.")
                        except Exception as err:
                            alert(str(err), True)
                    schedule_rows.append(button("Confirmar esta propuesta", confirm_schedule,
                                                icon=ft.Icons.CHECK_CIRCLE))
        else:
            schedule_rows.append(ft.Text("Todavía no se ha propuesto fecha y modalidad.",color=MUTED))

        if active:
            date = ft.TextField(label="Fecha y hora (AAAA-MM-DD HH:MM)",
                                value=info.get("meeting_datetime") or "",
                                hint_text="2026-12-12 16:00")
            virtual = ft.Checkbox(label="Videollamada virtual (desmarcar para presencial)",
                                  value=info.get("meeting_mode", "virtual") != "presencial")
            link = ft.TextField(label="Enlace HTTPS de Google Meet, Zoom o Teams (si es virtual)",
                                value=info.get("meeting_url") or "")
            place = ft.TextField(label="Lugar de encuentro (si es presencial)",
                                 value=info.get("meeting_place") or "")
            def propose_schedule(e):
                try:
                    is_virtual = bool(virtual.value)
                    request("POST",f"/f4/sessions/{sid}/coordination/schedule",{
                        "meeting_datetime": (date.value or "").strip(),
                        "meeting_mode": "virtual" if is_virtual else "presencial",
                        "meeting_url": (link.value or "").strip() if is_virtual else "",
                        "meeting_place": (place.value or "").strip() if not is_virtual else "",
                    })
                    refresh()
                    alert("Propuesta guardada. La otra persona debe confirmar el horario.")
                except Exception as err:
                    alert(str(err),True)
            schedule_rows.extend([separator(),
                ft.Text("Proponer o modificar horario", weight=ft.FontWeight.BOLD,color=NAVY),
                date, virtual, link, place,
                button("Guardar propuesta de reunión", propose_schedule,icon=ft.Icons.CALENDAR_MONTH)])
        else:
            schedule_rows.append(ft.Text("Esta tutoría está cerrada; no se puede modificar la reunión.",color=MUTED))
        controls.append(card(*schedule_rows))

        connection_label = ft.Text("Conectando chat en tiempo real…" if active
                                   else "Historial archivado · solo lectura", color=MUTED, size=12)
        live_messages = ft.Column(_vista_mensajes(info["messages"]), spacing=10)
        messages=[ft.Row([ft.Icon(ft.Icons.CHAT, color=PURPLE),
                          ft.Text("Chat de esta tutoría", size=17,
                                  weight=ft.FontWeight.BOLD, color=NAVY)]),
                  ft.Text("Mensajes privados entre tutor y estudiante. Llegan automáticamente.", color=MUTED),
                  connection_label, live_messages]
        if active:
            draft=ft.TextField(label="Escribe un mensaje (máx. 1000 caracteres)",
                               multiline=True, max_lines=4, max_length=1000)
            def send(e):
                try:
                    if not (draft.value or "").strip():
                        alert("Escribe un mensaje antes de enviarlo.", True)
                        return
                    request("POST",f"/f4/sessions/{sid}/coordination/messages",{
                        "content": draft.value or ""})
                    draft.value = ""
                    # La respuesta HTTP guarda el mensaje. El socket actualiza
                    # automáticamente ambas ventanas con el historial autorizado.
                    actualizar_seguro()
                except Exception as err:
                    alert(str(err), True)
            messages.extend([draft, button("Enviar mensaje", send, icon=ft.Icons.SEND)])
        else:
            messages.append(ft.Text("Esta tutoría finalizó; el chat se conserva en solo lectura.", color=MUTED))
        controls.append(card(*messages))
        if active:
            generation = coordinacion_state["generation"]
            coordinacion_state["live_task"] = page.run_task(
                _live_chat, sid, generation, live_messages, connection_label)
        return controls

    def action_call(session_id, action):
        try:
            request("POST",f"/f4/sessions/{session_id}/{action}")
            refresh()
            alert("Tutoría actualizada")
        except Exception as err:
            alert(str(err),True)

    async def plus_download(kind, jobid):
        filename = {"guia":"01_guia_explicativa.pdf", "simulacro":"02_simulacro.pdf",
                    "solucionario":"03_solucionario.pdf"}[kind]
        try:
            auth = {"Authorization": "Bearer " + token}
            def get_pdf():
                resp = requests.get(API + f"/plus/download/{jobid}/{kind}", headers=auth, timeout=30)
                if resp.status_code >= 400:
                    raise RuntimeError(resp.json().get("detail", "Descarga fallida"))
                return resp.content
            pdf_content = await asyncio.to_thread(get_pdf)
            target = await ft.FilePicker().save_file(file_name=filename,
                                                      file_type=ft.FilePickerFileType.CUSTOM,
                                                      allowed_extensions=["pdf"],
                                                      src_bytes=pdf_content)
            plus_status.value = ("Documento guardado: " + str(target)) if target else "Descarga cancelada o guardada por el dispositivo."
        except Exception as err:
            plus_status.value = "No se pudo descargar el PDF: " + str(err)
        actualizar_seguro()

    async def plus_retry(e):
        """Continuar un trabajo anterior SIN volver a generar contenido."""
        nonlocal plus_busy
        if plus_busy:
            return
        jid = plus_previous.get("job_id")
        previous_name = plus_previous.get("source_name")
        if not jid:
            plus_status.value = "No hay una revisión anterior pendiente."
            actualizar_seguro()
            return
        if not selected_pdf["bytes"] or selected_pdf["name"] != previous_name:
            plus_status.value = f"Selecciona de nuevo el PDF original: {previous_name}."
            actualizar_seguro()
            return
        if not plus_consent.value:
            plus_status.value = "Debes autorizar el envío de extractos del PDF a Groq."
            actualizar_seguro()
            return
        plus_busy = True
        plus_status.value = "Revisando SOLO los conceptos pendientes; se conservarán los aprobados..."
        actualizar_seguro()
        try:
            auth = {"Authorization": "Bearer " + token}
            def send():
                resp = requests.post(
                    API + f"/plus/review/{jid}", headers=auth,
                    files={"file": (selected_pdf["name"], selected_pdf["bytes"], "application/pdf")},
                    data={"consent": "true"}, timeout=220)
                if resp.status_code >= 400:
                    try: reason = resp.json().get("detail", resp.text)
                    except ValueError: reason = f"HTTP {resp.status_code}"
                    raise RuntimeError(str(reason))
                return resp.json()
            output = await asyncio.to_thread(send)
            st = output.get("revision", {})
            approved = int(st.get("conceptos_aprobados_automaticamente", 0))
            total = approved + int(st.get("conceptos_por_revisar", 0))
            remaining = int(st.get("reintentos_disponibles", 0))
            plus_previous["revision"] = st
            plus_status.value = (
                f"Revisión actualizada: {approved}/{total} conceptos aprobados automáticamente. "
                + (f"Quedan {remaining} sin revisión por fallo técnico; no repitas inmediatamente si Groq indica HTTP 429."
                   if remaining else "No quedan reintentos pendientes por error técnico.")
                + " Revisa el contenido antes de estudiar."
            )
            plus_results.controls = [
                ft.Text(output.get("titulo", "Guía explicativa"), size=20,
                        weight=ft.FontWeight.BOLD, color=BLUE),
                ft.Text(output.get("notice", ""), color="#A42C2C")]
            for c in output.get("conceptos", []):
                plus_results.controls.append(card(
                    ft.Text(c.get("titulo", "Concepto"), weight=ft.FontWeight.BOLD, color=BLUE),
                    ft.Text(c.get("explicacion", "")),
                    ft.Text("Ejemplo: " + str(c.get("ejemplo", ""))),
                    ft.Text("Página PDF: " + str(c.get("pagina") or "sin identificar"), size=12)))
            if output.get("advertencias"):
                plus_results.controls.append(card(
                    ft.Text("Advertencias pendientes", color="#A42C2C"),
                    *[ft.Text(str(x), size=12) for x in output["advertencias"][:6]]))
            async def save_reviewed_guide(e):
                await plus_download("guia", jid)
            plus_results.controls.append(button("Guardar 01_guia_explicativa.pdf", save_reviewed_guide))
            if remaining:
                plus_results.controls.append(button(
                    "Reintentar únicamente las revisiones pendientes", plus_retry))
        except Exception as err:
            plus_status.value = "No se pudo reanudar la revisión: " + str(err)
        finally:
            plus_busy = False
            actualizar_seguro()

    async def plus_exam_retry(e):
        """Revisa preguntas de un examen existente, sin volver a generarlo."""
        nonlocal plus_busy
        if plus_busy:
            return
        jid = plus_exam_previous.get("job_id")
        nombre = plus_exam_previous.get("source_name")
        if not jid:
            plus_status.value = "No hay un simulacro previo pendiente."
            actualizar_seguro()
            return
        if selected_pdf.get("name") != nombre or not selected_pdf.get("bytes"):
            plus_status.value = "Selecciona de nuevo el PDF original: " + str(nombre)
            actualizar_seguro()
            return
        if not plus_consent.value:
            plus_status.value = "Debes autorizar el envío de fragmentos del PDF a Groq."
            actualizar_seguro()
            return
        plus_busy = True
        plus_status.value = "Revisando hasta dos preguntas existentes, sin regenerar el examen..."
        actualizar_seguro()
        try:
            headers = {"Authorization": "Bearer " + token}
            def send():
                resp = requests.post(API + f"/plus/review-exam/{jid}", headers=headers,
                    files={"file":(selected_pdf["name"],selected_pdf["bytes"],"application/pdf")},
                    data={"consent":"true"},timeout=220)
                if resp.status_code>=400:
                    try: motivo=resp.json().get("detail",resp.text)
                    except ValueError: motivo=f"HTTP {resp.status_code}"
                    raise RuntimeError(str(motivo))
                return resp.json()
            result = await asyncio.to_thread(send)
            estado = result.get("revision",{})
            aprobadas=int(estado.get("preguntas_aprobadas",0))
            pendientes=int(estado.get("preguntas_pendientes",0))
            plus_exam_previous["revision"] = estado
            if not pendientes:
                plus_exam_previous["seleccion_catalogo"] = False
            plus_status.value = (f"Simulacro: {aprobadas} aprobadas; {pendientes} pendientes; "
                                  f"{estado.get('preguntas_revision_academica',0)} necesitan redacción nueva. "
                                  "Las aprobaciones no sustituyen revisión humana.")
            plus_results.controls=[ft.Text("Revisión académica del simulacro",size=20,color=BLUE),
                ft.Text(result.get("notice",""),size=12,color="#A42C2C")]
            for q in result.get("preguntas",[]):
                plus_results.controls.append(card(ft.Text(q.get("enunciado",""),weight=ft.FontWeight.BOLD),
                    ft.Text("Página PDF: " + str(q.get("pagina") or "sin identificar")),
                    ft.Text("Estado: aprobación automática, no certificada",color=TEAL)))
            if result.get("auditoria"):
                detalles=[]
                for item in result["auditoria"]:
                    if item.get("estado") not in ("PENDIENTE_REVISION", None):
                        detalles.append(ft.Text(
                            f"Pregunta {item.get('numero')}: {item.get('estado')} — {item.get('motivo','')}",
                            size=12))
                if detalles:
                    plus_results.controls.append(card(ft.Text("Motivos de revisión",color="#A42C2C"),
                                                      *detalles[:8]))
            if result.get("advertencias"):
                plus_results.controls.append(card(ft.Text("Advertencias",color="#A42C2C"),
                    *[ft.Text(str(w),size=12) for w in result["advertencias"][-5:]]))
            for kind, filename in (("simulacro","02_simulacro.pdf"),
                                   ("solucionario","03_solucionario.pdf")):
                async def save(e, which=kind):
                    await plus_download(which,jid)
                plus_results.controls.append(button("Guardar " + filename,save))
            plus_results.controls.append(button("Ver mis simulacros", cargar_catalogo))
            if pendientes:
                plus_results.controls.append(button(
                    "Continuar revisión de preguntas pendientes",plus_exam_retry))
        except Exception as err:
            plus_status.value = "No se pudo revisar el simulacro: " + str(err)
        finally:
            plus_busy=False
            actualizar_seguro()

    async def plus_generate(kind):
        nonlocal plus_busy
        if plus_busy:
            return
        if not selected_pdf["bytes"]:
            plus_status.value = "Primero selecciona un PDF."
            actualizar_seguro()
            return
        if not plus_consent.value:
            plus_status.value = "Marca la autorización antes de generar recursos con IA."
            actualizar_seguro()
            return
        plus_busy = True
        plus_status.value = "Generando y revisando contenido con IA..."
        plus_results.controls = []
        actualizar_seguro()
        try:
            auth = {"Authorization": "Bearer " + token}
            def send():
                resp = requests.post(
                    API + "/plus/generate",
                    headers=auth,
                    files={"file": (selected_pdf["name"], selected_pdf["bytes"], "application/pdf")},
                    data={"tipo": kind, "consent": "true"},
                    timeout=240)
                if resp.status_code >= 400:
                    try:
                        reason = resp.json().get("detail", resp.text)
                    except ValueError:
                        reason = "Error del servidor " + str(resp.status_code)
                    raise RuntimeError(str(reason))
                return resp.json()
            output = await asyncio.to_thread(send)
            plus_previous.update({"job_id": output.get("job_id"),
                                  "source_name": selected_pdf["name"],
                                  "revision": output.get("revision", {})})
            control = output.get("revision", {})
            if kind in ("simulacro","ambos"):
                plus_exam_previous.update({"job_id":output.get("job_id"),
                    "source_name":selected_pdf["name"],"revision":control,
                    "seleccion_catalogo": False})
            aprobados = int(control.get("conceptos_aprobados_automaticamente", 0))
            total = aprobados + int(control.get("conceptos_por_revisar", 0))
            if kind in ("guia", "ambos") and total > 0 and aprobados == 0:
                plus_status.value = (
                    "Ningún concepto superó los controles (0/" + str(total) + "). "
                    "El PDF solo incluye un aviso; revisa las observaciones antes de utilizarlo para estudiar.")
            elif kind in ("guia", "ambos"):
                plus_status.value = ("Guía generada: " + str(aprobados) + "/" + str(total)
                                     + " conceptos superaron controles automáticos. No equivale a certificación académica.")
            else:
                plus_status.value = "Borrador de simulacro guardado. Sus respuestas NO se publican ni se califican antes de la revisión independiente."
            plus_results.controls = [ft.Text(output.get("titulo", "Material de estudio"),
                                              size=20, weight=ft.FontWeight.BOLD, color=BLUE),
                                     ft.Text(output.get("notice", ""), color="#A42C2C")]
            for c in output.get("conceptos", []):
                plus_results.controls.append(card(
                    ft.Text(c.get("titulo", "Concepto"), weight=ft.FontWeight.BOLD, color=BLUE),
                    ft.Text(c.get("explicacion", "")),
                    ft.Text("Ejemplo: " + str(c.get("ejemplo", ""))),
                    ft.Text("Página PDF: " + str(c.get("pagina") or "sin identificar"), size=12),
                    ft.Text("Estado: " + str(c.get("estado_revision", "REVISAR")).replace("_", " "),
                            size=12, color=TEAL)))
            for num, q in enumerate(output.get("preguntas", []), 1):
                controls = [ft.Text(f"Pregunta {num} · {q.get('nivel','intermedio')}", color=BLUE,
                                    weight=ft.FontWeight.BOLD), ft.Text(q.get("enunciado", ""))]
                feedback = ft.Text("", color=TEAL)
                if q.get("tipo") == "opcion_multiple":
                    for letter, opt in zip("ABCD", q.get("opciones", [])):
                        def choose(e, chosen=letter, target=q.get("respuesta", ""),
                                   explanation=q.get("explicacion", ""), display=feedback):
                            if chosen == target:
                                display.value = "Correcta. " + explanation
                                display.color = TEAL
                            else:
                                display.value = f"La respuesta propuesta es {target}. " + explanation
                                display.color = "#A42C2C"
                            actualizar_seguro()
                        controls.append(button(str(opt), choose, False))
                else:
                    def reveal(e, target=q.get("respuesta", ""),
                               explanation=q.get("explicacion", ""), display=feedback):
                        display.value = "Respuesta orientativa: " + target + "\n" + explanation
                        actualizar_seguro()
                    controls.append(button("Ver respuesta orientativa", reveal, False))
                controls.append(feedback)
                controls.append(ft.Text("Página propuesta: " + str(q.get("pagina") or "sin identificar"),
                                        size=12, color="#64748B"))
                plus_results.controls.append(card(*controls))
            if output.get("advertencias"):
                plus_results.controls.append(card(ft.Text("Observaciones para revisar", color="#A42C2C"),
                    *[ft.Text(str(x), size=12) for x in output["advertencias"][:6]]))
            if kind in ("simulacro", "ambos") and int(control.get("preguntas_pendientes", 0)):
                plus_results.controls.append(card(ft.Text(
                    "Examen pendiente: no se mostrarán soluciones sin segunda revisión.",
                    color="#A42C2C"),
                    button("Revisar hasta 2 preguntas del examen",plus_exam_retry)))
            if kind in ("guia", "ambos") and int(control.get("reintentos_disponibles", 0)):
                plus_results.controls.append(card(
                    ft.Text("Algunos conceptos no pudieron revisarse por un fallo temporal de Groq.",
                            color="#A42C2C"),
                    button("Revisar solo los conceptos pendientes", plus_retry)))
            jobid = output["job_id"]
            if kind in ("simulacro", "ambos"):
                plus_results.controls.append(button("Abrir biblioteca de simulacros", cargar_catalogo))
            for name, filename in output.get("files", {}).items():
                async def do_download(e, n=name, j=jobid):
                    await plus_download(n, j)
                plus_results.controls.append(button("Guardar " + filename, do_download))
        except Exception as err:
            plus_status.value = "No se generó contenido: " + str(err)
        finally:
            plus_busy = False
            actualizar_seguro()

    # --- Fase 5K: responder preguntas sin abrir el solucionario ---
    def comenzar_quiz_demo(e):
        """Demostración editorial; NO consulta Groq ni modifica datos."""
        try:
            ruta = Path(__file__).resolve().parent / "recursos" / "examen_vph_demostracion.json"
            fuente = json.loads(ruta.read_text(encoding="utf-8"))
            registro_demo = {"data": {"titulo": fuente.get("titulo", "Simulacro de muestra"),
                                      "preguntas": fuente["preguntas"]}}
            visible = publicar_quiz(registro_demo, demo=True)
            quiz_state.update({"modo": "demo", "job_id": None, "titulo": visible["titulo"],
                               "preguntas": visible["preguntas"], "respuestas": {},
                               "resultado": None, "demo_registro": registro_demo})
            go("quiz")
        except Exception as err:
            alert("No fue posible abrir la demostración: " + str(err), True)

    def comenzar_quiz_real(e):
        """Solo publica preguntas aprobadas de trabajos del propio usuario."""
        try:
            ultimo = request("GET", "/plus/quiz/latest")
            if not ultimo.get("available"):
                alert(ultimo.get("message", "Todavía no existen preguntas aprobadas para practicar."), True)
                return
            jid = ultimo["job_id"]
            visible = request("GET", f"/plus/quiz/{jid}")
            quiz_state.update({"modo": "real", "job_id": jid, "titulo": visible["titulo"],
                               "preguntas": visible["preguntas"], "respuestas": {},
                               "resultado": None, "demo_registro": None})
            go("quiz")
        except Exception as err:
            alert("No se pudo abrir el cuestionario: " + str(err), True)

    def elegir_quiz(e, pregunta_id, letra):
        quiz_state["respuestas"][pregunta_id] = letra
        refresh()

    def escribir_quiz(e, pregunta_id):
        quiz_state["respuestas"][pregunta_id] = str(e.control.value or "")[:2000]

    def finalizar_quiz(e):
        if quiz_state.get("resultado") is not None:
            return
        try:
            if quiz_state.get("modo") == "demo":
                resultado = request("POST", "/plus/quiz-demo/submit",
                                    {"respuestas": quiz_state["respuestas"]})
            elif quiz_state.get("modo") == "real":
                resultado = request("POST", f"/plus/quiz/{quiz_state['job_id']}/submit",
                                    {"respuestas": quiz_state["respuestas"]})
            else:
                raise RuntimeError("No se ha seleccionado un examen.")
            quiz_state["resultado"] = resultado
            refresh()
        except Exception as err:
            alert("No fue posible evaluar el cuestionario: " + str(err), True)

    def quiz_view():
        if not quiz_state.get("modo"):
            return [header(), card(ft.Text("No hay cuestionario abierto."),
                                   button("Regresar", lambda e: go("plus")))]
        demo = quiz_state["modo"] == "demo"
        resultado = quiz_state.get("resultado")
        controls = [header(), button("← Volver a StudySprint AI", lambda e: go("plus"), False),
                    card(title("Examen interactivo"),
                         ft.Text(quiz_state["titulo"], weight=ft.FontWeight.BOLD),
                         ft.Text("DEMOSTRACIÓN EDITORIAL · No validada para evaluar estudiantes."
                                 if demo else "Preguntas aprobadas por controles automáticos; no certificadas.",
                                 color="#A42C2C"),
                         ft.Text("Responde y pulsa «Enviar respuestas». La calificación automática "
                                 "solo considera las preguntas de opción múltiple."))]
        detalles = {str(x["id"]): x for x in resultado.get("detalles", [])} if resultado else {}
        if resultado:
            controls.append(card(
                title("Resultado de la práctica"),
                ft.Text(f"Aciertos en opción múltiple: {resultado['aciertos']} de "
                        f"{resultado['total_calificable']} "
                        f"({resultado['porcentaje_opcion_multiple'] if resultado['porcentaje_opcion_multiple'] is not None else 's/c'} %)."),
                ft.Text(f"Sin responder (opción múltiple): {resultado.get('sin_responder', 0)}; "
                        f"incorrectas: {resultado.get('incorrectas', 0)}."),
                ft.Text(f"Preguntas abiertas sin calificación automática: "
                        f"{resultado['abiertas_sin_calificar']}."),
                ft.Text("Resultado guardado en tu historial." if resultado.get("guardado_historial")
                        else "Resultado de esta sesión. Las respuestas abiertas no se califican.", color=TEAL),
                ft.Text("Las respuestas abiertas pueden compararse con la referencia, "
                        "pero no se contabilizan como aciertos.", color="#475569")))
        for num, q in enumerate(quiz_state["preguntas"], 1):
            qid = str(q["id"])
            elegido = quiz_state["respuestas"].get(qid, "")
            lineas = [ft.Text(f"Pregunta {num} · {q.get('nivel', '')}", color=BLUE,
                              weight=ft.FontWeight.BOLD), ft.Text(q["enunciado"])]
            if q["tipo"] == "opcion_multiple":
                for letra, opcion in zip("ABCD", q["opciones"]):
                    if not resultado:
                        lineas.append(button(("● " if elegido == letra else "○ ") + opcion,
                                             lambda e, i=qid, l=letra: elegir_quiz(e, i, l), False))
                    else:
                        lineas.append(ft.Text(("● " if elegido == letra else "○ ") + opcion,
                                               color=BLUE if elegido == letra else "#475569"))
            else:
                if not resultado:
                    lineas.append(ft.TextField(label="Tu respuesta", value=elegido,
                                               multiline=True, min_lines=2, max_lines=4,
                                               on_change=lambda e, i=qid: escribir_quiz(e, i)))
                else:
                    lineas.append(ft.Text("Tu respuesta: " + (elegido or "Sin responder")))
            if resultado:
                detalle = detalles.get(qid, {})
                if q["tipo"] == "opcion_multiple":
                    estado = detalle.get("estado", "")
                    if estado == "sin_responder" or not elegido.strip():
                        texto_estado, color_estado = "Sin responder", "#64748B"
                    elif detalle.get("correcta"):
                        texto_estado, color_estado = "Correcta", TEAL
                    else:
                        texto_estado, color_estado = "Incorrecta", "#A42C2C"
                    lineas.append(ft.Text(texto_estado, color=color_estado))
                else:
                    lineas.append(ft.Text("Respuesta abierta · Autoevaluación pendiente", color="#475569"))
                lineas.append(ft.Text("Referencia: " + str(detalle.get("respuesta_referencia", "")),
                                       weight=ft.FontWeight.BOLD))
                lineas.append(ft.Text("Explicación: " + str(detalle.get("explicacion", ""))))
                if detalle.get("paginas"):
                    lineas.append(ft.Text("Páginas PDF: " + ", ".join(map(str, detalle["paginas"])),
                                           color="#475569", size=12))
            controls.append(card(*lineas))
        if not resultado:
            controls.append(button("Enviar respuestas y ver retroalimentación", finalizar_quiz))
        else:
            controls.append(button("Ver historial de prácticas", cargar_historial))
            controls.append(button("Repetir el mismo examen", comenzar_quiz_demo if demo
                                   else (lambda e, j=quiz_state["job_id"]: abrir_quiz_por_id(e, j))))
        return controls

    # --- Fase 5M: abrir un examen generado desde un PDF del usuario ---
    def abrir_quiz_por_id(e, job_id):
        try:
            visible = request("GET", f"/plus/quiz/{job_id}")
            quiz_state.update({"modo": "real", "job_id": job_id,
                               "titulo": visible["titulo"], "preguntas": visible["preguntas"],
                               "respuestas": {}, "resultado": None, "demo_registro": None})
            go("quiz")
        except Exception as err:
            alert("No se pudo abrir este simulacro: " + str(err), True)

    def cargar_catalogo(e=None):
        try:
            respuesta = request("GET", "/plus/quiz/catalog")
            catalogo_state["examenes"] = respuesta.get("examenes", [])
            catalogo_state["aviso"] = respuesta.get("aviso", "")
            go("catalogo")
        except Exception as err:
            alert("No se pudo cargar la biblioteca de simulacros: " + str(err), True)

    def seleccionar_revision_catalogo(e, item):
        """Marca un examen del usuario para volver a elegir SU mismo PDF."""
        plus_exam_previous.update({"job_id": item["job_id"],
                                   "source_name": item["source_name"],
                                   "revision": {"preguntas_aprobadas": item["preguntas_aprobadas"],
                                                "preguntas_totales": item["preguntas_generadas"],
                                                "preguntas_pendientes": item["preguntas_pendientes"]},
                                   "seleccion_catalogo": True})
        go("plus")
        alert("Selecciona de nuevo «" + item["source_name"] +
              "», autoriza el envío de extractos y usa «Continuar revisión del simulacro».")

    def catalogo_view():
        controls = [header(), button("← Volver a StudySprint AI", lambda e: go("plus"), False),
                    card(title("Mis simulacros generados desde PDF"),
                         ft.Text("Cuestionarios de tu cuenta. Solo las preguntas aprobadas "
                                 "por controles automáticos pueden practicarse; "
                                 "las demás quedan como borrador.", color="#475569"))]
        if not catalogo_state["examenes"]:
            controls.append(card(ft.Text("Todavía no tienes simulacros generados. "
                                         "Vuelve y elige «Simulacro y solucionario» para un PDF.")))
            return controls
        for item in catalogo_state["examenes"]:
            acciones = [ft.Text(item["titulo"], color=BLUE, weight=ft.FontWeight.BOLD),
                        ft.Text("Documento: " + item["source_name"]),
                        ft.Text(f"Preguntas listas: {item['preguntas_aprobadas']} / "
                                f"{item['preguntas_generadas']} · "
                                f"{item['num_calificables']} calificables · "
                                f"{item['num_abiertas']} abiertas"),
                        ft.Text(f"Pendientes: {item['preguntas_pendientes']} · "
                                f"Revisión académica: {item['preguntas_revision_academica']}",
                                size=12, color="#475569")]
            if item["puede_practicar"]:
                acciones.append(button("Responder preguntas aprobadas",
                                       lambda e, j=item["job_id"]: abrir_quiz_por_id(e, j)))
            else:
                acciones.append(ft.Text("Aún no hay preguntas aprobadas para responder.",
                                       color="#A42C2C"))
            if item.get("preguntas_generadas",0) > item.get("preguntas_aprobadas",0):
                acciones.append(button("Corregir preguntas del borrador",
                                       lambda e, j=item["job_id"]: abrir_correcciones(e,j)))
            if item["puede_revisar"]:
                acciones.append(button("Preparar revisión pendiente (requiere PDF y autorización)",
                                       lambda e, x=item: seleccionar_revision_catalogo(e, x), False))
            controls.append(card(*acciones))
        return controls

    def abrir_correcciones(e, job_id):
        """Abrir el editor de un borrador propio; nunca muestra las claves."""
        try:
            detalle = request("GET", f"/plus/quiz/{job_id}/repair/status")
            reparar_state.update(detalle)
            reparar_status.value = "Selecciona de nuevo el PDF original. Una propuesta se guarda como borrador."
            go("reparar")
        except Exception as err:
            alert("No fue posible abrir el editor: " + str(err), True)

    async def ejecutar_reparacion(e, numero, accion):
        nonlocal reparacion_busy
        if reparacion_busy:
            return
        trabajo = reparar_state.get("job_id")
        if not trabajo:
            reparar_status.value = "No se ha seleccionado un examen."
            actualizar_seguro()
            return
        if selected_pdf.get("name") != reparar_state.get("source_name") or not selected_pdf.get("bytes"):
            reparar_status.value = "Selecciona el PDF original: " + str(reparar_state.get("source_name"))
            actualizar_seguro()
            return
        if not plus_consent.value:
            reparar_status.value = "Debes autorizar enviar fragmentos del PDF a Groq."
            actualizar_seguro()
            return
        reparacion_busy = True
        reparar_status.color = TEAL
        reparar_status.value = ("Generando UNA propuesta (no será aprobada automáticamente)..."
                                if accion == "propose" else "Revisando UNA pregunta con fuentes independientes...")
        actualizar_seguro()
        try:
            headers = {"Authorization": "Bearer " + token}
            def enviar():
                respuesta = requests.post(API + f"/plus/quiz/{trabajo}/repair/{accion}",
                    headers=headers, files={"file": (selected_pdf["name"], selected_pdf["bytes"], "application/pdf")},
                    data={"numero": str(numero), "consent": "true"}, timeout=130)
                if respuesta.status_code >= 400:
                    try:
                        detalle = respuesta.json().get("detail", respuesta.text)
                    except Exception:
                        detalle = respuesta.text
                    raise RuntimeError(str(detalle))
                return respuesta.json()
            nuevo = await asyncio.to_thread(enviar)
            reparar_state.update(await asyncio.to_thread(
                request, "GET", f"/plus/quiz/{trabajo}/repair/status"))
            reparar_status.value = str(nuevo.get("mensaje", "Revisión ejecutada."))
            reparar_status.color = TEAL
            if nuevo.get("advertencias"):
                reparar_status.value += " " + " ".join(map(str,nuevo["advertencias"][:2]))
            # No reiniciar la pantalla: muestra la propuesta recién guardada.
            refresh()
        except Exception as err:
            reparar_status.value = "No se completó: " + str(err)
            reparar_status.color = "#A42C2C"
            actualizar_seguro()
        finally:
            reparacion_busy = False
            actualizar_seguro()

    def reparar_view():
        controls = [header(), button("← Volver a mis simulacros", cargar_catalogo, False),
                    card(title("Reparar borrador de simulacro"),
                         ft.Text(str(reparar_state.get("titulo", "Simulacro"))),
                         ft.Text("Fuente: " + str(reparar_state.get("source_name", ""))),
                         ft.Text("Cada consulta es individual y puede gastar cuota de Groq. "
                                 "La propuesta NO se vuelve evaluable hasta pasar otra revisión independiente."),
                         ft.Button(content="Seleccionar PDF original",
                                   action=ft.PickFiles(pdf_picker, allow_multiple=False, with_data=True,
                                       file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["pdf"])),
                         plus_file_label, plus_consent, reparar_status)]
        revision = reparar_state.get("revision", {})
        controls.append(card(ft.Text(f"Aprobadas por controles automáticos: {revision.get('preguntas_aprobadas', 0)} / "
                                     f"{revision.get('preguntas_totales', 0)}",color=BLUE,weight=ft.FontWeight.BOLD),
                             ft.Text("Las preguntas no aprobadas siguen archivadas con su motivo. "
                                     "Puedes corregirlas una por una sin volver a generar diez preguntas.")))
        for p in reparar_state.get("preguntas",[]):
            numero = p["numero"]
            estado = p.get("estado", "")
            contenido = [ft.Text(f"Pregunta {numero} · {estado}",weight=ft.FontWeight.BOLD,color=BLUE),
                         ft.Text(p.get("enunciado", "")),
                         ft.Text("Motivo: " + str(p.get("motivo", ""))[:400], size=12,
                                 color="#A42C2C" if estado != "APROBACION_AUTOMATICA" else TEAL)]
            if estado == "PENDIENTE_REVISION":
                async def verificar_click(e, n=numero):
                    await ejecutar_reparacion(e,n,"verify")
                contenido.append(button("Revisar y habilitar si supera los controles", verificar_click))
            elif estado != "APROBACION_AUTOMATICA":
                async def proponer_click(e, n=numero):
                    await ejecutar_reparacion(e,n,"propose")
                contenido.append(button("Proponer corrección con IA (1 pregunta)", proponer_click))
            else:
                contenido.append(ft.Text("Lista para práctica (controles automáticos).",color=TEAL))
            controls.append(card(*contenido))
        controls.append(button("Actualizar biblioteca de simulacros", cargar_catalogo))
        return controls

    def cargar_historial(e=None):
        try:
            resultado = request("GET", "/plus/quiz-history")
            historial_state["intentos"] = resultado.get("intentos", [])
            historial_state["detalle"] = None
            go("historial")
        except Exception as err:
            alert("No se pudo leer el historial: " + str(err), True)

    def abrir_intento(e, intento_id):
        try:
            historial_state["detalle"] = request("GET", f"/plus/quiz-history/{intento_id}")
            refresh()
        except Exception as err:
            alert("No se pudo abrir el resultado: " + str(err), True)

    def historial_view():
        controls = [header(), button("← Volver a StudySprint AI", lambda e: go("plus"), False),
                    card(title("Historial de prácticas"),
                         ft.Text("Resultados de tu cuenta. Las pruebas de demostración "
                                 "no son evaluaciones académicas certificadas.", color="#475569"))]
        detalle = historial_state.get("detalle")
        if detalle:
            result = detalle["resultado"]
            controls.append(card(
                button("← Volver a la lista", lambda e: cargar_historial(), False),
                title("Resultado guardado"),
                ft.Text(detalle.get("titulo", "")),
                ft.Text(f"Aciertos: {result['aciertos']}/{result['total_calificable']}. "
                        f"Sin responder: {result.get('sin_responder', 0)}. "
                        f"Incorrectas: {result.get('incorrectas', 0)}."),
                ft.Text(f"Preguntas abiertas sin nota: {result['abiertas_sin_calificar']}.")))
            for num, d in enumerate(result.get("detalles", []), 1):
                estado = d.get("estado") or ("correcta" if d.get("correcta") else "incorrecta")
                if d.get("tipo") == "respuesta_corta":
                    estado = "Autoevaluación, sin nota" if d.get("respuesta_usuario") else "Abierta sin responder"
                controls.append(card(
                    ft.Text(f"Pregunta {num} · {estado}", color=BLUE, weight=ft.FontWeight.BOLD),
                    ft.Text(d.get("enunciado", "")),
                    ft.Text("Tu respuesta: " + (d.get("respuesta_usuario") or "Sin responder")),
                    ft.Text("Referencia: " + str(d.get("respuesta_referencia", ""))),
                    ft.Text("Explicación: " + str(d.get("explicacion", ""))),
                    ft.Text("Páginas PDF: " + ", ".join(map(str, d.get("paginas", []))), size=12)))
        elif not historial_state["intentos"]:
            controls.append(card(ft.Text("Todavía no hay prácticas guardadas.")))
        else:
            for intento in historial_state["intentos"]:
                porcentaje = (round(intento["aciertos"] / intento["total_calificable"] * 100, 1)
                              if intento["total_calificable"] else "s/c")
                controls.append(card(
                    ft.Text(intento["titulo"], weight=ft.FontWeight.BOLD, color=BLUE),
                    ft.Text(f"Fecha Ecuador: {fecha_ecuador(intento['creado_utc'])} · "
                            f"{'Demo' if intento['modo'] == 'DEMOSTRACION' else 'Simulacro'}"),
                    ft.Text(f"{intento['aciertos']}/{intento['total_calificable']} · {porcentaje}% · "
                            f"sin responder: {intento['sin_responder']}"),
                    button("Ver respuestas y explicación", lambda e, i=intento["intento_id"]: abrir_intento(e, i))))
        return controls

    def plus_view():
        info = request("GET", "/plus/status")
        access = bool(info.get("can_generate"))
        controls = [header(), button("← Volver al inicio", lambda e:go("home"), False),
                    card(title("StudySprint AI · Plus"),
                         ft.Text("Analiza apuntes PDF, practica preguntas y descarga guías de estudio."),
                         ft.Text("Piloto académico: IA y referencias pueden equivocarse. Máximo 10 páginas y 8 MB."),
                         ft.Text("Acceso: " + ("Piloto habilitado" if info.get("pilot_demo") else
                                                "Plus" if info.get("premium") else "Bloqueado (Free)"), color=TEAL if access else "#A42C2C"))]
        if access:
            # Recupera la guía más reciente de esta cuenta que perdió la revisión
            # por límites temporales. El PDF fuente debe volver a seleccionarse.
            try:
                anterior = request("GET", "/plus/latest")
                if anterior.get("available"):
                    plus_previous.update({"job_id": anterior["job_id"],
                                          "source_name": anterior["source_name"],
                                          "revision": anterior.get("revision", {})})
                    previo = anterior.get("revision", {})
                    controls.append(card(
                        ft.Text("Continuar una guía anterior", weight=ft.FontWeight.BOLD, color=BLUE),
                        ft.Text("Documento: " + anterior["source_name"]),
                        ft.Text(f"{previo.get('conceptos_aprobados_automaticamente', 0)} conceptos aprobados; "
                                f"{previo.get('reintentos_disponibles', 0)} sin revisión por fallo técnico."),
                        ft.Text("Selecciona otra vez ese PDF, autoriza el envío y pulsa continuar. "
                                "No se volverá a generar la guía."),
                        button("Continuar revisión pendiente", plus_retry)))
            except Exception:
                # Servidores anteriores a 5I: la pantalla principal sigue disponible.
                pass
            try:
                if plus_exam_previous.get("seleccion_catalogo") and plus_exam_previous.get("job_id"):
                    examen = {"available": True, **plus_exam_previous}
                else:
                    examen = request("GET", "/plus/latest-exam")
                if examen.get("available"):
                    plus_exam_previous.update({"job_id": examen["job_id"],
                        "source_name":examen["source_name"],
                        "revision":examen.get("revision",{})})
                    est = examen.get("revision", {})
                    controls.append(card(
                        ft.Text("Continuar un simulacro anterior",weight=ft.FontWeight.BOLD,color=BLUE),
                        ft.Text("Documento: " + examen["source_name"]),
                        ft.Text(f"Aprobadas: {est.get('preguntas_aprobadas',0)} / "
                                f"{est.get('preguntas_totales',0)}; pendientes: "
                                f"{est.get('preguntas_pendientes',0)}."),
                        ft.Text("Selecciona otra vez el mismo PDF y autoriza el análisis. "
                                "Se revisarán solo preguntas pendientes, sin regenerar."),
                        button("Continuar revisión del simulacro",plus_exam_retry)))
            except Exception:
                pass
            controls.append(card(
                ft.Text("Examen interactivo · Fase 5K", weight=ft.FontWeight.BOLD, color=BLUE),
                ft.Text("Prueba la interfaz con un examen editorial de VPH sin Groq ni consumo de créditos."),
                button("Mis simulacros generados desde PDF", cargar_catalogo),
                button("Ver historial de prácticas", cargar_historial),
                button("Probar examen interactivo (demostración)", comenzar_quiz_demo),
                ft.Text("Para practicar con tus propios simulacros, primero deben existir preguntas "
                        "que hayan superado la validación automática.", color="#475569"),
                button("Practicar con mi último examen aprobado", comenzar_quiz_real)))
            async def gen_guia(e):
                await plus_generate("guia")
            async def gen_simulacro(e):
                await plus_generate("simulacro")
            async def gen_ambos(e):
                await plus_generate("ambos")
            controls.append(card(
                button("Seleccionar apuntes PDF", lambda e: None),  # sustituido abajo por acción nativa
                plus_file_label,
                plus_consent,
                ft.Text("¿Qué deseas generar?", weight=ft.FontWeight.BOLD, color=BLUE),
                button("Guía explicativa", gen_guia),
                button("Simulacro y solucionario", gen_simulacro),
                button("Todo: guía + simulacro", gen_ambos)))
            # Este botón abre el selector desde el cliente (incluido Android).
            controls[-1].content.controls[0] = ft.Button(
                content="Seleccionar apuntes PDF",
                action=ft.PickFiles(pdf_picker, allow_multiple=False, with_data=True,
                    file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["pdf"]))
            # Opción de respaldo: útil cuando el diálogo nativo no responde
            # en algunos clientes web; no altera el flujo de generación.
            controls[-1].content.controls.insert(1,
                button("Seleccionar PDF (alternativo)", pick_pdf_alternativo, False))
            controls.extend([plus_status, plus_results])
        else:
            controls.append(card(ft.Text("El modo Plus requiere acceso autorizado. "
                                        "Para probarlo sin cobrar, activa STUDYSPRINT_PILOT_DEMO=1 "
                                        "en el .env del servidor y reinicia la Terminal 1.")))
        return controls

    def refresh():
        _stop_live()
        message.value=""
        try:
            views={"login":login_view,"register":register_view,"home":dashboard,
                   "skills":skills_view,"matches":matches_view,"sessions":sessions_view,"coordinacion":coordinacion_view,"plus":plus_view,"quiz":quiz_view,"historial":historial_view,"catalogo":catalogo_view,"reparar":reparar_view}
            blocks=views[stage]()
        except Exception as err:
            blocks=[header(),ft.Text(str(err),color="#A42C2C"),button("Regresar",lambda e:go("home" if token else "login"))]
        content.controls=[*blocks, message]
        actualizar_seguro()

    async def _actualizar_contador_pendientes():
        """Refresca solo el indicador de inicio (sin recargar pantallas)."""
        try:
            while True:
                await asyncio.sleep(20)
                if stage != "home" or not token:
                    continue
                chip = pendientes_ui.get("chip")
                if chip is None:
                    continue
                try:
                    recientes = await asyncio.to_thread(request, "GET", "/f4/sessions")
                    cantidad = contar_solicitudes_pendientes(recientes, user.get("id"))
                except Exception:
                    # Un error de red temporal no altera el contador ya visible.
                    continue
                if pendientes_ui.get("chip") is not chip or stage != "home":
                    continue
                if cantidad != pendientes_ui.get("cantidad"):
                    chip.content.value = str(cantidad)
                    chip.visible = cantidad > 0
                    pendientes_ui["cantidad"] = cantidad
                    page.update()
        except asyncio.CancelledError:
            pass

    page.add(content)
    refresh()
    page.run_task(_actualizar_contador_pendientes)

if __name__ == "__main__":
    ft.run(main)
