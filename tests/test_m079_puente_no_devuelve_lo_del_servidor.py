"""M-079 · El escritorio deja de declarar como suyas las herramientas de la web.

## El sintoma

`cable_local.construir_tools_schema()` le arma al modelo un esquema de **26**
herramientas: las **20** locales del escritorio + las **6** de la web, que hereda
porque el monorepo le deja importar `core.shell_tools`. Y `_ChatAdapter.create()`
copiaba **todos** esos nombres a `tools_locales_disponibles`.

## La consecuencia, que nadie busco

`core/agente_loop.py:449` comprueba las delegables **ANTES** que los ejecutores
(`:544`). Asi que cuando el modelo en la nube pedia `buscar_evidencia_cientifica`,
el servidor **paraba y le devolvia el turno al escritorio** en vez de ejecutarla
— teniendo a mano la red, el `evidence_seeker` y sus variables de entorno.

El escritorio la ejecutaba en el PC del doctor, donde esas variables no existen:

  * `pulso_ecosistema` queda ciega     — exige credenciales de un servicio de
                                         telemetria que vive en el backend.
  * `info_cad_protesis` se apaga sola  — exige EIR_CAD_ENABLED=1
                                         (`core/shell_tools.py`).

El `.exe` solo siembra EIR_DESKTOP_AUTOUPDATE y EIR_CLOUD_INFERENCE
(`eir_desktop_runtime_hook.py:15,24`). Ninguna de las otras.

Y se pagaba dos veces: cada POST a /api/v1/inference consume una unidad del cupo
diario (`routes_inference.py:594`), y una tool devuelta obliga a un segundo POST.
Hoy no se nota porque EIR_TIER_LIMITS_ENABLED esta apagado.

Medido antes y despues del arreglo: **19 delegables -> 13**, y las 6 que dejaron
de devolverse son exactamente las de la web.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_m079_puente_no_devuelve_lo_del_servidor.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
for _p in (_RAIZ, _RAIZ / "eir_desktop_v1"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from core_desktop import cable_local, cliente_cloud
from core_desktop.cliente_cloud import ClienteEirCloud


def _payload_que_sale(monkeypatch, tools):
    """Captura el cuerpo REAL del POST. No se prueba el helper suelto: se prueba
    lo que de verdad viaja por el cable."""
    capturado = {}
    lc = ClienteEirCloud(rol="odontologo", token="tok")

    def _falso_post(url, payload, headers=None):
        capturado.update(payload)
        return {"final_text": "ok", "traza_pasos": []}

    # token="tok" y `_post` anulado a proposito: un token vacio haria que
    # __init__ tomara la sesion real de la maquina y el test tocaria produccion
    # (ya paso una vez, ver test_aviso_honesto_no_se_pierde.py).
    monkeypatch.setattr(lc, "_post", _falso_post)
    lc.chat.completions.create(
        model="auto",
        messages=[{"role": "user", "content": "hola"}],
        tools=tools,
    )
    return capturado


# ═══════════════════════════ 1 · la propiedad: lo del servidor no se declara

def test_ninguna_tool_del_servidor_viaja_como_local(monkeypatch):
    """La propiedad, no el conteo: NINGUN nombre que el servidor sabe ejecutar
    por su cuenta puede aparecer en `tools_locales_disponibles`."""
    esquema = cable_local.construir_tools_schema()
    nombres = [(t.get("function") or {}).get("name") for t in esquema]
    del_servidor = cliente_cloud._nombres_del_servidor()
    assert del_servidor, "sin el set del servidor este test no prueba nada"

    payload = _payload_que_sale(monkeypatch, esquema)
    declaradas = set(payload["tools_locales_disponibles"])

    intrusas = declaradas & del_servidor
    assert not intrusas, (
        f"el escritorio le declaro al gateway como suyas {sorted(intrusas)}; "
        "el servidor se las va a devolver en vez de ejecutarlas"
    )
    # y el esquema SI las contenia: si no, el filtro no se estaria ejerciendo
    assert set(nombres) & del_servidor, (
        "el esquema ya no trae tools web — este test dejo de vigilar lo que cree"
    )


def test_las_locales_de_verdad_siguen_declarandose(monkeypatch):
    """La otra mitad, y la que importa para no romper nada: la delegacion de las
    herramientas que SOLO el escritorio puede hacer sigue viva."""
    payload = _payload_que_sale(monkeypatch, cable_local.construir_tools_schema())
    declaradas = set(payload["tools_locales_disponibles"])

    for local in ("leer_archivo", "listar_archivos", "buscar_texto"):
        assert local in declaradas, (
            f"{local} dejo de declararse: el filtro se llevo por delante la "
            "delegacion legitima"
        )


# ═══════════════════════════ 2 · el efecto medible del lado del SERVIDOR

def test_el_servidor_deja_de_recibir_las_web_como_delegables(monkeypatch):
    """La prueba de que el arreglo sirve para algo se hace donde duele: en el
    filtro real del servidor, no en el del cliente."""
    from routes_inference import _tools_delegables_validas

    esquema = cable_local.construir_tools_schema()
    todos = [(t.get("function") or {}).get("name") for t in esquema]
    payload = _payload_que_sale(monkeypatch, esquema)

    antes = _tools_delegables_validas([n for n in todos if n])
    ahora = _tools_delegables_validas(payload["tools_locales_disponibles"])

    assert ahora < antes, "el conjunto delegable no se redujo"
    assert (antes - ahora) == set(cliente_cloud._nombres_del_servidor()), (
        "lo que dejo de delegarse no coincide exactamente con las tools web"
    )
    assert ahora, "no puede quedar vacio: las locales de lectura siguen siendo delegables"


# ═══════════════════════════ 3 · mutacion, en las dos direcciones

def test_mutacion_sin_filtro_el_bug_vuelve(monkeypatch):
    """Si alguien quita el filtro, este arnes tiene que caerse. Se comprueba que
    la mutacion SE APLICO antes de creerle al resultado."""
    monkeypatch.setattr(cliente_cloud, "_nombres_del_servidor", frozenset)
    assert not cliente_cloud._nombres_del_servidor(), "la mutacion no se aplico"

    payload = _payload_que_sale(monkeypatch, cable_local.construir_tools_schema())
    declaradas = set(payload["tools_locales_disponibles"])

    from core.shell_tools import TOOLS_EXEC
    assert declaradas & set(TOOLS_EXEC), (
        "sin filtro las tools web deberian volver a declararse; si no vuelven, "
        "este test no esta midiendo el filtro sino otra cosa"
    )


def test_si_el_import_falla_no_se_borra_la_lista_entera(monkeypatch):
    """Fail-SAFE dirigido. En un bundle recortado `core.shell_tools` puede no
    estar. El filtro entonces no filtra —el comportamiento queda como estaba—,
    pero JAMAS deja al escritorio sin declarar sus propias herramientas: eso
    mataria tambien la delegacion legitima, que es la que le da las manos."""
    import builtins
    real = builtins.__import__

    def _sin_shell_tools(nombre, *a, **k):
        if nombre == "core.shell_tools":
            raise ImportError("bundle recortado")
        return real(nombre, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _sin_shell_tools)
    assert cliente_cloud._nombres_del_servidor() == frozenset(), (
        "la mutacion no se aplico: el import siguio funcionando"
    )
    monkeypatch.undo()

    payload = _payload_que_sale(monkeypatch, cable_local.construir_tools_schema())
    assert len(payload["tools_locales_disponibles"]) >= 20, (
        "con el import roto el escritorio se quedo sin declarar sus tools"
    )
