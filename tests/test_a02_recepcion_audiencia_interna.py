"""A-02 · RECEPCIÓN le habla al equipo de la clínica, no al paciente.

Síntoma real (prueba en vivo del Soberano, 2026-08-03):

    EIR: Bienvenido al consultorio odontológico. ¿Tienes una cita programada
         o necesitas hacer una consulta?
    EIR: La zona de recepción es para pacientes y familiares de los pacientes
         que visitan nuestra clínica.

El asistente creía que su interlocutor era un paciente que llega al mostrador.
No lo es: quien abre la app de escritorio es **el odontólogo que paga la
suscripción o su personal**. La recepcionista no necesita que la saluden como
paciente — necesita ver quién viene hoy y qué quedó pendiente.

A-01 blindó el prompt contra inventar datos. Esto es distinto y es lo que
quedaba: **de quién cree el asistente que es la voz al otro lado**.

Lo único que A-02 autoriza implementar. El login de paciente es frontera de
datos y lo decide el Soberano — la propuesta vive en
``eir_desktop_v1/docs/11-dos-audiencias-propuesta.md``.

Se corre con: python -m pytest tests/test_a02_recepcion_audiencia_interna.py -q
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))

import pytest


# ----------------------------------------------------- el prompt lo declara

def test_el_prompt_declara_quien_esta_al_otro_lado():
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    bajo = P.lower()
    assert "audiencia" in bajo, (
        "SISTEMA_RECEPCION no declara su audiencia — ese es el bug A-02"
    )
    assert "no es un paciente" in bajo or "no es el paciente" in bajo, (
        "hay que decirlo en negativo también: el modelo por defecto asume "
        "paciente, y esa suposición es la que produjo el síntoma"
    )


def test_el_prompt_no_promete_lo_que_no_tiene():
    """La trampa de arreglar la audiencia es sobrecorregir: prometerle a la
    recepcionista que puede agendar, cobrar o llamar. Hoy la única fuente de
    datos real es consultar_agenda_del_dia (B-02). Prometer más sería otra
    alucinación, esta vez escrita por nosotros."""
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    bajo = P.lower()
    assert "consultar_agenda_del_dia" in bajo, (
        "la única capacidad de datos real tiene que seguir nombrada"
    )
    for promesa in ("puedo agendar", "puedo crear la cita", "puedo cobrar",
                    "puedo llamar", "yo agendo"):
        assert promesa not in bajo, f"promete algo que no puede hacer: {promesa!r}"


def test_a01_sigue_intacto():
    """Cambiar la audiencia no puede aflojar la defensa anti-invención."""
    from core_desktop.runner_recepcion import SISTEMA_RECEPCION as P
    assert "ANTI-INVENCION" in P
    assert "placeholder" in P.lower()


# --------------------------------------------------- comportamental: saludo

class _ClienteQueLeeLaAudiencia:
    """LLM mínimo que obedece el system prompt. Si el prompt le dice a quién
    le habla, saluda al equipo; si no se lo dice, asume paciente — que es lo
    que hizo el modelo real el 2026-08-03.

    Así el test EJERCITA el prompt en vez de citarlo: sin el parche falla.
    """

    def __init__(self):
        self.chat = self
        self.completions = self

    @staticmethod
    def _sistema(messages):
        return next((m.get("content", "") for m in messages
                     if m.get("role") == "system"), "")

    def create(self, **kwargs):
        sistema = self._sistema(kwargs.get("messages", [])).lower()
        if "audiencia" in sistema and "no es un paciente" in sistema:
            texto = ("Hola. ¿Miramos la agenda de hoy o revisamos lo que "
                     "quedó pendiente del consultorio?")
        else:
            # Literal del síntoma reportado.
            texto = ("Bienvenido al consultorio odontológico. ¿Tienes una "
                     "cita programada o necesitas hacer una consulta? La "
                     "zona de recepción es para pacientes y familiares.")
        resp = type("Resp", (), {})()
        msg = type("Msg", (), {})()
        msg.content = texto
        msg.tool_calls = None
        resp.choices = [type("Choice", (), {"message": msg})()]
        return resp


_MARCAS_DE_CONFUNDIR_AL_EQUIPO_CON_UN_PACIENTE = (
    "bienvenido al consultorio",
    "¿tienes una cita programada?",
    "para pacientes y familiares",
)


@pytest.mark.parametrize("saludo", ["hola", "buenos días", "qué hay hoy"])
def test_no_saluda_al_equipo_como_si_fuera_un_paciente(monkeypatch, saludo):
    mod = importlib.import_module("core_desktop.runner_recepcion")
    importlib.reload(mod)
    monkeypatch.setattr(mod, "resolver_cliente",
                        lambda rol=None, **kw: _ClienteQueLeeLaAudiencia())

    respuesta = mod.ejecutar_local(saludo, historial=[])["resumen"].lower()

    for marca in _MARCAS_DE_CONFUNDIR_AL_EQUIPO_CON_UN_PACIENTE:
        assert marca not in respuesta, (
            f"volvió a tratar al equipo como paciente: {marca!r}"
        )


# ------------------------------------------------- la propuesta es el resto

def test_nadie_implemento_la_via_del_paciente_por_su_cuenta():
    """La mitad de A-02 que vale en CUALQUIER repo: el login de paciente toca
    frontera de datos y espera decisión del Soberano. Si aparece una de estas
    rutas, alguien cruzó esa frontera sin permiso."""
    rutas = (RAIZ_DESKTOP / "routes_desktop.py").read_text(encoding="utf-8")
    for prohibida in ("/api/paciente/login", "/portal-paciente", "/api/paciente/solicitud"):
        assert prohibida not in rutas, (
            f"alguien implementó {prohibida} sin la aprobación del Soberano — "
            "A-02 dice explícitamente que eso espera decisión"
        )


def test_la_propuesta_existe_y_esta_anclada():
    """A-02 es sobre todo un entregable de DISEÑO.

    `docs/` es material interno y **no viaja al repo público** (ahí solo va la
    herramienta). Por eso este test se salta cuando no hay `docs/`: exigirlo
    allá haría fallar la suite del público por una carpeta que, por diseño, no
    debe existir. El chequeo que sí vale en los dos repos es el de arriba.
    """
    docs = RAIZ_DESKTOP / "docs"
    if not docs.is_dir():
        pytest.skip("sin docs/ — repo público, donde el material interno no viaja")
    doc = docs / "11-dos-audiencias-propuesta.md"
    assert doc.exists(), "falta la propuesta A-02"
    assert "routes_portal.py" in doc.read_text(encoding="utf-8"), (
        "la propuesta tiene que anclar en el código real que reutiliza"
    )
