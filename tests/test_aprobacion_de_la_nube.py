"""
tests/test_aprobacion_de_la_nube.py · §M-071 · la pregunta que nadie oía
═══════════════════════════════════════════════════════════════════════════════
Las tools de memoria de paciente se ejecutan **en la nube** (el almacén vive
allá), así que es la nube la que pide el permiso para escribir. El escritorio ya
tenía toda la UI para responderla desde M-055 —`desktop_app.js:941` muestra el
modal y reintenta con el token— pero `ClienteEirCloud` leía `traza_pasos`,
`tool_call` y `final_text` y **tiraba `aprobacion_pendiente`**.

Resultado: la nube preguntaba, nadie oía, y la acción quedaba negada para
siempre sin que el doctor viera nunca qué había que aprobar.

Estos tests recorren el cable en los dos sentidos con un HTTP de mentira: que la
pregunta suba, y que la respuesta baje.
"""
from __future__ import annotations

import sys
from pathlib import Path

# El mismo preámbulo que el resto de la suite del escritorio: los módulos de
# `core_desktop` se importan entre sí como `core_desktop.x`, así que la raíz del
# escritorio tiene que estar en el path (no hay conftest que lo haga).
RAIZ_DESKTOP = Path(__file__).resolve().parents[1]
RAIZ_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ_REPO))
sys.path.insert(0, str(RAIZ_DESKTOP))

import pytest  # noqa: E402

from core_desktop import cliente_cloud as CC  # noqa: E402


@pytest.fixture
def nube(monkeypatch):
    """Intercepta el POST y deja ver el cuerpo que salió."""
    visto: dict = {}
    respuesta: dict = {"final_text": "listo", "traza_pasos": []}

    def _post(self, url, payload, headers=None):
        visto["url"] = url
        visto["payload"] = payload
        return respuesta

    monkeypatch.setattr(CC.ClienteEirCloud, "_post", _post)
    monkeypatch.setattr(CC, "_base_url", lambda: "https://eirdr.test")
    return visto, respuesta


def _cliente(**kw):
    return CC.ClienteEirCloud(rol="odontologo", token="tok-de-sesion", **kw)


class TestLaPreguntaSube:
    def test_la_aprobacion_de_la_nube_queda_a_la_vista(self, nube):
        visto, respuesta = nube
        respuesta["aprobacion_pendiente"] = {
            "token": "t.1.firma", "tool": "recordar_del_paciente",
            "resumen": "recordar_del_paciente(paciente_id='p-1', clave='alergias')",
            "args": {"paciente_id": "p-1", "clave": "alergias", "valor": "penicilina"},
        }
        c = _cliente()
        c._llamar_inference("hola", [], [])
        assert c.aprobacion_pendiente is not None, (
            "la nube pidió permiso y el escritorio no se enteró")
        assert c.aprobacion_pendiente["tool"] == "recordar_del_paciente"

    def test_un_turno_normal_no_deja_aprobacion(self, nube):
        c = _cliente()
        c._llamar_inference("hola", [], [])
        assert c.aprobacion_pendiente is None

    def test_no_arrastra_la_aprobacion_del_turno_anterior(self, nube):
        """Estado por TURNO, no por instancia: si el cliente se reusa, una
        pregunta vieja reaparecería como si fuera de ahora y el doctor
        aprobaría algo que ya no se está pidiendo."""
        visto, respuesta = nube
        respuesta["aprobacion_pendiente"] = {"token": "t", "tool": "x", "resumen": "x"}
        c = _cliente()
        c._llamar_inference("uno", [], [])
        assert c.aprobacion_pendiente is not None
        respuesta.pop("aprobacion_pendiente")
        c._llamar_inference("dos", [], [])
        assert c.aprobacion_pendiente is None


