"""Small Tk window: shows the lowest free code, copies it, generates another."""

import shutil
import sys
import threading
import tomllib
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__, bd
from .fuentes import cargar, guardar_conexion

URL_PROYECTO = "https://github.com/nuncaeslupus/cnr"
VACIO = ""
FUENTE = "Segoe UI"

AYUDA = (
    ("Para qué sirve",
     "Busca el código nacional libre más bajo para dar de alta un artículo propio en "
     "Farmatic, sin que choque con ningún código que ya exista: artículos, bases "
     "externas, sinónimos y el catálogo del Consejo."),
    ("Cómo se usa",
     "Al abrirse ya muestra un código. Pulse ⧉ para copiarlo, o selecciónelo y cópielo "
     "a mano, y péguelo en la ficha del artículo. «Generar otro» muestra el siguiente "
     "libre."),
    ("Configuración",
     "En Opciones → Conexión: el servidor SQL de Farmatic, un usuario de SQL Server y su "
     "contraseña. La contraseña se guarda en el Administrador de credenciales de "
     "Windows."),
    ("Seguridad",
     "CNr solo lee: nunca escribe nada en Farmatic."),
)


def _recurso(*partes: str) -> Path | None:
    """A bundled file: inside the PyInstaller bundle, else in the source checkout."""
    bases = [Path(getattr(sys, "_MEIPASS", "")), Path(__file__).resolve().parent.parent]
    for base in bases:
        ruta = base.joinpath(*partes)
        if ruta.is_file():
            return ruta
    return None


BLANCO = "#ffffff"
VERDE = "#1f8a5b"
VERDE_OSCURO = "#19744c"
VERDE_APAGADO = "#a9cfbd"
TINTA = "#0f3d2a"


