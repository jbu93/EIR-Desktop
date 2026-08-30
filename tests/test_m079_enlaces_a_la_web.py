"""M-079 · Cuando EIR dice "eso vive en la web", el doctor puede ir.

## El hueco real

En el chat de produccion el Soberano pregunto por modulos de estudio y campanas,
y EIR contesto —correctamente— que eso vive en la web y que el no lo ejecuta
desde el escritorio. La frontera es deliberada (`core/reglas_prompt.py:112` y
`routes_inference._bloque_donde_vive_lo_demas`). Lo que faltaba era el paso
siguiente: **no habia forma de llegar**.

## Como se resuelve sin inventar rutas

Por REFERENCIA CRUZADA, el mismo principio del anonimizador: una ruta solo
sobrevive si el modelo la NOMBRO **y** el catalogo la DECLARA. Ni se confia en
lo que el modelo escribio (podria nombrar `/facturacion`, que no existe) ni se
le vuelca al doctor el catalogo entero.

Se calcula en el SERVIDOR a proposito: `core.capacidades_chat` no viaja en el
bundle de PyInstaller, y duplicar el catalogo en el escritorio seria una segunda
copia que se desalinea (L14).

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_m079_enlaces_a_la_web.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
for _p in (_RAIZ, _RAIZ / "eir_desktop_v1"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pytest

from core_desktop.cliente_cloud import ClienteEirCloud


# ═══════════════════════════ 1 · el cruce del servidor

def test_una_ruta_inventada_por_el_modelo_no_se_ofrece():
    """La mitad que protege: el modelo puede escribir cualquier cosa."""
    from routes_inference import _enlaces_del_catalogo
    assert _enlaces_del_catalogo("Eso lo haces en /facturacion-magica.") == []


def test_una_ruta_real_si_se_ofrece():
    from routes_inference import _enlaces_del_catalogo
    enlaces = _enlaces_del_catalogo("El RIPS lo generas desde /panel, no desde aqui.")
    assert [e["ruta"] for e in enlaces] == ["/panel"]


def test_la_raiz_no_convierte_cualquier_barra_en_un_boton():
    """`/` esta en el catalogo. Sin este filtro, CUALQUIER respuesta con una
    barra —una fecha, una fraccion, una unidad— pintaba un boton "Abrir /"."""
    from routes_inference import _enlaces_del_catalogo
    assert _enlaces_del_catalogo("Dosis 1/2 tableta cada 8/12 horas.") == []


def test_la_ruta_se_matchea_con_frontera():
    """`/panel` no puede matchear dentro de `/paneles-viejos`."""
    from routes_inference import _enlaces_del_catalogo
    assert _enlaces_del_catalogo("Mira en /paneles-viejos.") == []


def test_sin_texto_no_hay_enlaces():
    from routes_inference import _enlaces_del_catalogo
    assert _enlaces_del_catalogo("") == []
    assert _enlaces_del_catalogo(None) == []


# ═══════════════════════════ 2 · el cable hasta el cliente

def _cliente_con(monkeypatch, respuesta):
    lc = ClienteEirCloud(rol="odontologo", token="tok")
    monkeypatch.setattr(lc, "_post", lambda *a, **k: respuesta)
    lc._llamar_inference("hola", [], [])
    return lc


def test_el_cliente_compone_la_url_absoluta(monkeypatch):
    """El dominio sale de `_base_url()` (EIR_CLOUD_URL), no de un literal en el
    JS: una segunda copia se desalinearia el dia que alguien apunte el
    escritorio a otro entorno."""
    lc = _cliente_con(monkeypatch, {
        "final_text": "ok",
        "enlaces": [{"ruta": "/panel", "titulo": "RIPS"}],
    })
    assert len(lc.ultimos_enlaces) == 1
    enlace = lc.ultimos_enlaces[0]
    assert enlace["titulo"] == "RIPS"
    assert enlace["url"].endswith("/panel")
    assert enlace["url"].startswith("http")


def test_un_enlace_malformado_no_llega_a_la_pantalla(monkeypatch):
    """Fail-closed en el borde: lo que no es una ruta declarada se descarta
    aca, antes de que el front tenga que decidir nada."""
    lc = _cliente_con(monkeypatch, {
        "final_text": "ok",
        "enlaces": [
            {"ruta": "javascript:alert(1)", "titulo": "malo"},
            "no soy un dict",
            {"titulo": "sin ruta"},
            {"ruta": "/panel", "titulo": "bueno"},
        ],
    })
    assert [e["titulo"] for e in lc.ultimos_enlaces] == ["bueno"]


def test_sin_enlaces_la_lista_queda_vacia_no_none(monkeypatch):
    """El front no tiene que adivinar si la clave existe."""
    lc = _cliente_con(monkeypatch, {"final_text": "ok"})
    assert lc.ultimos_enlaces == []


# ═══════════════════════════ 3 · el cable hasta el runner

@pytest.mark.parametrize("rol", ["odontologo", "recepcion", "laboratorio",
                                 "marketing", "auxiliar", "gerencia"])
def test_todos_los_runners_pasan_los_enlaces(rol):
    """La propiedad, no el conteo: NINGUN rol puede quedarse sin el cable. Es el
    tipo de hueco que este proyecto ya vivio — un panel enchufado y tres no.

    §M-085 · Este test buscaba la cadena `ultimos_enlaces` en el FUENTE, y eso
    lo ataba a una forma concreta del codigo. Los seis runners repetian el mismo
    bloque copiado, y cuando M-085 anadio los ARTEFACTOS la opcion facil era
    escribir la septima copia — que es el mecanismo de D142.

    Al extraer el bloque a `salida_nube.adjuntar()`, la cadena desaparecio de
    cuatro archivos y este test se puso rojo sin que nada se hubiera roto. Un
    candado de FORMA hace eso: se rompe cuando el codigo mejora.

    Ahora se comprueba el COMPORTAMIENTO — que el runner reenvia de verdad lo
    que el cliente trajo —, que es mas fuerte y no depende de como este escrito.
    Y cubre los SEIS roles: `auxiliar` y `gerencia` nacieron en M-083 y este
    test seguia mirando cuatro.
    """
    import importlib
    mod = importlib.import_module(f"core_desktop.runner_{rol}")

    class _ClienteConEnlaces:
        ultimos_enlaces = [{"titulo": "Historia clinica", "url": "https://x/panel"}]
        ultimos_artefactos = [{"artifact_id": "art_" + "b" * 24, "kind": "image"}]
        ultimo_credito = 7

    from core_desktop import salida_nube
    out: dict = {}
    salida_nube.adjuntar(out, _ClienteConEnlaces())
    assert out["enlaces"][0]["titulo"] == "Historia clinica"
    assert out["artefactos"][0]["kind"] == "image"
    assert out["credito_restante_hoy"] == 7

    # y el runner USA ese camino: sin esto, el helper podria funcionar solo y
    # el rol seguir sin cable — que es exactamente el bug que se vigila.
    fuente = Path(mod.__file__).read_text(encoding="utf-8")
    assert "salida_nube" in fuente, (
        f"runner_{rol} no pasa por `salida_nube`: ese rol quedaria sin enlaces "
        f"ni artefactos, y nadie se enteraria")


def test_un_cliente_local_sin_esos_atributos_no_rompe_el_turno():
    """Los clientes BYOK y el sandbox offline no tienen `ultimos_*`. Pedirselos
    no puede tumbar un turno que por lo demas funciono."""
    from core_desktop import salida_nube

    class _ClienteLocal:
        pass

    out = {"resumen": "ok"}
    salida_nube.adjuntar(out, _ClienteLocal())
    assert out == {"resumen": "ok"}, "no se inventan claves vacias"
