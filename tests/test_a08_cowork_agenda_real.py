"""Caso de oro A-08 — Cowork de RECEPCIÓN deja de estar en blanco.

El panel Cowork solo tenía contenido para Laboratorio (el visor STL). Para los
otros tres roles mostraba un placeholder honesto — correcto mientras no hubiera
datos, pero ya los hay: B-01 abrió el puente y B-02 lo cableó a la agenda.

Lo que este panel SÍ muestra y la tool NO: **el nombre del paciente**. No es una
contradicción, es la frontera: esta es la pantalla del doctor, autenticado, con
sus propios pacientes. El modelo es otra cosa (ver B-02).

Fallan antes del fix y pasan después:
  1. Existe el panel de recepción con sus tres estados separados.
  2. El JS los distingue: cargando · no se pudo consultar · no hay citas.
     Mezclar los dos últimos le diría al doctor que tiene el día libre cuando
     lo que pasó es que se le cayó la sesión.
  3. La lista se pinta con textContent (nunca innerHTML con datos del paciente).
  4. El placeholder genérico sobrevive para los roles que aún no tienen panel —
     un placeholder honesto no se borra hasta que haya algo real que poner.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a08_cowork_agenda_real.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

HTML = (RAIZ_DESKTOP / "templates" / "desktop_chat.html").read_text(encoding="utf-8")
JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(encoding="utf-8")


def test_existe_el_panel_de_recepcion_con_sus_estados():
    for marca in ('id="cowork-recepcion"', 'id="agenda-cargando"', 'id="agenda-error"',
                  'id="agenda-vacia"', 'id="agenda-lista"'):
        assert marca in HTML, f"falta {marca}"


def test_el_panel_distingue_no_hay_citas_de_no_pude_consultar():
    """Los dos estados existen por separado y dicen cosas distintas."""
    vacia = re.search(r'id="agenda-vacia".*?</div>\s*</div>', HTML, re.S)
    error = re.search(r'id="agenda-error".*?</div>\s*</div>', HTML, re.S)
    assert vacia and error
    assert "No hay citas agendadas" in vacia.group(0)
    assert "no un error" in vacia.group(0).lower(), (
        "hay que decirle al doctor que un día vacío es un dato, no una falla"
    )
    assert "No pude consultar" in error.group(0)


def test_el_js_enruta_el_rol_recepcion_a_su_panel():
    m = re.search(r"function updateCoworkVariant\(\)\s*\{(.*?)\n  \}", JS, re.S)
    assert m, "no se encontró updateCoworkVariant()"
    cuerpo = m.group(1)
    assert "recepcion" in cuerpo and "coworkRecepcion" in cuerpo
    assert "cargarAgenda" in cuerpo, "al entrar al panel se pide la agenda real"


def test_el_js_respeta_los_tres_estados_del_backend():
    m = re.search(r"async function cargarAgenda\(\)\s*\{(.*?)\n  \}", JS, re.S)
    assert m, "no se encontró cargarAgenda()"
    cuerpo = m.group(1)
    assert "data.ok" in cuerpo, "tiene que mirar el ok del backend"
    assert "data.motivo" in cuerpo, "el motivo del fallo se muestra, no se traga"
    assert "vacia: true" in cuerpo, "el día sin citas tiene su propio estado"


def test_las_citas_se_pintan_con_textcontent():
    """Los datos del paciente NUNCA entran por innerHTML."""
    m = re.search(r"async function cargarAgenda\(\)\s*\{(.*?)\n  \}", JS, re.S)
    cuerpo = m.group(1)
    assert "textContent" in cuerpo
    # El único innerHTML permitido es vaciar la lista. Cualquier otro sería
    # meter datos del paciente en el parser de HTML.
    asignaciones = re.findall(r"innerHTML\s*=\s*([^;]+);", cuerpo)
    assert asignaciones, "se espera al menos el vaciado de la lista"
    for valor in asignaciones:
        assert valor.strip() in ("''", '""'), f"innerHTML con datos: {valor.strip()}"


def test_el_placeholder_honesto_sigue_para_los_roles_sin_panel():
    """No se borra un placeholder honesto: se reemplaza cuando hay algo real.
    Odontólogo y marketing todavía no tienen panel propio."""
    assert 'id="cowork-generic"' in HTML
    m = re.search(r"function updateCoworkVariant\(\)\s*\{(.*?)\n  \}", JS, re.S)
    assert "coworkGeneric.hidden = isLab || isRecepcion" in m.group(1), (
        "el genérico debe seguir apareciendo para los roles que no tienen panel"
    )
