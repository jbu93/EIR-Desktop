"""
eir_desktop_v1/tests/test_frontera_archivos_paciente.py · §M-069
═══════════════════════════════════════════════════════════════════════════════
EL AGUJERO QUE ESTOS TESTS CIERRAN.

`leer_texto_local(ruta)` hacía `Path(ruta)` con la ruta que pedía el LLM y no
miraba DÓNDE estaba. Validaba que el archivo existiera, que no fuera PDF y que
pesara menos de 256 KB — nunca el lugar. Cualquier `.txt` de la máquina del
doctor era legible: un `.env`, unas credenciales, lo que fuera. Y las tres tools
están declaradas `efecto: lectura`, así que corren **sin aprobación humana**.

POR QUÉ NO SE USÓ EL SANDBOX DE CÓDIGO. Estas tools existen para leer "una
carpeta señalada por el doctor" (su propio docstring). Los archivos del paciente
no viven en `~/.eir_dr/sandbox`. Confinarlas ahí habría roto la función.

Decisión del Soberano (M-069): lista de carpetas autorizadas, con Documentos por
defecto para que el doctor típico no tenga que configurar nada.
"""
import os

import pytest

from eir_desktop_v1.core_desktop import local_tools as L


@pytest.fixture
def consultorio(tmp_path, monkeypatch):
    """Una carpeta autorizada, una fuera, y una oculta adentro."""
    autorizada = tmp_path / "Pacientes"
    autorizada.mkdir()
    (autorizada / "notas.txt").write_text("control periódico", encoding="utf-8")

    oculta = autorizada / ".secretos"
    oculta.mkdir()
    (oculta / "cred.txt").write_text("CLAVE=123", encoding="utf-8")

    fuera = tmp_path / "fuera.txt"
    fuera.write_text("no debería leerse", encoding="utf-8")

    monkeypatch.setenv("EIR_CARPETAS_PACIENTE", str(autorizada))
    return {"autorizada": autorizada, "oculta": oculta, "fuera": fuera,
            "raiz": tmp_path}


class TestLoQueSePermite:
    def test_un_archivo_del_paciente_se_lee(self, consultorio):
        r = L.leer_texto_local(str(consultorio["autorizada"] / "notas.txt"))
        assert r["ok"] is True
        assert "control" in r.get("contenido", "")

    def test_la_carpeta_autorizada_se_lista(self, consultorio):
        r = L.listar_archivos_paciente(str(consultorio["autorizada"]))
        assert r["ok"] is True


class TestLoQueSeNiega:
    def test_no_lee_fuera_de_lo_autorizado(self, consultorio):
        r = L.leer_texto_local(str(consultorio["fuera"]))
        assert r["ok"] is False
        assert r["motivo"] == "fuera_de_carpetas_autorizadas"

    def test_no_se_escapa_con_dos_puntos(self, consultorio):
        """Sin `resolve()` antes de comparar, un `..` en el medio burla
        cualquier comparación de prefijos. Es EL caso de esta clase de bug."""
        escape = consultorio["autorizada"] / ".." / "fuera.txt"
        r = L.leer_texto_local(str(escape))
        assert r["ok"] is False
        assert r["motivo"] == "fuera_de_carpetas_autorizadas"

    def test_no_lee_lo_oculto_aunque_este_adentro(self, consultorio):
        """`.env`, `.ssh`, `.aws`, `.claude`: los secretos viven en rutas que
        empiezan con punto, y a veces DENTRO de una carpeta autorizada."""
        r = L.leer_texto_local(str(consultorio["oculta"] / "cred.txt"))
        assert r["ok"] is False
        assert r["motivo"] == "ruta_oculta_denegada"

    def test_no_lista_una_carpeta_no_autorizada(self, consultorio):
        r = L.listar_archivos_paciente(str(consultorio["raiz"]))
        assert r["ok"] is False
        assert r["motivo"] == "fuera_de_carpetas_autorizadas"

    def test_el_stl_tambien_esta_confinado(self, consultorio):
        r = L.leer_stl_local(str(consultorio["raiz"] / "modelo.stl"))
        assert r["ok"] is False
        assert r["motivo"] == "fuera_de_carpetas_autorizadas"


class TestLaConfiguracion:
    def test_la_variable_manda_y_admite_varias(self, tmp_path, monkeypatch):
        a, b = tmp_path / "A", tmp_path / "B"
        a.mkdir()
        b.mkdir()
        monkeypatch.setenv("EIR_CARPETAS_PACIENTE", os.pathsep.join([str(a), str(b)]))
        autorizadas = {str(x) for x in L._carpetas_autorizadas()}
        assert str(a.resolve()) in autorizadas and str(b.resolve()) in autorizadas

    def test_sin_variable_hay_un_default_util(self, monkeypatch):
        """Si el default fuera vacío, la lista quedaría en cero y el doctor se
        encontraría con que EIR dejó de leer sus archivos, sin explicación."""
        monkeypatch.delenv("EIR_CARPETAS_PACIENTE", raising=False)
        assert L._carpetas_autorizadas(), "sin default, todo queda denegado en silencio"

    def test_se_lee_en_tiempo_de_llamada(self, tmp_path, monkeypatch):
        """L10: cambiar la carpeta no debe exigir reiniciar la app."""
        uno, dos = tmp_path / "uno", tmp_path / "dos"
        uno.mkdir()
        dos.mkdir()
        monkeypatch.setenv("EIR_CARPETAS_PACIENTE", str(uno))
        assert str(uno.resolve()) in {str(x) for x in L._carpetas_autorizadas()}
        monkeypatch.setenv("EIR_CARPETAS_PACIENTE", str(dos))
        assert str(dos.resolve()) in {str(x) for x in L._carpetas_autorizadas()}
