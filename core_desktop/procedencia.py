# -*- coding: utf-8 -*-
"""De que codigo esta hecho ESTE binario. M-085.

EL PROBLEMA QUE CIERRA
======================

Hasta hoy, un `.exe` de EIR Desktop solo sabia decir `__version__ = "1.0.0"` —el
numero del repo privado, correcto y deliberado (`ESTADO.md`), pero que **no
identifica el codigo**. El resultado fue literal:

    "veo Desktop pero no se si contiene las modificaciones del repo privado"

El Soberano miraba su escritorio, no veia el trabajo de varias misiones, y no
habia forma de saber si el binario era viejo o si el cambio no habia funcionado.
Eran dos diagnosticos opuestos con la misma pantalla.

`__version__` NO SE MUEVE
=========================

Mover el numero para tapar el sintoma es exactamente el error que D137 corrigio.
Aqui se AGREGA la procedencia, que es otro dato:

    product_version   la version publicada (la del release, no la del repo)
    git_commit        el commit exacto del que salio este binario
    build_date        cuando se compilo
    sha256            la huella del archivo (se calcula FUERA: un binario no
                      puede contener su propio hash)

DOS ORIGENES, Y SE DECLARA CUAL
===============================

  · Empaquetado: lee `_build_info.py`, que el spec de PyInstaller genera en el
    momento de compilar. Es el dato REAL de ese binario.
  · Desde fuente: pregunta a git. Es lo que corre un desarrollador, y decirlo
    evita el otro fallo de D141 —el fuente ofreciendose a si mismo una
    "actualizacion" al release publicado, o sea, a DEGRADARSE.

Si ninguna de las dos funciona, se dice `desconocido`. Nunca se inventa un
commit: un identificador falso es peor que no tener ninguno, porque parece un
dato.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DESCONOCIDO = "desconocido"


def empaquetado() -> bool:
    """¿Corre dentro de un binario de PyInstaller?"""
    return bool(getattr(sys, "frozen", False))


def _de_build_info() -> dict:
    """Lo que el spec escribio al compilar. {} si no existe."""
    try:
        from core_desktop import _build_info          # type: ignore[attr-defined]
        return {
            "product_version": getattr(_build_info, "PRODUCT_VERSION", DESCONOCIDO),
            "git_commit": getattr(_build_info, "GIT_COMMIT", DESCONOCIDO),
            "build_date": getattr(_build_info, "BUILD_DATE", DESCONOCIDO),
        }
    except Exception:                    # noqa: BLE001 — sin el modulo, no hay dato
        return {}


# Lo que de verdad entra en el binario. `+sucio` se calcula SOLO sobre esto.
#
# La primera version miraba el arbol entero, y marcaba sucio por
# `MEMORIA_EIR.pdf` — un archivo que `AGENTS.md:310` deja fuera de los commits a
# proposito y que no toca el `.exe`. Un aviso que salta siempre deja de ser un
# aviso: se aprende a ignorarlo, y el dia que haya codigo sin commitear tampoco
# se va a mirar.
# `eir_desktop_v1` es la carpeta en el repo PRIVADO (anidado) y `core_desktop` la
# del PUBLICO (plano). Se nombran las dos: `git status -- <ruta>` ignora en
# silencio una ruta que no existe, asi que sobra la que no aplique — y poner solo
# una hacia que en el otro repo el chequeo mirara nada y dijera "limpio" siempre.
RUTAS_DEL_BINARIO = ("eir_desktop_v1", "core_desktop", "core", "data")


def _raiz_del_repo() -> Path:
    """La carpeta que tiene el `.git`, buscando hacia arriba.

    §M-085 · Esto era `parents[2]`, y solo acertaba en el repo PRIVADO, donde el
    escritorio vive anidado (`eir_desktop_v1/core_desktop/`). En el repo publico
    la estructura es PLANA —`core_desktop/` cuelga de la raiz—, asi que
    `parents[2]` apuntaba FUERA del repo: `git -C` corria en otro sitio y
    reportaba el arbol limpio siempre. Un chequeo de "sucio" que nunca dice
    sucio es peor que no tenerlo.

    Es la tercera vez que la misma suposicion de estructura muerde en esta
    mision. `agent_hooks` y `app_control` ya la resuelven asi; se hace igual.
    """
    aqui = Path(__file__).resolve().parent
    for _ in range(4):
        if (aqui / ".git").exists():
            return aqui
        aqui = aqui.parent
    return Path(__file__).resolve().parents[2]


def _de_git() -> dict:
    """El commit de ESTE checkout. Solo tiene sentido corriendo desde fuente."""
    try:
        raiz = _raiz_del_repo()
        sha = subprocess.run(
            ["git", "-C", str(raiz), "rev-parse", "--short=12", "HEAD"],
            capture_output=True, text=True, timeout=5, check=False)
        sucio = subprocess.run(
            ["git", "-C", str(raiz), "status", "--porcelain", "--",
             *RUTAS_DEL_BINARIO],
            capture_output=True, text=True, timeout=5, check=False)
        commit = (sha.stdout or "").strip()
        if not commit:
            return {}
        # `+sucio` importa: un binario compilado sobre cambios sin commitear no
        # es reproducible, y callarlo haria creer que si.
        if (sucio.stdout or "").strip():
            commit += "+sucio"
        return {"git_commit": commit, "build_date": DESCONOCIDO,
                "product_version": DESCONOCIDO}
    except Exception:                    # noqa: BLE001 — sin git, no hay dato
        return {}


def info() -> dict:
    """La procedencia de este binario o checkout. Nunca lanza."""
    from core_desktop import __version__ as version_repo

    datos = _de_build_info() if empaquetado() else _de_git()
    return {
        # El numero del repo privado. Se conserva y se nombra como lo que es,
        # para que nadie lo confunda con la version publicada.
        "version_repo": version_repo,
        "product_version": datos.get("product_version") or DESCONOCIDO,
        "git_commit": datos.get("git_commit") or DESCONOCIDO,
        "build_date": datos.get("build_date") or DESCONOCIDO,
        "origen": "binario" if empaquetado() else "codigo fuente",
    }


def linea() -> str:
    """Una linea para la barra de estado y para el `doctor`."""
    d = info()
    return (f"EIR Desktop · {d['origen']} · commit {d['git_commit']} · "
            f"repo {d['version_repo']}")
