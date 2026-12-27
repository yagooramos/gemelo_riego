# Gemelo digital de riego

**Versión 0.19.0.** Proyecto de Yago Ramos para la asignatura Gemelos Digitales (UIE). La memoria del proyecto está en [docs/](docs/00_INDICE.md).

> **In English:** a digital twin for farm irrigation. Design the network in 3D, check pressure with EPANET 2.2, schedule irrigation with the FAO-56 water balance and Open-Meteo weather, and correct the soil state with your sensor readings. It runs locally (Python 3.12, no JavaScript framework). It has been tested against a simulated farm, not yet with real field equipment. The interface and docs are in Spanish; issues and pull requests in English are welcome.

Con esta aplicación diseñas el riego de una finca en 3D y compruebas con **EPANET 2.2** que la presión llega a cada zona. Después, con el **balance hídrico FAO-56** y el **clima real** de Open-Meteo, calculas cuánto y cuándo regar cada cultivo. Si subes las lecturas de tus sensores, el gemelo corrige con ellas el estado del suelo, ajusta su modelo y avisa de averías.

**El gemelo se puede poner en marcha.** Así se ejecuta solo y se conecta con la finca en los dos sentidos:

- un equipo de campo le envía las lecturas por una API;
- el gemelo mide cuánto se parece a la finca y decide el riego;
- el equipo recoge sus órdenes y confirma cada riego con los litros medidos.

Todavía no se ha probado con equipos reales: el bucle completo se comprueba con una **finca simulada** que habla con el gemelo por la misma API. Cómo está hecho y cómo se ha validado: [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md).

## Abrirla

1. Haz doble clic en **`Iniciar_Gemelo.cmd`**. La primera vez prepara Python y las dependencias; tarda unos minutos.
2. Se abre el navegador en `http://127.0.0.1:8765/`.
3. Deja abierta la ventana negra «Gemelo de riego - no cierres esta ventana mientras lo uses». Para terminar, ciérrala.

