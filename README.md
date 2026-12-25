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

La contraseña de Farmatic solo se usa con el servidor que Farmatic usa en ese PC; para otro
servidor hay que escribirla. La conexión va cifrada, pero por defecto no comprueba el
certificado (`confiar_certificado`), porque el SQL Server de una farmacia suele tener uno
autofirmado. Si el suyo tiene un certificado válido, póngalo en `false`.

## Actualizaciones

Al abrirse, CNr pregunta a GitHub si hay una versión nueva; es la única conexión a internet
que hace, y solo envía esa consulta. Si la hay, aparece una flecha ⬆ junto al código: al
pulsarla pide confirmación, descarga el instalador, comprueba que lleva la firma del autor y
que no ha cambiado, lo instala y vuelve a abrir CNr (también si se cancela el permiso de Windows). Sin red no pasa nada. Se desactiva
en **Opciones › Buscar actualizaciones**.

## Qué comprueba

Un código está libre si no aparece en ninguna de las tablas donde Farmatic guarda códigos:
`Articu`, `Impor` (bases externas), `Sinonimo`,
`ArticuMonoDosis`, `GS1Registro` y el catálogo del Consejo. La lista va dentro del programa,
así que se corrige con las actualizaciones. En cada columna reconoce el código con 6 cifras,
con 7 (con dígito de control) y como EAN 847000…

En `config.toml` se puede cambiar el rango (`[busqueda]`, por defecto 1-99999, el de los códigos
internos), añadir tablas (`[[fuentes]]`) o dejar de leer alguna (`ignorar`).

**Columnas nuevas.** La primera vez, CNr da por revisadas las columnas con aspecto de código que
ya existen y guarda la lista (`tablas-revisadas.txt`, junto a `config.toml`, con una copia
`.bak`). Si después aparece otra, por ejemplo una base externa tras una actualización de
Farmatic, CNr la tiene en cuenta sola y lo avisa en la ventana. No hay que hacer nada: al pulsar
el aviso se ve la lista y el aviso desaparece. Si una de esas columnas no guarda códigos de
artículos y oculta códigos libres, se puede añadir a `ignorar`.

**Lecturas sin bloqueo.** CNr lee con `NOLOCK` para no frenar nunca a Farmatic. A cambio, un
artículo que se esté guardando en ese mismo instante puede no verse.

**Dígito de control.** El séptimo dígito del código nacional es el dígito de control del
EAN-13 `847000` + código. CNr lo calcula así y las pruebas lo comprueban con todos los
códigos posibles.

## Línea de órdenes

```
python -m cnr buscar          # lista de códigos libres
python -m cnr descubrir       # columnas nuevas con códigos (sale con 1 si hay)
python -m cnr descubrir --aceptar   # las da por revisadas y deja de leerlas
python -m cnr guardar-clave
python -m cnr farmatic        # qué valores de conexión de Farmatic ve (solo nombres, nunca la contraseña)
```

## Desarrollo

Requiere Python 3.11 o posterior.

```
pip install -e ".[dev]"
pytest                        # las de la ventana necesitan pantalla (en Linux, xvfb-run)
ruff check
instalador\construir.ps1      # en Windows: exe y, si está Inno Setup, el instalador
```

**Publicar una versión.** Se sube `__version__` en `cnr/__init__.py`, se fusiona y se crea
la etiqueta `v<versión>` en ese commit de `main`. GitHub Actions ejecuta las pruebas, construye
el instalador y lo publica en *Releases* con un certificado de procedencia, que se comprueba con
`gh attestation verify CNr-instalador-<versión>.exe --repo nuncaeslupus/cnr`.

**Firma de las actualizaciones.** CNr solo instala una versión cuya huella esté firmada con la
clave privada del autor; la pública va en `CLAVE_PUBLICA`, en `cnr/actualizar.py`. Sin clave no se
puede publicar. Para crearla, una sola vez y fuera de la carpeta del repositorio:

```
openssl genrsa -out cnr-firma.pem 3072
openssl rsa -in cnr-firma.pem -noout -modulus    # lo que sigue a «Modulus=» es CLAVE_PUBLICA
```

El contenido de `cnr-firma.pem` se guarda como secreto `CNR_CLAVE_FIRMA` en el entorno `publicar`
del repositorio (*Settings › Environments*), con su autor como revisor obligatorio. Guarde también
una copia fuera de GitHub: si se pierde, las copias instaladas no podrán actualizarse solas.

**Dependencias del instalador.** Están fijadas en `instalador/requirements.txt`. Tras cambiar
`pyproject.toml`: `uv pip compile pyproject.toml --extra dev --universal --python-version 3.12
--generate-hashes -o instalador/requirements.txt`.

## Historia

CNr 0.1 (2016, Python 2.7) calculaba mal el dígito de control en la mayoría de códigos y se
conectaba con una contraseña escrita en el propio programa. Esta versión lo sustituye
por completo.

## Licencia

[MIT](LICENSE) © 2026 Ivan Marcos.
