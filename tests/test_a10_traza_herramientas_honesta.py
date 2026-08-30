"""Caso de oro A-10 — "Sin pasos de herramienta" deja de ser ambiguo.

Diagnóstico (verificado contra el código, no supuesto): NO es un bug.
``cliente_cloud.py:103`` asigna ``ultima_traza = resp.get("traza_pasos") or []``
y en el runner ``traza_cloud if traza_cloud else [...]`` — como ``[]`` es falsy
en Python, cuando el cloud no llamó tools el runner cae correctamente a
``r.pasos`` (vacío porque el loop terminó sin tools). El cartel vacío es
CORRECTO; lo que faltaba es que dijera POR QUÉ (L4: honestidad legible).

Falla antes del fix y pasa después:
  1. El llamador pasa ``motivo_fin`` a ``pintarTraza`` (antes solo pasos).
  2. El mensaje vacío distingue las causas reales: respuesta directa sin
     tools vs ``pregunta_aclaracion`` (M-063) vs topes/timeout.
  3. Guardia L4: la rama vacía jamás fabrica elementos ``paso-item``.
  4. Guardia: el texto histórico sigue disponible como caso por defecto.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a10_traza_herramientas_honesta.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(
    encoding="utf-8")


def _cuerpo_pintar_traza() -> str:
    m = re.search(r"function pintarTraza\(([^)]*)\)\s*\{(.*?)\n  \}", JS, re.S)
    assert m, "no se encontró pintarTraza() en desktop_app.js"
    return m.group(0)


def test_el_llamador_pasa_motivo_fin_a_pintar_traza():
    # §M-064 · El patrón exigía la expresión inline `resultado.pasos || []`, que
    # es un detalle de implementación por debajo de lo que este test declara
    # proteger: que `motivo_fin` viaje como 2º argumento. M-064 extrajo los pasos
    # a una variable para poder decidir con ellos si se muestra el panel (antes se
    # mostraba siempre y tapaba el composer), y eso rompía el match sin cambiar
    # el comportamiento. Se acepta cualquiera de las dos formas.
    assert re.search(r"pintarTraza\(\s*(?:resultado\.pasos\s*\|\|\s*\[\]|pasos)\s*,"
                     r"\s*resultado\.motivo_fin", JS), (
        "el llamador debe pasar resultado.motivo_fin como 2º argumento"
    )


def test_el_mensaje_vacio_distingue_las_causas_reales():
    cuerpo = _cuerpo_pintar_traza()
    assert "pregunta_aclaracion" in cuerpo, (
        "debe decir que el agente pidió aclaración (M-063), no 'sin pasos'"
    )
    assert re.search(r"respondi[óo]\s+directo|directo,?\s+sin", cuerpo), (
        "debe decir cuándo el asistente respondió directo sin tools"
    )


def test_guardia_l4_la_rama_vacia_nunca_fabrica_pasos():
    """La rama de vacío escribe un <p> honesto; los .paso-item solo nacen
    del forEach sobre pasos REALES (pasa antes y después)."""
    cuerpo = _cuerpo_pintar_traza()
    rama_vacia = cuerpo.split("if (!pasos || !pasos.length)")[1]
    rama_vacia = rama_vacia.split("pasos.forEach")[0]
    assert "paso-item" not in rama_vacia, "la rama vacía no puede fabricar pasos"


def test_guardia_texto_historico_conservado_como_defecto():
    assert "Sin pasos de herramienta" in JS, (
        "el texto histórico queda como caso por defecto (aditivo)"
    )
