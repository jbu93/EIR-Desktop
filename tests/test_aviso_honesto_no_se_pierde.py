"""M-064 · Cuando la nube falla, el doctor lee la causa — no jerga interna.

## El síntoma real

El Soberano saludó al escritorio ("¿Hola air, cómo estás? ¿Qué puedes hacer?") y
debajo le apareció **"No se ejecutó ninguna herramienta."**. Parecía un error del
producto. Y lo confundió tanto que en el turno siguiente **el propio modelo se
disculpó** y se puso a explicar que "debería haber respondido que no se ejecutó
ninguna herramienta" — hablando de esa frase como si fuera suya.

## Las dos causas, encadenadas

1. `agente_loop.EjecucionResultado.resumen_para_narrar()` devuelve esa frase con
   traza vacía. Su docstring dice que es **lo que se le pasa al LLM para que
   redacte**: un texto escrito para la máquina, que terminaba en la pantalla.

2. Llegaba ahí porque `cable_local.resolver_texto_final` la usaba como salida de
   la rama "cliente cloud que no dejó texto". Y ese caso NO es raro: la nube
   devuelve 401 (sesión vencida), 402 (límite diario), 429 o falla la red, y
   `ClienteEirCloud` ya construía el aviso correcto — *"tu sesión expiró"*—
   que esta rama **descartaba**.

El doctor veía jerga técnica en lugar de "volvé a iniciar sesión", que era todo
lo que hacía falta.

## Lo que fija este archivo

El aviso honesto sobrevive hasta la pantalla, y no se recicla entre turnos.
Cubre la rama `hasattr` de `cable_local.py`, que hasta hoy **no tenía ningún
test**: el arnés de D097 solo cubría el camino feliz.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_aviso_honesto_no_se_pierde.py -q
"""
from __future__ import annotations

import sys
import urllib.error
from pathlib import Path

