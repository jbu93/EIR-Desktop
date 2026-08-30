"""core_desktop/guia.py · La guía de uso del desktop, como DATOS.

A-11. El objetivo del producto es "cero entropía para el usuario no técnico":
el odontólogo no debería tener que preguntarle al chat qué hace cada sección.

Tres reglas que explican por qué este archivo es así:

1. **Vive en el desktop, no en la web.** ``core/eir_knowledge.py`` (el catálogo
   de las funciones de eirdr.com) NO se puede importar aquí: ``build_desktop.spec``
   empaqueta ``core/`` archivo por archivo y ese módulo no está en la lista.
   Importarlo funcionaría en desarrollo y reventaría dentro del .exe. La guardia
   de esa trampa está en ``tests/test_a11_guia_onboarding.py``.

2. **Los roles se declaran una sola vez** (``ROLES``) y la sección de roles se
   construye desde ahí. El test ancla ese diccionario contra
   ``routes_desktop._ROLES``: si nace un 5º rol, el arnés cae hasta documentarlo.

3. **Honestidad L4 también al explicar.** Lo que no existe se declara ausente
   (Automatizaciones), y lo que existe a medias se declara a medias (Cowork solo
   tiene panel propio en Laboratorio). Una guía que promete de más es la primera
   mentira que lee el usuario nuevo.

Todo es texto estático: la guía funciona con la máquina desconectada.
"""
from __future__ import annotations

# ─── Los 4 roles ───
# "hace" y "no_hace" resumen la frontera que cada runner ya lleva escrita en su
# system prompt (core_desktop/runner_*.py). Si un prompt cambia de frontera,
# esta entrada cambia con él.
ROLES: dict[str, dict] = {
    "odontologo": {
        "nombre": "Odontólogo",
        "hace": "Apoyo clínico con evidencia: te ayuda a razonar un caso, "
                "revisar opciones de tratamiento y redactar la nota.",
        "no_hace": "No reemplaza tu criterio ni firma por ti. Si no tiene el "
                   "respaldo de una fuente, lo dice en vez de inventar la cifra.",
    },
    "recepcion": {
        "nombre": "Recepción",
        "hace": "El día a día de la recepción: agenda, mensajes y el trato con "
                "el paciente que llama o escribe.",
        "no_hace": "No diagnostica ni recomienda tratamientos: eso lo escala al "
                   "rol Odontólogo. Y hoy todavía no tiene conectada la agenda "
                   "real del consultorio, así que cuando le preguntes por "
                   "doctores u horarios te dirá que no los tiene cargados — eso "
                   "es lo correcto, no un error.",
    },
    "laboratorio": {
        "nombre": "Laboratorio",
        "hace": "Pedidos a proveedores, resumen de fichas CAD y lectura de "
                "archivos .stl (los describe por su geometría real: caras, "
                "vértices, tamaño).",
        "no_hace": "No diseña la prótesis ni promete tiempos de entrega que el "
                   "laboratorio no haya confirmado.",
    },
    "marketing": {
        "nombre": "Marketing",
        "hace": "Contenido educativo para tus pacientes y cronogramas de "
                "publicación.",
        "no_hace": "No inventa testimonios ni promete resultados de tratamiento: "
                   "respeta la ética médica (Ley 1164). Los datos de un paciente "
                   "real no se usan como caso de marketing sin su permiso.",
    },
    "auxiliar": {
        "nombre": "Auxiliar dental",
        "hace": "El gabinete: inventario de insumos (resinas, anestesia, fresas), "
                "ciclos de esterilización y armado de bandeja según el "
                "procedimiento que viene.",
        "no_hace": "No diagnostica, no calcula dosis y no escribe en la historia "
                   "clínica. Alistar el instrumental para una endodoncia es su "
                   "trabajo; decidir que el diente la necesita, no. Tampoco "
                   "inventa existencias ni lotes: un lote fabricado en "
                   "bioseguridad es papeles en regla sobre un riesgo real.",
    },
    "gerencia": {
        "nombre": "Gerencia",
        "hace": "Cómo va el consultorio: ocupación de la agenda, historias "
                "pendientes de firma, consentimientos incompletos, órdenes de "
                "laboratorio abiertas.",
        "no_hace": "Mira y no toca — es el único rol de solo lectura, y es el "
                   "diseño, no una limitación que haya que rodear. Tampoco ve "
                   "historia clínica: trabaja con agregados del consultorio, "
                   "nunca con la evolución de un paciente con nombre propio "
                   "(Ley 1581, Res. 1995/1999).",
    },
}


def _puntos_roles() -> list[dict]:
    return [
        {
            "titulo": d["nombre"],
            "detalle": f"{d['hace']} {d['no_hace']}",
        }
        for d in ROLES.values()
    ]


