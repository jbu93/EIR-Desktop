"""Caso de oro A-05 — la espera dice lo que está pasando, sin inventarlo.

El Soberano: "el sistema de pensamiento y de loading no lo veo correctamente
armado, solo dice pensando". Era literal: `'…pensando'`, un string fijo del
principio al fin. No mentía, pero tampoco informaba — a los 30 segundos el
doctor no sabe si el motor sigue vivo o si se colgó.

LA LÍNEA que no se cruza: el cliente puede afirmar **cuándo** mandó la consulta
y **cuánto lleva** esperando. NO sabe en qué paso interno va el agente —
`/api/shell/conversar` responde una sola vez, no es streaming. Anunciar
"analizando tu caso" o "consultando la evidencia" sería fabricar una traza, que
es exactamente lo que A-10 vino a arreglar en el panel de abajo. Las fases
hablan del tiempo y del canal; nunca del razonamiento del modelo.

Fallan antes del fix y pasan después:
  1. Ya no existe el texto fijo '…pensando'.
  2. Hay fases con tiempos crecientes.
  3. Ninguna fase finge conocer el paso interno del agente.
  4. El temporizador se detiene SIEMPRE (también cuando hay error), antes de
     quitar la burbuja de espera.
  5. Sigue siendo POST, no SSE: convertir el endpoint crítico no valía el costo.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a05_espera_honesta.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(encoding="utf-8")


def _fases() -> list[tuple[int, str]]:
    m = re.search(r"const ESPERA_FASES = \[(.*?)\];", JS, re.S)
    assert m, "no existe la tabla de fases de espera"
    return [(int(ms), txt) for ms, txt in
            re.findall(r"\{\s*ms:\s*(\d+),\s*texto:\s*'([^']+)'", m.group(1))]


def _codigo() -> str:
    """El JS sin líneas de comentario: la mención de algo en un comentario que
    explica por qué se quitó no es la cosa viva."""
    return "\n".join(ln for ln in JS.splitlines()
                     if not ln.strip().startswith(("//", "*", "/*")))


def test_ya_no_es_un_texto_fijo():
    assert "'…pensando'" not in _codigo(), (
        "el string fijo era la queja original: no informa nada"
    )


def test_las_fases_avanzan_con_el_tiempo():
    fases = _fases()
    assert len(fases) >= 3, f"muy pocas fases para una espera larga: {fases}"
    tiempos = [ms for ms, _ in fases]
    assert tiempos == sorted(tiempos), "las fases tienen que ir en orden creciente"
    assert tiempos[0] == 0, "la primera se pinta de inmediato"
    assert max(tiempos) >= 8000, (
        "hace falta una fase tardía: es la que le dice al doctor que el motor "
        "sigue vivo cuando la consulta se demora"
    )


def test_ninguna_fase_finge_conocer_el_paso_interno():
    """El cliente no ve el interior del agente. Decir 'analizando tu caso'
    sería fabricar una traza — el mismo pecado que A-10 arregló abajo."""
    prohibidas = ("analizando", "razonando", "consultando la evidencia",
                  "revisando la historia", "buscando en", "diagnosticando",
                  "leyendo el paciente")
    for _ms, texto in _fases():
        bajo = texto.lower()
        for p in prohibidas:
            assert p not in bajo, f"la fase finge un paso interno: {texto!r}"


def test_el_temporizador_se_detiene_siempre():
    """Incluso cuando la consulta falla. Si no, los timers siguen escribiendo
    sobre una burbuja que ya se quitó."""
    m = re.search(r"async function enviarMensaje\(.*?\n  \}", JS, re.S)
    assert m
    cuerpo = m.group(0)
    i_detener = cuerpo.find("espera.detener()")
    i_remove = cuerpo.find("esperaRow.remove()")
    assert i_detener != -1, "falta detener el temporizador"
    assert i_remove != -1
    assert i_detener < i_remove, (
        "primero se paran los timers y después se quita la burbuja"
    )
    # y ocurre en el camino común, fuera del try/except del fetch
    assert cuerpo.count("espera.detener()") == 1, (
        "una sola llamada, en el camino común: así cubre éxito y error"
    )


def test_sigue_siendo_post_y_no_sse():
    """Decisión explícita: NO se convierte /api/shell/conversar a streaming.
    Es el endpoint crítico del producto y el costo no se justificaba."""
    assert "EventSource" not in JS
    m = re.search(r"fetch\('/api/shell/conversar'.{0,120}", JS, re.S)
    assert m, "no se encontró la llamada real (la del docstring no cuenta)"
    assert "method: 'POST'" in m.group(0)
