# -*- mode: python ; coding: utf-8 -*-
"""build_desktop.spec · Spec de PyInstaller para EIR Desktop v1.

Para construir:
    cd C:\\PROYECTOS_DEV\\DEV_DR_EIR_V1
    set PYTHONPATH=C:\\PROYECTOS_DEV\\DEV_DR_EIR_V1;C:\\PROYECTOS_DEV\\DEV_DR_EIR_V1\\eir_desktop_v1
    py -m PyInstaller eir_desktop_v1/build_desktop.spec --clean --noconfirm

Mitigacion del fail-closed silencioso (riesgo #2 del doc 08):
   - Empaqueta ``data/autonomia_zonas.json`` del proyecto principal DENTRO
     del bundle como recurso. Sin el, todas las tools quedan denegadas
     en runtime sin error visible.
"""

import os
from pathlib import Path

# Raiz del proyecto (donde se ejecuta pyinstaller)
PROYECTO_RAIZ = Path(os.getcwd())
DATA_ZONAS = PROYECTO_RAIZ / "data" / "autonomia_zonas.json"
ICON_PATH = PROYECTO_RAIZ / "static" / "img" / "eir_orb_oficial.ico"

# §M-085 · LA PROCEDENCIA DEL BINARIO, escrita en el momento de compilar.
#
# Hasta hoy un .exe solo sabia decir `__version__ = "1.0.0"` —el numero del
# repo privado, correcto y deliberado— que NO identifica el codigo. El Soberano
# lo dijo tal cual: "veo Desktop pero no se si contiene las modificaciones del
# repo privado". Eran dos diagnosticos opuestos con la misma pantalla: binario
# viejo, o cambio que no funciono.
#
# `__version__` NO se mueve (D137: mover el numero para tapar el sintoma es el
# error). Se AGREGA el commit y la fecha, que son otro dato.
#
# El SHA256 no va aqui: un binario no puede contener su propio hash. Se calcula
# despues del build y viaja en las variables de Railway.
import datetime as _dt
import subprocess as _sp


def _commit_exacto() -> str:
    """El commit del que sale ESTE binario, con marca si hay cambios sueltos.

    `+sucio` importa: un binario compilado sobre cambios sin commitear no es
    reproducible, y callarlo haria creer que si.
    """
    try:
        sha = _sp.run(["git", "rev-parse", "--short=12", "HEAD"],
                      capture_output=True, text=True, timeout=10,
                      check=False, cwd=str(PROYECTO_RAIZ)).stdout.strip()
        if not sha:
            return "desconocido"
        # SOLO lo que entra en el binario. Mirar el arbol entero marcaba sucio
        # por `MEMORIA_EIR.pdf`, que `AGENTS.md:310` deja fuera de los commits a
        # proposito y que no toca el .exe. Un aviso que salta siempre deja de
        # ser un aviso.
        sucio = _sp.run(["git", "status", "--porcelain", "--",
                         "eir_desktop_v1", "core_desktop", "core", "data"],
                        capture_output=True, text=True, timeout=10,
                        check=False, cwd=str(PROYECTO_RAIZ)).stdout.strip()
        return sha + ("+sucio" if sucio else "")
    except Exception:            # noqa: BLE001 — sin git no se inventa un commit
        return "desconocido"


_INFO = PROYECTO_RAIZ / "eir_desktop_v1" / "core_desktop" / "_build_info.py"
_VERSION_RELEASE = os.environ.get("EIR_DESKTOP_VERSION", "").strip() or "sin_release"
_INFO.write_text(
    "\n".join([
        "# -*- coding: utf-8 -*-",
        "# GENERADO POR build_desktop.spec AL COMPILAR. No editar a mano.",
        "# Existe para que un .exe pueda decir de que codigo esta hecho (M-085).",
        f'PRODUCT_VERSION = "{_VERSION_RELEASE}"',
        f'GIT_COMMIT = "{_commit_exacto()}"',
        f'BUILD_DATE = "{_dt.datetime.now().astimezone().isoformat(timespec="seconds")}"',
        "",
    ]),
    encoding="utf-8")
print("[spec] procedencia escrita:", _INFO.read_text(encoding="utf-8").splitlines()[-3:])


block_cipher = None

