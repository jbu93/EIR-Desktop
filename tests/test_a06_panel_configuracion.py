"""Caso de oro A-06 — el botón de configuración deja de mentir.

El engranaje de la barra superior tenía listener, y lo único que hacía era
imprimir *"Configuración: disponible próximamente. Hoy no hay ajustes que tocar
en el sandbox."* — una frase que ya era falsa: el modo de inferencia, el modelo,
la sesión, el historial y la versión existen y son endpoints vivos.

EL CRITERIO DE DISEÑO: los controles se **mudaron** al panel, no se copiaron.
Tener el mismo interruptor en dos sitios es peor que no tenerlo: el doctor
cambia uno, ve el otro en el estado viejo, y deja de confiar en los dos. En la
barra lateral quedó un **resumen de solo lectura** — mostrar el estado no es
duplicar el control.

Fallan antes del fix y pasan después:
  1. Desapareció la frase falsa.
  2. El botón abre el panel real.
  3. Cada control existe UNA sola vez en el HTML (nada duplicado).
  4. Los controles viven ahora dentro del panel.
  5. El sidebar muestra el resumen, y es un resumen — no un segundo control.
  6. El panel muestra diagnóstico real (versión, backend, OpenCode), leído al
     abrir y no precalculado.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a06_panel_configuracion.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

HTML = (RAIZ_DESKTOP / "templates" / "desktop_chat.html").read_text(encoding="utf-8")
JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(encoding="utf-8")


def _modal_config() -> str:
    m = re.search(r'id="settings-modal".*?\n  </div>', HTML, re.S)
    assert m, "no existe el panel de configuración"
    return m.group(0)


def test_desaparecio_la_frase_falsa():
    assert "disponible próximamente" not in HTML + JS, (
        "esa frase era falsa: los ajustes existen y son endpoints vivos"
    )


def test_el_boton_abre_el_panel():
    assert "els.settingsBtn.addEventListener('click', abrirConfiguracion)" in JS
    assert 'id="settings-modal"' in HTML


def test_ningun_control_esta_duplicado():
    """El mismo interruptor en dos sitios se desincroniza y destruye la
    confianza en ambos."""
    for control in ('id="inference-mode-selector"', 'id="model-selector-box"',
                    'id="model-select"', 'name="inference-mode" value="cloud"',
                    'name="inference-mode" value="byok"'):
        assert HTML.count(control) == 1, f"control duplicado: {control}"


def test_los_controles_viven_en_el_panel():
    modal = _modal_config()
    assert 'id="inference-mode-selector"' in modal, "el motor se cambia aquí"
    assert 'id="model-select"' in modal, "el modelo se cambia aquí"


def test_el_sidebar_muestra_un_resumen_no_un_control():
    assert 'id="config-resumen-texto"' in HTML, "falta el resumen en la barra lateral"
    m = re.search(r'id="config-resumen".*?</button>', HTML, re.S)
    assert m, "el resumen debe ser un botón que abre el panel"
    bloque = m.group(0)
    assert "<input" not in bloque and "<select" not in bloque, (
        "el resumen muestra el estado; si trae controles, vuelve la duplicación"
    )


def test_el_resumen_se_actualiza_cuando_cambia_la_configuracion():
    assert JS.count("actualizarResumenConfig()") >= 3, (
        "hay que refrescarlo al arrancar, al cambiar de motor y al cambiar de "
        "modelo; si no, el sidebar muestra un estado viejo"
    )


def test_el_panel_muestra_diagnostico_real_leido_al_abrir():
    modal = _modal_config()
    for campo in ('id="settings-version"', 'id="settings-backend"', 'id="settings-opencode"'):
        assert campo in modal, f"falta el diagnóstico: {campo}"
    m = re.search(r"async function abrirConfiguracion\(\)\s*\{(.*?)\n  \}", JS, re.S)
    assert m, "no se encontró abrirConfiguracion()"
    cuerpo = m.group(1)
    assert "/api/opencode/estado" in cuerpo, (
        "el estado de OpenCode se consulta al abrir: precalcularlo sería "
        "mostrar un diagnóstico viejo"
    )
    assert "state.connection" in cuerpo
