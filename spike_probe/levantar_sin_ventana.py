"""Arranca SOLO el backend Flask del sandbox (sin abrir ventana pywebview).

Utilidad de inspeccion y de smoke manual: permite hacer curl a los
endpoints sin bloquear la terminal con la GUI de pywebview.

Uso
---
    set PYTHONPATH=C:\\PROYECTOS_DEV\\DEV_DR_EIR_V1;C:\\PROYECTOS_DEV\\DEV_DR_EIR_V1\\eir_desktop_v1
    py eir_desktop_v1/spike_probe/levantar_sin_ventana.py
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYS_ROOT = HERE.parent.parent          # C:\\...\\DEV_DR_EIR_V1
DESKTOP_ROOT = HERE.parent             # ...\\DEV_DR_EIR_V1\\eir_desktop_v1

for p in (str(SYS_ROOT), str(DESKTOP_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
log = logging.getLogger("eir_desktop")

from eir_desktop_v1.app import _crear_app, _loguear_autonomia  # noqa: E402

if __name__ == "__main__":
    log.info("levantando Flask 127.0.0.1:%d (sin ventana)", 5175)
    app = _crear_app()
    _loguear_autonomia(app)
    app.run(host="127.0.0.1", port=5175, debug=False, use_reloader=False)
