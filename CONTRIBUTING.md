# Cómo contribuir

Gracias por tu interés en el gemelo digital de riego. Se aceptan errores, propuestas, documentación y código, en español o en inglés.

## Antes de empezar

- **Errores e ideas:** abre un *issue* con la plantilla que corresponda.
- **Cambios grandes** (un modelo nuevo, cambios en la API o en la base de datos): abre antes un *issue* para acordar el enfoque.
- **Fallos de seguridad:** no abras un *issue* público; sigue [SECURITY.md](SECURITY.md).

Al participar aceptas el [código de conducta](CODE_OF_CONDUCT.md).

## Preparar el entorno

Hace falta Python 3.12. Node es opcional: sin él se omiten las pruebas de JavaScript.

Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe arranque.py
```

Linux o macOS:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python arranque.py
```

## Pruebas

Ejecútalas antes de enviar un cambio:

```bash
python -m unittest discover
```

Si corriges un error, añade una prueba que falle sin tu cambio. Las pruebas no consultan Internet: simula el clima como en `test_gemelo.py`.

## Criterios del proyecto

- El servidor usa la biblioteca estándar de Python más `wntr`, y la interfaz es JavaScript sin *frameworks*. Justifica cualquier dependencia nueva.
- Los textos de la interfaz van en español y sin jerga; los términos técnicos se explican en el glosario (`ayuda.js`).
- El gemelo nunca inventa datos: si falta una lectura o el clima, lo dice.
- Indica la fuente y la licencia de cualquier dato, fórmula o código de terceros.
- Si el cambio lo nota el usuario, añádelo a [CHANGELOG.md](CHANGELOG.md).

La arquitectura y la API están en [DOCUMENTACION_TECNICA.md](DOCUMENTACION_TECNICA.md).

## Enviar el cambio

1. Crea una rama a partir de `main`.
2. Haz *commits* pequeños, con un mensaje que explique el porqué.
3. Abre un *pull request* y rellena la plantilla.

Tu contribución se publica con la [licencia MIT](LICENSE) del proyecto.