class TestLaRespuestaBaja:
    def test_el_token_viaja_a_la_nube(self, nube):
        visto, _ = nube
        _cliente(token_aprobacion="t.123.firma")._llamar_inference("hola", [], [])
        assert visto["payload"].get("token_aprobacion") == "t.123.firma"

    def test_sin_token_no_se_manda_la_clave(self, nube):
        """Un `token_aprobacion: ""` no rompe nada hoy, pero invita a que alguien
        lo lea como 'aprobado' mañana. Lo que no hay, no se manda."""
        visto, _ = nube
        _cliente()._llamar_inference("hola", [], [])
        assert "token_aprobacion" not in visto["payload"]

    def test_viaja_tambien_QUE_se_aprobo(self, nube):
        """Sin esto el reintento depende de que el modelo repita la misma tool
        con los mismos argumentos. Para una escritura clínica, 'casi siempre' no
        alcanza."""
        visto, _ = nube
        args = {"paciente_id": "p-1", "clave": "alergias", "valor": "penicilina"}
        _cliente(token_aprobacion="t.123.firma",
                 herramienta_aprobada="recordar_del_paciente",
                 argumentos_aprobados=args)._llamar_inference("hola", [], [])
        assert visto["payload"]["primera_herramienta"] == "recordar_del_paciente"
        assert visto["payload"]["primeros_argumentos"] == args

    def test_la_tool_sembrada_no_viaja_sin_token(self, nube):
        """Van juntas o no van: mandar una tool sin aprobación le pediría al
        servidor que confíe en el cliente para elegir el primer paso."""
        visto, _ = nube
        _cliente(herramienta_aprobada="recordar_del_paciente",
                 argumentos_aprobados={"paciente_id": "p-1"})._llamar_inference("hola", [], [])
        assert "primera_herramienta" not in visto["payload"]

    def test_argumentos_que_no_son_objeto_se_descartan(self, nube):
        visto, _ = nube
        _cliente(token_aprobacion="t.1.f", herramienta_aprobada="recordar_del_paciente",
                 argumentos_aprobados="no soy un objeto")._llamar_inference("hola", [], [])
        assert visto["payload"]["primeros_argumentos"] == {}


class TestElTokenSeUsaUnaSolaVez:
    """§M-071 · Lo cazó el /code-review.

    Un turno del escritorio hace 2-3 POST: el loop local llama al cliente varias
    veces. El token HITL es de UN SOLO USO (nonce firmado). Reenviarlo en cada
    POST hacía que el segundo volviera a sembrar la misma tool con el nonce ya
    gastado: el servidor la negaba, esa negación entraba en la traza, y venía una
    `aprobacion_pendiente` NUEVA — el doctor viendo que le preguntan otra vez por
    lo que acaba de aprobar.
    """

    def test_el_segundo_post_ya_no_lleva_el_token(self, nube):
        visto, _ = nube
        c = _cliente(token_aprobacion="t.1.firma",
                     herramienta_aprobada="recordar_del_paciente",
                     argumentos_aprobados={"paciente_id": "p-1"})
        c._llamar_inference("uno", [], [])
        assert visto["payload"]["token_aprobacion"] == "t.1.firma"
        c._llamar_inference("dos", [], [])
        assert "token_aprobacion" not in visto["payload"], (
            "el token se reenvió: el servidor lo verá gastado y negará el paso")

    def test_la_tool_sembrada_tampoco_se_repite(self, nube):
        """Es la mitad peor: una tool delegable se devuelve al caller ANTES de
        la frontera, así que el loop gastaría sus pasos reintentándola."""
        visto, _ = nube
        c = _cliente(token_aprobacion="t.1.firma",
                     herramienta_aprobada="recordar_del_paciente",
                     argumentos_aprobados={"paciente_id": "p-1"})
        c._llamar_inference("uno", [], [])
        c._llamar_inference("dos", [], [])
        assert "primera_herramienta" not in visto["payload"]


class TestElRunnerLaPasaALaUI:
    def test_prefiere_la_local_y_cae_a_la_de_la_nube(self):
        """`r.aprobacion_pendiente or lc.aprobacion_pendiente`: el loop local
        manda, pero si no pidió nada y la nube sí, el doctor tiene que verla."""
        import inspect

        from core_desktop import runner_odontologo

        fuente = inspect.getsource(runner_odontologo.ejecutar_local)
        assert 'getattr(lc, "aprobacion_pendiente", None)' in fuente, (
            "el runner volvió a devolver solo la aprobación del loop local")

    def test_los_cuatro_runners_lo_hacen_igual(self):
        """Cuatro roles con cuatro comportamientos distintos ante el mismo
        permiso es como se cuelan los agujeros: se arregla uno y quedan tres."""
        import inspect

        from core_desktop import (runner_laboratorio, runner_marketing,
                                  runner_odontologo, runner_recepcion)

        for mod in (runner_odontologo, runner_recepcion, runner_laboratorio,
                    runner_marketing):
            fuente = inspect.getsource(mod.ejecutar_local)
            assert 'getattr(lc, "aprobacion_pendiente", None)' in fuente, (
                f"{mod.__name__} no expone la aprobación de la nube")
            assert "token_aprobacion=token_aprobacion" in fuente, (
                f"{mod.__name__} no le pasa el token al cliente cloud")
