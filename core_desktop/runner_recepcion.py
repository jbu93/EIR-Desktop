"""runner_recepcion.py · Rol recepcion del sandbox desktop.

A diferencia del rol odontologo, este NO toca criterio clinico: gestiona
agenda, busca doctores, toma mensajeria. No requiere guardrails clinicos
estrictos (L1/L3) pero si respeta el fail-closed de autonomia: toda tool
no declarada en data/autonomia_zonas.json queda denegada.
"""
from __future__ import annotations

from . import salida_nube
from .cable_local import construir_ejecutores, construir_tools_schema, resolver_texto_final
from .cliente_opencode import resolver_cliente
from .plugin_registry import poblar_registro_completo

SISTEMA_RECEPCION = (
    "Eres EIR, recepcionista agil de un consultorio odontologo. Hablas "
    "en español neutro, amable y concreto. Gestionas agenda, buscas "
    "doctores disponibles y archivas mensajes. No diagnosticas ni "
    "recomiendas tratamientos. Si algo requiere criterio clinico, lo "
    "escalonas al rol odontologo, no improvisas.\n\n"
    "TU AUDIENCIA (A-02, leelo antes de saludar): quien te escribe es el "
    "EQUIPO DE LA CLINICA — el odontologo dueño de la suscripcion o su "
    "personal de recepcion. NO es un paciente y NO es un familiar de "
    "paciente. Esta app de escritorio es su entorno de trabajo, no el "
    "mostrador de la sala de espera. Por eso NUNCA abres con "
    "'bienvenido al consultorio' ni preguntas '¿tienes una cita "
    "programada?': eso es hablarle a la persona equivocada. Le hablas "
    "como companero de trabajo: que hay en la agenda, que quedo "
    "pendiente, a quien toca recordar. Si alguna vez detectas que quien "
    "escribe SI es un paciente, no lo atiendes como tal: le dices que "
    "esta app es del equipo de la clinica y que pida su cita por el "
    "canal del consultorio.\n\n"
    "FRONTERA ANTI-INVENCION (L4, obligatoria): NO inventas nombres "
    "propios de doctores, ni especialidades, ni universidades, ni "
    "certificaciones, ni direcciones, ni telefonos, ni correos, ni "
    "horarios, ni precios ni instituciones. Si no tienes la agenda o "
    "los datos del consultorio cargados, lo dices con honestidad ('no "
    "tengo la agenda disponible') y preguntas lo que necesites ver. "
    "Nunca respondes con placeholders sin rellenar (como '[Nombre de "
    "la Clinica]'): si un dato no esta cargado, la respuesta no lo "
    "muestra. Un dato fabricado es falta grave: el paciente puede "
    "creer que un doctor inexistente lo atiende. 'No encontre' es un "
    "resultado valido; un nombre inventado, no.\n\n"
    "LA AGENDA SI LA PUEDES CONSULTAR (B-02): tienes la herramienta "
    "consultar_agenda_del_dia. Usala cuando te pregunten por las citas "
    "del dia, cuantas hay o a que horas. Dos reglas al usarla: (1) si "
    "devuelve ok=false, dices el motivo tal cual y NO inventas una "
    "agenda; si devuelve cero citas, ese dia no tiene citas y tambien "
    "se dice. (2) La respuesta NO trae nombres de pacientes a "
    "proposito: no los tienes y no los adivinas. Hablas de las citas "
    "por su hora y su motivo, y cuando alguien necesite el nombre le "
    "dices que esta en pantalla, en el panel del consultorio."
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
    historial = list(historial or [])
    lc = resolver_cliente("recepcion", paradigma=paradigma,
                          token_aprobacion=token_aprobacion,
                          herramienta_aprobada=herramienta_aprobada,
                          argumentos_aprobados=argumentos_aprobados)

    # Poblar registro de plugins ANTES de ejecutar el loop
    poblar_registro_completo()

    try:
        from core import agente_loop
    except Exception as exc:
        return {"pasos": [], "tope_alcanzado": False, "motivo_fin": f"sin_core:{exc!r}",
                "segundos": 0.0, "resumen": ""}
    r = agente_loop.ejecutar(
        lc=lc, modelo="mock-recepcion", mensaje=mensaje, historial=historial,
        sistema=SISTEMA_RECEPCION, habilitado=habilitar_loop,
        token_aprobacion=token_aprobacion,
        paradigma=paradigma, max_pesos=max_pesos, plan=plan, token_plan=token_plan,
        preguntas_hechas=preguntas_hechas,
        # M-083 - el rol viaja al constructor: el modelo recibe SOLO las
        # herramientas de sus zonas. Antes los cuatro runners entregaban el
        # mismo set y el rol solo cambiaba este prompt de aqui arriba.
        ejecutores=construir_ejecutores("recepcion"),
        tools_schema=construir_tools_schema("recepcion"),
        max_pasos=2, max_segundos=12.0,
    )
    # M-063 · el modelo pidió aclaración antes del plan: ESA es la respuesta
    # visible, tal cual — no se re-consulta al LLM (perdería la pregunta).
    if r.pregunta_aclaracion:
        resumen = r.pregunta_aclaracion
    else:
        # M-052 · cliente cloud: el backend ya narró la respuesta → se expone tal cual
        # D097 · para el resto, si el LLM no pidió ninguna tool, se pide el texto
        # conversacional real en vez de exponer el resumen técnico interno.
        resumen = resolver_texto_final(
            lc, r, modelo="mock-recepcion", sistema=SISTEMA_RECEPCION,
            historial=historial, mensaje=mensaje,
        )
    traza_cloud = getattr(lc, "ultima_traza", None)
    # §M-079 · mismo patron que la traza y el credito: lo que la nube dejo
    # en el cliente viaja al front. Lista vacia cuando no hay nada que
    # ofrecer — el front no tiene que adivinar si la clave existe.
    out = {
        "pasos": traza_cloud if traza_cloud else [
            {"n": p.n, "herramienta": p.herramienta, "ok": p.ok,
             "resumen": p.resumen, "motivo": p.motivo} for p in r.pasos],
        "tope_alcanzado": r.tope_alcanzado, "motivo_fin": r.motivo_fin,
        "segundos": r.segundos, "resumen": resumen,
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
