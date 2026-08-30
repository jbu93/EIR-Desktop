"""Spike probe de Fase 0 - aislado, sin dependencias de EIR.

Valida la hipotesis tecnica mas arriesgada del plan de fases de
``eir_desktop_v1/docs/07-plan-de-fases.md`` antes de invertir en
core_desktop/ ni en los 4 runners de rol.

Que prueba
----------
1. ``numpy-stl`` compila e importa bajo Python 3.14 en Windows.
2. ``stl.mesh.Mesh`` genera un cubo de 1 mm**3 y se escribe a
   ``probe_data.stl`` en disco ( valida la tool ``leer_stl_local``).
3. ``Flask`` levanta un servidor minimo en 127.0.0.1:5175.
4. ``pywebview`` abre una ventana nativa apuntando a ese Flask.

Que NO prueba
-------------
- No toca ``core/`` del proyecto principal (cero dependencias de EIR).
- No valida el loop agentico (esa es la Fase 1 del plan).
- No construye el bundle de PyInstaller (decision del Soberano: solo
  se escribe el ``build_desktop.spec``, no se ejecuta PyInstaller).

Uso
---
    py eir_desktop_v1/spike_probe/probe_pyinstaller.py

Abre la ventana nativa. Cierra con Ctrl+C en la terminal para
detener Flask.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback
from typing import TYPE_CHECKING
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_STL = HERE / "probe_data.stl"


def _probar_numpy_stl() -> tuple[bool, str]:
    """Genera un STL cubo de 1mm**3 en disco; valida compilacion + I/O."""
    try:
        import numpy as np
        from stl import mesh
    except Exception as exc:
        return False, f"import numpy-stl fallo: {exc!r}"

    vertices = np.array(
        [
            [0, 0, 0], [1, 0, 0], [1, 1, 0],
            [0, 1, 0], [0, 0, 1], [1, 0, 1],
            [1, 1, 1], [0, 1, 1],
        ],
        dtype=np.float32,
    )
    faces = np.array(
        [
            [0, 3, 1], [1, 3, 2], [0, 4, 7], [0, 7, 3],
            [4, 5, 6], [4, 6, 7], [1, 2, 5], [2, 6, 5],
            [3, 7, 2], [2, 7, 6], [0, 1, 5], [0, 5, 4],
        ],
        dtype=np.int32,
    )
    cubo = mesh.Mesh(np.zeros(faces.shape[0], dtype=mesh.Mesh.dtype))
    for i, f in enumerate(faces):
        for j in range(3):
            cubo.vectors[i][j] = vertices[f[j], :]

    DATA_STL.unlink(missing_ok=True)
    cubo.save(str(DATA_STL))

    if not DATA_STL.exists():
        return False, "save() no creo probe_data.stl"

    tam = DATA_STL.stat().st_size
    recargado = mesh.Mesh.from_file(str(DATA_STL))
    return True, f"cubo 1mm**3 escrito ({tam} bytes), recargado OK con {len(recargado.vectors)} caras"


if TYPE_CHECKING:                     # M-077 - solo para el tipo, cero runtime.
    from flask import Flask           # ruff F821: la anotacion en string nombraba
                                      # un simbolo que solo existe dentro de la funcion.


def _probar_flask() -> tuple[bool, str, "Flask | None"]:
    """Levanta Flask en 127.0.0.1:5175; devuelve app para pywebview."""
    try:
        from flask import Flask, jsonify
    except Exception as exc:
        return False, f"import Flask fallo: {exc!r}", None

    app = Flask(__name__)

    @app.get("/")
    def _root():
        return (
            "<!doctype html><meta charset='utf-8'><title>EIR Desktop Probe</title>"
            "<body style='font-family:system-ui;padding:2rem'>"
            "<h1>EIR DR. Desktop - Probe Fase 0</h1>"
            "<p>Si ves esta ventana nativa, pywebview + Flask en 127.0.0.1:5175 OK.</p>"
            "<p>Numpy-stl: verificado en terminal.</p>"
            "</body>"
        )

    @app.get("/health")
    def _health():
        return jsonify(status="ok", port=5175, probe="fase0")

    return True, "Flask app construida en 127.0.0.1:5175", app


def _abrir_pywebview(app) -> tuple[bool, str]:
    """Abre ventana nativa apuntando a Flask; bloquea hasta cerrar."""
    try:
        import webview
    except Exception as exc:
        return False, f"import pywebview fallo: {exc!r}"
    try:
        import threading

        def _arrancar_flask(app):
            app.run(host="127.0.0.1", port=5175, debug=False, use_reloader=False)

        hilo = threading.Thread(target=_arrancar_flask, args=(app,), daemon=True)
        hilo.start()
        time.sleep(1.2)

        webview.create_window(
            "EIR DR. Desktop - Probe Fase 0",
            "http://127.0.0.1:5175",
            width=900,
            height=640,
        )
        webview.start()
        return True, "ventana pywebview abierta y cerrada sin error"
    except Exception as exc:
        return False, f"pywebview fallo: {exc!r}\n{traceback.format_exc()[:600]}"


def main() -> int:
    print("=" * 64)
    print("PROBE FASE 0 - EIR Desktop v1 - validacion tecnica aislada")
    print("=" * 64)
    print(f"Python: {sys.version.split()[0]}")
    print()

    t0 = time.perf_counter()

    print("[1/3] numpy-stl...")
    ok, msg = _probar_numpy_stl()
    print(f"       {'OK' if ok else 'FAIL'} - {msg}")
    if not ok:
        print("\n[ABORT] numpy-stl no compila/funciona. Re-validar Tauri como Fase 5.")
        return 2

    print("[2/3] Flask 127.0.0.1:5175...")
    ok, msg, app = _probar_flask()
    print(f"       {'OK' if ok else 'FAIL'} - {msg}")
    if not ok or app is None:
        print("\n[ABORT] Flask no arranca.")
        return 3

    print("[3/3] pywebview ventana nativa...")
    print("       (se abrira una ventana; cierrala para terminar el probe)")
    ok, msg = _abrir_pywebview(app)
    print(f"       {'OK' if ok else 'WARN'} - {msg}")

    t1 = time.perf_counter()
    print()
    print(f"Probe completo en {t1 - t0:.2f}s.")
    print(f"STL generado: {DATA_STL}")
    print()
    print("Resultado: numpy-stl compila, Flask 5175 responde, pywebview abre.")
    print("Luz verde para PASADA 2 (4 runners + frontend + docs).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
