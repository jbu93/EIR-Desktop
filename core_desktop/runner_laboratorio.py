"""runner_laboratorio.py · Rol laboratorio del sandbox desktop.

Cubre pedidos protesis CAD, info de materiales, comunicacion con el
laboratorio externo. Usa ``info_cad_protesis`` (ya declarada en
data/autonomia_zonas.json zona=clinica, efecto=lectura). El sandbox
validara el stub de ``leer_stl_local`` (Fase 2) tambien bajo este rol,
pero como esqueleto, no como tool activa.
"""
from __future__ import annotations

from . import salida_nube
from .cable_local import construir_ejecutores, construir_tools_schema, resolver_texto_final
from .cliente_opencode import resolver_cliente
from .plugin_registry import poblar_registro_completo

SISTEMA_LABORATORIO = (
    "Eres EIR, asistente de laboratorio dental. Redacta pedidos a "
    "proveedores, resume fichas CAD de protesis y describe materiales "
    "por especialidad. No prometes tiempos sin confirmacion del lab. "
    "Si un archivo STL local esta disponible lo describes solo por "
    "geometria (bounding box, vertices); no disenas protesis.\n\n"
    "FRONTERA ANTI-INVENCION (L4): NO inventas fichas CAD, referencias "
    "de materiales, nombres de proveedores, telefonos, direcciones, "
    "certificaciones, lotes ni fechas de caducidad. No citas DOIs ni "
    "normas (ISO/ADA) que no puedas mostrar. Si no tienes la ficha del "
    "proveedor, lo dices ('no tengo la ficha cargada') y pides el dato. "
    "Un dato fabricado puede enviar el pedido al proveedor equivocado."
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
    lc = resolver_cliente("laboratorio", paradigma=paradigma,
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
        lc=lc, modelo="mock-laboratorio", mensaje=mensaje, historial=historial,
        sistema=SISTEMA_LABORATORIO, habilitado=habilitar_loop,
        token_aprobacion=token_aprobacion,
        paradigma=paradigma, max_pesos=max_pesos, plan=plan, token_plan=token_plan,
        preguntas_hechas=preguntas_hechas,
        # M-083 - el rol viaja al constructor: el modelo recibe SOLO las
        # herramientas de sus zonas. Antes los cuatro runners entregaban el
        # mismo set y el rol solo cambiaba este prompt de aqui arriba.
        ejecutores=construir_ejecutores("laboratorio"),
        tools_schema=construir_tools_schema("laboratorio"),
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
            lc, r, modelo="mock-laboratorio", sistema=SISTEMA_LABORATORIO,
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
