# CNr

Busca **códigos nacionales libres** para dar de alta artículos internos en Farmatic.
Muestra cada código con su dígito de control y lo copia con un doble clic.

Es **de solo lectura**: solo lanza `SELECT` con un login de solo lectura (`botica_ro`) y
se niega a conectarse con `sa`.

## Qué comprueba

Un código está libre si no aparece en ninguna de las `[[fuentes]]` de `config.toml`
(por defecto `Articu`, `Impor`, `Sinonimo` (también como EAN 847000…) y `ArticuMonoDosis`).
Solo busca dentro del rango `[busqueda]` (por defecto 1-99999, el de los códigos internos).

**Tablas nuevas.** Cada búsqueda revisa también los metadatos de las bases de
`[descubrir]` y avisa si hay columnas con aspecto de código (`*codigo*`, `*ean*`…) que no
estén ni en `[[fuentes]]` ni en `ignorar`. Así una base externa nueva no pasa
desapercibida: se añade a una lista o a la otra.

## Instalación

1. Ejecutar `CNr-instalador-<versión>.exe` (crea el acceso directo y
   `C:\ProgramData\CNr\config.toml`).
2. Editar `config.toml`: el nombre del servidor.
3. Abrir CNr → *Opciones* → *Guardar contraseña…* (se guarda en el Administrador de
   credenciales de Windows, nunca en el fichero).

## Línea de órdenes

```
python -m cnr buscar          # lista de códigos libres
python -m cnr descubrir       # columnas con códigos sin revisar (sale con 1 si hay)
python -m cnr guardar-clave
```

## Desarrollo

```
pip install -e ".[dev]"
pytest
instalador\construir.ps1      # en Windows: exe e instalador
```

Historia: CNr 0.1 (2016, Python 2.7) calculaba mal el dígito de control en la mayoría de
códigos y usaba `sa`; esta versión lo sustituye.
