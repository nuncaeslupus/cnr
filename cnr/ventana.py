"""Small Tk window: search, list of free codes, copy one with a double click."""

import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from . import __version__, bd
from .codigos import formatear
from .fuentes import cargar


class Ventana(ttk.Frame):
    def __init__(self, raiz: tk.Tk, ruta_config: Path) -> None:
        super().__init__(raiz, padding=10)
        self.raiz, self.ruta_config = raiz, ruta_config
        raiz.title(f"CNr {__version__}: códigos libres")
        raiz.resizable(False, False)
        self.grid()

        self.libres: list[int] = []
        self.codigo = ttk.Label(self, text="······", font=("Consolas", 28, "bold"), anchor="center")
        self.codigo.grid(row=0, column=0, columnspan=2, pady=(0, 8))
        self.boton = ttk.Button(self, text="Copiar", command=self.copiar, default="active")
        self.boton.grid(row=1, column=0, sticky="ew", padx=(0, 5))
        self.otro = ttk.Button(self, text="Otro", command=self.siguiente)
        self.otro.grid(row=1, column=1, sticky="ew")
        self.estado = ttk.Label(self, text="", wraplength=240)
        self.estado.grid(row=2, column=0, columnspan=2, pady=(8, 0), sticky="w")

        menu = tk.Menu(raiz)
        opciones = tk.Menu(menu, tearoff=0)
        opciones.add_command(label="Buscar de nuevo", command=self.buscar)
        opciones.add_command(label="Revisar tablas nuevas", command=self.revisar)
        opciones.add_separator()
        opciones.add_command(label="Contraseña (solo en PCs sin Botica Suite)…",
                             command=self.pedir_clave)
        opciones.add_separator()
        opciones.add_command(label="Salir", command=raiz.destroy)
        menu.add_cascade(label="Opciones", menu=opciones)
        raiz.config(menu=menu)
        raiz.bind("<Return>", lambda _e: self.copiar())
        raiz.after(100, self.buscar)

    def _en_segundo_plano(self, trabajo, al_terminar) -> None:
        self.boton.state(["disabled"])
        self.estado.config(text="Consultando…")

        def ejecutar() -> None:
            try:
                resultado, error = trabajo(), None
            except Exception as exc:
                resultado, error = None, exc
            self.raiz.after(0, lambda: self._fin(resultado, error, al_terminar))

        threading.Thread(target=ejecutar, daemon=True).start()

    def _fin(self, resultado, error, al_terminar) -> None:
        self.boton.state(["!disabled"])
        if error is not None:
            self.estado.config(text="Error.")
            messagebox.showerror("CNr", str(error))
        else:
            al_terminar(resultado)

    def buscar(self) -> None:
        def trabajo():
            cfg = cargar(self.ruta_config)
            conn = bd.conectar(cfg)
            try:
                return bd.buscar(conn, cfg), bd.descubrir(conn, cfg)
            finally:
                conn.close()

        def mostrar(res) -> None:
            self.libres, sin_revisar = res
            self._mostrar_primero()
            if sin_revisar:
                self.estado.config(
                    text=f"¡Atención! {len(sin_revisar)} tablas nuevas con códigos (Opciones).")

        self._en_segundo_plano(trabajo, mostrar)

    def revisar(self) -> None:
        def trabajo():
            cfg = cargar(self.ruta_config)
            conn = bd.conectar(cfg)
            try:
                return bd.descubrir(conn, cfg)
            finally:
                conn.close()

        def mostrar(tablas: list[str]) -> None:
            self.estado.config(text="Revisión terminada.")
            if not tablas:
                messagebox.showinfo("CNr", "No hay tablas nuevas con códigos.")
                return
            aceptar = messagebox.askyesno(
                "CNr",
                "Estas tablas han aparecido después de la última revisión y parecen guardar "
                "códigos. Si alguna guarda códigos de artículo, añádala a [[fuentes]] en "
                "config.toml.\n\n"
                + "\n".join(tablas[:40])
                + ("\n…" if len(tablas) > 40 else "")
                + "\n\n¿Marcarlas como revisadas?",
            )
            if aceptar:
                self._en_segundo_plano(self._aceptar, lambda _r: self.estado.config(
                    text="Tablas marcadas como revisadas."))

        self._en_segundo_plano(trabajo, mostrar)

    def _aceptar(self) -> None:
        cfg = cargar(self.ruta_config)
        conn = bd.conectar(cfg)
        try:
            bd.aceptar_nuevas(conn, cfg)
        finally:
            conn.close()

    def _mostrar_primero(self) -> None:
        if not self.libres:
            self.codigo.config(text="······")
            self.estado.config(text="No quedan códigos libres en el rango configurado.")
            return
        self.codigo.config(text=formatear(self.libres[0]))
        self.estado.config(text="Copiar copia las 6 cifras, sin el dígito de control.")

    def siguiente(self) -> None:
        if len(self.libres) > 1:
            self.libres.pop(0)
            self._mostrar_primero()
        else:
            self.buscar()

    def copiar(self) -> None:
        if self.libres:
            codigo = f"{self.libres[0]:06d}"
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(codigo)
            self.estado.config(text=f"Copiado {codigo}.")

    def pedir_clave(self) -> None:
        try:
            cfg = cargar(self.ruta_config)
        except Exception as exc:
            messagebox.showerror("CNr", str(exc))
            return
        clave = simpledialog.askstring(
            "CNr", f"Contraseña de {cfg.usuario} en {cfg.servidor}:", show="*", parent=self.raiz
        )
        if clave:
            bd.guardar_clave(cfg, clave)
            self.estado.config(text="Contraseña guardada.")


def abrir(ruta_config: Path) -> int:
    raiz = tk.Tk()
    if not ruta_config.exists():
        raiz.withdraw()
        messagebox.showerror("CNr", f"No existe la configuración:\n{ruta_config}")
        return 2
    Ventana(raiz, ruta_config)
    raiz.mainloop()
    return 0
