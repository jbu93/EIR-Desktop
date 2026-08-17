"""Caso de oro A-04 — el motor de notificaciones deja de estar desconectado.

D106 construyó `eirNotifyDesktop()` completo —severidades, auto-cierre, pila,
botón de cerrar— y lo expuso en `window`. Y **nunca lo llamó nadie**: el grep
solo encontraba la definición y el export. El Soberano lo dijo probando la app:
"el sistema de notificaciones tampoco lo noto".

LA REGLA que evita convertir el arreglo en ruido:
  · toast  → estado del SISTEMA (crédito, conexión, motor, actualización)
  · nota en el chat → lo CONVERSACIONAL (plan rechazado, acción rechazada)
Nada se anuncia dos veces, y nada se anuncia en cada sondeo: `checkConnection`
corre cada 20 segundos, así que solo avisa en la TRANSICIÓN. Un aviso que se
repite cada 20s se ignora igual que uno que no existe.

Fallan antes del fix y pasan después:
  1. Hay llamadas reales (antes: cero).
  2. Avisa crédito agotado y crédito bajo, con severidades distintas.
  3. Avisa cuando el backend se cae Y cuando vuelve.
  4. No repite: hay guarda de estado para no avisar en cada sondeo.
  5. Avisa que OpenCode no está disponible (hoy solo lo susurra el sidebar).
  6. No duplica lo conversacional: plan/acción rechazados siguen SOLO en el chat.

Se corre con:
    python -m pytest eir_desktop_v1/tests/test_a04_notificaciones_cableadas.py -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ_DESKTOP))

JS = (RAIZ_DESKTOP / "static_desktop" / "desktop_app.js").read_text(encoding="utf-8")


def _cuerpo(nombre: str) -> str:
    m = re.search(rf"(?:async )?function {nombre}\([^)]*\)\s*\{{(.*?)\n  \}}", JS, re.S)
    assert m, f"no se encontró {nombre}()"
    return m.group(1)


def _llamadas_reales() -> list[str]:
    """Invocaciones de verdad: ni la definición ni el export en window."""
    return [ln.strip() for ln in JS.splitlines()
            if "eirNotifyDesktop(" in ln
            and not ln.strip().startswith("function ")
            and "window.eirNotifyDesktop" not in ln]


def test_el_motor_ya_no_esta_desconectado():
    llamadas = _llamadas_reales()
    assert len(llamadas) >= 5, (
        f"el motor sigue casi mudo: solo {len(llamadas)} llamada(s). Estaba "
        "construido y sin usar desde D106"
    )


def test_avisa_credito_agotado_y_credito_bajo():
    """El cableado (pintarSesion) y la regla (avisarCredito) viven separados:
    pintar es pintar. Se verifican los dos."""
    assert "avisarCredito(s)" in _cuerpo("pintarSesion"), (
        "el crédito es el aviso más útil que hay: pintarSesion debe dispararlo"
    )
    regla = _cuerpo("avisarCredito")
    assert "eirNotifyDesktop" in regla
    assert "'error'" in regla, "quedarse sin crédito es un error, no un dato de color"
    assert "'warning'" in regla, "crédito bajo es aviso"
    assert "avisado.credito" in regla, (
        "sin recordar el nivel ya avisado, cada cargarSesion repetiría el toast"
    )


def test_avisa_cuando_el_backend_cae_y_cuando_vuelve():
    cuerpo = _cuerpo("checkConnection")
    assert cuerpo.count("eirNotifyDesktop") >= 2, (
        "hay que avisar la caída Y la reconexión: enterarse de que volvió "
        "importa tanto como enterarse de que se fue"
    )


def test_no_avisa_en_cada_sondeo():
    """checkConnection corre cada 20s (setInterval en init). Sin guarda de
    transición, el doctor recibiría un toast cada 20 segundos."""
    cuerpo = _cuerpo("checkConnection")
    assert re.search(r"const\s+previo\s*=\s*state\.connection", cuerpo), (
        "hay que guardar el estado ANTERIOR antes de sobrescribirlo"
    )
    assert re.search(r"previo\s*[!=]==?\s*'(offline|online)'", cuerpo), (
        "y compararlo, para avisar solo en el cambio"
    )


def test_avisa_que_opencode_no_esta_disponible():
    """Hoy solo se escribe en letra chica del sidebar; el doctor no lo ve y
    cree que el chat está roto."""
    i = JS.find("/api/shell/modo-inferencia")
    assert i != -1
    bloque = JS[i:i + 1600]
    assert "eirNotifyDesktop" in bloque


def test_no_duplica_lo_conversacional():
    """Plan rechazado y acción rechazada pertenecen a la conversación: se
    quedan como nota en el chat y NO se convierten además en toast."""
    for frase in ("Plan rechazado", "Acción rechazada"):
        i = JS.find(frase)
        assert i != -1, f"desapareció la nota conversacional: {frase}"
        contexto = JS[max(0, i - 200):i + 200]
        assert "addSystemNote" in contexto
        assert "eirNotifyDesktop" not in contexto, (
            f"{frase} se estaría anunciando dos veces (chat + toast)"
        )
