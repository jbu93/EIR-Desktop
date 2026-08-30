# -*- coding: utf-8 -*-
"""M-085 · Un binario tiene que poder decir de que codigo esta hecho.

EL PROBLEMA, EN PALABRAS DEL SOBERANO
=====================================

    "veo Desktop pero no se si contiene las modificaciones del repo privado"

Un `.exe` solo sabia decir `__version__ = "1.0.0"` —el numero del repo privado,
correcto y deliberado— que NO identifica el codigo. Ante un escritorio que no
mostraba el trabajo esperado habia dos diagnosticos opuestos y ninguna forma de
distinguirlos: binario viejo, o cambio que no funciono.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_m085_procedencia.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _raiz_del_repo() -> Path:
    """La carpeta que tiene el `.git`, buscando hacia arriba.

    §M-085 · Esto era `RAIZ.parent`, y solo funcionaba en el repo PRIVADO, donde
    el escritorio vive anidado (`eir_desktop_v1/`). En el repo publico la
    estructura es PLANA —`core_desktop/` cuelga de la raiz—, asi que `RAIZ.parent`
    apuntaba fuera del repo y el test fallaba alli.

    Es la misma clase de suposicion que `agent_hooks` y `app_control` ya resuelven
    buscando hacia arriba en vez de contar carpetas. Se hace igual.
    """
    aqui = RAIZ
    for _ in range(4):
        if (aqui / ".git").exists():
            return aqui
        aqui = aqui.parent
    return RAIZ.parent


REPO = _raiz_del_repo()

from core_desktop import procedencia                       # noqa: E402


def test_la_version_del_repo_no_se_mueve():
    """D137 · mover el numero para tapar un sintoma es el error, no el arreglo.
    La procedencia se AGREGA; `__version__` se queda donde esta."""
    from core_desktop import __version__
    assert __version__ == "1.0.0"
    assert procedencia.info()["version_repo"] == "1.0.0"


def test_desde_fuente_se_declara_como_tal():
    """Y no se hace pasar por un binario. Es la otra mitad de D141: el fuente
    ofreciendose a si mismo una 'actualizacion' al release publicado."""
    d = procedencia.info()
    assert d["origen"] == "codigo fuente"
    assert d["git_commit"] != procedencia.DESCONOCIDO, (
        "corriendo desde un checkout de git, el commit tiene que salir")


def test_las_cuatro_piezas_siempre_estan():
    """Un dato ausente se declara `desconocido`; nunca falta la clave, porque
    entonces quien lo lea tendria que adivinar si es que no se sabe o si es que
    la version del binario es vieja."""
    d = procedencia.info()
    for clave in ("version_repo", "product_version", "git_commit",
                  "build_date", "origen"):
        assert clave in d and d[clave], clave


def test_un_checkout_sucio_lo_dice():
    """Un binario compilado sobre cambios sin commitear NO es reproducible, y
    callarlo haria creer que si.

    Se mira SOLO lo que entra en el binario. La primera version miraba el
    arbol entero y marcaba sucio por `MEMORIA_EIR.pdf` —un archivo que
    `AGENTS.md:310` deja fuera de los commits y que no toca el .exe—, asi que
    el aviso salia SIEMPRE. Un aviso que salta siempre deja de ser un aviso: se
    aprende a ignorarlo, y el dia que haya codigo sin commitear tampoco se mira.
    """
    import subprocess
    sucio = subprocess.run(
        ["git", "status", "--porcelain", "--", *procedencia.RUTAS_DEL_BINARIO],
        capture_output=True, text=True, cwd=str(REPO),
        check=False).stdout.strip()
    commit = procedencia.info()["git_commit"]
    assert ("+sucio" in commit) == bool(sucio), (
        f"el codigo del binario {'tiene' if sucio else 'no tiene'} cambios "
        f"sueltos y el commit dice {commit!r}")


def test_un_cambio_fuera_del_binario_no_lo_marca_sucio():
    """El caso real que lo destapo: `MEMORIA_EIR.pdf` esta permanentemente
    modificado por politica, y hacia que TODO binario naciera marcado."""
    assert "eir_desktop_v1" in procedencia.RUTAS_DEL_BINARIO
    assert "core" in procedencia.RUTAS_DEL_BINARIO
    for fuera in ("MEMORIA_EIR.pdf", "DECISIONES", "docs"):
        assert fuera not in procedencia.RUTAS_DEL_BINARIO


def test_el_spec_mira_las_mismas_rutas_que_el_modulo():
    """Dos criterios distintos de "sucio" darian dos verdades sobre el mismo
    binario — el error que costo D118 y D119."""
    spec = (RAIZ / "build_desktop.spec").read_text(encoding="utf-8")
    for ruta in procedencia.RUTAS_DEL_BINARIO:
        assert f'"{ruta}"' in spec, f"el spec no vigila {ruta}"


def test_jamas_se_inventa_un_commit(monkeypatch):
    """Un identificador falso es peor que ninguno: parece un dato."""
    monkeypatch.setattr(procedencia, "_de_git", dict)
    monkeypatch.setattr(procedencia, "_de_build_info", dict)
    d = procedencia.info()
    assert d["git_commit"] == procedencia.DESCONOCIDO


def test_la_linea_de_estado_no_miente_sobre_el_origen():
    linea = procedencia.linea()
    assert "codigo fuente" in linea and "EIR Desktop" in linea


def test_el_spec_declara_la_procedencia_en_el_bundle():
    """La trampa de los imports perezosos de PyInstaller ya nos mordio: un
    modulo que no se declara no viaja, y el binario se queda sin poder decir de
    que esta hecho — que es todo el punto."""
    spec = (RAIZ / "build_desktop.spec").read_text(encoding="utf-8")
    # `_build_info` NO se declara a proposito: lo genera el propio spec, asi que
    # PyInstaller lo encuentra al analizar el import de `procedencia`. Declararlo
    # rompia el arnes del repo publico, donde no existe hasta que se compila.
    for modulo in ("core_desktop.procedencia",):
        assert f'"{modulo}"' in spec, f"{modulo} no viaja en el .exe"
    assert "_commit_exacto()" in spec, "el spec no captura el commit al compilar"


def test_el_archivo_generado_esta_fuera_de_git():
    """Versionarlo lo dejaria viejo, y un dato de procedencia obsoleto es peor
    que ninguno."""
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
    assert "_build_info.py" in ignore


# ─── M-086 · el bucle de actualizacion tiene que TERMINAR ─────────────────
#
# EL BUG QUE ESTOS TESTS REPRODUCEN
#
#   servidor        : disponible 1.2.0-beta
#   el .exe dice    : actual 1.0.0        <- siempre, haga lo que haga
#   descarga, verifica, reemplaza el binario
#   el .exe NUEVO   : actual 1.0.0        <- otra vez  ->  ofrece sin fin
#
# El Soberano lo vivio: "actualizo y sigue quedando en la v1.0.0; le presiono
# actualizar y vuelve a abrir la misma interfaz".
#
# Lo cazable NO era el string: `smoke_agente_local.py` ya comprobaba que
# `version_actual()` fuera un string no vacio, y "1.0.0" lo es siempre. El
# invariante es que **el bucle termine**.

class _BinarioFalso:
    """Simula un .exe empaquetado con una PRODUCT_VERSION horneada."""

    def __init__(self, monkeypatch, version):
        from core_desktop import actualizador, procedencia
        self.act = actualizador
        monkeypatch.setattr(procedencia, "empaquetado", lambda: True)
        monkeypatch.setattr(procedencia, "_de_build_info",
                            lambda: {"product_version": version,
                                     "git_commit": "abc123", "build_date": "hoy"})
        monkeypatch.setattr(actualizador, "corriendo_desde_fuente", lambda: False)
        actualizador._ULTIMO_ESTADO, actualizador._ULTIMO_TS = None, 0.0


def test_m086_el_binario_reporta_la_version_publicada_no_la_del_repo(monkeypatch):
    """Es el bug, no una parafrasis: antes devolvia `__version__` = 1.0.0."""
    from core_desktop import actualizador
    _BinarioFalso(monkeypatch, "1.2.1-beta")
    assert actualizador.version_actual() == "1.2.1-beta"
    assert actualizador.version_actual() != "1.0.0"


def test_m086_el_bucle_termina(monkeypatch):
    """EL INVARIANTE. Un binario que ya es la version publicada NO se ofrece
    actualizarse a si mismo. Sin esto, cada actualizacion pide otra."""
    from core_desktop import actualizador

    _BinarioFalso(monkeypatch, "1.2.1-beta")
    monkeypatch.setattr(actualizador, "_pedir_senal",
                        lambda: {"ok": True, "version_desktop": "1.2.1-beta",
                                 "url_windows": "https://x/y.exe", "sha256": "0" * 64},
                        raising=False)
    # La senal se pide por red; se simula respondiendo la MISMA version.
    import json as _json

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return _json.dumps({"ok": True, "version_desktop": "1.2.1-beta",
                                "url_windows": "https://x/y.exe",
                                "sha256": "0" * 64}).encode()

    monkeypatch.setattr(actualizador.urllib.request, "urlopen",
                        lambda *a, **k: _Resp())
    est = actualizador.estado(force=True)
    assert est["actual"] == "1.2.1-beta"
    assert est["disponible"] == "1.2.1-beta"
    assert est["hay_actualizacion"] is False, (
        "el binario se ofrece actualizarse a SI MISMO: ese es el bucle infinito")


def test_m086_un_build_sin_version_no_ofrece_nada(monkeypatch):
    """`sin_release` es lo que quedo horneado al compilar sin
    `EIR_DESKTOP_VERSION`. Con el, `version_actual()` caia a "1.0.0" —menor que
    cualquier release— y el bucle empezaba.

    Un binario que no sabe que version es tiene un defecto de BUILD. Ofrecerle
    al doctor una actualizacion eterna es peor que no ofrecerle ninguna: la
    segunda se nota y se arregla; la primera lo deja apretando un boton que
    nunca termina."""
    from core_desktop import actualizador
    _BinarioFalso(monkeypatch, actualizador.SIN_RELEASE)

    # Se ANOTA la llamada en vez de lanzar: `estado()` envuelve la red en un
    # `except Exception` —hace bien— y se tragaria el assert, dejando un
    # KeyError confuso en vez del motivo real.
    salio_a_la_red = []
    monkeypatch.setattr(actualizador.urllib.request, "urlopen",
                        lambda *a, **k: salio_a_la_red.append(1))

    est = actualizador.estado(force=True)
    assert not salio_a_la_red, (
        "pidio la senal pese a no saber que version es: sin cortar antes, "
        "compara contra 1.0.0 y arranca el bucle")
    assert est.get("motivo") == "build_sin_version", est
    assert est.get("hay_actualizacion") is False, est
    assert "version" in str(est.get("detalle", "")).lower()


@pytest.mark.parametrize("basura", ["", "desconocido", "sin_release", "beta"])
def test_m086_una_version_no_comparable_no_arranca_el_bucle(monkeypatch, basura):
    """`_claves()` de algo sin digitos da (0,0,0) — mas viejo que cualquier
    release. Una version que no se puede comparar no es una version."""
    from core_desktop import actualizador
    _BinarioFalso(monkeypatch, basura)
    assert actualizador.version_publicada() is None


def test_m086_desde_el_fuente_sigue_sin_ofrecer(monkeypatch):
    """D141 intacto: un checkout no es una instalacion vieja."""
    from core_desktop import actualizador
    actualizador._ULTIMO_ESTADO, actualizador._ULTIMO_TS = None, 0.0
    est = actualizador.estado(force=True)
    assert est["hay_actualizacion"] is False
    assert est["motivo"] == "corriendo_desde_fuente"
