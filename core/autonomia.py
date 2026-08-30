"""
core/autonomia.py · §M-027 · Frontera de autonomía de EIR DR.
═══════════════════════════════════════════════════════════════════════════════
**El candado que va antes que el animal.**

La pregunta que ordena este módulo no es "¿cómo hacemos a EIR más autónomo?" sino
**"¿dónde SÍ conviene subir la autonomía y dónde no?"** — y esa frontera se CODIFICA,
no se documenta en un README que nadie lee.

  ZONA clínica        ⛔  autonomía total aquí no es avance: es ilegal. La firma es humana.
  ZONA investigación  ✅  sin PHI, sin efectos irreversibles, auditable contra fuente.
  ZONA administrativa 🟡  reversible, pero con efecto económico/legal → exige confirmación.
  ZONA producto       🟡  operar apps de escritorio del usuario (WhatsApp Business, etc.)
                       sin APIs oficiales (D074): lectura/reversible autónomas, lo
                       irreversible exige humano siempre (requiere_humano, dry-run).

Propiedades (deliberadas):
  · DETERMINISTA — sin LLM, sin red, sin estado. La misma pregunta da la misma respuesta.
  · FAIL-CLOSED  — lo que no está declarado, se niega. Añadir una herramienta al sistema
                   OBLIGA a declararla en data/autonomia_zonas.json.
  · DATA         — las zonas viven en JSON versionado (patrón norma-as-data, como
                   reglas_rvc.json y casos_oro.json). Cambiar política ≠ cambiar código.
  · AUDITADO     — cada denegación deja telemetría en core/guardas.py, sin PHI.

Consumidores previstos: M-028 (loop agéntico) y M-032 (equipo multi-agente de
investigación). Ninguno de los dos puede invocar una herramienta sin pasar por aquí.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _recurso(relativo: str) -> Path:
    """Resuelve un archivo empaquetado: en bundle PyInstaller usa sys._MEIPASS,
    en el repo la raiz del proyecto. Sin esto, el desktop empaquetado ve
    fail-closed (todo denegado) porque el JSON no aparece donde __file__ dice."""
    if getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS) / relativo
    return Path(__file__).resolve().parent.parent / relativo

# ─── vocabulario cerrado (si no está aquí, es inválido) ───
ZONAS = frozenset({"clinica", "investigacion", "administrativa", "producto",
                   "audio", "seguridad"})
EFECTOS = frozenset({"lectura", "escritura_reversible", "escritura_irreversible"})
MODOS = frozenset({"autonomo", "asistido", "firmado"})

GUARDA_ID = "autonomia.denegada"        # debe existir en guardas.CATALOGO (si no, no emite)

# ─── LA MATRIZ · (zona, efecto) -> ¿permitido SIN humano presente? ───
# Esta tabla ES la tesis del plan, en ejecutable. Leerla de arriba a abajo cuenta la
# doctrina completa de EIR DR. sobre autonomía.
_MATRIZ_AUTONOMO: dict[tuple[str, str], bool] = {
    # La historia clínica jamás se escribe sola. Ni una coma.
    ("clinica",        "lectura"):                True,
    ("clinica",        "escritura_reversible"):   False,
    ("clinica",        "escritura_irreversible"): False,
    # Investigación: la zona donde EIR sí puede trabajar solo (aquí vive la Etapa 3).
    ("investigacion",  "lectura"):                True,
    ("investigacion",  "escritura_reversible"):   True,
    ("investigacion",  "escritura_irreversible"): False,
    # Administrativo: reversible, pero mueve dinero y obligaciones legales → confirma.
    ("administrativa", "lectura"):                True,
    ("administrativa", "escritura_reversible"):   False,
    ("administrativa", "escritura_irreversible"): False,
    # Producto (D074): operar apps del escritorio del usuario vía UI automation.
    # Reversible autónoma (traer_al_frente); lo irreversible jamás sin humano
    # (además las dos irreversibles llevan requiere_humano=true, override que gana).
    ("producto", "lectura"):                      True,
    ("producto", "escritura_reversible"):         True,
    ("producto", "escritura_irreversible"):       False,
    # Audio (Fish Audio): TTS local, no toca PHI ni estado clínico, solo
    # reproduce sonido y guarda un MP3 en Downloads. Safe para autonomía total.
    ("audio", "lectura"):                         True,
    ("audio", "escritura_reversible"):            True,
    ("audio", "escritura_irreversible"):          False,
    # §M-070 · Seguridad: la zona MAS restringida de todas, y a proposito.
    # Un agente que puede restringir sesiones puede hacerle denegacion de
    # servicio a su propio doctor; uno que puede marcar anomalias puede ahogar
    # la senal con ruido. Ni siquiera la LECTURA es autonoma: estas tools las
    # llama el servidor cuando la politica lo indica, nunca el modelo.
    # Ademas `herramientas_para_agente()` las excluye por zona, asi que el
    # agente clinico no puede ni nombrarlas.
    ("seguridad", "lectura"):                     False,
    ("seguridad", "escritura_reversible"):        False,
    ("seguridad", "escritura_irreversible"):      False,
}

_RUTA_DATA = _recurso("data/autonomia_zonas.json")


def _cargar_registro() -> dict[str, dict]:
    """Carga las declaraciones desde el JSON versionado. Si el archivo falta o está
    corrupto devuelve {} — y entonces TODO queda negado (fail-closed hasta el final:
    preferimos un EIR que no actúe solo a un EIR que actúe solo sin frontera)."""
    try:
        datos = json.loads(_RUTA_DATA.read_text(encoding="utf-8-sig"))
        return dict(datos.get("herramientas") or {})
    except Exception:                    # noqa: BLE001 — sin frontera legible, no hay permiso
        return {}


def _cargar_roles() -> dict[str, dict]:
    """Carga la frontera de ROL desde el MISMO JSON versionado. §M-083.

    Si falta o esta corrupto devuelve {} — y entonces cualquier rol declarado
    queda negado, igual que una herramienta sin declaracion. Fail-closed hasta
    el final: preferimos una recepcionista que no pueda actuar a una que pueda
    todo porque el archivo no se pudo leer.
    """
    try:
        datos = json.loads(_RUTA_DATA.read_text(encoding="utf-8-sig"))
        return dict(datos.get("roles") or {})
    except Exception:                # noqa: BLE001 — sin frontera legible, no hay permiso
        return {}


REGISTRO: dict[str, dict] = _cargar_registro()
ROLES: dict[str, dict] = _cargar_roles()


def _telemetria(tool: str, motivo: str) -> None:
    """Deja rastro de la denegación. Nunca lanza: si la telemetría falla, la frontera
    ya hizo su trabajo (negar) — que es lo que importa."""
    try:
        from core import guardas
        guardas.registrar(GUARDA_ID, herramienta=str(tool)[:40], motivo=motivo)
    except Exception:                    # noqa: BLE001
        pass


def zonas_del_rol(rol: str | None) -> frozenset[str]:
    """Las zonas que ese rol alcanza. `None` = todas (retrocompatible). §M-083."""
    if rol is None:
        return frozenset(ZONAS)
    decl = ROLES.get(rol)
    if not decl:
        return frozenset()            # rol desconocido: no alcanza nada
    return frozenset(decl.get("zonas") or ())


def tool_visible_para(tool: str, rol: str | None) -> bool:
    """¿Este rol siquiera puede VER esta herramienta? §M-083.

    Se separa de `puede_ejecutar` a proposito, y no es un duplicado: aquella
    responde "¿puede hacerlo AHORA, en este modo y esta sesion?"; esta responde
    "¿existe para el?". La usa el escritorio para recortar el `tools_schema`
    ANTES de dárselo al modelo.

    Que el LLM no vea la herramienta es mejor que negársela después: no puede
    pedir lo que no sabe que existe, y cada negación que no ocurre es un turno
    de conversacion que no se gasta explicandole al doctor por que su
    recepcionista recibio un "no".

    Fail-closed: sin declaracion de tool o de rol, no es visible.
    """
    decl = REGISTRO.get(tool)
    if not decl:
        return False
    if rol is None:
        return True                   # sin rol declarado, todo como antes
    return decl.get("zona") in zonas_del_rol(rol)


def puede_ejecutar(tool: str, modo: str = "autonomo",
                   sesion: dict | None = None,
                   rol: str | None = None) -> tuple[bool, str]:
    """¿Puede ejecutarse `tool` en este `modo`, en esta `sesion`?

    Devuelve (permitido, motivo). El motivo es un código estable —apto para tests,
    telemetría y mensajes— nunca una frase generada.

    modo:
      · "autonomo" — el agente actúa solo (loop M-028, equipo M-032). Rige la matriz.
      · "asistido" — hay un humano presente confirmando la acción.
      · "firmado"  — el humano ya autenticó explícitamente (contraseña / firma).

    §M-070 · `sesion` (opcional, retrocompatible: sin él la decisión es
    EXACTAMENTE la de antes). Es lo que el encargo llamaba "Guardian Agent" —
    pero no como una segunda autoridad, sino como dos datos más que mira LA
    MISMA. Dos códigos decidiendo lo mismo es el error que costaron D118 y D119.

        {"restringida": bool,
         "preferencias": {"confirmar_siempre_clinica": bool}}

    Nada de esto lleva PHI: es estado de sesión y preferencias del doctor.

    §M-083 · `rol` (opcional, retrocompatible: `None` decide EXACTAMENTE como
    antes). Es QUIEN pregunta, no QUE pregunta.

    Hasta M-083 el rol del consultorio solo cambiaba el prompt del sistema: los
    cuatro runners del escritorio entregaban el MISMO `construir_ejecutores()`,
    ninguno filtraba, y esta funcion nunca lo miraba. "La recepcionista no ve
    evoluciones clinicas" era una sugerencia escrita en un prompt — y un prompt
    no es un candado.

    Va ANTES de los atajos de `firmado` y `asistido`, y es deliberado por la
    misma razon que `restringida`: el rol es IDENTIDAD, no confianza. Que la
    recepcionista firme con su contraseña prueba que es ella — no la convierte
    en odontóloga.
    """
    if modo not in MODOS:
        _telemetria(tool, "modo_invalido")
        return False, "modo_invalido"

    decl = REGISTRO.get(tool)
    if not decl:
        _telemetria(tool, "no_declarada")
        return False, "no_declarada"      # ← fail-closed: el corazón de este módulo

    zona, efecto = decl.get("zona"), decl.get("efecto")
    if zona not in ZONAS or efecto not in EFECTOS:
        _telemetria(tool, "declaracion_invalida")
        return False, "declaracion_invalida"

    ses = sesion or {}

    # ─── §M-083 · frontera de ROL ────────────────────────────────────────────
    # Antes que los modos, incluido "firmado": ver el docstring. La zona de la
    # herramienta tiene que estar entre las del rol, y punto.
    if rol is not None:
        decl_rol = ROLES.get(rol)
        if not decl_rol:
            _telemetria(tool, "rol_no_declarado")
            return False, "rol_no_declarado"   # ← fail-closed, igual que la tool
        if zona not in set(decl_rol.get("zonas") or ()):
            _telemetria(tool, "zona_fuera_del_rol")
            return False, "zona_fuera_del_rol"
        # Un rol de solo lectura mira y no toca. Es lo que separa a quien audita
        # el consultorio de quien lo opera.
        if decl_rol.get("solo_lectura") and efecto != "lectura":
            _telemetria(tool, "rol_solo_lectura")
            return False, "rol_solo_lectura"

    # ─── §M-070 · sesión restringida ─────────────────────────────────────────
    # Va ANTES de los modos, incluido "firmado", y es deliberado: si el Incident
    # Agent restringió la sesión por sospecha de abuso, dejar que ESA MISMA
    # sesión firme su salida anula la restricción. Levantarla es un acto aparte,
    # no un efecto lateral de aprobar una herramienta.
    # Lo único que sobrevive es la LECTURA: el doctor no queda encerrado sin
    # poder consultar nada mientras se aclara lo que pasó.
    if ses.get("restringida") and efecto != "lectura":
        _telemetria(tool, "sesion_restringida")
        return False, "sesion_restringida"

    # ─── modo firmado: el humano ya puso su firma; solo restan zonas válidas ───
    if modo == "firmado":
        return True, "permitido_firmado"

    # ─── modo asistido: hay humano. Lo irreversible en clínica aún exige firma ───
    if modo == "asistido":
        if zona == "clinica" and efecto == "escritura_irreversible":
            _telemetria(tool, "requiere_firma_explicita")
            return False, "requiere_firma_explicita"
        return True, "permitido_asistido"

    # ─── modo autónomo: sin humano. Aquí manda la matriz ───
    if decl.get("requiere_humano") is True:
        _telemetria(tool, "requiere_humano")
        return False, "requiere_humano"   # override explícito: gana sobre la matriz

    if not _MATRIZ_AUTONOMO.get((zona, efecto), False):   # .get con default False = fail-closed
        motivo = f"zona_{zona}_bloquea_{efecto}"
        _telemetria(tool, motivo)
        return False, motivo

    # §M-070 · preferencia del doctor: "preguntame SIEMPRE antes de algo clínico".
    # Solo aplica en autónomo — en asistido/firmado el humano ya está presente,
    # que es justo lo que la preferencia pide. Negar acá no mata la acción: el
    # loop la convierte en una solicitud HITL (`_solicitar_aprobacion`).
    #
    # §M-071 · Va DESPUÉS de la matriz, y el orden es la corrección de un fallo
    # que este mismo trabajo introdujo. Estaba antes, y como M-071 hizo que un
    # token humano pudiera levantar `preferencia_del_doctor`, quedaba así:
    #
    #   · doctor SIN la preferencia → `zona_clinica_bloquea_*`, negación dura
    #   · doctor CON la preferencia → `preferencia_del_doctor`, levantable
    #
    # Es decir: pedir "preguntame siempre" volvía al sistema MENOS estricto. Una
    # preferencia de cautela no puede abrir una puerta que la matriz cierra.
    #
    # Acá abajo el significado es el único que tiene sentido: **convierte un SÍ
    # de la matriz en un "preguntame"**, nunca un NO en un "quizás". Por eso sí
    # es correcto que un token humano la levante — el humano es justo lo que la
    # preferencia pedía.
    if zona == "clinica" and (ses.get("preferencias") or {}).get("confirmar_siempre_clinica"):
        _telemetria(tool, "preferencia_del_doctor")
        return False, "preferencia_del_doctor"

    return True, "permitido_autonomo"


# §M-070 · Zonas que JAMAS se le ofrecen a un agente clinico, ni para nombrarlas.
# Sin esto, la unica defensa seria que la matriz niegue la ejecucion — pero el
# modelo veria la tool, la intentaria, y cada intento seria una denegacion mas en
# el log. Peor: sabria que existe. Se excluyen antes, por zona.
ZONAS_INTERNAS = frozenset({"seguridad"})


def herramientas_para_agente() -> list[str]:
    """Las que un agente clinico puede siquiera VER en su turno.

    Fail-closed por partida doble: se excluye la zona interna Y se exige que la
    matriz permita la ejecucion autonoma.
    """
    return sorted(
        t for t, d in REGISTRO.items()
        if d.get("zona") not in ZONAS_INTERNAS and puede_ejecutar(t, modo="autonomo")[0]
    )


def herramientas_autonomas() -> list[str]:
    """Las que un agente PUEDE invocar solo. Útil para armar la whitelist del loop
    de M-028 sin que el modelo elija: se le ofrece únicamente lo permitido."""
    return sorted(t for t in REGISTRO if puede_ejecutar(t, modo="autonomo")[0])


def explicar(tool: str) -> dict:
    """Ficha legible de una herramienta — para el panel de transparencia y para
    que un auditor humano entienda la decisión sin leer código."""
    decl = REGISTRO.get(tool)
    if not decl:
        return {"herramienta": tool, "declarada": False,
                "veredicto": "negada (no declarada · fail-closed)"}
    resultados = {m: puede_ejecutar(tool, modo=m) for m in ("autonomo", "asistido", "firmado")}
    return {
        "herramienta": tool,
        "declarada": True,
        "zona": decl.get("zona"),
        "efecto": decl.get("efecto"),
        "requiere_humano": bool(decl.get("requiere_humano")),
        "descripcion": decl.get("descripcion", ""),
        "modos": {m: {"permitido": r[0], "motivo": r[1]} for m, r in resultados.items()},
    }


def resumen() -> dict:
    """Estado de la frontera — para el panel de guardas del producto."""
    por_zona: dict[str, int] = {}
    for d in REGISTRO.values():
        z = d.get("zona", "?")
        por_zona[z] = por_zona.get(z, 0) + 1
    return {
        "declaradas": len(REGISTRO),
        "por_zona": por_zona,
        "autonomas": herramientas_autonomas(),
        "ley": "fail-closed · lo no declarado se niega",
    }


def _recargar() -> None:
    """Solo para tests: relee el JSON de disco."""
    global REGISTRO
    REGISTRO = _cargar_registro()