En Linux o macOS, con Python 3.12:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python arranque.py
```

Si ya había un gemelo abierto, el iniciador lo detecta:

- si es **este mismo código**, solo abre el navegador;
- si es **otra versión**, la cierra y abre esta.

Una pestaña que se quedó abierta con archivos de otra versión muestra un aviso con el botón **Recargar**.

## Crear tu finca en 3 pasos

En la portada, pulsa **Crear finca nueva**. El asistente hace tres preguntas y muestra la finca en planta mientras contestas:

1. **Medidas.** Nombre, largo y ancho en metros. La finca se divide sola en bloques de un tamaño redondo; cada bloque tiene una sola altura. Si quieres otro tamaño, está en «Avanzado».
2. **Terreno.** **Llano**, **en pendiente** (desnivel total y hacia dónde sube) o **en bancales** (número de escalones y altura de cada uno). Luego puedes retocar bloque a bloque.
3. **Riego.** Número de zonas, cultivo y la esquina donde están el depósito y la bomba. La vista previa dibuja las zonas y las tuberías que se van a crear.

Con **Crear mi finca**, el asistente coloca el depósito y la bomba en esa esquina, reparte la finca en zonas y las une con tuberías por un pasillo junto al borde. El caudal de cada zona sale de su superficie. La bomba se elige **calculando la red**: entre las que dan la presión con margen en todas las zonas, la que gasta menos energía. «¿Qué bomba conviene?», en el paso 4, sigue la misma regla. La finca se guarda y se abre en «Diseñar el riego», lista para pulsar **Calcular**.

Si prefieres colocarlo todo a mano, pulsa **Prefiero dibujar el riego yo**: se crea solo el terreno.

Cada término técnico lleva un **?** que explica qué es. El botón **?** de la cabecera abre la guía rápida y el **glosario**, con buscador.

## Los cinco pasos

La barra de pasos está siempre arriba y se puede saltar entre pasos en cualquier orden. Cada paso hecho lleva ✓, según el estado real de la finca.

| Paso | Qué haces | Qué obtienes |
|---|---|---|
| **1 · Inicio** | Abres una de tus fincas, un ejemplo o creas una nueva con el asistente. | Tus fincas y los ejemplos, con su maqueta 3D. |
| **2 · Definir alturas** | Eliges una forma rápida (llano, pendiente o bancales) o seleccionas bloques y les das altura. Puedes deshacer, rehacer y cambiar las dimensiones. | El relieve: bancales y pendientes. |
| **3 · Diseñar el riego** | Dibujas zonas, colocas depósito y bomba y los unes con tuberías: con la herramienta Tubería, pulsa la bomba y luego cualquier punto de la zona. **Conectar todo** une de una vez las zonas sueltas. En Propiedades ves lo básico de cada elemento; lo técnico está plegado en «Avanzado». Los cambios se aplican al salir de cada campo. | Una red lista para calcular: la banda «Siguiente paso» dice qué falta. |
| **4 · Calcular** | Eliges la bomba, la duración y el agua máxima, y pulsas **Calcular**. | Si la presión llega a cada zona (semáforo verde, ámbar o rojo), la lámina en mm/h, el coste de cada riego y la bomba que conviene. |
| **5 · Gemelo** | Fijas la ubicación de la finca (coordenadas o enlace de Google Maps) y eliges una pestaña. | Ver la tabla siguiente. |

Arriba del paso 5, **Hoy en tu finca** resume cómo está la finca ahora: el tiempo, el depósito, el agua útil que queda en cada zona, su próximo riego y las **alertas** (estrés próximo, falta de caudal, lluvia que permite aplazar un riego, depósito escaso, presión fuera de rango, calor, helada). «Ver» lleva la maqueta a la zona y la hora de cada alerta. El gemelo se calcula solo al abrir el paso si la finca tiene ubicación.

Al reproducir el gemelo, la maqueta 3D **vive con los datos**: el sol sale y se pone según la fecha y la ubicación, llueve cuando lo da la previsión, el agua corre por las tuberías de las zonas que riegan, el suelo se moja al pie de las plantas y los cultivos amarillean si les falta agua. Si el equipo va lento, elige **Calidad: Ligera** en el reproductor o en «Opciones de la vista».

Las pestañas del paso 5:

| Pestaña | Qué hace |
|---|---|
| **Programa de 7 días** | Simula cada zona con los últimos 14 días de clima y la previsión de 7. Propone cuándo y cuánto regar y dice si el caudal basta. |
| **Sensores** | Sube las lecturas de tus sondas de humedad, caudalímetros y pluviómetro (CSV o desde un equipo). El gemelo usa el riego y la lluvia medidos, corrige el suelo con la sonda (filtro de Kalman, con su incertidumbre), ajusta el modelo a tu finca y avisa de fugas, goteros atascados y sondas que fallan. «Probar con sensores simulados» lo enseña sin sensores. |
| **En marcha** | El gemelo funcionando solo. Muestra el nivel de integración (modelo, sombra o gemelo digital) según los datos que van y vuelven de verdad, y el modo asesor (tú apruebas cada riego) o automático (con enclavamientos de seguridad). Incluye la salud del gemelo (cuánto acierta al predecir 24 h), las órdenes de riego, los equipos de campo con su clave, el registro (CSV) y la exportación W3C SOSA/SSN. **Probar con una finca simulada** lo enseña sin equipos. |
| **Comparar estrategias** | Simula un día con dos estrategias para las mismas zonas, el mismo depósito y la misma bomba: un **temporizador** (minutos fijos por zona y hora) y un **control por humedad**. Termina con una frase de conclusión. |
| **Ejemplo con datos reales** | Solo en el ejemplo de Arnesano. Contrasta el modelo con las sondas de humedad de dos fincas publicadas: Arnesano (Italia, 2025) y Paraguay (2022). |

Los ejemplos se abren como **copia sin guardar**: el original no cambia. La copia pasa a «Mis fincas» al pulsar **Guardar**, o al calcular, porque el resultado necesita una finca guardada; en ese caso un aviso lo indica.

«Esta finca», en la cabecera, sirve para:

- renombrar la finca;
- ver los cálculos anteriores;
- exportar o importar el diseño;
- eliminar la finca. Desaparece de «Mis fincas», pero sus revisiones se conservan en la base de datos local.

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| Aparece una versión antigua o botones que ya no existen | Cierra todas las ventanas negras del gemelo y abre `Iniciar_Gemelo.cmd`. Si la página sigue igual, pulsa **Ctrl+F5**. |
| «El puerto 8765 está ocupado por otro programa» | Cierra ese programa o abre el gemelo en otro puerto: `Iniciar_Gemelo.cmd --puerto 8766`. |
| «No se pudo cerrar el gemelo que ocupa el puerto» | Cierra su ventana negra a mano y vuelve a abrir `Iniciar_Gemelo.cmd`. |
| Sin Internet | El editor, EPANET y los ejemplos con datos reales funcionan sin conexión. El clima de tu finca usa la última previsión guardada del mismo punto (hasta 24 h) y lo indica. Sin ninguna previsión, el gemelo avisa: nunca inventa datos. |
| «No se encuentra Python» | Instala Python 3.12 (`winget install Python.Python.3.12`) y vuelve a abrir el iniciador. |
| Cualquier otro error | La ventana negra muestra los errores y el detalle queda en `datos/servidor.log`. |

## Documentación

- [docs/](docs/00_INDICE.md): **memoria del proyecto** según la guía y la rúbrica de la asignatura:
  - CONOPS, requisitos, diseño, interfaces, maqueta, fichas de modelo, código y despliegue, verificación, sostenimiento, presentación, glosario y bibliografía;
  - la matriz de verificación se genera con `comprobaciones\matriz_verificacion.py`.
- [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md): memoria técnica del gemelo digital:
  - nivel de integración y arquitectura de referencia;
  - ciclo, salud y órdenes con enclavamientos;
  - API de equipos y SOSA/SSN;
  - validación en bucle cerrado.
- [CHANGELOG.md](CHANGELOG.md): cambios de cada versión, de la 0.9 a la 0.19. Cada versión, desde la 0.15, está guardada en git con su etiqueta (`git tag`).
- [DOCUMENTACION_TECNICA.md](DOCUMENTACION_TECNICA.md): arquitectura, rutas de la API, modelos FAO-56 e hidráulico, fuentes de datos, licencias y pruebas.
- [archivo/](archivo/): el prototipo del laboratorio inicial (0.4) y las notas de versión anteriores.

## Pruebas

Pruebas del servidor, los modelos y el arranque:

```powershell
.\.venv\Scripts\python.exe -m unittest discover
```

Recorridos en Edge, con Playwright:

```powershell
.\.venv\Scripts\python.exe comprobaciones\verificar_navegacion.py
```

Validación del modelo con datos reales de 6 sectores (sin red, alrededor de 1 min):

```powershell
.\.venv\Scripts\python.exe comprobaciones\validacion_datos_reales.py
```

Experimento de validación del gemelo en bucle cerrado (unos 35 s):

```powershell
.\.venv\Scripts\python.exe comprobaciones\experimento_bucle_cerrado_0180.py
```

Matriz de verificación: ejecuta las pruebas, evalúa cada requisito y actualiza la memoria (1–2 min):

```powershell
.\.venv\Scripts\python.exe comprobaciones\matriz_verificacion.py
```

Hay más recorridos en `comprobaciones/`. Los detalles están en la documentación técnica.

## Despliegue en contenedor

Con Docker, el gemelo se instala en otra máquina con un comando. Los datos quedan en un volumen y el puerto se publica solo en la propia máquina:

```powershell
docker compose up -d --build
```

Copia de seguridad en caliente:

```powershell
docker compose exec riego python copia_seguridad.py crear
```

Parada, restauración y actualización: [docs/07_CODIGO_Y_DESPLIEGUE.md](docs/07_CODIGO_Y_DESPLIEGUE.md).

## Contribuir

Lee [CONTRIBUTING.md](CONTRIBUTING.md) y el [código de conducta](CODE_OF_CONDUCT.md). Para avisar de una vulnerabilidad, sigue [SECURITY.md](SECURITY.md).

## Licencia

El código es de Yago Ramos Sánchez y se publica con la [licencia MIT](LICENSE).

Los datos y las bibliotecas de terceros conservan la suya: los conjuntos de datos de campo y el clima de Open-Meteo son CC BY 4.0, y Three.js es MIT. Fuentes, citas y condiciones: [DOCUMENTACION_TECNICA.md](DOCUMENTACION_TECNICA.md), §6.
