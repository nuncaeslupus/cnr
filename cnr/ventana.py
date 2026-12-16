"""Small Tk window: shows the lowest free code, copies it, generates another."""

import shutil
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__, bd
from .fuentes import cargar, guardar_conexion

URL_PROYECTO = "https://github.com/nuncaeslupus/cnr"
VACIO = "······"
FUENTE = "Segoe UI"

AYUDA = (
    "CNr busca el código nacional libre más bajo para dar de alta un artículo "
    "propio en Farmatic, sin que choque con ningún código que ya exista.\n\n"
    "Uso: al abrirse ya muestra un código. Pulse ⧉ para copiarlo (o selecciónelo) "
    "y péguelo en la ficha del artículo. «Generar otro» muestra el siguiente libre.\n\n"
    "Configuración: Opciones → Conexión: el servidor SQL de Farmatic, un usuario de "
    "solo lectura (botica_ro) y su contraseña.\n\n"
    "CNr solo lee: nunca escribe nada en Farmatic."
)


def _recurso(*partes: str) -> Path | None:
    """A bundled file: inside the PyInstaller bundle, else in the source checkout."""
    bases = [Path(getattr(sys, "_MEIPASS", "")), Path(__file__).resolve().parent.parent]
    for base in bases:
        ruta = base.joinpath(*partes)
        if ruta.is_file():
            return ruta
    return None


class Ventana(ttk.Frame):
    def __init__(self, raiz: tk.Tk, ruta_config: Path) -> None:
        super().__init__(raiz, padding=(28, 22, 28, 24))
        self.raiz, self.ruta_config = raiz, ruta_config
        raiz.title("CNr")
        raiz.resizable(False, False)
        icono = _recurso("cnr.ico") or _recurso("instalador", "cnr.ico")
        if icono:
            raiz.iconbitmap(default=str(icono))
        self.grid()

        self.libres: list[int] = []
        self.texto = tk.StringVar(value=VACIO)
        # A read-only Entry: the code can also be selected and copied by hand.
        self.campo = ttk.Entry(self, textvariable=self.texto, state="readonly", width=7,
                               justify="right", font=(FUENTE, 26))
        self.campo.grid(row=0, column=0, sticky="ew")
        ttk.Style().configure("Copia.TButton", font=("Segoe UI Symbol", 16))
        self.copia = ttk.Button(self, text="⧉", width=3, command=self.copiar, style="Copia.TButton")
        self.copia.grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.otro = ttk.Button(self, text="Generar otro", command=self.siguiente)
        self.otro.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0), ipady=4)

        menu = tk.Menu(raiz)
        opciones = tk.Menu(menu, tearoff=0)
        opciones.add_command(label="Conexión…", command=self.conexion)
        opciones.add_separator()
        opciones.add_command(label="Salir", command=raiz.destroy)
        menu.add_cascade(label="Opciones", menu=opciones)
        ayuda = tk.Menu(menu, tearoff=0)
        ayuda.add_command(label="Cómo se usa", command=self.ayuda)
        ayuda.add_command(label="Acerca de CNr", command=self.acerca_de)
        menu.add_cascade(label="Ayuda", menu=ayuda)
        raiz.config(menu=menu)
        raiz.bind("<Return>", lambda _e: self.copiar())

        raiz.after(100, self.buscar if ruta_config.exists() else self.conexion)

    # --- search ---------------------------------------------------------------
    def _ocupado(self, si: bool) -> None:
        for boton in (self.copia, self.otro):
            boton.state(["disabled"] if si else ["!disabled"])
        self.raiz.config(cursor="watch" if si else "")

    def buscar(self) -> None:
        self._ocupado(True)

        def trabajo() -> None:
            try:
                cfg = cargar(self.ruta_config)
                conn = bd.conectar(cfg)
                try:
                    resultado, error = bd.buscar(conn, cfg), None
                finally:
                    conn.close()
            except Exception as exc:
                resultado, error = None, exc
            self.raiz.after(0, lambda: self._fin(resultado, error))

        threading.Thread(target=trabajo, daemon=True).start()

    def _fin(self, libres, error) -> None:
        self._ocupado(False)
        if error is not None:
            self.texto.set(VACIO)
            messagebox.showerror("CNr", str(error), parent=self.raiz)
            return
        self.libres = libres
        if not libres:
            self.texto.set(VACIO)
            messagebox.showinfo("CNr", "No quedan códigos libres en el rango configurado.",
                                parent=self.raiz)
            return
        self.texto.set(f"{libres[0]:06d}")

    def siguiente(self) -> None:
        if len(self.libres) > 1:
            self.libres.pop(0)
            self.texto.set(f"{self.libres[0]:06d}")
        else:
            self.buscar()

    def copiar(self) -> None:
        if self.libres:
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(f"{self.libres[0]:06d}")
            self.campo.select_range(0, "end")

    # --- menus ----------------------------------------------------------------
    def conexion(self) -> None:
        Conexion(self)

    def ayuda(self) -> None:
        messagebox.showinfo("Cómo se usa CNr", AYUDA, parent=self.raiz)

    def acerca_de(self) -> None:
        if messagebox.askyesno(
            "Acerca de CNr",
            f"CNr {__version__}\nCódigos nacionales libres para Farmatic.\n\n"
            f"{URL_PROYECTO}\n\n¿Abrir la página del proyecto?",
            parent=self.raiz,
        ):
            webbrowser.open(URL_PROYECTO)


