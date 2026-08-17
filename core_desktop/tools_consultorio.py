"""tools_consultorio.py · Las tools que leen el consultorio real (B-02).

B-01 abrió el puente: el escritorio ya puede leer `/api/med/*`. Esto es lo que
RECEPCIÓN hace con él — y, sobre todo, **lo que NO le llega al modelo**.

LA FRONTERA (L6/L1), que es la razón de que este módulo exista:

    A la PANTALLA del doctor  →  la cita completa, con el nombre del paciente.
    Al MODELO de lenguaje     →  hora, duración, motivo, estado y una
                                 referencia corta. NUNCA el nombre, el teléfono
                                 ni el correo.

Por qué. El doctor puede ver a sus pacientes: son suyos y está autenticado. El
modelo es otra cosa: lo que entra en un prompt sale del equipo, viaja a un
proveedor y puede quedar en logs que no controlamos. Y para responder "¿cuántos
pacientes tengo hoy?" o "¿a qué hora está libre la tarde?" el nombre no aporta
nada. Si el dato no hace falta para la respuesta, no cruza la frontera.

Consecuencia deliberada: RECEPCIÓN **no puede** decir "a las 9 viene Ana" —
porque no lo sabe. Puede decir "a las 9 hay una cita de control, la ves en
pantalla". Eso no es una limitación que haya que disimular: es el diseño.
"""
from __future__ import annotations

# Campos que JAMÁS se le pasan al modelo. La lista es explícita a propósito:
# una allowlist silenciosa deja pasar cualquier campo nuevo que alguien añada
# mañana a la cita.
_PII_PROHIBIDA = ("paciente_nombre", "paciente_telefono", "paciente_email", "notas")


def _anonimizar_cita(cita: dict, indice: int) -> dict:
    """La cita como la ve el modelo: útil para razonar, inservible para
    identificar a nadie."""
    return {
        "ref": f"cita_{indice + 1}",          # referencia estable dentro de la respuesta
        "hora": cita.get("hora", ""),
        "duracion_min": cita.get("duracion_min"),
        "motivo": (cita.get("motivo") or "")[:120],
        "estado": cita.get("estado", ""),
        "con_doctor": (cita.get("doctor") or "") or None,
    }


def consultar_agenda_del_dia(fecha: str | None = None) -> dict:
    """Cuántas citas hay hoy (o en `fecha`) y a qué horas, SIN nombres.

    Devuelve siempre un dict con `ok`. Si no se pudo consultar, `ok=False` y un
    `motivo` legible: el modelo tiene que poder decir la verdad ("no tengo la
    agenda disponible") en vez de inventar una agenda, que fue exactamente el
    bug A-01.
    """
    try:
        from .cliente_datos_med import ClienteDatosMed, DatosNoDisponibles
    except ImportError:                              # pragma: no cover
        from core_desktop.cliente_datos_med import ClienteDatosMed, DatosNoDisponibles

    try:
        datos = ClienteDatosMed().agenda_del_dia(fecha)
    except DatosNoDisponibles as e:
        return {"ok": False, "motivo": e.motivo,
                "resumen": f"no pude consultar la agenda: {e.motivo}"}

    citas = datos.get("citas") or []
    anonimas = [_anonimizar_cita(c, i) for i, c in enumerate(citas)]
    if not anonimas:
        return {"ok": True, "fecha": datos.get("fecha") or fecha, "total": 0,
                "citas": [], "resumen": "no hay citas agendadas para ese día"}
    horas = ", ".join(c["hora"] for c in anonimas if c["hora"])
    return {
        "ok": True,
        "fecha": datos.get("fecha") or fecha,
        "total": len(anonimas),
        "citas": anonimas,
        "nota_para_el_modelo": ("Los nombres de los pacientes NO están en esta "
                                "respuesta a propósito. Se ven en pantalla."),
        "resumen": f"{len(anonimas)} cita(s): {horas}",
    }
