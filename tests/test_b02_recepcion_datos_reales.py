"""Caso de oro B-02 — RECEPCIÓN consulta la agenda, y el modelo no ve nombres.

A-01 le puso el candado a la boca (dejó de inventar doctores). B-01 abrió el
puente (el escritorio ya puede leer los datos). B-02 es lo que faltaba: darle a
RECEPCIÓN la fuente que no tenía, sin que los pacientes crucen al modelo.

LA FRONTERA que estos tests fijan:
    a la PANTALLA del doctor →  la cita completa, con nombre
    al MODELO de lenguaje    →  hora, motivo, estado, referencia corta

Lo que entra en un prompt sale del equipo, viaja a un proveedor y puede quedar
en logs que no controlamos. Para responder "¿cuántas citas tengo hoy?" el
nombre no aporta nada — así que no cruza. La consecuencia es deliberada:
RECEPCIÓN **no puede** decir "a las 9 viene Ana", y eso no se disimula.

Fallan antes del fix y pasan después:
  1. La tool existe y está declarada en la matriz de autonomía (sin eso, el
     fail-closed de core/autonomia.py la deniega y no se ofrece al modelo).
  2. La respuesta al modelo NO lleva nombre, teléfono, correo ni notas.
  3. Sí lleva lo que sirve para razonar: hora, motivo, estado, total.
  4. Si la nube falla, devuelve ok=False con motivo — para que RECEPCIÓN diga
     la verdad en vez de inventar la agenda (que es el bug A-01 otra vez).
  5. Un día sin citas se responde como cero citas, no como error.
  6. El prompt de RECEPCIÓN le enseña las dos reglas y conserva A-01.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_b02_recepcion_datos_reales.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))


def _matriz_autonomia() -> Path:
    """La matriz vive en `<raiz>/data/autonomia_zonas.json`, pero *cuál* es la
    raíz depende del repo: en el privado el escritorio cuelga de
    `DEV_DR_EIR_V1/`, y en el repo público el escritorio **es** la raíz. Fijar
    `parents[2]` funcionaba acá y se salía del repo allá. Se busca hacia
    arriba en vez de contar carpetas."""
    for base in (RAIZ_DESKTOP, RAIZ_REPO):
        candidata = base / "data" / "autonomia_zonas.json"
        if candidata.exists():
            return candidata
    raise AssertionError("no encontré data/autonomia_zonas.json en ningún layout")

import pytest

from core_desktop import tools_consultorio
from core_desktop.cliente_datos_med import DatosNoDisponibles

_CITA_COMPLETA = {
    "id": "c_abc123", "fecha": "2026-08-20", "hora": "09:00", "duracion_min": 30,
    "paciente_nombre": "Ana Martínez Ruiz",
    "paciente_telefono": "3151234567",
    "paciente_email": "ana@correo.com",
    "motivo": "control de ortodoncia", "doctor": "Dra. Salazar",
    "estado": "confirmada", "notas": "viene con su mamá",
}


def _falsa_agenda(monkeypatch, citas):
    class _Cliente:
        def __init__(self, *a, **k):
            pass

        def agenda_del_dia(self, fecha=None):
            return {"ok": True, "fecha": fecha or "2026-08-20", "citas": citas}

    monkeypatch.setattr(tools_consultorio, "ClienteDatosMed", _Cliente, raising=False)
    import core_desktop.cliente_datos_med as cdm
    monkeypatch.setattr(cdm, "ClienteDatosMed", _Cliente)


# ------------------------------------- 1 · declarada en la matriz (L2)

def test_la_tool_esta_declarada_en_la_matriz_de_autonomia():
    matriz = json.loads(_matriz_autonomia().read_text(encoding="utf-8"))
    decl = matriz["herramientas"].get("consultar_agenda_del_dia")
    assert decl, (
        "sin declararla, el fail-closed de core/autonomia.py la deniega y el "
        "modelo ni siquiera la ve ofrecida"
    )
    assert decl["efecto"] == "lectura", "B-02 es solo lectura; escribir es otra decisión"
    assert decl["requiere_humano"] is False


def test_la_tool_esta_registrada_como_ejecutor():
    from core_desktop import plugin_registry
    plugin_registry.poblar_registro_completo()
    assert "consultar_agenda_del_dia" in plugin_registry.listar()


# --------------------------------- 2 y 3 · la frontera de datos (L6/L1)

def test_al_modelo_no_le_llega_ni_un_dato_del_paciente(monkeypatch):
    _falsa_agenda(monkeypatch, [_CITA_COMPLETA])

    salida = json.dumps(tools_consultorio.consultar_agenda_del_dia("2026-08-20"),
                        ensure_ascii=False)

    for pii in ("Ana Martínez Ruiz", "Ana", "3151234567", "ana@correo.com",
                "viene con su mamá"):
        assert pii not in salida, f"PII filtrada al modelo: {pii!r}"


def test_al_modelo_si_le_llega_lo_que_sirve_para_razonar(monkeypatch):
    _falsa_agenda(monkeypatch, [_CITA_COMPLETA])

    r = tools_consultorio.consultar_agenda_del_dia("2026-08-20")

    assert r["ok"] is True and r["total"] == 1
    cita = r["citas"][0]
    assert cita["hora"] == "09:00"
    assert cita["motivo"] == "control de ortodoncia"
    assert cita["estado"] == "confirmada"
    assert cita["ref"] == "cita_1", "una referencia estable para poder hablar de ella"


def test_un_campo_nuevo_con_pii_no_se_cuela_por_omision(monkeypatch):
    """La anonimización arma la respuesta campo por campo. Si mañana la cita
    gana un campo nuevo con datos del paciente, NO aparece solo."""
    _falsa_agenda(monkeypatch, [{**_CITA_COMPLETA,
                                 "paciente_documento": "CC 1144123456",
                                 "acudiente": "Marta Ruiz"}])

    salida = json.dumps(tools_consultorio.consultar_agenda_del_dia(), ensure_ascii=False)

    assert "1144123456" not in salida and "Marta Ruiz" not in salida


# ------------------------------- 4 y 5 · honestidad cuando no hay dato

def test_si_la_nube_falla_lo_dice_y_no_inventa_agenda(monkeypatch):
    class _Cliente:
        def __init__(self, *a, **k):
            pass

        def agenda_del_dia(self, fecha=None):
            raise DatosNoDisponibles("tu sesión expiró. Vuelve a iniciar sesión.", 401)

    import core_desktop.cliente_datos_med as cdm
    monkeypatch.setattr(cdm, "ClienteDatosMed", _Cliente)

    r = tools_consultorio.consultar_agenda_del_dia()

    assert r["ok"] is False
    assert "expiró" in r["motivo"]
    assert "citas" not in r, "sin dato no se devuelve una lista: se devuelve el motivo"


def test_dia_sin_citas_no_es_un_error(monkeypatch):
    _falsa_agenda(monkeypatch, [])
    r = tools_consultorio.consultar_agenda_del_dia("2026-08-21")
    assert r["ok"] is True and r["total"] == 0 and r["citas"] == []
    assert "no hay citas" in r["resumen"]


# ------------------------------------------- 6 · el prompt lo sabe usar

def test_el_prompt_de_recepcion_ensena_las_dos_reglas():
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    assert "consultar_agenda_del_dia" in P, "debe saber que la herramienta existe"
    assert "no inventas" in P.lower() or "no inventa" in P.lower()
    assert "pantalla" in P.lower(), (
        "tiene que saber a dónde mandar al usuario por el nombre, ya que él no lo ve"
    )


def test_el_prompt_conserva_la_clausula_de_a01():
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    assert "ANTI-INVENCION" in P, "B-02 no puede aflojar el candado que puso A-01"
