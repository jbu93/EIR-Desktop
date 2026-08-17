"""Caso de oro A-07 — el texto del panel Laboratorio no contradice al visor.

Hallazgo (bitácora 2026-08-03): la UI decía "hoy no hay lector STL real"
justo ENCIMA de un visor STL con three.js que sí funciona (botón "Abrir
STL", canvas, metadatos medidos). Un texto que niega una capacidad real es
desinformación (L4 a la inversa: tampoco se niega lo que sí existe).

Falla antes del fix y pasa después:
  1. El HTML ya no afirma que "no hay lector STL real".
  2. El texto declara el visor como funcional y local (honestidad medible).
  3. La honestidad L4 se mantiene: sin telemetría de hardware inventada.
  4. Guardia: el visor real (canvas + botón Abrir STL) sigue intacto.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a07_texto_stl_honesto.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

HTML = (RAIZ_DESKTOP / "templates" / "desktop_chat.html").read_text(
    encoding="utf-8")


def _parrafo_cowork_lab() -> str:
    """El <p> bajo el título 'Laboratorio · Gestión CAD/STL'."""
    m = re.search(
        r'Gestión CAD/STL</h1>\s*<p[^>]*>(.*?)</p>', HTML, re.S)
    assert m, "no se encontró el párrafo del panel Laboratorio"
    return m.group(1)


def test_ya_no_dice_que_no_hay_lector_stl():
    assert "no hay lector STL real" not in _parrafo_cowork_lab(), (
        "el visor STL SÍ existe (líneas ~241-262): negarlo es desinformación"
    )


def test_declara_el_visor_funcional_y_local():
    p = _parrafo_cowork_lab()
    assert "ya funciona" in p, "debe declarar el visor como funcional"
    assert "local" in p, "debe declarar que es 100% local (three.js vendor)"


def test_l4_sin_telemetria_inventada():
    p = _parrafo_cowork_lab()
    assert "telemetría" in p and ("sin sensores" in p or "inventada" in p), (
        "L4: la telemetría de hardware se declara ausente, no se inventa"
    )


def test_guardia_visor_real_intacto():
    """Pasa antes y después: el cambio es de texto, no del visor."""
    for marca in ('id="stl-canvas"', 'id="stl-open-btn"', "Abrir STL"):
        assert marca in HTML, f"el visor STL real debe seguir intacto: {marca}"
