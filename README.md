# CNr

![CNr](docs/cnr-demo.gif)

**Códigos nacionales libres para Farmatic.** CNr busca el código nacional libre más bajo
para dar de alta un artículo propio en Farmatic sin que choque con ningún código que ya
exista: artículos, bases externas, sinónimos y el catálogo del Consejo.

- Al abrirse ya muestra un código; ⧉ lo copia y **Generar otro** da el siguiente.
- **Solo lee.** Únicamente lanza `SELECT`: nunca escribe nada en Farmatic.
- **Sin configurar.** En un PC con Farmatic usa la misma conexión que Farmatic.

## Descargar e instalar

1. Descargue el [instalador de la última versión](https://github.com/nuncaeslupus/cnr/releases/latest/download/CNr-instalador.exe)
   (o elija otra en [versiones publicadas](https://github.com/nuncaeslupus/cnr/releases)).
2. Ejecútelo. Crea el acceso directo en el menú Inicio (y, si se marca, en el escritorio)
   y el fichero de configuración `C:\ProgramData\CNr\config.toml`.
3. Abra CNr. En un PC con Farmatic no hay que configurar nada.

Requiere Windows 10 o posterior y el controlador ODBC de SQL Server, que ya está en los PC
con Farmatic.

## Conexión

La primera vez CNr prueba, sin preguntar, con el servidor, el usuario y la contraseña que
usa Farmatic en ese PC. Si conecta, lo guarda y no vuelve a preguntar; la contraseña de
Farmatic la vuelve a leer en cada conexión y no la guarda en ningún sitio. Si no conecta,
abre **Opciones › Conexión** vacío.

En **Opciones › Conexión** nada se pone en marcha solo:

- **Detectar con Farmatic** rellena servidor, usuario y contraseña con los de Farmatic.
- **Guardar** prueba la conexión y solo se cierra si funciona. Una contraseña escrita a mano
  se guarda cifrada en el Administrador de credenciales de Windows, nunca en el fichero; si
  ya hay una, el campo muestra puntos y, si no se toca, no cambia.
- **Borrar** olvida el servidor, el usuario y la contraseña guardada, y CNr se queda sin
  conexión (no la vuelve a detectar sola) hasta que se configure de nuevo.

## Actualizaciones

Al abrirse, CNr pregunta a GitHub si hay una versión nueva; es la única conexión a internet
que hace, y solo envía esa consulta. Si la hay, aparece una flecha ⬆ junto al código: al
pulsarla pide confirmación, descarga el instalador, comprueba su huella SHA-256 con la que
se publicó junto a él, lo instala y vuelve a abrir CNr. Sin red no pasa nada. Se desactiva
en **Opciones › Buscar actualizaciones**.

## Qué comprueba

Un código está libre si no aparece en ninguna de las `[[fuentes]]` de `config.toml`. Por
defecto son `Articu`, `Impor` (bases externas), `Sinonimo` (también como EAN 847000…),
`ArticuMonoDosis` y el catálogo del Consejo. Solo busca dentro del rango `[busqueda]`
(por defecto 1-99999, el de los códigos internos).

**Tablas nuevas.** La primera vez, CNr guarda una lista de las tablas que tienen columnas
con aspecto de código (`tablas-revisadas.txt`, junto a `config.toml`). Si después aparece
una tabla nueva, por ejemplo una base externa tras una actualización de Farmatic, sus
columnas de código se tienen en cuenta solas.

**Dígito de control.** El séptimo dígito del código nacional es el dígito de control del
EAN-13 `847000` + código. CNr lo calcula así y las pruebas lo comprueban con todos los
códigos posibles.

## Línea de órdenes

```
python -m cnr buscar          # lista de códigos libres
python -m cnr descubrir       # tablas nuevas con códigos (sale con 1 si hay)
python -m cnr descubrir --aceptar
python -m cnr guardar-clave
python -m cnr farmatic        # qué valores de conexión de Farmatic ve (solo nombres, nunca la contraseña)
```

## Desarrollo

Requiere Python 3.11 o posterior.

```
pip install -e ".[dev]"
pytest
instalador\construir.ps1      # en Windows: exe y, si está Inno Setup, el instalador
```

**Publicar una versión.** Se sube `__version__` en `cnr/__init__.py`, se fusiona y se crea
la etiqueta `v<versión>` en ese commit. GitHub Actions ejecuta las pruebas, construye el
instalador y lo publica en *Releases*.

## Historia

CNr 0.1 (2016, Python 2.7) calculaba mal el dígito de control en la mayoría de códigos y se
conectaba con una contraseña escrita en el propio programa. Esta versión lo sustituye
por completo.

## Licencia

[MIT](LICENSE) © 2026 Ivan Marcos.
