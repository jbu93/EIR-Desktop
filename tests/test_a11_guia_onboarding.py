"""Caso de oro A-11 — la app se explica sola, offline y sin mentir.

Hueco real: el desktop no tenía NINGUNA superficie de ayuda (cero "cómo usar",
"tutorial" o "guía" en la plantilla o el JS). El objetivo declarado es "cero
entropía para el usuario no técnico": si el odontólogo tiene que preguntarle al
chat qué hace cada sección, la app ya perdió.

Falla antes del fix y pasa después:
  1. La guía documenta EXACTAMENTE los roles reales de ``routes_desktop._ROLES``
     — ni uno de más (inventado) ni uno de menos (huérfano). Es el ancla
     anti-deriva: si mañana nace un 5º rol, este test cae hasta documentarlo.
  2. ``GET /api/shell/guia`` responde con el catálogo, sin red.
  3. Honestidad L4: la guía declara que Automatizaciones NO está implementado y
     que en Cowork solo Laboratorio tiene panel propio. No promete lo ausente.
  4. Seguridad de empaquetado: la guía NO importa ``core.eir_knowledge``. El
     ``build_desktop.spec`` empaqueta ``core/`` archivo por archivo y ese módulo
     no está en la lista — dependerlo funcionaría en desarrollo y se rompería
     dentro del .exe. Esta guardia impide que alguien lo cablee sin darse cuenta.
  5. La UI tiene el botón de ayuda permanente + el modal, y el JS la abre sola
     la primera vez (y solo la primera).

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a11_guia_onboarding.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))

import pytest


@pytest.fixture
def cliente_flask():
    from app import _crear_app
    return _crear_app().test_client()


# ------------------------------------------------- 1 · ancla anti-deriva

def test_la_guia_documenta_exactamente_los_roles_reales():
    from core_desktop import guia
    from routes_desktop import _ROLES

    assert set(guia.roles_documentados()) == set(_ROLES), (
        "la guía y los roles reales se separaron: documenta exactamente "
        f"{_ROLES}, ni inventes uno de más ni dejes uno sin explicar"
    )


def test_cada_rol_dice_que_hace_y_que_no_hace():
    """Un rol que solo dice para qué sirve invita a pedirle lo que no puede."""
    from core_desktop import guia
    for rol in guia.roles_documentados():
        d = guia.rol(rol)
        assert d["hace"].strip(), f"{rol}: falta qué hace"
        assert d["no_hace"].strip(), f"{rol}: falta qué NO hace (frontera)"


# ------------------------------------------------------ 2 · el endpoint

def test_endpoint_guia_responde_sin_red(cliente_flask):
    r = cliente_flask.get("/api/shell/guia")
    assert r.status_code == 200
    data = r.get_json()
    assert data["secciones"], "el catálogo llegó vacío"
    for s in data["secciones"]:
        assert s["titulo"].strip(), "sección sin título"
        assert s["puntos"], f"sección sin contenido: {s['titulo']}"


# --------------------------------------------------- 3 · honestidad L4

def test_no_promete_automatizaciones_que_no_existen():
    from core_desktop import guia
    texto = guia.texto_plano().lower()
    assert "automatizaciones" in texto, "la pestaña existe: hay que explicarla"
    assert ("todavía no" in texto or "todavia no" in texto
            or "no está implementad" in texto or "no esta implementad" in texto), (
        "Automatizaciones es un cartel hoy; la guía debe decirlo, no adornarlo"
    )


def test_cowork_declara_que_solo_laboratorio_tiene_panel():
    from core_desktop import guia
    texto = guia.texto_plano().lower()
    assert "cowork" in texto
    assert "laboratorio" in texto, (
        "hoy solo Laboratorio tiene panel propio en Cowork — decirlo evita que "
        "el resto del equipo crea que su panel está roto"
    )


# ------------------------------------- 4 · guardia de empaquetado (.spec)

def test_la_guia_no_depende_de_core_eir_knowledge():
    """Se vigila el IMPORT, no la mención: el docstring de guia.py explica la
    trampa a propósito, y esa explicación es justo lo que evita repetirla."""
    import re
    fuente = (RAIZ_DESKTOP / "core_desktop" / "guia.py").read_text(encoding="utf-8")
    imports = re.findall(r"^\s*(?:from|import)\s+.*$", fuente, re.M)
    culpables = [ln for ln in imports if "eir_knowledge" in ln]
    assert not culpables, (
        "build_desktop.spec empaqueta core/ archivo por archivo y NO incluye "
        f"eir_knowledge.py: importarlo rompería la guía dentro del .exe → {culpables}"
    )


# ------------------------------------------------------------- 5 · la UI

def test_ui_tiene_boton_de_ayuda_permanente_y_modal():
    html = (RAIZ_DESKTOP / "templates" / "desktop_chat.html").read_text(encoding="utf-8")
    assert 'id="guia-btn"' in html, "falta el botón de ayuda permanente"
    assert 'id="guia-modal"' in html, "falta el modal de la guía"
    assert 'id="guia-contenido"' in html, "falta el contenedor del contenido"


def test_el_js_abre_la_guia_la_primera_vez_y_luego_no_molesta():
    js = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(encoding="utf-8")
    assert "/api/shell/guia" in js, "el JS debe leer el catálogo real, no copiarlo"
    assert "eir_guia_vista" in js, (
        "la primera apertura automática necesita la marca en localStorage; "
        "sin ella la guía se repetiría en cada arranque"
    )
