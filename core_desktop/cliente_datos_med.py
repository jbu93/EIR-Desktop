"""cliente_datos_med.py · El puente de datos del escritorio (B-01).

`cliente_cloud.py` habla con el **gateway de inferencia** (el cerebro).
Este habla con los **datos del consultorio** (`/api/med/*`): la agenda, la
bandeja de solicitudes, lo que el equipo necesita para trabajar.

Por qué existe: hasta hoy el escritorio no consumía **ningún** dato del propio
producto. Por eso RECEPCIÓN no podía responder "¿quién viene hoy?" — no tenía
de dónde sacarlo — y terminaba inventando. Este adapter es la fuente que le
faltaba.

PRINCIPIOS (los mismos del cliente hermano, no unos nuevos):
  · Misma sesión: reusa el token de ``sesion.token()``. No hay una segunda
    credencial que mantener ni que se pueda desincronizar.
  · L2 · Fail-closed: cualquier fallo devuelve ``None`` con un motivo legible.
    Nunca datos de relleno. Quien llame decide qué decirle al usuario, y lo que
    dice es la verdad ("no tengo la agenda disponible"), no una agenda inventada.
  · L10 · La URL base se lee en tiempo de llamada.
  · L6 · Esto trae datos a la PANTALLA del doctor. Mandar cualquiera de estos
    campos a un LLM exige anonimizar antes (eso es B-02, no esto).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from core_desktop import sesion

TIMEOUT = 20.0


def _base_url() -> str:
    return os.getenv("EIR_CLOUD_URL", "https://eirdr.com").strip().rstrip("/") or "https://eirdr.com"


class DatosNoDisponibles(Exception):
    """El dato no se pudo traer. Trae el motivo en texto legible para el humano.

    Es una excepción y no un dict vacío a propósito: un dict vacío se confunde
    con "no hay citas hoy", y esas dos cosas NO son lo mismo. Confundirlas es
    exactamente cómo una UI empieza a mentir.
    """

    def __init__(self, motivo: str, codigo: int | None = None):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo = codigo


class ClienteDatosMed:
    """Lectura de los datos del consultorio del doctor con sesión iniciada."""

    def __init__(self, token: str | None = None):
        self._token = (token or "").strip() or sesion.token()

    def __repr__(self) -> str:
        return (f"ClienteDatosMed(sesion={'ok' if self._token else 'sin_sesion'}, "
                f"base={_base_url()!r})")

    # ─── HTTP ──────────────────────────────────────────────
    def _get(self, ruta: str, params: dict | None = None) -> dict:
        if not self._token:
            raise DatosNoDisponibles(
                "inicia sesión (menú de sesión) para ver los datos de tu consultorio")

        url = _base_url() + ruta
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self._token}"}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detalle = ""
            try:
                cuerpo = json.loads(exc.read().decode("utf-8"))
                detalle = cuerpo.get("mensaje") or cuerpo.get("error") or ""
            except Exception:                        # noqa: BLE001
                pass
            if exc.code == 401:
                raise DatosNoDisponibles(
                    "tu sesión expiró. Vuelve a iniciar sesión.", 401) from exc
            if exc.code == 403:
                raise DatosNoDisponibles(
                    "esta cuenta no tiene acceso a esos datos.", 403) from exc
            if exc.code == 429:
                raise DatosNoDisponibles(
                    "demasiadas consultas seguidas. Intenta en un momento.", 429) from exc
            raise DatosNoDisponibles(
                f"la nube respondió HTTP {exc.code}{': ' + detalle if detalle else ''}",
                exc.code) from exc
        except urllib.error.URLError as exc:
            raise DatosNoDisponibles(
                f"no hay conexión con la nube ({exc.reason})") from exc
        except Exception as exc:                     # noqa: BLE001
            raise DatosNoDisponibles(f"no se pudo leer el dato: {exc}") from exc

    # ─── Lecturas ──────────────────────────────────────────
    def agenda_del_dia(self, fecha: str | None = None) -> dict:
        """Las citas de un día. `fecha` en YYYY-MM-DD; por defecto, hoy.

        Devuelve el cuerpo tal cual lo da la web. Un día sin citas devuelve la
        estructura con la lista vacía — y eso significa "no hay citas", que es
        distinto de "no pude preguntar" (eso levanta DatosNoDisponibles).
        """
        return self._get("/api/med/agenda/dia", {"fecha": fecha})

    # ─── Odontólogo ────────────────────────────────────────
    def historias(self) -> dict:
        """Las historias clínicas del doctor: `{ok, historias: [...]}`.

        Cada una trae `{id, paciente_id, cerrada, diagnostico, actualizado_en}`.
        Lo que importa en el escritorio es `cerrada`: una historia abierta es
        trabajo pendiente, y hoy el doctor no tiene dónde verlo de un vistazo.
        """
        return self._get("/api/med/historias")

    def ortodoncia(self) -> dict:
        """Resumen de casos de ortodoncia activos.

        Si el módulo está apagado la web responde 503 y `_get` levanta
        `DatosNoDisponibles` — que es lo correcto: "no pude preguntar" y NO
        "no hay casos". Confundir esas dos cosas es cómo una UI empieza a mentir.
        """
        return self._get("/api/med/ortodoncia")

    # ─── Recepción ─────────────────────────────────────────
    def solicitudes(self) -> dict:
        """Solicitudes de valoración que llegaron por el portal del paciente."""
        return self._get("/api/med/solicitudes")

    def recall(self) -> dict:
        """A quién hay que recontactar hoy y por qué (control, cita perdida,
        tratamiento abierto). Es el GAP3 de la comparativa, ya resuelto en la
        web: acá solo se trae a la pantalla del escritorio."""
        return self._get("/api/med/recall")

    # ─── Laboratorio ───────────────────────────────────────
    def ordenes_lab(self) -> dict:
        """Órdenes de laboratorio: `{ok, ordenes: [...]}`.

        Cada una trae `{id, paciente_nombre, trabajo, diente_fdi, material,
        color, fecha_entrega, estado}`; `estado` ∈ recibido · en_diseno ·
        impreso · entregado (`core/medcore/lab.ESTADOS`).
        """
        return self._get("/api/med/ordenes")
