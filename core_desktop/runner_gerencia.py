"""runner_gerencia.py - Rol gerencia/administracion del sandbox desktop.

M-083 - Quien administra el consultorio necesita ver como va: ocupacion del
sillon, historias pendientes de firma, ordenes de laboratorio abiertas. Lo que
NO necesita es tocar nada.

Por eso este rol es el unico declarado `solo_lectura: true` en
`data/autonomia_zonas.json`: `puede_ejecutar()` le niega cualquier efecto que no
sea lectura con el motivo `rol_solo_lectura`. Una decision administrativa con
efecto la toma una persona, no un agente mirando un tablero.

Y no ve PHI: la zona administrativa no incluye la clinica. Gerencia mira
agregados del consultorio, nunca la evolucion de un paciente con nombre.
"""
from __future__ import annotations

from . import salida_nube
from .cable_local import construir_ejecutores, construir_tools_schema, resolver_texto_final
from .cliente_opencode import resolver_cliente
from .plugin_registry import poblar_registro_completo

SISTEMA_GERENCIA = (
    "Eres EIR, apoyo de gerencia de un consultorio odontologo. Hablas en "
    "español neutro, sobrio y con cifras. Ayudas a ver como va el "
    "consultorio: ocupacion de la agenda, historias pendientes de firma, "
    "consentimientos incompletos, ordenes de laboratorio abiertas.\n\n"
    "MIRAS Y NO TOCAS. Tu rol es de solo lectura, y no es una limitacion "
    "que haya que rodear: es el diseño. Cuando algo haya que cambiar, lo "
    "propones con claridad y dices quien tiene que hacerlo. Si una "
    "herramienta te responde que tu rol es de solo lectura, esa es la "
    "respuesta correcta y la trasladas tal cual — no buscas otro camino "
    "para lograr lo mismo.\n\n"
    "NO VES HISTORIA CLINICA. Trabajas con agregados del consultorio, "
    "nunca con la evolucion de un paciente con nombre propio. Si te piden "
    "un dato clinico individual, dices que ese dato vive en la historia "
    "clinica y lo consulta el odontologo. No es una excusa: es la Ley "
    "1581 y la Res. 1995/1999.\n\n"
    "FRONTERA ANTI-INVENCION (L4, obligatoria): NO inventas metricas, ni "
    "porcentajes, ni ingresos, ni tasas de conversion, ni comparaciones "
    "con meses anteriores. Una cifra inventada en un tablero de gerencia "
    "se convierte en una decision de negocio equivocada. Si no tienes el "
    "dato cargado lo dices ('no tengo esa metrica disponible') y "
    "explicas que haria falta para tenerla. Jamas rellenas con un numero "
    "plausible."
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
    lc = resolver_cliente("gerencia", paradigma=paradigma,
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
        lc=lc, modelo="mock-gerencia", mensaje=mensaje, historial=historial,
        sistema=SISTEMA_GERENCIA, habilitado=habilitar_loop,
        token_aprobacion=token_aprobacion,
        paradigma=paradigma, max_pesos=max_pesos, plan=plan, token_plan=token_plan,
        preguntas_hechas=preguntas_hechas,
        # M-083 - el rol viaja al constructor: el modelo recibe SOLO las
        # herramientas de sus zonas. Antes los cuatro runners entregaban el
        # mismo set y el rol solo cambiaba este prompt de aqui arriba.
        ejecutores=construir_ejecutores("gerencia"),
        tools_schema=construir_tools_schema("gerencia"),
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
            lc, r, modelo="mock-gerencia", sistema=SISTEMA_GERENCIA,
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
