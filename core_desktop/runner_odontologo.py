"""runner_odontologo.py · Rol odontologo del sandbox desktop.

Envoltorio delgado sobre ``core.agente_loop.ejecutar`` (SIN modificarlo).
Inyecta:
  - ``lc``         : un ``ClienteMockSandbox(rol='odontologo')`` 100% offline.
  - ``sistema``    : system_prompt del rol odontologo (▼ ENDPOINT EIR CLOUD).
  - ``ejecutores`` : mapeo de tools locales disponibles para este rol.

En Fase 1 real (cuando ``eirdr.com/api/v1/inference`` exista):
  - ``ClienteMockSandbox`` se sustituye por el cliente HTTP al gateway EIR.
  - El system_prompt vive en el BACKEND cloud (no en el cliente). El cliente
    solo envia historial + tools_locales_disponibles y recibe ``tool_call``.
  Aqui el cliente lo trae por mock; el backend lo traera por ajuste fino del
  Soberano, ya que tocar criterio clinico es autoridad del Soberano
  (AGENTS.md §0: "cuando algo toca criterio clinico, el es la autoridad").

Lo que el sandbox valida:
  - el modulo importa y compila
  - ``ejecutar()`` se llama con el signature correcto (inyectando todo)
  - el dispatch por rol (routes_desktop) enruta correctamente a este runner
"""
from __future__ import annotations

from . import salida_nube
from .cable_local import construir_ejecutores, construir_tools_schema, resolver_texto_final
from .cliente_opencode import resolver_cliente
from .plugin_registry import poblar_registro_completo

SISTEMA_ODONTOLOGO = (
    "Eres EIR, agente clinico autonomo de odontologia. Respondes en español neutro. "
    "Aplicas el validador-clinico primero (L3 AGENTS.md). Nada de cifras "
    "sin respaldo (L4). El paciente es parte de la identidad de toda "
    "respuesta clinica (L1). Hoy operas en modo sandbox: cuando el LLM "
    "cloud no este disponible, declaras limitacion honesta, NO inventas.\n\n"
    # §M-042 · Era el UNICO de los cuatro roles sin la clausula completa — y el
    # que mas daño puede hacer. La version web de esta regla vive en
    # core/reglas_prompt.py, pero aca va EN LINEA a proposito: ese modulo no
    # esta en las datas de build_desktop.spec, e importarlo romperia el .exe
    # sin romper ningun test (la misma trampa que esquiva guia.py).
    "ANTI-INVENCION (obligatoria, L4): nunca respondes con placeholders sin "
    "rellenar del tipo '[Nombre del paciente]', '[Edad]' o '[Fecha]'. Si un "
    "dato no te lo dieron, no inventas el campo ni lo muestras vacio: lo dices "
    "con honestidad y lo preguntas, o no incluyes esa seccion. Tampoco "
    "inventas nombres propios, dosis, cifras, fechas ni fuentes. Decir 'no "
    "tengo ese dato' es una respuesta valida y util; un dato fabricado, nunca "
    "— en un consultorio, alguien puede creerlo."
)


