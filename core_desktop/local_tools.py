"""local_tools.py · Tools locales 100% offline (Fase 2).

Cada tool local nueva del sandbox debe registrarse aditivamente en
``data/autonomia_zonas.json`` (zona=lectura) para no quedar denegada por
el fail-closed de ``core/autonomia.py``.

Fase 2 activa (2026-07-31): las 3 tools locales estan implementadas y
registradas en ``data/autonomia_zonas.json`` como zona=lectura.

Verificadas via exploracion del repo principal:
  - data/autonomia_zonas.json ya declara 6+3 tools zona=lectura:
      buscar_doctor, ver_protocolo, pulso_ecosistema,
      info_cad_protesis, buscar_evidencia_cientifica, buscar_normativa_salud,
      leer_stl_local, listar_archivos_paciente, leer_texto_local
  - ninguna requiere_humano=true
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np


# ═══════════════════════════════════════════════════════════════════════════
# §M-069 · Frontera de archivos del paciente
# ═══════════════════════════════════════════════════════════════════════════
# EL AGUJERO QUE CIERRA. Las tres tools de abajo hacian `Path(ruta)` con la ruta
# que pedia el LLM, sin mirar DONDE estaba. `leer_texto_local` validaba que el
# archivo existiera, que no fuera PDF y que pesara menos de 256 KB — nunca el
# lugar. Cualquier .txt de la maquina del doctor era legible: un `.env`, unas
# credenciales, lo que fuera. Y estan declaradas `efecto: lectura`, asi que
# corren SIN aprobacion humana.
#
# POR QUE NO SE USA `confinar_ruta` DEL SANDBOX DE CODIGO. Estas tools existen
# para leer "una carpeta senalada por el doctor" (su propio docstring). Los
# archivos del paciente no viven en `~/.eir_dr/sandbox`: viven donde el doctor
# decida, y a veces en otra unidad. Confinarlas ahi romperia la funcion.
#
# LA REGLA. Una lista de carpetas autorizadas, leida EN TIEMPO DE LLAMADA (L10,
# igual que `terminal_tools._raiz_sandbox`) para que cambiarla no exija
# reiniciar. Y ademas, dentro de una carpeta autorizada, se niegan los archivos
# y carpetas OCULTOS: ahi es donde viven `.env`, `.ssh`, `.aws` y `.claude`.

_ENV_CARPETAS = "EIR_CARPETAS_PACIENTE"


def _carpetas_autorizadas() -> list[Path]:
    """Carpetas donde el doctor guarda archivos de pacientes.

    `EIR_CARPETAS_PACIENTE` manda siempre (rutas separadas por os.pathsep). Sin
    ella se toma la primera carpeta de Documentos que exista — asi el doctor
    tipico no tiene que configurar nada y el flujo sigue funcionando igual.
    """
    crudo = os.environ.get(_ENV_CARPETAS, "").strip()
    if crudo:
        salida = []
        for parte in crudo.split(os.pathsep):
            parte = parte.strip()
            if not parte:
                continue
            try:
                salida.append(Path(parte).expanduser().resolve())
            except Exception:            # noqa: BLE001 — una ruta mala no tumba las demas
                continue
        return salida

    hogar = Path.home()
    for nombre in ("Documents", "Documentos",
                   "OneDrive/Documents", "OneDrive/Documentos"):
        cand = hogar / nombre
        if cand.is_dir():
            return [cand.resolve()]
    # §M-070 · Sin carpeta de Documentos NO se cae al $HOME entero. Esa
    # "degradacion amable" autorizaba la carpeta de usuario COMPLETA a una tool
    # que corre sin aprobacion humana: cualquier archivo no oculto del doctor
    # quedaba legible. Fail-closed, y el error dice exactamente que hacer.
    return []


def _raiz_que_contiene(destino: Path, raices: list) -> "Path | None":
    """La raiz autorizada bajo la que cae `destino`, o None."""
    for raiz in raices:
        try:
            destino.relative_to(raiz)
            return raiz
        except ValueError:
            continue
    return None


def _dentro_de_autorizadas(destino: Path) -> bool:
    for raiz in _carpetas_autorizadas():
        try:
            destino.relative_to(raiz)
            return True
        except ValueError:
            continue
    return False


def _tiene_parte_oculta(destino: Path) -> bool:
    """¿Algun tramo de la ruta empieza con punto? Ahi viven los secretos."""
    return any(parte.startswith(".") and parte not in (".", "..")
               for parte in destino.parts)


def confinar_a_carpetas_del_doctor(ruta: str) -> tuple[Path | None, dict | None]:
    """(ruta_resuelta, None) si se permite; (None, error) si no.

    Se resuelve ANTES de comparar: sin `resolve()`, un `..` en el medio burla
    cualquier comparacion de prefijos.
    """
    try:
        destino = Path(ruta).expanduser().resolve()
    except Exception:                    # noqa: BLE001 — ruta sintacticamente rota
        return None, {"ok": False, "motivo": "ruta_invalida", "ruta": ruta}

    raices = _carpetas_autorizadas()
    if not raices:
        return None, {"ok": False, "motivo": "sin_carpetas_autorizadas",
                      "detalle": f"no encontre tu carpeta de Documentos. Declara "
                                 f"{_ENV_CARPETAS} con la ruta donde guardas los "
                                 f"archivos de pacientes."}

    raiz = _raiz_que_contiene(destino, raices)
    if raiz is None:
        permitidas = ", ".join(str(x) for x in raices)
        return None, {"ok": False, "motivo": "fuera_de_carpetas_autorizadas",
                      "detalle": f"solo leo dentro de: {permitidas}. "
                                 f"Agrega otra en {_ENV_CARPETAS} si la necesitas."}

    # §M-070 · Lo oculto se mira SOLO en el tramo BAJO la raiz autorizada. La
    # primera version lo miraba en la ruta COMPLETA: si el doctor guardaba sus
    # pacientes en una ruta con un tramo con punto (p. ej. Users/x/.consultorio/
    # Pacientes), TODA lectura quedaba denegada — y el mensaje hablaba de
    # credenciales, que no era el caso. Lo que hay que proteger es lo oculto
    # DENTRO de su carpeta, no como se llame la carpeta.
    relativa = destino.relative_to(raiz)
    if _tiene_parte_oculta(relativa):
        return None, {"ok": False, "motivo": "ruta_oculta_denegada",
                      "detalle": "dentro de tu carpeta no leo archivos ni carpetas "
                                 "que empiecen con punto (ahi viven credenciales)"}
    return destino, None


def leer_stl_local(ruta: str) -> dict:
    """Lee metadatos de un STL local sin subirlo a la nube.

    Usa ``numpy-stl`` (validado en probe Fase 0). Devuelve vertices,
    bounding box, volumen y nombre del archivo. NO interpreta geometria
    clinica — solo mide la malla. L4: sin cifras inventadas.
    """
    p, error = confinar_a_carpetas_del_doctor(ruta)   # §M-069
    if error:
        return error
    if not p.is_file():
        return {"ok": False, "motivo": "archivo_no_existe", "ruta": ruta}
    if p.suffix.lower() != ".stl":
        return {"ok": False, "motivo": "no_es_stl", "ruta": ruta}

    try:
        from stl import mesh as stl_mesh
    except ImportError:
        return {
            "ok": False,
            "motivo": "numpy_stl_no_disponible",
            "detalle": "instala numpy-stl para activar leer_stl_local",
        }

    try:
        m = stl_mesh.Mesh.from_file(str(p))
    except Exception as exc:
        return {"ok": False, "motivo": "stl_ilegible", "detalle": str(exc)}

    vertices = np.vstack((m.v0, m.v1, m.v2))
    bbox_min = vertices.min(axis=0).tolist()
    bbox_max = vertices.max(axis=0).tolist()
    tamano_mm = [round(bbox_max[i] - bbox_min[i], 4) for i in range(3)]

    # get_mass_properties() -> (volume, center_of_gravity, inertia)
    volumen_escalar = float(m.get_mass_properties()[0])
    volumen = float(round(volumen_escalar, 6))
    n_caras = int(len(m.vectors))
    n_vertices = int(len(np.unique(vertices, axis=0)))

    return {
        "ok": True,
        "archivo": p.name,
        "ruta": str(p),
        "n_caras": n_caras,
        "n_vertices": n_vertices,
        "bounding_box_mm": {
            "min": [round(c, 4) for c in bbox_min],
            "max": [round(c, 4) for c in bbox_max],
            "tamano_mm": tamano_mm,
        },
        "volumen_mm3": volumen,
        "formato": "binario" if _es_binario(p) else "ascii",
    }


def _es_binario(p: Path) -> bool:
    with open(p, "rb") as f:
        head = f.read(80)
    return b"facet" not in head.lower()


def listar_archivos_paciente(carpeta: str) -> dict:
    """Lista archivos .stl/.dcm/.pdf de una carpeta senalada por el doctor.

    Sin subir nada a la nube. Recorre solo el nivel inmediato (sin subdir)
    para evitar fuga de estructura. L6: no lee contenido, solo nombres.
    """
    c, error = confinar_a_carpetas_del_doctor(carpeta)   # §M-069
    if error:
        return error
    if not c.is_dir():
        return {"ok": False, "motivo": "carpeta_no_existe", "carpeta": carpeta}

    extensiones = {".stl", ".dcm", ".pdf"}
    archivos = []
    for entrada in sorted(c.iterdir()):
        if entrada.is_file() and entrada.suffix.lower() in extensiones:
            try:
                tam = entrada.stat().st_size
            except OSError:
                continue
            archivos.append({
                "nombre": entrada.name,
                "extension": entrada.suffix.lower(),
                "tamano_bytes": tam,
            })

    return {
        "ok": True,
        "carpeta": str(c),
        "n_archivos": len(archivos),
        "archivos": archivos,
    }


def leer_texto_local(ruta: str) -> dict:
    """Lee un .txt simple para dar contexto adicional al agente.

    NO lee .pdf binario (requiere parser pesado y riesgo de PHI). Solo texto
    plano UTF-8/latin-1, con tope defensivo (256 KB) para no inyectar megabytes
    en el contexto del chat. L8: limite calibrado a la capacidad del contexto.
    """
    p, error = confinar_a_carpetas_del_doctor(ruta)   # §M-069
    if error:
        return error
    if not p.is_file():
        return {"ok": False, "motivo": "archivo_no_existe", "ruta": ruta}

    if p.suffix.lower() == ".pdf":
        return {
            "ok": False,
            "motivo": "pdf_no_soportado_texto_plano",
            "detalle": "leer_texto_local solo lee .txt; los PDF requieren parser aparte",
        }

    TOPE_BYTES = 256 * 1024
    try:
        tam = p.stat().st_size
    except OSError:
        return {"ok": False, "motivo": "no_accesible", "ruta": ruta}

    truncado = tam > TOPE_BYTES
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            if truncado:
                contenido = f.read(TOPE_BYTES)
            else:
                contenido = f.read()
    except OSError as exc:
        return {"ok": False, "motivo": "lectura_fallo", "detalle": str(exc)}

    return {
        "ok": True,
        "archivo": p.name,
        "ruta": str(p),
        "tamano_bytes": tam,
        "truncado": truncado,
        "tope_bytes": TOPE_BYTES,
        "contenido": contenido,
    }
