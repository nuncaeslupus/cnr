"""Small Tk window: shows the lowest free code, copies it, generates another."""

import shutil
import sys
import threading
import tomllib
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__, actualizar, bd
from .fuentes import borrar_conexion, cargar, guardar_conexion

URL_PROYECTO = "https://github.com/nuncaeslupus/cnr"
VACIO = ""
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
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


class Pulso(tk.Label):
    """«Conectando…» fading slowly between two greys: connecting is what takes the time."""

    CLARO, OSCURO = "#8fc7ab", "#1f8a5b"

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
        if icono:
            raiz.iconbitmap(default=str(icono))
        self.grid()

        self.libres: list[int] = []
        self.texto = tk.StringVar(value=VACIO)
        # A borderless read-only Entry: the code can also be selected and copied by hand.
        self.campo = tk.Entry(self, textvariable=self.texto, state="readonly", width=7,
                              justify="right", font=(FUENTE_CODIGO, 30), fg=TINTA,
                              readonlybackground=BLANCO, relief="flat", bd=0,
                              highlightthickness=0, selectbackground="#cfe6da",
                              selectforeground=TINTA)
        tk.Label(self, text="Código Nacional libre", font=(FUENTE, 9), fg="#8a8f8c", bg=BLANCO,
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
        # Loading text laid over the code's place, so the window never changes size.
        self.carga = Pulso(self)

        menu = tk.Menu(raiz)
        opciones = tk.Menu(menu, tearoff=0)
        opciones.add_command(label="Conexión…", command=self.conexion)
        opciones.add_command(label="Restablecer conexión…", command=self.restablecer)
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

        raiz.after(100, self._arrancar)
        raiz.after(1500, self._comprobar_novedades)

    def _sobre(self, dentro: bool) -> None:
        if str(self.otro["state"]) != "disabled":
            self.otro.config(bg=VERDE_OSCURO if dentro else VERDE)

    def _conexion_completa(self) -> bool:
        if not self.ruta_config.exists():
            return False
        try:
            con = tomllib.loads(self.ruta_config.read_text(encoding="utf-8")).get("conexion", {})
        except Exception:
            return False
        return bool(str(con.get("servidor", "")).strip() and str(con.get("usuario", "")).strip())

    def _arrancar(self) -> None:
        """Search at once when configured. The first time, take Farmatic's own server and login;
        ask only when they cannot be found."""
        if self._conexion_completa():
            self.buscar()
            return
        self._ocupado(True)

        def trabajo() -> None:
            servidor, login = bd.detectar_servidor(), bd.login_farmatic()
            self.raiz.after(0, lambda: self._primera_vez(servidor, login))

        threading.Thread(target=trabajo, daemon=True).start()

    def _primera_vez(self, servidor: str | None, login: tuple[str, str] | None) -> None:
        self._ocupado(False)
        if servidor and login:
            try:
                _crear_config(self.ruta_config)
                guardar_conexion(self.ruta_config, servidor, login[0])
            except Exception:
                self.conexion()
                return
            self.buscar()
        else:
            self.conexion()

    # --- search ---------------------------------------------------------------
    def _ocupado(self, si: bool) -> None:
        estado = "disabled" if si else "normal"
        self.copia.config(state=estado)
        self.otro.config(state=estado, bg=VERDE_APAGADO if si else VERDE)
        if si:
            self.texto.set(VACIO)
            self.carga.place(in_=self.campo, relx=1.0, rely=0.5, anchor="e")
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
        if not self._conexion_completa():
            self.conexion()
        elif len(self.libres) > 1:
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
                try:
                    self.raiz.after(0, lambda: self._hay_novedad(nueva))
                except (RuntimeError, tk.TclError):
                    pass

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
            self.raiz.after(0, lambda: self._instalar(ruta, error))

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

    def restablecer(self) -> None:
        """Forget server, user and saved password, as on a first run."""
        if not messagebox.askyesno(
                "CNr", "Se borrarán el servidor, el usuario y la contraseña guardada, "
                "como si CNr se abriera por primera vez. ¿Continuar?", parent=self.raiz):
            return
        try:
            if self.ruta_config.exists():
                try:
                    bd.borrar_clave(cargar(self.ruta_config))
                except ValueError:  # already without server or user: nothing stored for it
                    pass
                borrar_conexion(self.ruta_config)
        except Exception as exc:
            messagebox.showerror("CNr", str(exc), parent=self.raiz)
            return
        self.libres = []
        self.texto.set(VACIO)
        self.conexion()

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
    """Server, user and password. Server and user can be taken from Farmatic; a password typed
    here goes to Windows Credential Manager and is never shown."""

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

        marco = ttk.Frame(self, padding=(24, 20, 24, 20))
        marco.grid()
        self.servidor = tk.StringVar(value=servidor)
        self.usuario = tk.StringVar(value=usuario)
        self.clave = tk.StringVar()

        ttk.Label(marco, text="Servidor").grid(row=0, column=0, sticky="w", pady=4)
        self.lista = ttk.Combobox(marco, textvariable=self.servidor, width=26)
        self.lista.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        self.detectar = ttk.Button(marco, text="Detectar con Farmatic", command=self.buscar_servidores)
        self.detectar.grid(row=1, column=1, sticky="e", pady=(0, 6))
        for fila, (etiqueta, variable, oculto) in enumerate(
                (("Usuario", self.usuario, ""), ("Contraseña", self.clave, "•")), start=2):
            ttk.Label(marco, text=etiqueta).grid(row=fila, column=0, sticky="w", pady=4)
            entrada = ttk.Entry(marco, textvariable=variable, show=oculto, width=28)
            entrada.grid(row=fila, column=1, sticky="ew", padx=(12, 0), pady=4)
        # Placeholder dots: typing replaces them; left alone, the password is not changed.
        # Another user means another password, so the dots go.
        self.usuario.trace_add("write", lambda *_a: self.clave.get() == RELLENO and self.clave.set(""))
        entrada.bind("<FocusIn>", lambda _e: entrada.select_range(0, "end")
                     if self.clave.get() == RELLENO else None)
        botones = ttk.Frame(marco)
        botones.grid(row=4, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(botones, text="Cancelar", command=self.destroy).grid(row=0, column=0)
        ttk.Button(botones, text="Guardar", command=self.guardar, default="active").grid(
            row=0, column=1, padx=(8, 0))
        self.bind("<Return>", lambda _e: self.guardar())
        self.bind("<Escape>", lambda _e: self.destroy())
        centrar(self, ventana.raiz)
        self.lista.focus_set()
        self.grab_set()
        self.buscar_servidores(rellenar=not servidor, avisar=False)
        if servidor and usuario:
            self._comprobar_clave()

    def _comprobar_clave(self) -> None:
        """Show placeholder dots when a password is already available (only whether, never which)."""
        ruta = self.ventana.ruta_config

        def trabajo() -> None:
            try:
                cfg = cargar(ruta)
                hay = bool(bd.clave_guardada(cfg) or bd.clave_de_farmatic(cfg))
            except Exception:
                hay = False
            try:
                self.after(0, lambda: hay and not self.clave.get() and self.clave.set(RELLENO))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=trabajo, daemon=True).start()

    def buscar_servidores(self, rellenar: bool = True, avisar: bool = True) -> None:
        """Fill the server list in the background: Farmatic's own server first."""
        if not hasattr(bd, "listar_servidores"):
            return
        self.detectar.state(["disabled"])
        self.detectar.config(text="Buscando…")

        def trabajo() -> None:
            try:
                encontrados = bd.listar_servidores()
            except Exception:
                encontrados = []
            login = bd.login_farmatic() if rellenar else None
            try:
                self.after(0, lambda: self._servidores(encontrados, rellenar, avisar, login))
            except (RuntimeError, tk.TclError):  # dialog closed meanwhile
                pass

        threading.Thread(target=trabajo, daemon=True).start()

    def _servidores(self, encontrados: list[str], rellenar: bool, avisar: bool,
                    login: tuple[str, str] | None = None) -> None:
        if not self.winfo_exists():
            return
        self.detectar.state(["!disabled"])
        self.detectar.config(text="Detectar con Farmatic")
        self.lista.config(values=encontrados)
        if encontrados and rellenar:
            self.servidor.set(encontrados[0])
        if login:  # Farmatic's own user; its password is read again on each connection
            self.usuario.set(login[0])
            self.clave.set(RELLENO)
        elif not encontrados and avisar:
            messagebox.showinfo("CNr", "No se ha encontrado ningún servidor de Farmatic. "
                                "Escriba su nombre.", parent=self)

    def guardar(self) -> None:
        ruta = self.ventana.ruta_config
        try:
            _crear_config(ruta)
            guardar_conexion(ruta, bd.normalizar_servidor(self.servidor.get()), self.usuario.get())
            if self.clave.get() and self.clave.get() != RELLENO:
                bd.guardar_clave(cargar(ruta), self.clave.get())
        except Exception as exc:
            messagebox.showerror("CNr", str(exc), parent=self)
            return
        self.destroy()
        self.ventana.buscar()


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
