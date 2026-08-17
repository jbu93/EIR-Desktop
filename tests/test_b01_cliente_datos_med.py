"""Caso de oro B-01 (lado escritorio) — el puente trae datos o dice por qué no.

La mitad servidora está en `tests/test_b01_puente_datos_bearer.py` (el guard
aprende Bearer con fail-closed). Esta es la mitad del cliente: el adapter que
usa la MISMA sesión que el cliente de inferencia y que, cuando falla, **dice
qué pasó** en vez de devolver una agenda vacía.

La distinción que sostiene todo:
    "no hay citas hoy"   → dato real, lista vacía
    "no pude preguntar"  → sesión caída, red, límite → motivo legible
Mezclarlas es exactamente cómo una pantalla empieza a mentir: el doctor vería
"sin pacientes" un día que sí tenía agenda.

Sin red: se simula la capa HTTP, no se llama a eirdr.com.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_b01_cliente_datos_med.py -q
"""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))

import pytest

from core_desktop.cliente_datos_med import ClienteDatosMed, DatosNoDisponibles


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _falso_urlopen(cuerpo: dict, capturado: dict | None = None):
    def _abrir(req, timeout=None):
        if capturado is not None:
            capturado["url"] = req.full_url
            capturado["auth"] = req.headers.get("Authorization")
        return _Respuesta(json.dumps(cuerpo).encode("utf-8"))
    return _abrir


def _error_http(codigo: int, cuerpo: dict | None = None):
    def _abrir(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, codigo, "err", {},
            io.BytesIO(json.dumps(cuerpo or {}).encode("utf-8")))
    return _abrir


# ----------------------------------------------- 1 · trae el dato real

def test_trae_la_agenda_con_el_token_de_la_sesion(monkeypatch):
    capturado: dict = {}
    monkeypatch.setattr("urllib.request.urlopen",
                        _falso_urlopen({"ok": True, "citas": [{"paciente_nombre": "Ana"}]},
                                       capturado))

    datos = ClienteDatosMed(token="tok-abc").agenda_del_dia("2026-08-20")

    assert datos["citas"][0]["paciente_nombre"] == "Ana"
    assert capturado["auth"] == "Bearer tok-abc", (
        "el puente debe reusar la sesión existente, no una credencial aparte"
    )
    assert "/api/med/agenda/dia" in capturado["url"] and "fecha=2026-08-20" in capturado["url"]


def test_dia_sin_citas_es_un_dato_no_un_error(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen",
                        _falso_urlopen({"ok": True, "citas": []}))
    datos = ClienteDatosMed(token="tok").agenda_del_dia("2026-08-20")
    assert datos["citas"] == [], "un día vacío se responde vacío, sin drama"


# --------------------------------- 2 · cuando falla, DICE por qué (L2/L4)

def test_sin_sesion_no_inventa_agenda(monkeypatch):
    monkeypatch.setattr("core_desktop.sesion.token", lambda: "")
    with pytest.raises(DatosNoDisponibles) as exc:
        ClienteDatosMed().agenda_del_dia()
    assert "inicia sesión" in exc.value.motivo


@pytest.mark.parametrize("codigo,pista", [
    (401, "expiró"),
    (403, "acceso"),
    (429, "demasiadas"),
    (500, "HTTP 500"),
])
def test_cada_fallo_trae_su_motivo_legible(monkeypatch, codigo, pista):
    monkeypatch.setattr("urllib.request.urlopen", _error_http(codigo))
    with pytest.raises(DatosNoDisponibles) as exc:
        ClienteDatosMed(token="tok").agenda_del_dia()
    assert pista.lower() in exc.value.motivo.lower()
    assert exc.value.codigo == codigo


def test_sin_red_lo_dice_y_no_devuelve_lista_vacia(monkeypatch):
    def _cae(req, timeout=None):
        raise urllib.error.URLError("conexión rechazada")
    monkeypatch.setattr("urllib.request.urlopen", _cae)

    with pytest.raises(DatosNoDisponibles) as exc:
        ClienteDatosMed(token="tok").agenda_del_dia()
    assert "conexión" in exc.value.motivo.lower() or "conexion" in exc.value.motivo.lower()


# ------------------------------- 3 · el endpoint local mantiene la distinción

@pytest.fixture
def cliente_flask():
    from app import _crear_app
    return _crear_app().test_client()


def test_endpoint_local_devuelve_datos(cliente_flask, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen",
                        _falso_urlopen({"ok": True, "citas": [{"paciente_nombre": "Ana"}]}))
    monkeypatch.setattr("core_desktop.sesion.token", lambda: "tok")

    r = cliente_flask.get("/api/datos/agenda/dia?fecha=2026-08-20")

    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    assert r.get_json()["citas"][0]["paciente_nombre"] == "Ana"


def test_endpoint_local_declara_el_fallo_en_vez_de_fingir(cliente_flask, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", _error_http(401))
    monkeypatch.setattr("core_desktop.sesion.token", lambda: "tok-vencido")

    r = cliente_flask.get("/api/datos/agenda/dia")
    cuerpo = r.get_json()

    assert cuerpo["ok"] is False, (
        "un fallo que responde ok=True con lista vacía le dice al doctor que "
        "no tiene pacientes hoy — que es justo lo contrario de la verdad"
    )
    assert cuerpo["motivo"] and cuerpo["codigo"] == 401
    assert "citas" not in cuerpo