a = Analysis(
    [
        "app.py",
    ],
    pathex=[
        str(PROYECTO_RAIZ),
        str(PROYECTO_RAIZ / "core"),
    ],
    binaries=[],
    datas=[
        # (origen, destino_relativo_dentro_del_bundle) - all absolute paths from PROYECTO_RAIZ
        (str(PROYECTO_RAIZ / "eir_desktop_v1" / "templates"), "templates"),
        (str(PROYECTO_RAIZ / "eir_desktop_v1" / "static_desktop"), "static_desktop"),
        # Core desktop modules (runners, tools, cliente_llm)
        (str(PROYECTO_RAIZ / "eir_desktop_v1" / "core_desktop"), "core_desktop"),
        # Core modules from main project (read-only, never modified)
        (str(PROYECTO_RAIZ / "core" / "agente_loop.py"), "core/agente_loop.py"),
        (str(PROYECTO_RAIZ / "core" / "autonomia.py"), "core/autonomia.py"),
        (str(PROYECTO_RAIZ / "core" / "shell_tools.py"), "core/shell_tools.py"),
        (str(PROYECTO_RAIZ / "core" / "contexto_chat.py"), "core/contexto_chat.py"),
        (str(PROYECTO_RAIZ / "core" / "llm_providers.py"), "core/llm_providers.py"),
        (str(PROYECTO_RAIZ / "core" / "schemas.py"), "core/schemas.py"),
        (str(PROYECTO_RAIZ / "core" / "anonymizer.py"), "core/anonymizer.py"),
        (str(PROYECTO_RAIZ / "core" / "validator.py"), "core/validator.py"),
        # BUG 1 (Fase E, D-bundle-verdad): el harness (capa 1 esquema, capa 2
        # HITL/riesgo, cliente LSP) NUNCA viajaba en el bundle. terminal_tools
        # importa core.harness.layer1_schema.validator en su cabecera: sin
        # esto, el .exe moria con ModuleNotFoundError en el primer tool call.
        (str(PROYECTO_RAIZ / "core" / "harness"), "core/harness"),
        # Fail-closed silencioso mitigado: el JSON de autonomia VIAJA
        # en el bundle; el sandbox lo monta via PyInstaller.resource_path
        (str(DATA_ZONAS), "data"),
        # Skills clínicas (protocol.md por especialidad) que lee ver_protocolo
        (str(PROYECTO_RAIZ / "skills"), "skills"),
    ],
    hiddenimports=[
        # Importados dinamicamente por los runners
        "core_desktop.cliente_llm",
        "core_desktop.runner_odontologo",
        "core_desktop.runner_recepcion",
        "core_desktop.runner_laboratorio",
        "core_desktop.runner_marketing",
        "core_desktop.local_tools",
        # M-054/M-055: terminal tools (capa 1), LSP y utilidades nuevas del
        # desktop — antes NO estaban declaradas y PyInstaller no las
        # descubria (BUG 1, Fase E).
        "core_desktop.terminal_tools",
        "core_desktop.lsp_tools",
        "core_desktop.fish_audio_tools",
        "core_desktop.model_catalog",
        "core_desktop.opencode_server",
        # 2026-08-16 · misma familia que BUG 1. Todos se importan DENTRO de
        # funciones (import perezoso), asi que PyInstaller no los ve en el
        # analisis estatico; la carpeta core_desktop viaja como data, pero eso
        # no hace que analice SUS dependencias.
        #   app_control  -> arrastra pywinauto (externa): este era un hueco
        #                   real preexistente, no de esta tanda.
        #   guia, cliente_datos_med, tools_consultorio -> hoy solo usan
        #                   libreria estandar, asi que el riesgo es bajo; se
        #                   declaran igual para que el dia que alguno importe
        #                   algo externo no se descubra en produccion.
        # El candado que lo vigila: tests/test_spec_imports_perezosos.py
        "core_desktop.app_control",
        "core_desktop.guia",
        "core_desktop.cliente_datos_med",
        "core_desktop.tools_consultorio",
        # Importados lazy por agente_loop
        # §M-085 · la procedencia y su archivo generado. Sin declararlos, el
        # binario no puede decir de que codigo esta hecho — que es todo el
        # punto. La trampa de los imports perezosos de PyInstaller ya nos
        # mordio antes.
        "core_desktop.procedencia",
        # `core_desktop._build_info` NO se declara: lo GENERA este mismo spec
        # unas lineas mas arriba, asi que PyInstaller lo encuentra solo al
        # analizar el import de `procedencia.py`. Declararlo ademas rompia el
        # arnes del repo publico, que exige que todo modulo declarado exista en
        # el arbol — y alli no existe hasta que alguien compila.
        "core.agente_loop",
        "core.autonomia",
        "core.shell_tools",
        "core.contexto_chat",
        "core.llm_providers",
        "core.schemas",
        "core.anonymizer",
        "core.validator",
        # Harness (capa 1 esquema, capa 2 HITL/riesgo, cliente LSP) — BUG 1.
        "core.harness",
        "core.harness.layer1_schema.validator",
        "core.harness.layer1_schema.sanitizers",
        "core.harness.layer2_risk.hitl",
        "core.harness.layer2_risk.risk_engine",
        "core.harness.lsp.cliente_lsp",
        # La capa 1 valida esquemas de tool call con Pydantic v2.
        "pydantic",
        # Flask & pywebview
        "flask",
        "webview",
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
        # numpy-stl (pure python, no MSVC needed)
        "numpy",
        "stl",
        # stdlib modules that pyinstaller sometimes misses
        "json", "pathlib", "uuid", "hashlib", "base64", "mimetypes",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[
        str(PROYECTO_RAIZ / "eir_desktop_v1" / "core_desktop" / "eir_desktop_runtime_hook.py"),
    ],
    excludes=[
        # Excluimos dependencias cloud-only del proyecto principal para
        # mantener bundle liviano y BYOK-only para lo cloud:
        "pinecone",
        "google",
        "google.genai",
        "google.generativeai",
        "anthropic",
        "boto3",
        "redis",
        "psycopg2",
        "reportlab",
        "gunicorn",
        "mercadopago",
        # GUI frameworks we don't use
        "tkinter", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6",
        # Heavy stdlib
        "test", "unittest", "pydoc", "doctest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="EIR_DR_Desktop",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="x86_64",
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH) if ICON_PATH.exists() else None,
)