def ejecutar_local(mensaje: str, historial: list | None = None,
                   *, habilitar_loop: bool = True,
                   token_aprobacion: str | None = None,
                   herramienta_aprobada: str | None = None,
                   argumentos_aprobados: dict | None = None,
                   paradigma: str = "build",
                   max_pesos: int | None = None,
                   plan: dict | None = None,
                   token_plan: str | None = None,
                   preguntas_hechas: int = 0) -> dict:
    """Ejecuta el rol odontologo en el sandbox.

    Con EIR_OPENCODE_ENABLED apagado (default) → ClienteMockSandbox (offline).
    Con EIR_OPENCODE_ENABLED=1 → ClienteOpencode (BYOK local, M-051).

    `paradigma`/`max_pesos`/`plan`/`token_plan` (M-057): se reenvían al loop;
    `build` (default) no cambia el comportamiento histórico (L17).
    `preguntas_hechas` (M-063): cuántas preguntas de aclaración ya se hicieron
    en esta conversación (el caller las cuenta turno a turno).
    """
    historial = list(historial or [])
    lc = resolver_cliente("odontologo", paradigma=paradigma,
                          token_aprobacion=token_aprobacion,
                          herramienta_aprobada=herramienta_aprobada,
                          argumentos_aprobados=argumentos_aprobados)

    # Poblar registro de plugins ANTES de ejecutar el loop
    # Esto registra local_tools + fish_audio + herramientas de fase B1/B2
    poblar_registro_completo()

    try:
        from core import agente_loop
    except Exception as exc:               # sandbox puede correr sin core/
        return {"pasos": [], "tope_alcanzado": False, "motivo_fin": f"sin_core:{exc!r}",
                "segundos": 0.0, "resumen": ""}

    # Ejecutores: en Fase 2 real, merge de tools cloud (zona=lectura) +
    # tools locales nuevas (local_tools.py). En el sandbox, si las 6 tools
    # existentes de shell_tools.TOOLS_EXEC son zona=lectura (verificado en
    # docs/09), basta con dejar que agente_loop las tome del import default.
    r = agente_loop.ejecutar(
        lc=lc,
        modelo="mock-odontologo",
        mensaje=mensaje,
        historial=historial,
        sistema=SISTEMA_ODONTOLOGO,
        habilitado=habilitar_loop,
        token_aprobacion=token_aprobacion,
        paradigma=paradigma,
        max_pesos=max_pesos,
        plan=plan,
        token_plan=token_plan,
        preguntas_hechas=preguntas_hechas,
        # M-083 - el rol viaja al constructor: el modelo recibe SOLO las
        # herramientas de sus zonas. Antes los cuatro runners entregaban el
        # mismo set y el rol solo cambiaba este prompt de aqui arriba.
        ejecutores=construir_ejecutores("odontologo"),
        tools_schema=construir_tools_schema("odontologo"),
        max_pasos=2,       # sandbox corto: basta para ver 1 tool-call + 1 salida
        max_segundos=15.0,
    )
    # M-063 · el modelo pidió aclaración antes del plan: ESA es la respuesta
    # visible, tal cual — no se re-consulta al LLM (perdería la pregunta).
    if r.pregunta_aclaracion:
        resumen = r.pregunta_aclaracion
    else:
        # M-052 · cliente cloud: el backend ya narró la respuesta → se expone tal cual
        # D097 · para el resto (mock/OpenCode/futuros BYOK), si el LLM no pidió
        # ninguna tool, resolver_texto_final() pide el texto conversacional real
        # en vez de exponer el resumen técnico interno.
        resumen = resolver_texto_final(
            lc, r, modelo="mock-odontologo", sistema=SISTEMA_ODONTOLOGO,
            historial=historial, mensaje=mensaje,
        )
    traza_cloud = getattr(lc, "ultima_traza", None)
    # §M-079 · mismo patron que la traza y el credito: lo que la nube dejo
    # en el cliente viaja al front. Lista vacia cuando no hay nada que
    # ofrecer — el front no tiene que adivinar si la clave existe.
    out = {
        "pasos": traza_cloud if traza_cloud else [
            {"n": p.n, "herramienta": p.herramienta, "ok": p.ok,
             "resumen": p.resumen, "motivo": p.motivo}
            for p in r.pasos
        ],
        "tope_alcanzado": r.tope_alcanzado,
        "motivo_fin": r.motivo_fin,
        "segundos": r.segundos,
        "resumen": resumen,
        # §M-071 · la del loop LOCAL manda; si no hay, la que pidió la NUBE.
        # Sin este `or`, una tool que se ejecuta en el servidor (la memoria de
        # paciente) pedía permiso y el escritorio devolvía None: el doctor no
        # veía nada que aprobar y la acción quedaba negada para siempre.
        "aprobacion_pendiente": (r.aprobacion_pendiente
                                 or getattr(lc, "aprobacion_pendiente", None)),
        "plan": r.plan,
        "peso_total": r.peso_total,
    }
    salida_nube.adjuntar(out, lc)
    return out
