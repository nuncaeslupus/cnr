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

        self.boton = ttk.Button(self, text="Buscar", command=self.buscar, default="active")
        self.boton.grid(row=0, column=0, sticky="n", padx=(0, 10))
        self.lista = tk.Listbox(self, width=14, height=12, font=("Consolas", 12))
        self.lista.grid(row=0, column=1)
        barra = ttk.Scrollbar(self, orient="vertical", command=self.lista.yview)
        barra.grid(row=0, column=2, sticky="ns")
        self.lista.config(yscrollcommand=barra.set)
        self.lista.bind("<Double-Button-1>", self.copiar)
        self.estado = ttk.Label(self, text="Doble clic en un código para copiarlo.", wraplength=260)
        self.estado.grid(row=1, column=0, columnspan=3, pady=(8, 0), sticky="w")

        menu = tk.Menu(raiz)
        opciones = tk.Menu(menu, tearoff=0)
        opciones.add_command(label="Guardar contraseña…", command=self.pedir_clave)
        opciones.add_command(label="Revisar tablas nuevas", command=self.revisar)
        opciones.add_separator()
        opciones.add_command(label="Salir", command=raiz.destroy)
        menu.add_cascade(label="Opciones", menu=opciones)
        raiz.config(menu=menu)
        raiz.bind("<Return>", lambda _e: self.buscar())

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
            libres, sin_revisar = res
            self.lista.delete(0, "end")
            for cn in libres:
                self.lista.insert("end", f" {formatear(cn)}")
            texto = f"{len(libres)} códigos libres. Doble clic para copiar."
            if sin_revisar:
                texto += f"\n¡Atención! {len(sin_revisar)} tablas nuevas con códigos (Opciones)."
            self.estado.config(text=texto)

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

    def copiar(self, _evento) -> None:
        sel = self.lista.curselection()
        if sel:
            codigo = self.lista.get(sel[0]).strip()
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(codigo.split(".")[0])
            self.estado.config(text=f"Copiado {codigo.split('.')[0]} (sin dígito de control).")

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
