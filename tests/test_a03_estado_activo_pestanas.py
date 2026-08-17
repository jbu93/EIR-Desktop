"""Caso de oro A-03 — la pestaña activa (Chat/Cowork/Automatizaciones) se ve.

Queja del Soberano (2026-08-03): "la parte de arriba que dice Chat / Cowork /
Automatizaciones no se señala el color, no se sabe si está uno en chat, en
cowork o en automatizaciones". Causa: `.mode-btn.active` era un gris casi
imperceptible (#e8e8e3) y el JS movía la clase `active` pero jamás el
`aria-selected` (bug de accesibilidad: los 3 botones son role="tab").

Falla antes del fix y pasa después:
  1. La regla `.mode-btn.active` usa el verde sólido de marca (#154212 con
     texto blanco), coherente con `.role-btn.active` — no el gris.
  2. `switchMode()` también mueve `aria-selected` (accesibilidad, spec §3).
  3. Guardia: el HTML sigue naciendo con role="tab" + aria-selected.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a03_estado_activo_pestanas.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

CSS = (RAIZ_DESKTOP / "static_desktop" / "desktop_organic.css").read_text(
    encoding="utf-8")
JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(
    encoding="utf-8")
HTML = (RAIZ_DESKTOP / "templates" / "desktop_chat.html").read_text(
    encoding="utf-8")


def _regla_mode_btn_active() -> str:
    """El cuerpo de la regla `.mode-btn.active { ... }` (sin comentarios)."""
    m = re.search(r"\.mode-btn\.active\s*\{([^}]*)\}", CSS)
    assert m, "no existe la regla .mode-btn.active en desktop_organic.css"
    return m.group(1)


def test_pestana_activa_es_verde_solido_de_marca():
    cuerpo = _regla_mode_btn_active()
    assert "#154212" in cuerpo, "el fondo activo debe ser el verde de marca"
    assert "#ffffff" in cuerpo, "el texto activo debe ser blanco"


def test_pestana_activa_ya_no_es_el_gris_imperceptible():
    cuerpo = _regla_mode_btn_active()
    assert "#e8e8e3" not in cuerpo, (
        "el gris #e8e8e3 era la queja del Soberano: no se distingue del "
        "estado inactivo"
    )


def test_switchmode_mueve_aria_selected_no_solo_la_clase():
    """Spec §3: si el JS no mueve aria-selected, es un bug de accesibilidad
    que se arregla aquí mismo (los 3 botones son role='tab')."""
    m = re.search(r"function switchMode\(mode\)\s*\{(.*?)\n\s*\}", JS, re.S)
    assert m, "no se encontró switchMode() en desktop_app.js"
    cuerpo = m.group(1)
    assert "classList.toggle('active'" in cuerpo, "toggle de clase intacto"
    assert "aria-selected" in cuerpo, (
        "switchMode mueve la clase .active pero no aria-selected — un lector "
        "de pantalla no sabe qué pestaña está activa"
    )


def test_html_nace_con_tabs_y_aria_selected():
    """Guardia (pasa antes y después): el marcado de tabs no se rompió."""
    pestanas = re.findall(
        r'role="tab"[^>]*aria-selected="(true|false)"[^>]*data-mode="(\w+)"',
        HTML)
    modos = {modo for _, modo in pestanas}
    assert {"chat", "cowork", "auto"} <= modos, (
        f"las 3 pestañas deben nacer con role=tab + aria-selected: {modos}"
    )