class Barra(tk.Canvas):
    """Thin indeterminate bar drawn by hand: ttk's native bar cannot be thinned or recoloured."""

    def __init__(self, padre, ancho: int) -> None:
        super().__init__(padre, width=ancho, height=4, bg="#e4efe9", highlightthickness=0, bd=0)
        self.ancho, self.pos, self.tarea = ancho, 0, None
        self.tramo = self.create_rectangle(0, 0, ancho // 3, 4, fill=VERDE, width=0)

    def start(self) -> None:
        def paso() -> None:
            self.pos = (self.pos + 6) % (self.ancho + self.ancho // 3)
            x = self.pos - self.ancho // 3
            self.coords(self.tramo, x, 0, x + self.ancho // 3, 4)
            self.tarea = self.after(16, paso)
        if self.tarea is None:
            paso()

    def stop(self) -> None:
        if self.tarea is not None:
            self.after_cancel(self.tarea)
            self.tarea = None


class Ventana(tk.Frame):
    def __init__(self, raiz: tk.Tk, ruta_config: Path) -> None:
        super().__init__(raiz, bg=BLANCO, padx=24, pady=20)
        self.raiz, self.ruta_config = raiz, ruta_config
        raiz.title("CNr")
        raiz.resizable(False, False)
        raiz.config(bg=BLANCO)
        icono = _recurso("cnr.ico") or _recurso("instalador", "cnr.ico")
        if icono:
            raiz.iconbitmap(default=str(icono))
        self.grid()

        self.libres: list[int] = []
        self.texto = tk.StringVar(value=VACIO)
        # A borderless read-only Entry: the code can also be selected and copied by hand.
        self.campo = tk.Entry(self, textvariable=self.texto, state="readonly", width=7,
                              justify="right", font=(FUENTE + " Semibold", 30), fg=TINTA,
                              readonlybackground=BLANCO, relief="flat", bd=0,
                              highlightthickness=0, selectbackground="#cfe6da",
                              selectforeground=TINTA)
        self.campo.grid(row=0, column=0, sticky="e")
        self.copia = tk.Button(self, text="⧉", command=self.copiar, font=("Segoe UI Symbol", 20),
                               fg=VERDE, bg=BLANCO, activeforeground=VERDE_OSCURO,
                               activebackground="#eef5f1", disabledforeground=VERDE_APAGADO,
                               relief="flat", bd=0, width=2, cursor="hand2", takefocus=0)
        self.copia.grid(row=0, column=1, padx=(10, 0))
        self.otro = tk.Button(self, text="Generar otro", command=self.siguiente,
                              font=(FUENTE, 11), fg=BLANCO, bg=VERDE, activeforeground=BLANCO,
                              activebackground=VERDE_OSCURO, disabledforeground=BLANCO,
                              relief="flat", bd=0, cursor="hand2", pady=8)
        self.otro.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.otro.bind("<Enter>", lambda _e: self._sobre(True))
        self.otro.bind("<Leave>", lambda _e: self._sobre(False))
        self.update_idletasks()
        # Loading bar: laid over the code's place, so the window never changes size.
        self.carga = Barra(self, self.campo.winfo_reqwidth() - 8)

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

        raiz.after(100, self._arrancar)

    def _sobre(self, dentro: bool) -> None:
        if str(self.otro["state"]) != "disabled":
            self.otro.config(bg=VERDE_OSCURO if dentro else VERDE)

    def _arrancar(self) -> None:
        """Search at once; fill a missing server silently; ask only for what is missing."""
        if self.ruta_config.exists():
            try:
                con = tomllib.loads(self.ruta_config.read_text(encoding="utf-8")).get("conexion", {})
            except Exception:
                con = {}
            servidor, usuario = str(con.get("servidor", "")), str(con.get("usuario", ""))
            if not servidor and usuario and hasattr(bd, "detectar_servidor"):
                detectado = bd.detectar_servidor()
                if detectado:
                    try:
                        guardar_conexion(self.ruta_config, detectado, usuario)
                        servidor = detectado
                    except Exception:
                        pass
            if servidor and usuario:
                self.buscar()
                return
        self.conexion()

    # --- search ---------------------------------------------------------------
    def _ocupado(self, si: bool) -> None:
        estado = "disabled" if si else "normal"
        self.copia.config(state=estado)
        self.otro.config(state=estado, bg=VERDE_APAGADO if si else VERDE)
        if si:
            self.texto.set(VACIO)
            self.carga.place(in_=self.campo, relx=1.0, rely=0.5, x=-4, anchor="e")
            self.carga.start()
        else:
            self.carga.stop()
            self.carga.place_forget()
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
            self.copia.config(text="✓")
            self.after(1000, lambda: self.copia.config(text="⧉"))

    # --- menus ----------------------------------------------------------------
    def conexion(self) -> None:
        Conexion(self)

    def ayuda(self) -> None:
        Ayuda(self.raiz)

    def acerca_de(self) -> None:
        if messagebox.askyesno(
            "Acerca de CNr",
            f"CNr {__version__}\nCódigos nacionales libres para Farmatic.\n\n"
            f"{URL_PROYECTO}\n\n¿Abrir la página del proyecto?",
            parent=self.raiz,
        ):
            webbrowser.open(URL_PROYECTO)


class Ayuda(tk.Toplevel):
    """Short help: one bold heading per section."""

    def __init__(self, raiz: tk.Tk) -> None:
        super().__init__(raiz)
        self.title("Ayuda de CNr")
        self.resizable(False, False)
        self.transient(raiz)
        marco = ttk.Frame(self, padding=(28, 22, 28, 22))
        marco.grid()
        ttk.Label(marco, text="CNr", font=(FUENTE, 18, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(marco, text="Códigos nacionales libres para Farmatic", foreground="#555555",
                  font=(FUENTE, 10)).grid(row=1, column=0, sticky="w", pady=(0, 6))
        fila = 2
        for titulo, texto in AYUDA:
            ttk.Label(marco, text=titulo, font=(FUENTE, 10, "bold")).grid(
                row=fila, column=0, sticky="w", pady=(12, 2))
            ttk.Label(marco, text=texto, font=(FUENTE, 10), wraplength=380, justify="left").grid(
                row=fila + 1, column=0, sticky="w")
            fila += 2
        cerrar = ttk.Button(marco, text="Cerrar", command=self.destroy, default="active")
        cerrar.grid(row=fila, column=0, sticky="e", pady=(18, 0))
        cerrar.focus_set()
        self.bind("<Return>", lambda _e: self.destroy())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()


class Conexion(tk.Toplevel):
    """Server, user and password. The password goes to Windows Credential Manager."""

    def __init__(self, ventana: Ventana) -> None:
        super().__init__(ventana.raiz)
        self.ventana = ventana
        self.title("Conexión")
        self.resizable(False, False)
        self.transient(ventana.raiz)

        servidor, usuario = "", ""
        if ventana.ruta_config.exists():
            try:  # raw read: a config without server or user does not load
                con = tomllib.loads(ventana.ruta_config.read_text(encoding="utf-8")).get("conexion", {})
                servidor, usuario = str(con.get("servidor", "")), str(con.get("usuario", ""))
            except Exception:
                pass
        if not servidor:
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
