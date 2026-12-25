"""The window with the database replaced. Needs a display (on Linux, xvfb-run)."""

import shutil
import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

from cnr import bd, ventana  # noqa: E402
from cnr.fuentes import guardar_conexion, leer_conexion  # noqa: E402


class Conexion:
    cerrada = False

    def close(self):
        self.cerrada = True


@pytest.fixture
def app(tmp_path, monkeypatch):
    """`abrir()` starts the window on `app.ruta`; `app.codigos` are the free codes on the server."""
    try:
        raiz = tk.Tk()
    except tk.TclError:
        pytest.skip("sin pantalla")

    class App:
        ruta = tmp_path / "config.toml"
        codigos, sin_revisar, avisos, busquedas = [1, 2, 3], [], [], 0
        respuesta, error = None, None
        v = None

        def abrir(self):
            self.v = ventana.Ventana(raiz, self.ruta)
            self.espera(lambda: self.v.texto.get() or self.avisos or self.dialogos())

        def espera(self, hecho):
            fin = time.monotonic() + 10
            while not hecho():
                assert time.monotonic() < fin, "la ventana no responde"
                raiz.update()
                time.sleep(0.01)

        def dialogos(self):
            return [w for w in self.v.raiz.winfo_children() if isinstance(w, ventana.Conexion)]

        def copiado(self):
            return raiz.clipboard_get()

    a = App()
    shutil.copyfile(Path(__file__).parent.parent / "config.ejemplo.toml", a.ruta)
    guardar_conexion(a.ruta, "SRV", "lector")
    raiz.clipboard_clear()
    raiz.clipboard_append("nada")

    def buscar(_conn, cfg, despues_de=0):
        a.busquedas += 1
        return bd.Busqueda([c for c in a.codigos if c > despues_de][:cfg.cantidad], a.sin_revisar)

    def conectar(_cfg, _clave=None):
        if a.error:
            raise RuntimeError(a.error)
        return Conexion()

    monkeypatch.setattr(bd, "buscar", buscar)
    monkeypatch.setattr(bd, "conectar", conectar)
    monkeypatch.setattr(bd, "clave_guardada", lambda _cfg: None)
    for nombre in ("showerror", "showinfo"):
        monkeypatch.setattr(ventana.messagebox, nombre, lambda _t, texto, **_kw: a.avisos.append(texto))
    monkeypatch.setattr(ventana.messagebox, "askyesnocancel",
                        lambda _t, texto, **_kw: a.avisos.append(texto) or a.respuesta)
    yield a
    raiz.destroy()


def test_shows_copies_and_goes_on_without_searching_again(app):
    app.abrir()
    assert app.v.texto.get() == "000001"
    app.v.copiar()
    assert app.copiado() == "000001"
    app.v.siguiente()
    assert app.v.texto.get() == "000002" and app.busquedas == 1


def test_an_old_list_is_searched_again_for_the_next_code(app):
    app.abrir()
    app.codigos = [1, 3]
    app.v.leidos -= ventana.CADUCIDAD + 1
    app.v.siguiente()
    app.espera(lambda: app.v.texto.get() == "000003")
    assert app.busquedas == 2


def test_an_old_code_is_checked_before_copying(app):
    app.abrir()
    app.v.leidos -= ventana.CADUCIDAD + 1
    app.v.copiar()
    app.espera(lambda: app.copiado() == "000001")
    app.codigos = [2, 3]
    app.v.leidos -= ventana.CADUCIDAD + 1
    app.v.copiar()
    app.espera(lambda: app.avisos)
    assert "000001 ya está cogido" in app.avisos[0]
    assert app.v.texto.get() == "000002" and app.copiado() == "000001"


@pytest.mark.parametrize("respuesta", [True, False, None])
def test_new_columns_are_shown_and_reviewed(app, monkeypatch, respuesta):
    marcadas = []
    monkeypatch.setattr(bd, "marcar_revisadas", lambda _cfg, claves, leer: marcadas.append((claves, leer)))
    app.sin_revisar, app.respuesta = ["farmatic.dbo.x.codigo"], respuesta
    app.abrir()
    assert app.v.nuevas.winfo_manager() == "grid"
    if respuesta is not None:
        app.sin_revisar = []
    app.v.revisar_nuevas()
    assert "farmatic.dbo.x.codigo" in app.avisos[0]
    if respuesta is None:
        assert marcadas == []
    else:
        app.espera(lambda: app.v.texto.get())
        assert marcadas == [(["farmatic.dbo.x.codigo"], respuesta)]
        assert app.v.nuevas.winfo_manager() == ""


def test_a_config_that_does_not_parse_is_explained_and_kept(app):
    app.ruta.write_text("[conexion\n", encoding="utf-8")
    app.abrir()
    assert "tiene un error" in app.avisos[0] and not app.dialogos()
    app.v.conexion()
    assert not app.dialogos() and app.ruta.read_text(encoding="utf-8") == "[conexion\n"


def test_a_wrong_value_in_the_config_does_not_open_the_connection(app):
    with app.ruta.open("a", encoding="utf-8") as f:
        f.write("[busqueda]\ncantidad = 0\n")
    app.abrir()
    assert "cantidad" in app.avisos[0] and not app.dialogos()


def test_a_failed_connection_opens_the_dialog_and_saving_a_good_one_searches(app):
    app.error = "no hay servidor"
    app.abrir()
    app.espera(app.dialogos)
    dialogo, app.error = app.dialogos()[0], None
    assert app.avisos == ["no hay servidor"]
    dialogo.servidor.set("\\\\OTRO")
    dialogo.guardar()
    app.espera(lambda: app.v.texto.get())
    assert leer_conexion(app.ruta)["servidor"] == "OTRO" and not app.dialogos()


def test_detecting_fills_the_dialog(app, monkeypatch):
    app.abrir()
    app.v.conexion()
    dialogo = app.dialogos()[0]
    monkeypatch.setattr(bd, "detectar_servidor", lambda: "FARMA")
    monkeypatch.setattr(bd, "login_farmatic", lambda: ("sa", "secreta"))
    dialogo.detectar()
    app.espera(lambda: dialogo.usuario.get() == "sa")
    assert dialogo.servidor.get() == "FARMA" and dialogo.clave.get() == ventana.RELLENO


def test_closing_the_dialog_while_it_connects_closes_the_connection(app, monkeypatch):
    app.abrir()
    app.v.conexion()
    dialogo, nueva = app.dialogos()[0], Conexion()
    monkeypatch.setattr(bd, "conectar", lambda *_a: nueva)
    dialogo.guardar()
    dialogo.destroy()
    app.espera(lambda: nueva.cerrada)
