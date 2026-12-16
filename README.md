# CNr

Busca **códigos nacionales libres** para dar de alta artículos internos en Farmatic.
Al abrirse muestra el código libre más bajo; ⧉ lo copia y *Generar otro* da el siguiente.

Es **de solo lectura**: solo lanza `SELECT`. Funciona con el usuario de SQL Server que
tenga la farmacia (el de Farmatic suele ser `sa`); si se puede, mejor uno de solo lectura.

## Qué comprueba

Un código está libre si no aparece en ninguna de las `[[fuentes]]` de `config.toml`
(por defecto `Articu`, `Impor`, `Sinonimo` (también como EAN 847000…) y `ArticuMonoDosis`).
Solo busca dentro del rango `[busqueda]` (por defecto 1-99999, el de los códigos internos).

**Tablas nuevas.** La primera vez, CNr guarda una foto de las tablas que tienen columnas
con aspecto de código (`tablas-revisadas.txt`, junto a `config.toml`). Si después aparece
una tabla nueva (por ejemplo una base externa tras una actualización de Farmatic), sus
columnas de código se tienen en cuenta solas, sin preguntar.

## Instalación

1. Ejecutar `CNr-instalador-<versión>.exe` (crea el acceso directo y
   `C:\ProgramData\CNr\config.toml`).
2. Abrir CNr → *Opciones* → *Conexión…*: servidor, usuario (`botica_ro`) y contraseña.
   Si el equipo ya tiene Botica Suite configurado, la contraseña no hace falta: CNr usa la
   que Botica guarda cifrada. La contraseña se guarda en el Administrador de credenciales
   de Windows, nunca en el fichero.

## Línea de órdenes

```
python -m cnr buscar          # lista de códigos libres
python -m cnr descubrir       # tablas nuevas con códigos (sale con 1 si hay)
python -m cnr descubrir --aceptar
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