# §M-066 · Sin rutas absolutas de una máquina concreta: este archivo se sincroniza
# al repo público, y allá esas rutas no existen. Se derivan del propio archivo.
_RAIZ = Path(__file__).resolve().parents[2]
for _p in (_RAIZ, _RAIZ / "eir_desktop_v1"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pytest

from core_desktop import cable_local
from core_desktop.cliente_cloud import ClienteEirCloud


class _ResultadoSinTraza:
    """Lo que deja el loop cuando la nube no respondió: cero pasos."""
    pasos: list = []
    tope_alcanzado = False

    @staticmethod
    def resumen_para_narrar() -> str:
        # El texto REAL de core/agente_loop.py:69-73 — el que se veía en pantalla.
        return "No se ejecutó ninguna herramienta."


def _resolver(lc):
    return cable_local.resolver_texto_final(
        lc, _ResultadoSinTraza(), modelo="auto", sistema="s",
        historial=[], mensaje="hola",
    )


# ════════════════════════════════════ 1 · el aviso llega hasta la pantalla

@pytest.mark.parametrize("codigo,esperado", [
    (401, "sesión expiró"),
    (402, "límite diario"),
    (429, "demasiadas consultas"),
])
def test_el_fallo_de_nube_se_explica_no_se_disfraza(monkeypatch, codigo, esperado):
    """Los tres fallos que el doctor va a ver de verdad: sesión vencida, cuota
    agotada, y demasiadas consultas seguidas."""
    lc = ClienteEirCloud(rol="odontologo", token="tok")

    def _falla(*a, **k):
        raise urllib.error.HTTPError("u", codigo, "err", {}, None)
    monkeypatch.setattr(lc, "_post", _falla)

    lc._llamar_inference("hola", [], [])
    texto = _resolver(lc)
    assert esperado in texto, f"HTTP {codigo} no explicó la causa: {texto!r}"
    assert "No se ejecutó ninguna herramienta" not in texto, (
        "el aviso honesto se perdió y volvió la jerga interna"
    )


def test_sin_red_lo_dice_en_castellano(monkeypatch):
    lc = ClienteEirCloud(rol="odontologo", token="tok")

    def _falla(*a, **k):
        raise urllib.error.URLError("sin conexión")
    monkeypatch.setattr(lc, "_post", _falla)

    lc._llamar_inference("hola", [], [])
    texto = _resolver(lc)
    assert "nube no disponible" in texto
    assert "No se ejecutó ninguna herramienta" not in texto


def test_sin_sesion_dice_que_inicie_sesion(monkeypatch):
    """El caso más común de todos, y el más fácil de resolver para el doctor.

    ⚠️ `ClienteEirCloud.__init__` hace `token or sesion.token()`: pasarle `""` NO
    da un cliente sin sesión, sino uno con la sesión guardada de la máquina. La
    primera versión de este test llamó a producción de verdad y gastó un crédito
    real. Hay que anular la fuente del token, no el argumento."""
    from core_desktop import cliente_cloud
    monkeypatch.setattr(cliente_cloud.sesion, "token", lambda: "")
    lc = ClienteEirCloud(rol="odontologo", token="")
    assert not lc._token, "el cliente sigue teniendo sesión; el test tocaría la red"
    lc._llamar_inference("hola", [], [])
    assert "inicia sesión" in _resolver(lc)


def test_respuesta_vacia_de_la_nube_tambien_se_declara(monkeypatch):
    lc = ClienteEirCloud(rol="odontologo", token="tok")
    monkeypatch.setattr(lc, "_post", lambda *a, **k: {"final_text": ""})
    lc._llamar_inference("hola", [], [])
    assert "respuesta vacía" in _resolver(lc)


# ═══════════════════════════════════ 2 · el camino feliz no se tocó (D097)

def test_cuando_la_nube_responde_gana_su_texto(monkeypatch):
    """La regresión que más importa: D097 sigue en pie."""
    lc = ClienteEirCloud(rol="odontologo", token="tok")
    monkeypatch.setattr(lc, "_post", lambda *a, **k: {"final_text": "La pieza 46 presenta..."})
    lc._llamar_inference("caso", [], [])
    assert _resolver(lc) == "La pieza 46 presenta..."


# ══════════════════════════════════════ 3 · el estado no se recicla entre turnos

def test_un_turno_fallido_no_repite_la_respuesta_del_anterior(monkeypatch):
    """Si el cliente se reusa, el texto del turno 1 no puede presentarse como la
    respuesta del turno 2. Sería peor que un error: sería una respuesta creíble
    y equivocada."""
    lc = ClienteEirCloud(rol="odontologo", token="tok")
    monkeypatch.setattr(lc, "_post", lambda *a, **k: {"final_text": "respuesta del turno 1"})
    lc._llamar_inference("uno", [], [])
    assert _resolver(lc) == "respuesta del turno 1"

    def _falla(*a, **k):
        raise urllib.error.HTTPError("u", 401, "err", {}, None)
    monkeypatch.setattr(lc, "_post", _falla)
    lc._llamar_inference("dos", [], [])
    texto = _resolver(lc)
    assert "respuesta del turno 1" not in texto, (
        "el turno fallido reutilizó la respuesta del turno anterior"
    )
    assert "sesión expiró" in texto


def test_un_turno_ok_no_arrastra_el_aviso_del_fallido(monkeypatch):
    """La otra dirección: recuperada la sesión, el aviso viejo desaparece."""
    lc = ClienteEirCloud(rol="odontologo", token="tok")

    def _falla(*a, **k):
        raise urllib.error.HTTPError("u", 401, "err", {}, None)
    monkeypatch.setattr(lc, "_post", _falla)
    lc._llamar_inference("uno", [], [])
    assert "sesión expiró" in _resolver(lc)

    monkeypatch.setattr(lc, "_post", lambda *a, **k: {"final_text": "ya funciona"})
    lc._llamar_inference("dos", [], [])
    assert _resolver(lc) == "ya funciona"


# ═════════════════════════════ 4 · los clientes que NO son cloud, intactos

def test_un_cliente_sin_el_atributo_sigue_narrando_su_traza():
    """Mock, OpenCode y futuros BYOK no exponen `ultimo_texto_final`: su rama es
    otra y este cambio no la toca."""
    class _Otro:
        pass

    class _ConPasos(_ResultadoSinTraza):
        pasos = [object()]

    texto = cable_local.resolver_texto_final(
        _Otro(), _ConPasos(), modelo="auto", sistema="s",
        historial=[], mensaje="hola",
    )
    assert texto == "No se ejecutó ninguna herramienta."
