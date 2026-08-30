# -*- coding: utf-8 -*-
"""Lo que la nube dejo en el cliente y tiene que llegar al front. M-085.

POR QUE EXISTE ESTE ARCHIVO
===========================

Los seis runners terminaban con el MISMO bloque copiado:

    enlaces = getattr(lc, "ultimos_enlaces", None) or []
    ...
    if enlaces:
        out["enlaces"] = enlaces
    if credito is not None:
        out["credito_restante_hoy"] = credito

Seis copias del mismo hecho. Cuando M-085 anadio los ARTEFACTOS —los archivos
que una tool del servidor produce— la opcion facil era escribir la septima y
octava copia. Y esa opcion es exactamente el mecanismo de D142: cinco listas de
roles coherentes cada una consigo misma y en desacuerdo con el motor.

Peor todavia: si alguien anade un runner nuevo y se olvida de copiar el bloque,
ese rol pierde los enlaces y los artefactos en silencio. No hay error, no hay
test rojo — el doctor simplemente ve "imagen generada" sin imagen.

Con este modulo, una clave nueva de la nube se agrega UNA vez y los seis roles
la reciben. Es la misma doctrina del Tool Protocol, aplicada al camino de vuelta.
"""
from __future__ import annotations


def adjuntar(out: dict, lc) -> dict:
    """Copia al `out` del runner lo que el cliente cloud trajo de vuelta.

    Solo agrega claves que TIENEN contenido: el front no tiene que distinguir
    entre "vino vacio" y "no vino". Aditivo (L17): un runner que no llame a esto
    sigue funcionando, solo se pierde lo nuevo.

    `getattr` con default a proposito: los clientes LOCALES (BYOK, sandbox) no
    tienen estos atributos, y pedirselos no puede romper un turno offline.
    """
    enlaces = getattr(lc, "ultimos_enlaces", None) or []
    if enlaces:
        out["enlaces"] = enlaces

    # §M-085 · Los archivos que produjo una tool del SERVIDOR. Viajan como
    # REFERENCIA con su URL absoluta, jamas como bytes: la imagen vive en el
    # almacen de EIR Cloud y el escritorio esta en otro computador.
    artefactos = getattr(lc, "ultimos_artefactos", None) or []
    if artefactos:
        out["artefactos"] = artefactos

    credito = getattr(lc, "ultimo_credito", None)
    if credito is not None:
        out["credito_restante_hoy"] = credito
    return out
