"""Small Tk window: shows the lowest free code, copies it, generates another."""

import os
import queue
import shutil
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__, actualizar, bd
from .fuentes import (
    Config,
    borrar_conexion,
    cargar,
    detectar_con_farmatic,
    guardar_conexion,
    leer_conexion,
    marcar_detectar,
)

URL_PROYECTO = "https://github.com/nuncaeslupus/cnr"
VACIO = ""
# Seconds a list of free codes is trusted; later, the code is searched again before use.
CADUCIDAD = 120
# Shown (as dots) in the password field when one is already available; never a real password.
RELLENO = "\u2063" * 8
FUENTE = "Segoe UI"
# Code font: fixed-width digits that read as a plain sans (no slashed or dotted zero).
FUENTE_CODIGO = "Segoe UI"  # regular weight has tabular digits: the code never shifts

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
     "La primera vez usa el servidor, el usuario y la contraseña con los que Farmatic "
     "se conecta en este PC. Para usar otros: Opciones → Conexión. Una contraseña "
     "escrita ahí se guarda en el Administrador de credenciales de Windows."),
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


def _mezcla(a: str, b: str, t: float) -> str:
    """Colour between a and b (#rrggbb) at fraction t."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb, strict=True))


class Pulso(tk.Label):
    """«Conectando…» fading slowly between two greys: connecting is what takes the time."""

    # Both ends stay above 4.5:1 contrast on white (WCAG AA), so it reads at every moment.
    CLARO, OSCURO = "#6b716e", "#2f3532"

    def __init__(self, padre) -> None:
        super().__init__(padre, text="Conectando…", font=(FUENTE + " Semibold", 13), bg=BLANCO,
                         fg=self.OSCURO)
        self.paso, self.tarea = 0, None

    def start(self) -> None:
        import math

        def latido() -> None:
            self.paso += 1
            t = (1 - math.cos(self.paso * math.pi / 30)) / 2  # 60 frames ≈ 2 s per cycle
            self.config(fg=_mezcla(self.OSCURO, self.CLARO, t))
            self.tarea = self.after(33, latido)
        if self.tarea is None:
            self.paso = 0
            latido()

    def stop(self) -> None:
        if self.tarea is not None:
            self.after_cancel(self.tarea)
            self.tarea = None


def centrar(hija: tk.Toplevel, madre: tk.Misc) -> None:
    """Place a dialog over the middle of its parent window, kept on screen."""
    hija.withdraw()
    hija.update_idletasks()
    w, h = hija.winfo_reqwidth(), hija.winfo_reqheight()
    x = madre.winfo_rootx() + (madre.winfo_width() - w) // 2
    y = madre.winfo_rooty() + (madre.winfo_height() - h) // 3
    x = max(0, min(x, hija.winfo_screenwidth() - w))
    y = max(0, min(y, hija.winfo_screenheight() - h - 40))
    hija.geometry(f"+{x}+{y}")
    hija.deiconify()


class Ventana(tk.Frame):
    def __init__(self, raiz: tk.Tk, ruta_config: Path) -> None:
        super().__init__(raiz, bg=BLANCO, padx=24, pady=20)
        self.raiz, self.ruta_config = raiz, ruta_config
        raiz.title("CNr")
        raiz.resizable(False, False)
        raiz.config(bg=BLANCO)
        icono = _recurso("cnr.ico") or _recurso("instalador", "cnr.ico")
        if icono and sys.platform == "win32":
            raiz.iconbitmap(default=str(icono))
        self.grid()

        # Worker threads never touch Tk: they leave their result here for the main loop.
        self.cola: queue.SimpleQueue = queue.SimpleQueue()
        self.libres: list[int] = []
        self.leidos = 0.0  # when `libres` was read (time.monotonic)
        self.sin_revisar: list[str] = []
        self.conn = None  # kept open between batches, so «Generar otro» never reconnects
        self.texto = tk.StringVar(value=VACIO)
        # A borderless read-only Entry: the code can also be selected and copied by hand.
        self.campo = tk.Entry(self, textvariable=self.texto, state="readonly", width=7,
                              justify="right", font=(FUENTE_CODIGO, 30), fg=TINTA,
                              readonlybackground=BLANCO, relief="flat", bd=0,
                              highlightthickness=0, selectbackground="#cfe6da",
                              selectforeground=TINTA)
        tk.Label(self, text="Código Nacional libre", font=(FUENTE, 10), fg="#5f6562", bg=BLANCO,
                 bd=0, padx=0).grid(row=0, column=0, sticky="e")
        # Update marker: empty (but laid out) until a newer release exists, so nothing moves.
        self.aviso = tk.Label(self, text="", font=("Segoe UI Symbol", 10), fg=VERDE, bg=BLANCO,
                              bd=0, cursor="hand2")
        self.aviso.grid(row=0, column=1)
        self.aviso.bind("<Button-1>", lambda _e: self.actualizar())
        self.novedad = None
        self.campo.grid(row=1, column=0, sticky="e")
        self.copia = tk.Button(self, text="⧉", command=self.copiar, font=("Segoe UI Symbol", 20),
                               fg=VERDE, bg=BLANCO, activeforeground=VERDE_OSCURO,
                               activebackground="#eef5f1", disabledforeground=VERDE_APAGADO,
                               relief="flat", bd=0, width=2, cursor="hand2", takefocus=0)
        self.copia.grid(row=1, column=1, padx=(10, 0))
        self.otro = tk.Button(self, text="Generar otro", command=self.siguiente,
                              font=(FUENTE, 11), fg=BLANCO, bg=VERDE, activeforeground=BLANCO,
                              activebackground=VERDE_OSCURO, disabledforeground=BLANCO,
                              relief="flat", bd=0, cursor="hand2", pady=8)
        self.otro.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.otro.bind("<Enter>", lambda _e: self._sobre(True))
        self.otro.bind("<Leave>", lambda _e: self._sobre(False))
        # Shown only when Farmatic has new code columns that nobody has reviewed.
        self.nuevas = tk.Label(self, text="", font=(FUENTE, 9, "underline"), fg="#8a5a00",
                               bg=BLANCO, bd=0, cursor="hand2")
        self.nuevas.bind("<Button-1>", lambda _e: self.revisar_nuevas())
        # Loading text laid over the code's place, so the window never changes size.
        self.carga = Pulso(self)

        menu = tk.Menu(raiz)
        self.opciones = opciones = tk.Menu(menu, tearoff=0)
        opciones.add_command(label="Conexión…", command=self.conexion)
        self.buscar_novedades = tk.BooleanVar(value=not self._marca_sin_novedades().exists())
        if actualizar.disponible():
            opciones.add_checkbutton(label="Buscar actualizaciones", variable=self.buscar_novedades,
                                     command=self._cambiar_novedades)
        opciones.add_separator()
        opciones.add_command(label="Salir", command=raiz.destroy)
        menu.add_cascade(label="Opciones", menu=opciones)
        ayuda = tk.Menu(menu, tearoff=0)
        ayuda.add_command(label="Cómo se usa", command=self.ayuda)
        ayuda.add_command(label="Acerca de CNr", command=self.acerca_de)
        menu.add_cascade(label="Ayuda", menu=ayuda)
        raiz.config(menu=menu)
        raiz.bind("<Return>", lambda _e: self.copiar())

        self._sondear()
        raiz.after(100, self._arrancar)
        raiz.after(1500, self._comprobar_novedades)

    def _sobre(self, dentro: bool) -> None:
        if str(self.otro["state"]) != "disabled":
            self.otro.config(bg=VERDE_OSCURO if dentro else VERDE)

    def _sondear(self) -> None:
        """Run what the worker threads left in the queue."""
        self.raiz.after(50, self._sondear)  # first: a message box below must not stop the queue
        while True:
            try:
                tarea = self.cola.get_nowait()
            except queue.Empty:
                return
            tarea()

    def _config_ilegible(self) -> bool:
        """Say what is wrong with config.toml if it cannot be read: the dialog cannot fix that."""
        try:
            leer_conexion(self.ruta_config)
        except (OSError, ValueError) as exc:
            messagebox.showerror("CNr", str(exc), parent=self.raiz)
            return True
        return False

    def _conexion_completa(self) -> bool:
        try:
            con = leer_conexion(self.ruta_config)
        except (OSError, ValueError):
            return False
        return bool(str(con.get("servidor", "")).strip() and str(con.get("usuario", "")).strip())

    def _arrancar(self) -> None:
        """Saved connection: use it. First run: try Farmatic's own, quietly. Otherwise ask."""
        if self._config_ilegible():
            return
        if self._conexion_completa():
            self.buscar()
        elif detectar_con_farmatic(self.ruta_config):
            self._ocupado(True)

            def trabajo() -> None:
                try:
                    servidor, login = bd.detectar_servidor(), bd.login_farmatic()
                    if not (servidor and login):
                        raise LookupError("Farmatic no está configurado en este PC.")
                    conn = bd.conectar(_config_con(self.ruta_config, servidor, login[0]))
                except Exception:
                    self.cola.put(lambda: (self._ocupado(False), self.conexion()))
                    return
                self.cola.put(lambda: self._primera_vez(servidor, login[0], conn))

            threading.Thread(target=trabajo, daemon=True).start()
        else:
            self.conexion()

    def _primera_vez(self, servidor: str, usuario: str, conn) -> None:
        try:
            _crear_config(self.ruta_config)
            guardar_conexion(self.ruta_config, servidor, usuario)
        except Exception as exc:
            conn.close()
            self._ocupado(False)
            messagebox.showerror("CNr", str(exc), parent=self.raiz)
            return
        self.buscar(conn)

    # --- search ---------------------------------------------------------------
    def _ocupado(self, si: bool) -> None:
        self._activar(not si)
        if si:
            self.texto.set(VACIO)
            self.carga.place(in_=self.campo, relx=1.0, rely=0.5, anchor="e")
            self.carga.start()
        else:
            self.carga.stop()
            self.carga.place_forget()

    def _activar(self, si: bool) -> None:
        """One worker at a time: nothing that starts another can be used until it ends."""
        estado = "normal" if si else "disabled"
        self.copia.config(state=estado)
        self.otro.config(state=estado, bg=VERDE if si else VERDE_APAGADO)
        self.opciones.entryconfig("Conexión…", state=estado)
        self.raiz.config(cursor="" if si else "watch")

    def cerrar_conexion(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def buscar(self, conn=None) -> None:
        """A fresh search from the lowest code; `conn` is one just opened and tested."""
        self.cerrar_conexion()
        self._ocupado(True)

        def trabajo() -> None:
            nueva, sin_conexion = conn, False
            try:
                cfg = cargar(self.ruta_config)
                if nueva is None:
                    sin_conexion = True
                    nueva = bd.conectar(cfg)
                    sin_conexion = False
                resultado, error = bd.buscar(nueva, cfg), None
            except Exception as exc:
                resultado, error = None, exc
                if nueva is not None:
                    nueva.close()
                    nueva = None
            self.cola.put(lambda: self._fin(resultado, error, nueva, sin_conexion))

        threading.Thread(target=trabajo, daemon=True).start()

    def _fin(self, resultado, error, conn=None, sin_conexion=False) -> None:
        self._ocupado(False)
        self.conn = conn
        if error is not None:
            self.texto.set(VACIO)
            messagebox.showerror("CNr", str(error), parent=self.raiz)
            if sin_conexion:  # could not even connect: the fix is in the connection
                self.conexion()
            return
        self._recibir(resultado)
        if not self.libres:
            self.texto.set(VACIO)
            messagebox.showinfo("CNr", "No quedan códigos libres en el rango configurado.",
                                parent=self.raiz)
            return
        self.texto.set(f"{self.libres[0]:06d}")

    def _recibir(self, resultado: bd.Busqueda) -> None:
        self.libres, self.sin_revisar = resultado
        self.leidos = time.monotonic()
        n = len(self.sin_revisar)
        if n:
            self.nuevas.config(text="Hay 1 columna nueva sin revisar" if n == 1
                               else f"Hay {n} columnas nuevas sin revisar")
            self.nuevas.grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        else:
            self.nuevas.grid_remove()

    def _caducado(self) -> bool:
        return time.monotonic() - self.leidos > CADUCIDAD

    def siguiente(self) -> None:
        if not self._conexion_completa():
            self.conexion()
        elif len(self.libres) > 1 and not self._caducado():
            self.libres.pop(0)
            self.texto.set(f"{self.libres[0]:06d}")
        elif self.libres:
            self._mas(self.libres[0], self._fin_mas)
        else:
            self.buscar()

    def _mas(self, ultimo: int, fin) -> None:
        """Codes after `ultimo`, on the open connection: no «Conectando…». `fin` gets the result."""
        self._activar(False)

        def trabajo() -> None:
            conn = self.conn
            try:
                cfg = cargar(self.ruta_config)
                try:
                    if conn is None:
                        raise ConnectionError
                    resultado = bd.buscar(conn, cfg, despues_de=ultimo)
                except Exception:  # the connection went stale while idle: open it again once
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    conn = bd.conectar(cfg)
                    resultado = bd.buscar(conn, cfg, despues_de=ultimo)
                error = None
            except Exception as exc:
                resultado, error, conn = None, exc, None
            self.cola.put(lambda: self._mas_listo(resultado, error, conn, fin))

        threading.Thread(target=trabajo, daemon=True).start()

    def _mas_listo(self, resultado, error, conn, fin) -> None:
        self.conn = conn
        self._activar(True)
        if error is not None:
            messagebox.showerror("CNr", str(error), parent=self.raiz)
        else:
            fin(resultado)

    def _fin_mas(self, resultado) -> None:
        if not resultado.libres:
            messagebox.showinfo("CNr", "No quedan más códigos libres en el rango configurado.",
                                parent=self.raiz)
        else:
            self._recibir(resultado)
            self.texto.set(f"{self.libres[0]:06d}")

    def copiar(self) -> None:
        if not self.libres or str(self.copia["state"]) == "disabled":
            return
        if self._caducado():  # someone may have used the code since it was read
            mostrado = self.libres[0]
            self._mas(mostrado - 1, lambda resultado: self._copiar_comprobado(mostrado, resultado))
        else:
            self._copiar()

    def _copiar_comprobado(self, mostrado: int, resultado) -> None:
        self._fin_mas(resultado)
        if resultado.libres and resultado.libres[0] == mostrado:
            self._copiar()
        elif resultado.libres:
            messagebox.showinfo("CNr", f"El código {mostrado:06d} ya está cogido. El siguiente libre "
                                f"es {resultado.libres[0]:06d}: cópielo si le sirve.", parent=self.raiz)
        else:
            self.libres = []
            self.texto.set(VACIO)

    def _copiar(self) -> None:
        if self.libres:
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(f"{self.libres[0]:06d}")
            self.campo.select_range(0, "end")
            self.copia.config(text="✓")
            self.after(1000, lambda: self.copia.config(text="⧉"))

    def revisar_nuevas(self) -> None:
        """Ask what the new code columns hold; until answered, they count as taken codes."""
        claves = self.sin_revisar[:10]  # the answer covers only the columns shown
        if not claves or str(self.otro["state"]) == "disabled":
            return
        lista, resto = "\n".join(claves), len(self.sin_revisar) - len(claves)
        if resto:
            lista += f"\n\n(Hay {resto} más: CNr preguntará por ellas después.)"
        leer = messagebox.askyesnocancel(
            "CNr", f"Desde la última revisión han aparecido estas columnas:\n\n{lista}\n\n"
            "¿Alguna guarda códigos de artículos?\n\n"
            "Sí: CNr las seguirá teniendo en cuenta y no volverá a avisar.\n"
            "No: CNr dejará de leerlas (por ejemplo, si son códigos de clientes).\n"
            "Cancelar: decidir más tarde; mientras, se tienen en cuenta.",
            default="cancel", parent=self.raiz)
        if leer is None:
            return
        try:
            bd.marcar_revisadas(cargar(self.ruta_config), claves, leer)
        except Exception as exc:
            messagebox.showerror("CNr", str(exc), parent=self.raiz)
            return
        self.buscar()

    # --- menus ----------------------------------------------------------------
    def conexion(self) -> None:
        if not self._config_ilegible():
            Conexion(self)

    # --- updates --------------------------------------------------------------
    def _marca_sin_novedades(self) -> Path:
        return self.ruta_config.parent / "sin-actualizaciones"

    def _cambiar_novedades(self) -> None:
        marca = self._marca_sin_novedades()
        try:
            if self.buscar_novedades.get():
                marca.unlink(missing_ok=True)
                self._comprobar_novedades()
            else:
                marca.parent.mkdir(parents=True, exist_ok=True)
                marca.touch()
                self.novedad = None
                self.aviso.config(text="")
        except OSError as exc:
            messagebox.showerror("CNr", str(exc), parent=self.raiz)

    def _comprobar_novedades(self) -> None:
        """Ask GitHub in the background; any failure is silent."""
        if not (actualizar.disponible() and self.buscar_novedades.get()):
            return

        def trabajo() -> None:
            nueva = actualizar.buscar(__version__)
            if nueva:
                self.cola.put(lambda: self._hay_novedad(nueva))

        threading.Thread(target=trabajo, daemon=True).start()

    def _hay_novedad(self, nueva) -> None:
        self.novedad = nueva
        self.aviso.config(text="⬆")

    def actualizar(self) -> None:
        nueva = self.novedad
        if nueva is None or not messagebox.askyesno(
                "CNr", f"Hay una versión nueva de CNr ({nueva.version}).\n\n"
                "¿Descargarla e instalarla ahora? CNr se cerrará y volverá a abrirse.",
                parent=self.raiz):
            return
        self.aviso.config(text="…", cursor="")

        def trabajo() -> None:
            try:
                ruta, error = actualizar.descargar(nueva), None
            except Exception as exc:
                ruta, error = None, exc
            self.cola.put(lambda: self._instalar(ruta, error))

        threading.Thread(target=trabajo, daemon=True).start()

    def _instalar(self, ruta, error) -> None:
        if error is not None:
            self.aviso.config(text="⬆", cursor="hand2")
            messagebox.showerror("CNr", f"No se ha podido descargar la actualización.\n\n{error}",
                                 parent=self.raiz)
            return
        try:
            actualizar.instalar(ruta)
        except OSError as exc:
            self.aviso.config(text="⬆", cursor="hand2")
            messagebox.showerror("CNr", str(exc), parent=self.raiz)
            return
        self.raiz.destroy()

    def ayuda(self) -> None:
        Ayuda(self.raiz)

    def acerca_de(self) -> None:
        AcercaDe(self.raiz)


class AcercaDe(tk.Toplevel):
    """Name, version, one line on what it does, and the project link."""

    def __init__(self, raiz: tk.Tk) -> None:
        super().__init__(raiz)
        self.title("Acerca de CNr")
        self.resizable(False, False)
        self.transient(raiz)
        marco = ttk.Frame(self, padding=(32, 24, 32, 22))
        marco.grid()
        ttk.Label(marco, text="CNr", font=(FUENTE, 22, "bold"), foreground=TINTA).grid(
            row=0, column=0, sticky="w")
        ttk.Label(marco, text=f"Versión {__version__}", foreground="#6b6b6b",
                  font=(FUENTE, 10)).grid(row=1, column=0, sticky="w")
        ttk.Label(marco, text="Códigos nacionales libres para Farmatic.", font=(FUENTE, 11),
                  wraplength=320, justify="left").grid(row=2, column=0, sticky="w", pady=(16, 2))
        ttk.Label(marco, text="Solo lee: nunca escribe nada en Farmatic.", foreground="#555555",
                  font=(FUENTE, 10)).grid(row=3, column=0, sticky="w")
        ttk.Label(marco, text="Proyecto", font=(FUENTE, 10, "bold")).grid(
            row=4, column=0, sticky="w", pady=(18, 2))
        enlace = ttk.Label(marco, text=URL_PROYECTO.removeprefix("https://"), foreground=VERDE,
                           font=(FUENTE, 10, "underline"), cursor="hand2")
        enlace.grid(row=5, column=0, sticky="w")
        enlace.bind("<Button-1>", lambda _e: webbrowser.open(URL_PROYECTO))
        cerrar = ttk.Button(marco, text="Cerrar", command=self.destroy, default="active")
        cerrar.grid(row=6, column=0, sticky="e", pady=(22, 0))
        cerrar.focus_set()
        self.bind("<Return>", lambda _e: self.destroy())
        self.bind("<Escape>", lambda _e: self.destroy())
        centrar(self, raiz)
        self.grab_set()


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
        centrar(self, raiz)
        self.grab_set()


class Conexion(tk.Toplevel):
    """Server, user and password. Nothing runs by itself: «Detectar con Farmatic» fills the three
    fields on demand, «Borrar» forgets the connection at once (after asking), and «Guardar» only
    closes once the connection works.
    A typed password goes to Windows Credential Manager; a saved one shows as dots, never as text."""

    def __init__(self, ventana: Ventana) -> None:
        super().__init__(ventana.raiz)
        self.ventana = ventana
        self.title("Conexión")
        self.resizable(False, False)
        self.transient(ventana.raiz)

        con = leer_conexion(ventana.ruta_config)  # raw: a config without server or user does not load
        servidor, usuario = str(con.get("servidor", "")), str(con.get("usuario", ""))

        marco = ttk.Frame(self, padding=(24, 20, 24, 18))
        marco.grid()
        self.servidor = tk.StringVar(value=servidor)
        self.usuario = tk.StringVar(value=usuario)
        self.clave = tk.StringVar()
        entradas = []
        for fila, (etiqueta, variable, oculto) in enumerate(
                (("Servidor", self.servidor, ""), ("Usuario", self.usuario, ""),
                 ("Contraseña", self.clave, "•"))):
            ttk.Label(marco, text=etiqueta).grid(row=fila, column=0, sticky="w", pady=4)
            entrada = ttk.Entry(marco, textvariable=variable, show=oculto, width=30)
            entrada.grid(row=fila, column=1, sticky="ew", padx=(12, 0), pady=4)
            entradas.append(entrada)
        clave = entradas[2]
        # Placeholder dots: typing replaces them; left alone, the password is not changed.
        # Another server or user means another password, so the dots go.
        for variable in (self.servidor, self.usuario):
            variable.trace_add("write", lambda *_a: self.clave.get() == RELLENO and self.clave.set(""))
        clave.bind("<FocusIn>", lambda _e: clave.select_range(0, "end")
                   if self.clave.get() == RELLENO else None)

        acciones = ttk.Frame(marco)
        acciones.grid(row=3, column=1, sticky="w", padx=(12, 0), pady=(6, 0))
        self.boton_detectar = ttk.Button(acciones, text="Detectar con Farmatic", command=self.detectar)
        self.boton_detectar.grid(row=0, column=0)
        ttk.Button(acciones, text="Borrar", command=self.borrar).grid(row=0, column=1, padx=(8, 0))
        self.estado = ttk.Label(marco, text="", foreground="#5f6562")
        self.estado.grid(row=4, column=0, columnspan=2, sticky="w", pady=(14, 0))
        botones = ttk.Frame(marco)
        botones.grid(row=5, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(botones, text="Cancelar", command=self.destroy).grid(row=0, column=0)
        self.boton_guardar = ttk.Button(botones, text="Guardar", command=self.guardar,
                                        default="active")
        self.boton_guardar.grid(row=0, column=1, padx=(8, 0))
        self.bind("<Return>", lambda _e: self.guardar())
        self.bind("<Escape>", lambda _e: self.destroy())
        centrar(self, ventana.raiz)
        entradas[1 if servidor and not usuario else 0].focus_set()
        self.grab_set()
        if servidor and usuario:
            self._comprobar_clave()

    def _comprobar_clave(self) -> None:
        """Dots when a password is already available for this server and user (whether, never which)."""
        try:
            cfg = cargar(self.ventana.ruta_config)
            hay = bool(bd.clave_guardada(cfg) or bd.clave_de_farmatic(cfg) or bd.clave_de_botica(cfg))
        except Exception:
            hay = False
        if hay:
            self.clave.set(RELLENO)

    def detectar(self) -> None:
        """Fill the three fields from Farmatic's own settings on this PC."""
        self.boton_detectar.state(["disabled"])

        def trabajo() -> None:  # looks the server's name up on the network: may take seconds
            try:
                servidor, login = bd.detectar_servidor(), bd.login_farmatic()
            except Exception:
                servidor = login = None
            self.ventana.cola.put(lambda: self.winfo_exists() and self._detectado(servidor, login))

        threading.Thread(target=trabajo, daemon=True).start()

    def _detectado(self, servidor, login) -> None:
        self.boton_detectar.state(["!disabled"])
        if not (servidor and login):
            messagebox.showinfo("CNr", "En este PC no hay una conexión de Farmatic que se pueda "
                                "usar. Escriba el servidor, el usuario y la contraseña.", parent=self)
            return
        self.servidor.set(servidor)
        self.usuario.set(login[0])
        self.clave.set(RELLENO)  # Farmatic's password is read again on each connection

    def borrar(self) -> None:
        if messagebox.askyesno(
                "CNr", "Se borrarán el servidor, el usuario y la contraseña guardada, y CNr se "
                "quedará sin conexión hasta que la vuelva a configurar aquí. ¿Continuar?",
                parent=self):
            self._sin_conexion()

    def guardar(self) -> None:
        servidor = bd.normalizar_servidor(self.servidor.get())
        usuario, clave = self.usuario.get().strip(), self.clave.get()
        if not (servidor and usuario):
            messagebox.showerror("CNr", "Faltan el servidor o el usuario.", parent=self)
            return
        escrita = clave if clave and clave != RELLENO else None
        self.boton_guardar.state(["disabled"])
        self.estado.config(text="Probando la conexión…")
        self.config(cursor="watch")
        ruta = self.ventana.ruta_config

        def trabajo() -> None:
            try:
                conn, error = bd.conectar(_config_con(ruta, servidor, usuario), escrita), None
            except Exception as exc:
                conn, error = None, exc
            self.ventana.cola.put(lambda: self._probada(servidor, usuario, escrita, conn, error))

        threading.Thread(target=trabajo, daemon=True).start()

    def _probada(self, servidor, usuario, escrita, conn, error) -> None:
        if not self.winfo_exists():  # dialog closed meanwhile
            if conn is not None:
                conn.close()
            return
        self.config(cursor="")
        self.boton_guardar.state(["!disabled"])
        if error is not None:
            self.estado.config(text="")
            messagebox.showerror("CNr", str(error), parent=self)
            return
        ruta = self.ventana.ruta_config
        try:
            _crear_config(ruta)
            guardar_conexion(ruta, servidor, usuario)
            marcar_detectar(ruta, True)
            if escrita:
                bd.guardar_clave(cargar(ruta), escrita)
        except Exception as exc:
            conn.close()
            self.estado.config(text="")
            messagebox.showerror("CNr", str(exc), parent=self)
            return
        self.destroy()
        self.ventana.buscar(conn)

    def _sin_conexion(self) -> None:
        """Forget the connection and never fill it in by itself again."""
        ruta = self.ventana.ruta_config
        try:
            if ruta.exists():
                con = leer_conexion(ruta)
                if con.get("servidor") and con.get("usuario"):
                    bd.borrar_clave(Config(servidor=str(con["servidor"]), usuario=str(con["usuario"])))
                borrar_conexion(ruta)
            else:
                _crear_config(ruta)
            marcar_detectar(ruta, False)
        except Exception as exc:
            messagebox.showerror("CNr", str(exc), parent=self)
            return
        self.ventana.cerrar_conexion()
        self.ventana._recibir(bd.Busqueda([], []))
        self.ventana.texto.set(VACIO)
        self.destroy()


def _config_con(ruta: Path, servidor: str, usuario: str):
    """The configuration as it would be with this server and user, without saving it."""
    import tempfile

    origen = ruta if ruta.exists() else _recurso("config.ejemplo.toml")
    if origen is None:
        raise RuntimeError("Falta config.ejemplo.toml junto al programa.")
    fd, nombre = tempfile.mkstemp(suffix=".toml")
    os.close(fd)
    prueba = Path(nombre)
    try:
        shutil.copyfile(origen, prueba)
        guardar_conexion(prueba, servidor, usuario)
        cfg = cargar(prueba)
    finally:
        prueba.unlink(missing_ok=True)
    # Keep the real paths (reviewed-tables list) next to the real config.
    from dataclasses import replace
    return replace(cfg, ruta_revisadas=ruta.parent / cfg.ruta_revisadas.name)


def _crear_config(ruta: Path) -> None:
    """Copy the example config the first time."""
    if ruta.exists():
        return
    ejemplo = _recurso("config.ejemplo.toml")
    if ejemplo is None:
        raise RuntimeError("Falta config.ejemplo.toml junto al programa.")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ejemplo, ruta)


def abrir(ruta_config: Path) -> int:
    raiz = tk.Tk()
    Ventana(raiz, ruta_config)
    raiz.mainloop()
    return 0
