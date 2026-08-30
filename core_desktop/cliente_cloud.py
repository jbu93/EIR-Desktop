"""cliente_cloud.py · Adapter a eirdr.com/api/v1/inference (M-052).

Convierte en real la Fase futura del contrato documentado en ``cliente_llm.py``:
el desktop habla contra el gateway cloud de EIR DR. (el cerebro vive en la nube,
el cliente nunca ve claves de Groq/NVIDIA/Google).

Mima la superficie ``chat.completions.create(**kw)`` que usa
``core/agente_loop._pedir_siguiente_herramienta`` — drop-in para el loop.

PRINCIPIOS:
  · L6 · PHI nunca sale en claro: el historial que arma el loop ya pasó por
         core/anonymizer en el runner; este adapter confía en esa frontera.
  · L2 · Fail-closed: 401 → "inicia sesión", 402 → límite, 503 → motor caído.
         Nunca inventa contenido del LLM.
  · L5 · Si no hay sesión, responde honesto; el desktop sigue funcionando
         en modo local con otros clientes.
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error

from core_desktop.cliente_llm import _MockResponse, _MockMessage  # reusa la forma
from core_desktop import sesion


def _nombres_del_servidor() -> frozenset:
    """Las herramientas que el SERVIDOR ya sabe ejecutar por su cuenta.

    §M-079 · `cable_local.construir_tools_schema()` le entrega al escritorio
    un esquema de 26: las 20 suyas + las 6 de la web, que hereda porque el
    monorepo le deja importar `core.shell_tools`. Declararle esas 6 al gateway
    como "locales" tenia una consecuencia que nadie busco: `agente_loop:449`
    comprueba las delegables ANTES que los ejecutores, asi que el servidor
    PARABA y le devolvia el turno al escritorio en vez de ejecutar la tool —
    teniendo a mano la red, el `evidence_seeker` y sus variables de entorno.

    El doctor lo pagaba dos veces: esas tools dependen de credenciales y de
    servicios que viven en el backend, NO en su PC —asi que alli se apagan
    solas—, y cada tool devuelta obliga a un segundo POST, que consume otra
    unidad del cupo diario.

    Fail-SAFE a proposito, y en esta direccion nada mas: si el import no esta
    (bundle recortado), devuelve vacio y el comportamiento queda como estaba.
    Al reves seria peor — un filtro que se rompe y borra la lista entera
    mataria tambien la delegacion de las 20 locales, que si es correcta.

    El servidor NO confia en esto: `_tools_delegables_validas` sigue cruzando
    cada nombre contra la matriz (L14). Este filtro no reemplaza esa guarda,
    le evita el viaje.
    """
    try:
        from core.shell_tools import TOOLS_EXEC
        return frozenset(TOOLS_EXEC)
    except Exception:      # noqa: BLE001 — sin el modulo, no se filtra nada
        return frozenset()


def _base_url() -> str:
    return os.getenv("EIR_CLOUD_URL", "https://eirdr.com").strip().rstrip("/") or "https://eirdr.com"


class ClienteEirCloud:
    """Adapter al gateway cloud EIR. Superficie chat.completions.create."""

    DEFAULT_TIMEOUT = 60.0

    def __init__(self, rol: str = "odontologo", token: str | None = None,
                 token_aprobacion: str | None = None,
                 herramienta_aprobada: str | None = None,
                 argumentos_aprobados: dict | None = None):
        self.rol = rol
        # §M-071 · La confirmación del doctor, en los dos sentidos.
        #
        # Las tools de memoria de paciente se ejecutan EN LA NUBE (el almacén
        # vive allá), así que es la nube la que pide el permiso. Este cliente
        # devolvía `traza_pasos`, `tool_call` y `final_text`, y tiraba
        # `aprobacion_pendiente`: la nube preguntaba y nadie oía la pregunta.
        # El escritorio ya tenía toda la UI para responderla
        # (`desktop_app.js:941`) — le faltaba llegar el mensaje.
        self._token_aprobacion = (token_aprobacion or "").strip() or None
        self._herramienta_aprobada = (herramienta_aprobada or "").strip() or None
        self._argumentos_aprobados = (argumentos_aprobados
                                      if isinstance(argumentos_aprobados, dict) else None)
        self.aprobacion_pendiente: dict | None = None
        self._token = (token or "").strip() or sesion.token()
        self.ultimo_texto_final: str | None = None
        # §M-064 · El aviso honesto que se le debe al doctor cuando la nube no
        # respondió (sesión vencida, límite diario, red caída). Antes se
        # construía, se devolvía… y `cable_local.resolver_texto_final` lo tiraba
        # a la basura para mostrar "No se ejecutó ninguna herramienta." — una
        # frase escrita para el LLM. El doctor veía jerga en vez de la causa.
        self.ultimo_aviso_honesto: str | None = None
        self.ultima_traza: list | None = None
        # §M-079 · A donde ir por lo que EIR no ejecuta desde aqui. Las calcula
        # el SERVIDOR (`routes_inference._enlaces_del_catalogo`): el catalogo
        # `core.capacidades_chat` no viaja en el bundle de PyInstaller, asi que
        # el escritorio no puede deducirlas solo — y duplicarlo seria una
        # segunda copia del catalogo que se desalinea (L14).
        self.ultimos_enlaces: list = []
        # §M-085 · Los archivos que una tool del SERVIDOR produjo en este
        # turno (una imagen de marketing, manana un PDF o un STL).
        #
        # Sin esto el escritorio los habria tirado igual que tiraba los
        # enlaces antes de M-079: el gateway los manda, este adapter se queda
        # solo con `final_text`, y el doctor ve "imagen generada" sin imagen.
        # Es la familia F13 —el puente que no trae de vuelta lo que le dan— y
        # es la tercera vez que aparece en este mismo archivo.
        self.ultimos_artefactos: list = []
        self.ultimo_credito: int | None = None
        self.chat = _ChatAdapter(self)

    def __repr__(self) -> str:
        return (f"ClienteEirCloud(rol={self.rol!r}, "
                f"sesion={'ok' if self._token else 'sin_sesion'}, base={_base_url()!r})")

    # ─── HTTP ──────────────────────────────────────────────
    def _post(self, url: str, payload: dict, headers: dict | None = None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        h = {"Content-Type": "application/json"}
        if headers:
            h.update(headers)
        req = urllib.request.Request(url, data=data, headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=self.DEFAULT_TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))

    def _respuesta_honesta(self, motivo: str) -> _MockResponse:
        """Fail-closed honesto (L2/L4): NO finge contenido del LLM.

        §M-064 · Además de devolverlo, lo GUARDA: es la única forma de que
        sobreviva hasta la pantalla. `cable_local.resolver_texto_final` lo lee
        antes de caer al resumen técnico de la traza.
        """
        texto = f"[EIR · cloud] {motivo}"
        self.ultimo_aviso_honesto = texto
        return _MockResponse({"content": texto, "tool_calls": None})

    def _llamar_inference(self, mensaje: str, historial: list,
                          tools_disponibles: list) -> _MockResponse:
        # §M-064 · Estado por TURNO, no por instancia. Si el cliente se reusa y
        # este turno falla, un texto (o un aviso) del turno anterior se
        # presentaría como si fuera la respuesta de ahora.
        self.ultimo_texto_final = None
        self.ultimo_aviso_honesto = None
        self.aprobacion_pendiente = None
        if not self._token:
            return self._respuesta_honesta(
                "inicia sesión (menú de sesión) para usar la inferencia cloud.")

        payload = {
            "rol": self.rol,
            "mensaje": mensaje,
            "historial": historial,
            "tools_locales_disponibles": tools_disponibles,
        }
        # El token viaja solo cuando existe: un `token_aprobacion: ""` en el
        # cuerpo no rompe nada hoy, pero invita a que alguien lo lea como
        # "aprobado" mañana. Lo que no hay, no se manda.
        # §M-071 · Se CONSUME. Un turno hace 2-3 POST (el loop del escritorio
        # llama al cliente varias veces) y el token es de un solo uso: si se
        # reenviara, el segundo POST volvería a sembrar la misma tool con el
        # nonce ya gastado, el servidor la negaría, y esa negación aparecería en
        # la traza junto a una `aprobacion_pendiente` nueva — el doctor viendo
        # que le vuelven a preguntar por algo que acaba de aprobar.
        # Lo cazó el /code-review.
        if self._token_aprobacion:
            payload["token_aprobacion"] = self._token_aprobacion
            if self._herramienta_aprobada:
                payload["primera_herramienta"] = self._herramienta_aprobada
                payload["primeros_argumentos"] = self._argumentos_aprobados or {}
            self._token_aprobacion = None
            self._herramienta_aprobada = None
            self._argumentos_aprobados = None
        try:
            resp = self._post(
                _base_url() + "/api/v1/inference", payload,
                headers={"Authorization": f"Bearer {self._token}"},
            )
        except urllib.error.HTTPError as exc:
            code = exc.code
            try:
                detalle = json.loads(exc.read().decode("utf-8"))
                msg = detalle.get("mensaje") or detalle.get("error") or str(exc)
            except Exception:
                msg = str(exc)
            if code == 401:
                return self._respuesta_honesta("tu sesión expiró. Vuelve a iniciar sesión.")
            if code == 402:
                return self._respuesta_honesta(f"límite diario alcanzado: {msg}")
            if code == 429:
                return self._respuesta_honesta("demasiadas consultas. Intenta en un momento.")
            return self._respuesta_honesta(f"la nube respondió HTTP {code}: {msg}")
        except urllib.error.URLError as exc:
            return self._respuesta_honesta(f"nube no disponible: {exc.reason} (modo local activo)")
        except Exception as exc:
            return self._respuesta_honesta(f"nube no disponible: {exc}")

        self.ultima_traza = resp.get("traza_pasos") or []
        # La URL absoluta se compone AQUI, no en el JS: `_base_url()` ya es la
        # unica fuente de EIR_CLOUD_URL. Escribir "https://eirdr.com" en el
        # front seria una segunda copia del dominio que se desalinea el dia
        # que alguien apunte el escritorio a otro entorno.
        self.ultimos_enlaces = [
            {"titulo": e.get("titulo") or e.get("ruta"),
             "url": _base_url() + e.get("ruta", "")}
            for e in (resp.get("enlaces") or [])
            if isinstance(e, dict) and str(e.get("ruta", "")).startswith("/")
        ]
        # La URL se compone AQUI por la misma razon que la de los enlaces:
        # `_base_url()` es la unica fuente del dominio. El JS solo pinta.
        self.ultimos_artefactos = [
            {"artifact_id": a.get("artifact_id"), "kind": a.get("kind"),
             "mime_type": a.get("mime_type"), "filename": a.get("filename"),
             "size_bytes": a.get("size_bytes"),
             "url": _base_url() + "/api/v1/artefacto/" + str(a.get("artifact_id"))}
            for a in (resp.get("artifacts") or [])
            if isinstance(a, dict) and a.get("artifact_id")
        ]
        self.ultimo_credito = resp.get("credito_restante_hoy")
        self.aprobacion_pendiente = resp.get("aprobacion_pendiente") or None
        tool_call = resp.get("tool_call")
        if tool_call and tool_call.get("name"):
            from core_desktop.cliente_llm import _MockToolCall
            try:
                args = json.loads(tool_call.get("arguments") or "{}")
            except Exception:
                args = {}
            return _MockResponse({
                "content": None,
                "tool_calls": [_MockToolCall(tool_call["name"], args)],
            })
        final_text = resp.get("final_text")
        if not final_text:
            return self._respuesta_honesta("la nube devolvió una respuesta vacía.")
        self.ultimo_texto_final = final_text
        return _MockResponse({"content": final_text, "tool_calls": None})


class _ChatAdapter:
    """Mima `cliente.chat`."""

    def __init__(self, padre: "ClienteEirCloud"):
        self.completions = _CompletionsAdapter(padre)


class _CompletionsAdapter:
    """Mima `cliente.chat.completions.create(**kw)` — drop-in para agente_loop."""

    def __init__(self, padre: "ClienteEirCloud"):
        self.padre = padre

    def create(self, *, model: str | None = None, messages: list | None = None,
               tools: list | None = None, **_):
        mensajes = list(messages or [])
        historial = mensajes[:-1] if mensajes else []
        ultimo = (mensajes[-1].get("content") or "") if mensajes else ""
        tools_disponibles = []
        # §M-079 · solo se declara lo que el servidor NO puede hacer solo.
        del_servidor = _nombres_del_servidor()
        for t in tools or []:
            nombre = (t.get("function") or {}).get("name") if isinstance(t, dict) else None
            if nombre and nombre not in del_servidor:
                tools_disponibles.append(nombre)
        return self.padre._llamar_inference(ultimo, historial, tools_disponibles)
