"""El .exe no se entera de los módulos que solo se importan dentro de funciones.

Historia real, escrita en el propio `build_desktop.spec:68-70`: *"antes NO
estaban declaradas y PyInstaller no las descubría (BUG 1, Fase E)"*. Pasó con
`terminal_tools`, `lsp_tools`, `fish_audio_tools`, `model_catalog` y
`opencode_server`.

La mecánica: PyInstaller sigue los `import` **estáticos** desde el punto de
entrada. Un `from core_desktop.x import y` escrito **dentro de una función** es
invisible para ese análisis. La carpeta `core_desktop/` viaja al bundle como
*data*, así que el `.py` está ahí — pero PyInstaller nunca analizó **sus**
dependencias, y si el módulo necesita una librería externa, esa librería no
viaja. El síntoma aparece en el equipo del doctor, no acá.

Este test no congela la lista del spec: verifica la **correspondencia** entre lo
que el código importa perezosamente y lo que el spec declara (D112). El día que
alguien agregue un módulo con ese patrón, cae acá y no en producción.

Se corre con: python -m pytest tests/test_spec_imports_perezosos.py -q
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PAQUETE = RAIZ / "core_desktop"


def _modulos_del_paquete() -> set[str]:
    return {p.stem for p in PAQUETE.glob("*.py") if p.stem != "__init__"}


def _clasificar_imports(archivo: Path, modulos: set[str]):
    """Devuelve (estáticos, perezosos) de core_desktop vistos en `archivo`."""
    try:
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return set(), set()

    dentro_de_funcion = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for hijo in ast.walk(nodo):
                dentro_de_funcion.add(id(hijo))

    estaticos, perezosos = set(), set()
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.Import, ast.ImportFrom)):
            continue
        candidatos: list[str] = []
        if isinstance(nodo, ast.ImportFrom):
            modulo = nodo.module or ""
            if modulo.endswith("core_desktop") or modulo == "":
                candidatos = [a.name for a in nodo.names]
            elif modulo.startswith("core_desktop."):
                candidatos = [modulo.split("core_desktop.", 1)[1].split(".")[0]]
        destino = perezosos if id(nodo) in dentro_de_funcion else estaticos
        destino.update(c for c in candidatos if c in modulos)
    return estaticos, perezosos


def _dependencias_externas(nombre: str) -> list[str]:
    """Librerías de fuera de la stdlib que el módulo necesita. Son las que
    PyInstaller no empaquetaría si nunca analiza este archivo."""
    modulos = _modulos_del_paquete()
    arbol = ast.parse((PAQUETE / f"{nombre}.py").read_text(encoding="utf-8"))
    fuera: set[str] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            fuera.update(a.name.split(".")[0] for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom) and not nodo.level:
            fuera.add((nodo.module or "").split(".")[0])
    return sorted(
        m for m in fuera
        if m and m not in sys.stdlib_module_names and m not in modulos
        and m not in {"core", "core_desktop", "__future__"}
    )


@pytest.fixture(scope="module")
def analisis():
    modulos = _modulos_del_paquete()
    estaticos, perezosos = set(), set()
    for archivo in list(RAIZ.glob("*.py")) + list(PAQUETE.glob("*.py")):
        e, p = _clasificar_imports(archivo, modulos)
        estaticos |= e
        perezosos |= p
    spec = (RAIZ / "build_desktop.spec").read_text(encoding="utf-8")
    declarados = set(re.findall(r'"core_desktop\.(\w+)"', spec))
    return {"solo_perezosos": perezosos - estaticos, "declarados": declarados}


def test_lo_perezoso_con_dependencia_externa_esta_declarado(analisis):
    """El caso peligroso de verdad: el módulo trae una librería de fuera y
    PyInstaller nunca la ve. `fish_audio_tools`/`opencode_server` (httpx) y
    `app_control` (pywinauto) son de esta familia."""
    culpables = {}
    for modulo in sorted(analisis["solo_perezosos"] - analisis["declarados"]):
        externas = _dependencias_externas(modulo)
        if externas:
            culpables[modulo] = externas
    assert not culpables, (
        "estos módulos solo se importan dentro de funciones, arrastran "
        f"librerías externas y NO están en hiddenimports: {culpables}. "
        "Se descubriría en el equipo del doctor, no acá. Declararlos en "
        "build_desktop.spec."
    )


def test_los_modulos_de_esta_tanda_siguen_declarados(analisis):
    """Anti-regresión concreta: guia (A-11), cliente_datos_med (B-01) y
    tools_consultorio (B-02) nacieron con import perezoso. Hoy solo usan
    stdlib, pero si alguien quita su declaración vuelve la ruleta."""
    for modulo in ("guia", "cliente_datos_med", "tools_consultorio"):
        assert modulo in analisis["declarados"], (
            f"core_desktop.{modulo} salió de hiddenimports en build_desktop.spec"
        )


def test_el_spec_declara_lo_que_existe(analisis):
    """Un nombre mal escrito en hiddenimports no falla el build: falla en
    silencio y deja de proteger. Esto lo caza."""
    modulos = _modulos_del_paquete()
    fantasmas = sorted(analisis["declarados"] - modulos)
    assert not fantasmas, (
        f"build_desktop.spec declara módulos que no existen: {fantasmas}"
    )
