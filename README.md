![CNr](docs/cnr-demo.gif)

# CNr

Busca **códigos nacionales libres** para dar de alta artículos internos en Farmatic.
Al abrirse muestra el código libre más bajo; ⧉ lo copia y *Generar otro* da el siguiente.

Es **de solo lectura**: solo lanza `SELECT`. La primera vez se conecta sola con el servidor,
el usuario y la contraseña que Farmatic usa en ese PC (los lee del registro en cada conexión
y no los guarda en ningún sitio). Si se prefiere otro usuario, por ejemplo uno de solo
lectura, se escribe en *Opciones › Conexión*.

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
2. Abrir CNr. Si en el PC está Farmatic, no hay que configurar nada. Si no lo encuentra,
   abre *Conexión*: servidor, usuario y contraseña. La contraseña se guarda en el
   Administrador de credenciales de Windows, nunca en el fichero.
3. *Opciones › Restablecer conexión…* lo deja como recién instalado.

## Línea de órdenes

```
python -m cnr buscar          # lista de códigos libres
python -m cnr descubrir       # tablas nuevas con códigos (sale con 1 si hay)
python -m cnr descubrir --aceptar
python -m cnr guardar-clave
python -m cnr farmatic        # qué valores de login de Farmatic ve (solo nombres, nunca la contraseña)
```

## Desarrollo

```
pip install -e ".[dev]"
pytest
instalador\construir.ps1      # en Windows: exe e instalador
```

Historia: CNr 0.1 (2016, Python 2.7) calculaba mal el dígito de control en la mayoría de
códigos y usaba `sa`; esta versión lo sustituye.
