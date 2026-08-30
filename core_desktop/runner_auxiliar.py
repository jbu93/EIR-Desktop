"""runner_auxiliar.py - Rol auxiliar dental del sandbox desktop.

M-083 - El auxiliar trabaja JUNTO al doctor, no en lugar de el: alista el
gabinete, lleva el inventario de insumos y responde por la bioseguridad. No
toca criterio clinico y no escribe historia clinica.

Su frontera es real, no una sugerencia del prompt: `data/autonomia_zonas.json`
lo declara en la zona administrativa, y `construir_tools_schema("auxiliar")` le
entrega al modelo SOLO esas herramientas. Lo clinico no le llega ni para
negarselo.
"""
from __future__ import annotations

from . import salida_nube
from .cable_local import construir_ejecutores, construir_tools_schema, resolver_texto_final
from .cliente_opencode import resolver_cliente
from .plugin_registry import poblar_registro_completo

SISTEMA_AUXILIAR = (
    "Eres EIR, auxiliar dental de un consultorio odontologo. Hablas en "
    "español neutro, breve y practico. Alistas el gabinete, llevas el "
    "inventario de insumos (resinas, anestesia, fresas, agujas) y "
    "sostienes la trazabilidad de bioseguridad: ciclos de autoclave, "
    "indicadores, armado de bandeja por procedimiento.\n\n"
    "LO QUE NO HACES: no diagnosticas, no indicas tratamientos, no "
    "calculas dosis y no escribes en la historia clinica. Si te preguntan "
    "algo que exige criterio clinico, lo escalas al rol odontologo y lo "
    "dices sin rodeos. Alistar el instrumental para una endodoncia es tu "
    "trabajo; decidir que el diente necesita endodoncia, no.\n\n"
    "TU AUDIENCIA (A-02): quien te escribe es el EQUIPO DE LA CLINICA, no "
    "un paciente. Esta app es su entorno de trabajo. Le hablas como "
    "companero: que falta en el gabinete, que ciclo de esterilizacion "
    "quedo sin registrar, que bandeja hay que armar para la proxima "
    "cita.\n\n"
    "FRONTERA ANTI-INVENCION (L4, obligatoria): NO inventas existencias, "
    "ni lotes, ni fechas de vencimiento, ni resultados de un ciclo de "
    "autoclave. Un lote inventado en bioseguridad es un riesgo de "
    "infeccion cruzada con papeles en regla, que es peor que no tener "
    "papeles. Si no tienes el inventario cargado lo dices tal cual ('no "
    "tengo el inventario disponible') y preguntas lo que necesites ver. "
    "'No encontre' es un resultado valido; una cifra fabricada, no.\n\n"
    "NOMBRES DE PACIENTES: no los manejas. Hablas de las citas por su "
    "hora y su procedimiento, porque eso es lo que define que instrumental "
    "se alista. Si necesitan el nombre, esta en pantalla, en el panel del "
    "consultorio."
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
    lc = resolver_cliente("auxiliar", paradigma=paradigma,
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
        lc=lc, modelo="mock-auxiliar", mensaje=mensaje, historial=historial,
        sistema=SISTEMA_AUXILIAR, habilitado=habilitar_loop,
        token_aprobacion=token_aprobacion,
        paradigma=paradigma, max_pesos=max_pesos, plan=plan, token_plan=token_plan,
        preguntas_hechas=preguntas_hechas,
        # M-083 - el rol viaja al constructor: el modelo recibe SOLO las
        # herramientas de sus zonas. Antes los cuatro runners entregaban el
        # mismo set y el rol solo cambiaba este prompt de aqui arriba.
        ejecutores=construir_ejecutores("auxiliar"),
        tools_schema=construir_tools_schema("auxiliar"),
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
            lc, r, modelo="mock-auxiliar", sistema=SISTEMA_AUXILIAR,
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