SECCIONES: list[dict] = [
    {
        "id": "roles",
        "titulo": "Los cuatro roles",
        "resumen": "El botón de arriba elige quién te responde. Cada rol tiene "
                   "su oficio y su frontera.",
        "puntos": _puntos_roles(),
    },
    {
        "id": "pestanas",
        "titulo": "Las tres pestañas",
        "resumen": "Chat, Cowork y Automatizaciones. Hoy no todas tienen el "
                   "mismo grado de avance, y preferimos decírtelo.",
        "puntos": [
            {
                "titulo": "Chat",
                "detalle": "La conversación con el rol activo. Abajo aparece "
                           "«Proceso de análisis · traza real»: son los pasos "
                           "que EIR ejecutó de verdad. Si no usó ninguna "
                           "herramienta, también te lo dice.",
            },
            {
                "titulo": "Cowork",
                "detalle": "El espacio donde EIR trabaja sobre tus archivos. "
                           "Hoy solo Laboratorio tiene panel propio (el visor "
                           "3D de .stl). Para los demás roles está en blanco a "
                           "propósito: preferimos un panel vacío honesto antes "
                           "que uno lleno de datos de ejemplo inventados.",
            },
            {
                "titulo": "Automatizaciones",
                "detalle": "Todavía no está implementado. La pestaña existe "
                           "para que sepas hacia dónde va la app, pero hoy no "
                           "ejecuta ninguna receta.",
            },
        ],
    },
    {
        "id": "inferencia",
        "titulo": "De dónde sale la inteligencia",
        "resumen": "En la barra lateral eliges el motor. Son dos caminos "
                   "distintos y conviene saber cuál estás usando.",
        "puntos": [
            {
                "titulo": "Gratis en la nube",
                "detalle": "Usa los modelos de EIR DR. Necesita que inicies "
                           "sesión con tu cuenta de eirdr.com y tiene un tope "
                           "diario: el crédito que te queda aparece en la barra "
                           "lateral al iniciar sesión. Sin sesión, EIR te lo "
                           "dice en vez de responder a medias.",
            },
            {
                "titulo": "BYOK avanzado",
                "detalle": "Usa OpenCode instalado en tu propio equipo, con tus "
                           "modelos. Si no está instalado o no arranca, la app "
                           "te lo dice con el motivo real; nunca finge que "
                           "funcionó.",
            },
        ],
    },
    {
        "id": "modo_plan",
        "titulo": "Modo plan: ver antes de que pase",
        "resumen": "El interruptor «Modo plan» de la barra superior cambia cómo "
                   "trabaja EIR.",
        "puntos": [
            {
                "titulo": "Con Modo plan activo",
                "detalle": "EIR te presenta los pasos que piensa dar y su peso "
                           "ANTES de ejecutar nada. Nada corre hasta que "
                           "apruebas el plan completo.",
            },
            {
                "titulo": "Acciones de riesgo alto",
                "detalle": "Con o sin Modo plan, una acción delicada siempre te "
                           "pide permiso mostrando exactamente lo que va a "
                           "hacer. Apruebas el hecho, no un resumen amable del "
                           "hecho. Ese permiso vale una sola vez.",
            },
        ],
    },
    {
        "id": "datos",
        "titulo": "Qué pasa con tus datos",
        "resumen": "La regla de la casa: lo que puede quedarse en tu equipo, se "
                   "queda en tu equipo.",
        "puntos": [
            {
                "titulo": "Los archivos .stl",
                "detalle": "Se abren y se dibujan dentro de esta aplicación. La "
                           "malla no se sube a ninguna parte.",
            },
            {
                "titulo": "El historial de conversaciones",
                "detalle": "Vive en este computador. Lo borras cuando quieras "
                           "con el botón de la barra lateral, junto a "
                           "«Historial».",
            },
            {
                "titulo": "Lo que sí viaja a la nube",
                "detalle": "Pasa antes por la frontera de anonimización. Y si el "
                           "backend se cae, la app sigue mostrándote tu sesión "
                           "guardada en vez de quedarse en blanco.",
            },
        ],
    },
    {
        "id": "fallos",
        "titulo": "Cuando EIR dice que no puede",
        "resumen": "Una respuesta que declara un límite no es una falla del "
                   "programa: es la regla más importante que tiene.",
        "puntos": [
            {
                "titulo": "«No tengo ese dato cargado»",
                "detalle": "Significa que la información no está en el sistema. "
                           "EIR prefiere decirlo a fabricar un nombre, un "
                           "horario o una cifra que suene bien.",
            },
            {
                "titulo": "Mensajes de motor caído",
                "detalle": "Si ves «OpenCode no está instalado» o un aviso de "
                           "sesión, ese es el diagnóstico real. Arréglalo desde "
                           "la barra lateral y vuelve a intentar.",
            },
        ],
    },
]


def roles_documentados() -> tuple[str, ...]:
    """Los roles que esta guía explica. El arnés lo compara con los reales."""
    return tuple(ROLES.keys())


def rol(rol_id: str) -> dict:
    """Ficha de un rol. KeyError si no existe (fail-closed, no inventa)."""
    return ROLES[rol_id]


def catalogo() -> dict:
    """El contenido completo, listo para servir por JSON."""
    return {"secciones": SECCIONES}


def texto_plano() -> str:
    """Todo el contenido concatenado (para búsquedas y para el arnés)."""
    partes: list[str] = []
    for s in SECCIONES:
        partes.append(s["titulo"])
        partes.append(s.get("resumen", ""))
        for p in s["puntos"]:
            partes.append(p["titulo"])
            partes.append(p["detalle"])
    return "\n".join(partes)
