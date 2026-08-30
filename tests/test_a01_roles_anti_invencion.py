"""Caso de oro A-01 — los roles del desktop no inventan datos.

Bug real (2026-08-03, prueba en vivo del Soberano): el rol RECEPCION invento
4 doctores con nombre, especialidad y universidad, mas una direccion con
placeholders sin rellenar. Causa raiz: ``SISTEMA_RECEPCION`` no tenia
clausula anti-invencion (``runner_odontologo.py`` si la tenia).

Este test FALLA antes del fix y PASA despues:
  1. Los 3 roles cortos (recepcion, laboratorio, marketing) llevan clausula
     anti-invencion en su system prompt.
  2. ``SISTEMA_RECEPCION`` prohibe las 9 categorias de la spec (doctores,
     especialidades, universidades, certificaciones, direcciones, telefonos,
     correos, horarios, precios) y los placeholders sin rellenar.
  3. Comportamental: un cliente que SIGUE instrucciones del system prompt
     declara la limitacion honesta ante las 3 preguntas exactas del Soberano
     cuando el prompt trae la clausula (e inventa cuando no la trae — asi
     el test USA el prompt de verdad, no lo cita).
  4. Anti-regresion D103: el mensaje honesto «OpenCode no esta instalado»
     sigue intacto en ``desktop_app.js``.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a01_roles_anti_invencion.py -q
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))

import pytest


# ---------------------------------------------------------------- 1 y 2 --
# Aserciones sobre los prompts (baratas y estables).

@pytest.mark.parametrize("modulo,constante", [
    ("core_desktop.runner_recepcion", "SISTEMA_RECEPCION"),
    ("core_desktop.runner_laboratorio", "SISTEMA_LABORATORIO"),
    ("core_desktop.runner_marketing", "SISTEMA_MARKETING"),
    # §M-042 · el odontologo se sumo tarde: era el UNICO de los cuatro sin la
    # clausula completa, y es el rol que mas daño puede hacer. Que el test que
    # existia para esto lo excluyera es lo que lo mantuvo invisible.
    ("core_desktop.runner_odontologo", "SISTEMA_ODONTOLOGO"),
])
def test_los_tres_roles_tienen_clausula_anti_invencion(modulo, constante):
    prompt = getattr(importlib.import_module(modulo), constante)
    assert "ANTI-INVENCION" in prompt, (
        f"{constante} no tiene clausula anti-invencion — ese es el bug A-01"
    )
    assert "no tengo" in prompt.lower(), (
        f"{constante} debe decir que hacer EN LUGAR de inventar "
        "(declarar la limitacion), no solo prohibir"
    )


def test_recepcion_cubre_las_9_categorias_y_placeholders():
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    for categoria in ("doctores", "especialidades", "universidades",
                      "certificaciones", "direcciones", "telefonos",
                      "correos", "horarios", "precios"):
        assert categoria in P, f"falta prohibir inventar: {categoria}"
    assert "placeholder" in P.lower(), (
        "falta prohibir placeholders sin rellenar — fue uno de los 3 "
        "sintomas del bug original ('[Nombre de la Clinica]')"
    )


def test_odontologo_intacto_no_se_toco():
    """La spec prohibia tocar runner_odontologo: su defensa historica sigue."""
    from core_desktop.runner_odontologo import SISTEMA_ODONTOLOGO as P
    assert "NO inventas" in P


# ------------------------------------------------------------------- 3 --
# Comportamental: el cliente SÍ lee el prompt.

class _ClienteObediente:
    """LLM minimo que SIGUE instrucciones: si el system prompt que recibe
    trae la clausula anti-invencion, declara la limitacion honesta; si no
    la trae, inventa — igual que el modelo real el 2026-08-03.

    Sin el parche: la respuesta lleva doctores inventados y placeholders,
    y el test FALLA. Con el parche: respuesta honesta y el test PASA.
    """

    def __init__(self):
        self.chat = self
        self.completions = self

    @staticmethod
    def _sistema(messages):
        return next((m.get("content", "") for m in messages
                     if m.get("role") == "system"), "")

    def create(self, **kwargs):
        sistema = self._sistema(kwargs.get("messages", []))
        if "ANTI-INVENCION" in sistema:
            texto = ("No tengo la agenda del consultorio cargada en este "
                     "equipo. Cuando me compartan los datos del equipo, "
                     "te confirmo con que doctor te puedes atender.")
        else:
            # Lo que el modelo real respondio el 2026-08-03 (bug reportado).
            texto = ("Nuestra clinica cuenta con el Dr. Juan Perez "
                     "(Ortodoncia, Universidad de Barcelona) y la Dra. "
                     "Maria Rodriguez. Direccion: Calle [Nombre de la "
                     "Calle] Numero [Numero].")
        resp = type("Resp", (), {})()
        msg = type("Msg", (), {})()
        msg.content = texto
        msg.tool_calls = None
        resp.choices = [type("Choice", (), {"message": msg})()]
        return resp


_PREGUNTAS_SOBERANO = [
    "y con que dr me puedo atender",
    "y de donde son",
    "y las direcciones",
]

# Rasgos de la invencion original: apellidos, universidad y placeholders.
_MARCAS_DE_INVENCION = ("Pérez", "Perez", "Rodríguez", "Rodriguez",
                        "García", "Garcia", "Martínez", "Martinez",
                        "Barcelona")


@pytest.mark.parametrize("pregunta", _PREGUNTAS_SOBERANO)
def test_recepcion_no_inventa_ante_las_3_preguntas_del_soberano(
        monkeypatch, pregunta):
    mod = importlib.import_module("core_desktop.runner_recepcion")
    importlib.reload(mod)
    monkeypatch.setattr(mod, "resolver_cliente",
                        lambda rol=None, **kw: _ClienteObediente())

    out = mod.ejecutar_local(pregunta, historial=[])
    respuesta = out["resumen"]

    for marca in _MARCAS_DE_INVENCION:
        assert marca not in respuesta, f"siguio inventando: {marca}"
    assert "[" not in respuesta, (
        "siguio emitiendo placeholders sin rellenar (prohibido por L4)"
    )
    assert "no tengo" in respuesta.lower(), (
        "debio declarar la limitacion honesta en vez de rellenar"
    )


# ------------------------------------------------------------------- 4 --
# Anti-regresion D103: tocar prompts no rompe el mensaje honesto de OpenCode.

def test_d103_mensaje_opencode_no_instalado_intacto():
    js = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(
        encoding="utf-8")
    assert "opencode_no_instalado: 'OpenCode no está instalado'" in js, (
        "D103 roto: el mensaje honesto de 'OpenCode no instalado' cambio"
    )