class Conexion(tk.Toplevel):
    """Server, user and password. The password goes to Windows Credential Manager."""

    def __init__(self, ventana: Ventana) -> None:
        super().__init__(ventana.raiz)
        self.ventana = ventana
        self.title("Conexión")
        self.resizable(False, False)
        self.transient(ventana.raiz)

        servidor, usuario = "", "botica_ro"
        if ventana.ruta_config.exists():
            try:
                cfg = cargar(ventana.ruta_config)
                servidor, usuario = cfg.servidor, cfg.usuario
            except Exception:
                pass
        if not servidor or servidor == "NOMBRE-DEL-SERVIDOR":
            servidor = (bd.detectar_servidor() if hasattr(bd, "detectar_servidor") else None) or ""

        marco = ttk.Frame(self, padding=(24, 20, 24, 20))
        marco.grid()
        self.servidor = tk.StringVar(value=servidor)
        self.usuario = tk.StringVar(value=usuario)
        self.clave = tk.StringVar()
        filas = (("Servidor", self.servidor, ""), ("Usuario", self.usuario, ""),
                 ("Contraseña", self.clave, "•"))
        for fila, (etiqueta, variable, oculto) in enumerate(filas):
            ttk.Label(marco, text=etiqueta).grid(row=fila, column=0, sticky="w", pady=4)
            entrada = ttk.Entry(marco, textvariable=variable, show=oculto, width=28)
            entrada.grid(row=fila, column=1, sticky="ew", padx=(12, 0), pady=4)
            if fila == 0:
                entrada.focus_set()
        botones = ttk.Frame(marco)
        botones.grid(row=4, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(botones, text="Cancelar", command=self.destroy).grid(row=0, column=0)
        ttk.Button(botones, text="Guardar", command=self.guardar, default="active").grid(
            row=0, column=1, padx=(8, 0))
        self.bind("<Return>", lambda _e: self.guardar())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def guardar(self) -> None:
        ruta = self.ventana.ruta_config
        try:
            if not ruta.exists():
                ejemplo = _recurso("config.ejemplo.toml")
                if ejemplo is None:
                    raise RuntimeError("Falta config.ejemplo.toml junto al programa.")
                ruta.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ejemplo, ruta)
            guardar_conexion(ruta, self.servidor.get(), self.usuario.get())
            if self.clave.get():
                bd.guardar_clave(cargar(ruta), self.clave.get())
        except Exception as exc:
            messagebox.showerror("CNr", str(exc), parent=self)
            return
        self.destroy()
        self.ventana.buscar()


def abrir(ruta_config: Path) -> int:
    raiz = tk.Tk()
    Ventana(raiz, ruta_config)
    raiz.mainloop()
    return 0
