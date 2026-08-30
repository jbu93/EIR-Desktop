"""
eir_desktop_v1/core_desktop/recetas.py · A-09 — El almacen de instrucciones que el doctor ya repite

## Por que existe

`docs/10-alcance-automatizaciones.md` (A-09) diagnostico que la pestania
"Automatizaciones" era un cartel y encontro tres piezas para que deje de
serlo: guardar, disparar y ejecutar una receta. La de EJECUTAR ya existe:
`workflow_orchestrator.WorkflowDef` orquesta secuencias de herramientas y cada
paso pasa por `agent_hooks.run_pre_hooks` (fail-closed contra las zonas de
`data/autonomia_zonas.json`). La de DISPARAR queda deliberadamente afuera: no
hay planificador en el escritorio, y prometerlo seria inventar una funcion que
nadie escribio. Esta pieza es la que falta primero: GUARDAR.

Por eso una receta NO es un plan de pasos de herramientas — eso ya lo resuelve
el orquestador que existe. Una receta es mas chica y mas humana: **una
instruccion guardada + el rol que la ejecuta**. "Resume la ficha CAD de este
caso" para laboratorio, "prepara el post semanal" para marketing. El doctor la
escribe una vez y la dispara con un clic las veces que la repite — exactamente
lo que ya escribiria a mano, sin abrir un camino de ejecucion nuevo ni enviar
nada solo a un paciente (A-09 §4).

## Por que los roles vienen de otro lado

Los 6 roles del sistema no se redeclaran aca: se leen de `core.autonomia.ROLES`
(cargado desde `data/autonomia_zonas.json`, §M-083). Copiar esa lista en este
archivo seria la misma trampa que este repo ya pago dos veces (D118/D119): dos
copias del mismo hecho divergen apenas alguien cambia una sin acordarse de la
otra. Si mañana se agrega un rol, esta pieza lo hereda sin tocar una linea; si
se le pide guardar una receta para un rol que `ROLES` no conoce, es
`ValueError` — nunca se inventa un rol para complacer al llamador.

## Molde: `core/preferencias_doctor.py`

Mismo aislamiento por `user_id` (un doctor jamas ve ni borra las recetas de
otro), misma escritura atomica (`core.escritura_atomica`, temporal unico por
proceso/hilo/instante) y mismo saneo del nombre de archivo: se filtra a
`isalnum()` mas `-_`, lo que de paso mata el path traversal — un `user_id`
como `"../../etc/passwd"` pierde cada `.` y cada `/` y termina siendo un
nombre de archivo plano dentro de `data/recetas/`, nunca una ruta.

## Fail-closed en dos capas

1. **El interruptor.** `habilitado()` lee `EIR_RECETAS_ENABLED` en TIEMPO DE
   LLAMADA, nunca en el import: un modulo cacheado en la carga no se puede
   apagar sin reiniciar el proceso, y eso es justo lo que un kill-switch tiene
   que poder hacer. Nace en "0" (L10): el modo Automatizaciones no se enciende
   solo porque alguien importo este archivo. Lo vigila CEN-F6-01.
2. **El disco.** Si el JSON de un usuario esta corrupto o no existe, `listar`
   devuelve `[]` — nunca una excepcion, nunca datos inventados. "No encontre
   recetas" es un resultado valido; una `IsADirectoryError` filtrandose hasta
   el chat del doctor no lo es.

## Los limites

Un almacen sin techo es un disco lleno esperando (y antes de llegar al disco
lleno, un JSON tan grande que cada guardado se vuelve mas lento que el anterior
porque se reescribe entero). Los tres valores:

- `_MAX_RECETAS = 50` por usuario: un consultorio chico repite un puñado de
  instrucciones (CAD, el post semanal, el resumen de turno); 50 es mas de lo
  que alguien arma a mano antes de que el problema deje de ser "cuantas
  recetas guardo" y pase a ser otra cosa.
- `_MAX_NOMBRE = 80`: entra completo en una fila de lista sin truncarse ni
  desbordar la UI.
- `_MAX_INSTRUCCION = 4000`: alcanza para varios parrafos de instruccion en
  texto libre. Para contenido mas largo que eso ya existe el resto del
  sistema (notas, HC, archivos) — una receta dispara una instruccion, no la
  reemplaza.
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from core import escritura_atomica
from core.autonomia import ROLES

_BASE = Path(__file__).resolve().parent.parent.parent  # eir_desktop_v1/core_desktop -> raiz del repo
_DIR = _BASE / "data" / "recetas"
_LOCK = threading.Lock()

_MAX_RECETAS = 50
_MAX_NOMBRE = 80
_MAX_INSTRUCCION = 4000


def habilitado() -> bool:
    """L10: kill-switch leido en TIEMPO DE LLAMADA, nunca cacheado en el import.

    Apagado por defecto. Un despliegue por si solo no activa "recetas"; solo
    el Soberano la enciende con `EIR_RECETAS_ENABLED=1`. Lo vigila CEN-F6-01.
    """
    return os.getenv("EIR_RECETAS_ENABLED", "0").strip() == "1"


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _path(user_id: str) -> Path:
    _DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in (user_id or "anon") if ch.isalnum() or ch in "-_")
    return _DIR / f"{safe or 'anon'}.json"


def _leer_todas(user_id: str) -> list[dict]:
    """Recetas crudas del disco. Fail-CLOSED: sin archivo o ilegible -> vacio.

    A diferencia de `preferencias_doctor.leer` (que cae a defaults razonables),
    aca no hay un default honesto para "que recetas tenia guardadas" — devolver
    cualquier otra cosa seria inventar datos que el doctor nunca escribio.
    Vacio es el unico resultado que no miente.
    """
    p = _path(user_id)
    if not p.exists():
        return []
    try:
        datos = json.loads(p.read_text(encoding="utf-8-sig") or "[]")
    except Exception:                    # noqa: BLE001 — JSON roto: no se explota
        return []
    if not isinstance(datos, list):
        return []
    return [r for r in datos if isinstance(r, dict) and r.get("id")]


def _escribir_todas(user_id: str, recetas: list[dict]) -> None:
    escritura_atomica.escribir_texto(
        _path(user_id), json.dumps(recetas, ensure_ascii=False, indent=2)
    )


def listar(user_id: str, rol: str | None = None) -> list[dict]:
    """Todas las recetas del usuario, o solo las de `rol`. Mas nueva primero.

    Ordenar por `creada` desc es lo que un doctor espera al abrir la pestania:
    lo ultimo que guardo arriba, sin tener que buscarlo.
    """
    recetas = _leer_todas(user_id)
    if rol is not None:
        recetas = [r for r in recetas if r.get("rol") == rol]
    return sorted(recetas, key=lambda r: r.get("creada") or "", reverse=True)


def guardar(user_id: str, nombre: str, instruccion: str, rol: str) -> dict:
    """Crea una receta y la persiste. Devuelve la receta creada.

    Valida ANTES de tomar el lock y ANTES de tocar disco: un `ValueError` con
    mensaje util (que campo fallo y por que) es mas barato de corregir para
    quien llama que una excepcion generica despues de escribir a medias.
    """
    if not user_id:
        raise ValueError("no se puede guardar una receta sin user_id")
    nombre = (nombre or "").strip()
    instruccion = (instruccion or "").strip()
    if not nombre:
        raise ValueError("el nombre de la receta no puede estar vacio")
    if not instruccion:
        raise ValueError("la instruccion de la receta no puede estar vacia")
    if len(nombre) > _MAX_NOMBRE:
        raise ValueError(f"el nombre supera el maximo de {_MAX_NOMBRE} caracteres")
    if len(instruccion) > _MAX_INSTRUCCION:
        raise ValueError(
            f"la instruccion supera el maximo de {_MAX_INSTRUCCION} caracteres"
        )
    if rol not in ROLES:
        raise ValueError(
            f"rol desconocido: {rol!r} (validos: {', '.join(sorted(ROLES)) or 'ninguno cargado'})"
        )
    with _LOCK:
        actuales = _leer_todas(user_id)
        if len(actuales) >= _MAX_RECETAS:
            raise ValueError(
                f"limite de {_MAX_RECETAS} recetas por usuario alcanzado; "
                "borra alguna antes de guardar una nueva"
            )
        receta = {
            "id": uuid.uuid4().hex[:12],
            "nombre": nombre,
            "instruccion": instruccion,
            "rol": rol,
            "creada": _ahora(),
        }
        actuales.append(receta)
        _escribir_todas(user_id, actuales)
        return receta


def obtener(user_id: str, receta_id: str) -> dict | None:
    """Una receta puntual, o `None` si no existe (para ese usuario o en total).

    Ninguna busqueda cruza usuarios: una receta de otro doctor no es "no
    encontrada", pero desde afuera se ve identica — no hay diferencia
    observable entre "no existe" y "no es tuya".
    """
    if not receta_id:
        return None
    for r in _leer_todas(user_id):
        if r.get("id") == receta_id:
            return r
    return None


def borrar(user_id: str, receta_id: str) -> bool:
    """Borra una receta del usuario. `True` si existia y se borro."""
    if not receta_id:
        return False
    with _LOCK:
        actuales = _leer_todas(user_id)
        restantes = [r for r in actuales if r.get("id") != receta_id]
        if len(restantes) == len(actuales):
            return False
        _escribir_todas(user_id, restantes)
        return True
