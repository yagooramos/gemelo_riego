# El gemelo digital · memoria técnica (0.19.0)

> La memoria completa del proyecto, con las fichas de los modelos, la validación con datos reales, la matriz de verificación y el plan de sostenimiento, está en [docs/](docs/00_INDICE.md). Este documento se centra en el gemelo en marcha.

Esta memoria explica qué hace de esta aplicación un **gemelo digital** y no solo un simulador: cómo se conecta con la finca en los dos sentidos, cómo sabe cuánto se parece a ella, cómo actúa sobre ella con seguridad y cómo se ha validado. Los modelos (FAO-56, filtro de Kalman, EPANET) se describen en la [documentación técnica](DOCUMENTACION_TECNICA.md); el uso, en el [README](README.md).

## Resumen

- El gemelo de una finca **se ejecuta solo**: cada 15 minutos y en cuanto un equipo de campo envía lecturas, asimila los datos, predice, diagnostica y replanifica el riego.
- **Los datos van y vuelven por una API de equipos.** Un registrador o un controlador envía sondas, caudalímetros y pluviómetro, recoge las órdenes de riego del gemelo y confirma cada una con los litros que han pasado.
- **El nivel de integración se mide, no se declara** (Kritzinger et al., 2018). Es «modelo digital», «sombra digital» o «gemelo digital» según los flujos automáticos que ha habido de verdad en las últimas 24 h.
- **El gemelo vigila su propia fidelidad.** Mide su error de predicción a 24 h, su sesgo y la consistencia estadística de su filtro (NIS) y, cuando se desvía, pide ajustar el modelo.
- **Actúa con salvaguardas.** Hay un modo asesor (una persona aprueba) y uno automático. Los enclavamientos retienen el riego si hay fuga o la presión o el depósito no dan. Hay una sola orden abierta por zona y el registro guarda quién decidió qué.
- **Se valida en bucle cerrado** contra una finca simulada, por HTTP, cuya realidad esconde parámetros y averías distintos del diseño. El gemelo:
  - llega a «gemelo digital» en el primer intercambio;
  - detecta las dos averías;
  - baja su error de predicción a 24 h de 0,72–0,83 a 0,28–0,29 puntos (fuera de muestra) al ajustarse con las lecturas;
  - mantiene el cultivo sin estrés salvo mientras un enclavamiento retiene el riego por la fuga (§9).
- **El modelo se valida con datos reales** de 6 sectores publicados, con datos no usados en el ajuste (0.19). Sincronizado una vez al día, el error de predicción es ≤ 10 % del agua útil en 4 de 6 sectores (mediana del 9,1 %); sin sincronizar, en ninguno. Detalle en [docs/06_MODELOS.md](docs/06_MODELOS.md), §6.10.

## 1. Qué es un gemelo digital y en qué nivel está este

Una definición de trabajo, en la línea de ISO/IEC 30173 (2023) y de Grieves (2014): una **representación digital de una entidad física** (aquí, la finca) **conectada con ella por datos**, de modo que su estado físico y su estado digital convergen con una frecuencia y una fidelidad adecuadas para el uso que se le da. Kritzinger et al. (2018) distinguen tres niveles según qué flujos son automáticos:

| Nivel | Finca → modelo | Modelo → finca | En la aplicación |
|---|---|---|---|
| **Modelo digital** | a mano | a mano | Diseño, clima y archivos CSV subidos por una persona. |
| **Sombra digital** | automático | a mano | Un equipo envía lecturas por la API; el gemelo se sincroniza solo, pero sus decisiones no vuelven a la finca. |
| **Gemelo digital** | automático | automático | Además, un equipo recoge las órdenes de riego del gemelo y confirma su ejecución. |

`operacion.nivel` calcula el nivel con los **flujos reales de las últimas `conectado_h` horas** (24 h): qué equipos han enviado lecturas y cuáles han recogido órdenes, y si el gemelo está en marcha. Si un equipo deja de hablar, el nivel baja solo. La pestaña «En marcha» muestra la escalera de niveles, los dos flujos con su última hora y qué falta para subir de nivel. Si el nivel se alcanza solo con la finca simulada, se marca como «(simulado)».

**Dónde está el proyecto:**

- Con la finca simulada, el bucle completo funciona y se ha validado (§9).
- Con un registrador real que solo envía datos sería una sombra digital.
- Con un controlador que además recoja órdenes, un gemelo digital.
- No se ha conectado todavía hardware real; la API es la misma que usaría un ESP32 o un PLC con cliente HTTP.

## 2. Arquitectura

La tabla relaciona los componentes con las cinco dimensiones del modelo de Tao et al. (2019) y con las entidades funcionales de la arquitectura de referencia ISO 23247-2 (2021). ISO 23247 se escribió para fabricación, pero su reparto de funciones sirve igual para una finca, como señalan Verdouw et al. (2021) y Pylianidis et al. (2021).

| Dimensión (Tao) | Entidad (ISO 23247-2) | En este proyecto | Código |
|---|---|---|---|
| Entidad física | Elementos observables | Zonas de cultivo, electroválvulas, sondas de humedad, caudalímetros, pluviómetro, depósito y bomba. Para validar, la finca simulada. | `campo_virtual.py` |
| Conexión | Comunicación con dispositivos (recogida de datos y control) | API de equipos: lecturas, órdenes y confirmaciones, con clave por equipo. | `servidor.py` (`/api/equipo/…`), `operacion.py` (`entregar`, `informar`) |
| Entidad virtual | Núcleo: el modelo | Balance hídrico FAO-56 horario por zona con filtro de Kalman, red hidráulica EPANET, ajuste del modelo con las lecturas. | `balance_hidrico.py`, `gemelo.py`, `hidraulica.py`, `sensores.py` |
| Servicios | Operación y gestión; aplicaciones y servicios | Ciclo automático, salud del gemelo, alertas y averías, plan de riego, órdenes con enclavamientos, registro. | `operacion.py`, `salud.py`, `alertas.py` |
| Datos | Acceso a recursos e intercambio | SQLite (fincas y revisiones, lecturas, gemelos, órdenes, equipos, eventos), clima de Open-Meteo, exportación W3C SOSA/SSN y CSV. | `servidor.py`, `clima.py`, `interoperabilidad.py` |
| (usuario) | Entidad de usuario | Paso 5 del navegador: «Hoy en tu finca», la maqueta 3D que vive con los datos y la pestaña «En marcha». | `gemelo.js`, `gemelo_operacion.js` |

```
        FINCA (o finca simulada)                               SERVIDOR DEL GEMELO (servidor.py)
 ┌──────────────────────────────────┐   POST /api/equipo/lecturas    ┌───────────────────────────────────────────┐
 │ sondas · caudalímetros ·         │ ─────────────────────────────▶ │ lecturas (SQLite) ──▶ despierta el ciclo   │
 │ pluviómetro                      │                                │                                           │
 │                                  │   GET /api/equipo/ordenes      │ Servicio (hilo de fondo, cada 15 min)     │
 │ controlador ── electroválvulas   │ ◀───────────────────────────── │  └─ Operacion.ciclo:                      │
 │      │                           │                                │      clima + lecturas + finca guardada    │
 │      └─ confirma cada orden      │   POST /api/equipo/ordenes/<id>│      → gemelo.finca (FAO-56 + Kalman)     │
 │         (en curso, ejecutada,    │ ─────────────────────────────▶ │      → salud, alertas, averías            │
 │          fallida, litros)        │                                │      → plan → órdenes (enclavamientos)    │
 └──────────────────────────────────┘                                │      → registro de eventos                │
                                                                     └───────────────┬───────────────────────────┘
                                                      navegador (pestaña «En marcha»)│ GET /api/fincas/<id>/gemelo
                                                      exportación SOSA/SSN · CSV     │ GET …/sosa · …/gemelo/eventos
```

## 3. El ciclo del gemelo

El **servicio de fondo** (`operacion.Servicio`, un hilo que arranca con el servidor) lanza un ciclo por cada gemelo en marcha en estos casos:

- cada `periodo_min` (15 min);
- en cuanto un equipo envía lecturas, porque la llegada de datos «despierta» al gemelo;
- al poner el gemelo en marcha o cambiar de modo.

Además, cuando una persona calcula el gemelo en el navegador con la finca guardada, ese resultado pasa por el mismo procesado.

Cada ciclo (`Operacion.ciclo` → `procesar`):

1. Lee la **última revisión guardada** de la finca, sus lecturas y el clima (14 días observados y 7 de previsión).
2. Simula cada zona con FAO-56. En las horas pasadas usa el riego y la lluvia **medidos**, y el filtro de Kalman corrige el estado del suelo con cada lectura de la sonda.
3. Calcula la **salud** de cada zona (§4), las alertas y las averías.
4. **Registra lo que ha cambiado**: alertas nuevas y resueltas, y cambios de salud. Lo que sigue igual no vuelve a registrarse, para que el registro sea legible.
5. Calcula el **plan**: el siguiente riego de cada zona en las próximas `horizonte_h` horas (24 h).
6. **Replanifica las órdenes** con sus reglas (§5) y guarda el último resultado.

El ciclo es **tolerante a fallos**: si algo falla, por ejemplo el clima, el error queda en el registro y a la vista en «En marcha», y el servicio sigue con el siguiente ciclo. Las horas son las locales de la finca, y cada hora del modelo cubre el intervalo (H − 1 h, H], como la lluvia de Open-Meteo.

## 4. Sincronización y fidelidad: la salud del gemelo

Un gemelo útil tiene que saber cuánto se parece a la finca. `salud.py` lo mide por zona con las lecturas de la sonda.

**Asimilación.** El filtro de Kalman escalar (Kalman, 1960) sigue el agua del suelo; su ecuación está en la documentación técnica, §5. En cada lectura z se obtienen:

- la innovación ν = z − x⁻ (lectura menos estado previsto);
- su varianza esperada S = P⁻ + R;
- el NIS = ν²/S.

El ruido del modelo se escala con un factor α que se adapta con las innovaciones (Mehra, 1970).

| Indicador | Cómo se calcula | Para qué sirve |
|---|---|---|
| **Error de predicción a 24 h** (RMSE y sesgo) | Desde el estado estimado de cada medianoche de la última semana, se simula el día siguiente **sin mirar la sonda**, con el riego y la lluvia que hubo de verdad, y se compara con las lecturas. | Es la fidelidad que importa: las órdenes se planifican a 24 h. |
| **Error a 1 h** | RMSE de las innovaciones de las últimas 72 h. | Lo bien que el gemelo sigue a la sonda hora a hora. |
| **Consistencia (NIS)** | Media del NIS frente a su intervalo del 95 %, χ²(N)/N (Bar-Shalom et al., 2001), con la aproximación de Wilson y Hilferty (1931): χ²ₚ(N) ≈ N·(1 − 2/(9N) + zₚ·√(2/(9N)))³. | Dentro del intervalo, la banda ±2σ es honesta. Por encima, el filtro es **optimista**: cree saber más de lo que sabe. Por debajo es **conservador**: su banda es más ancha de lo necesario. |
| **α** | Factor con el que el filtro ha tenido que inflar el ruido del modelo. | Un α alto sostenido indica que el modelo se equivoca. |

**Estado de cada zona** (umbrales en `configuracion_riego.json → salud`), siendo «tramo» el intervalo de la sonda entre el punto de marchitez (PWP) y la capacidad de campo (FC):

- **sincronizado**;
- **desviado**, si a 24 h el RMSE supera el 10 % del tramo o el sesgo supera el 3 %. El sesgo dice además hacia dónde se equivoca: «seca el suelo de más» (el modelo gasta más agua que la finca) o «de menos»;
- **sin datos**, si la sonda lleva más de 6 h callada; el gemelo sigue solo con el modelo.

**Cuando una zona se desvía**, la alerta «El gemelo de … se ha desviado de la finca» sustituye a la sugerencia de «ajustar el modelo», y su botón lleva al ajuste. El ajuste (`sensores.calibrar`) busca la superficie mojada, el factor de ET0, el drenaje τ y el sesgo de la sonda que mejor explican las lecturas, con validación cruzada temporal: ajusta con 2/3 de las lecturas y comprueba con el último tercio. Al aplicarlo se guarda en la finca, y el ciclo siguiente vuelve a medir la salud. Cada cambio de estado queda en el registro.

## 5. Del gemelo a la finca: las órdenes de riego

### Ciclo de vida

```
                      ┌──────────────▶ rechazada                                  (una persona)
 propuesta ◀──────▶ retenida                                                      (enclavamiento)
     │                 │
     └──────┬──────────┘
            ▼
        aprobada ──── 2 h antes de su hora ────▶ enviada ──▶ en curso ──▶ ejecutada (con litros)
            │                                      │            └──────▶ fallida
            ├─▶ caducada (pasó su hora sin enviarse)└─▶ sin confirmar (2 h sin noticias del equipo)
            └─▶ anulada (el plan ya no la necesita, pausa, o una persona)
```

- **Modo asesor:** el gemelo propone y una persona aprueba o rechaza cada orden.
- **Modo automático:** el gemelo aprueba sus órdenes **si pasan los enclavamientos**.
- **Regar ahora:** orden manual de una persona, aprobada directamente.

En todos los casos cada cambio guarda en el historial de la orden la hora, el motivo y quién lo hizo (el gemelo, una persona o el equipo).

### Reglas

- **Una sola orden abierta del gemelo por zona.** Si el plan cambia, la orden se ajusta en vez de crear otra. Si el plan ya no la necesita, se anula.
- **Histéresis.** Los retoques pequeños se aplican sin registrarlos. Solo un cambio de hora mayor que `tolerancia_min` (90 min) o de minutos mayor que `cambio_pct` (20 %) cuenta como «el gemelo mueve el riego». Así se evita que la orden cambie a cada ciclo.
- **Lo comprometido no se toca.** Una orden ya en el equipo, o aprobada por una persona, no se mueve. Mientras exista, la zona no recibe otra propuesta: el gemelo replanifica cuando llegan la confirmación y las lecturas.
- **Antelación.** El equipo recoge cada orden aprobada `antelacion_h` (2 h) antes de su hora. Hasta entonces el gemelo aún puede moverla con información nueva.
- **Riegos largos.** Una orden cubre como mucho `max_minutos_orden` (240 min); los litros y los milímetros se escalan en proporción.
- **Lluvia.** En modo automático, si se espera lluvia suficiente y el cultivo no llega a estrés, el gemelo aplaza el riego y lo registra.
- **Pausa.** Poner el gemelo en pausa anula las órdenes que aún no tiene el equipo. Las que ya tiene siguen; una persona puede anularlas.

### Enclavamientos de seguridad (`operacion.enclavamientos`)

Una orden queda **retenida**, también en modo automático, hasta que una persona la revise o desaparezca el motivo:

| Motivo | Alerta que lo activa |
|---|---|
| Posible fuga en la zona | `fuga` (aviso o crítica) |
| Sale agua con la válvula cerrada | `agua_valvula_cerrada` |
| Presión muy fuera de rango en la zona | `presion` crítica |
| El depósito no basta para el riego del día | `deposito` crítica |

Es un diseño de **fallo seguro**: ante una avería probable, el gemelo deja de regar solo y pide una persona. En §9 se mide su coste.

### Bucle de comprobación

Al ejecutar una orden, el equipo informa de los litros que han pasado. El gemelo calcula el **cumplimiento** (litros medidos frente a previstos). Si se aparta más de un 15 %, lo registra («ha recibido un 72 % del agua prevista: revisa goteros, filtro y caudalímetro»). Así el gemelo comprueba la ejecución de sus propias órdenes.

## 6. API de equipos

Cada equipo se da de alta en «En marcha» y recibe una **clave** (`gdr_…`, 192 bits aleatorios) que **solo se muestra una vez**. El servidor guarda solo su huella SHA-256. Al dar de baja un equipo, su clave deja de valer. La clave viaja en `Authorization: Bearer <clave>` (o en `X-Gemelo-Clave`).

| Método y ruta | Cuerpo | Respuesta |
|---|---|---|
| `GET /api/equipo/config` | — | La finca, su ubicación y sus zonas (id, nombre, cultivo, superficie, caudal), la versión y el periodo del ciclo. |
| `POST /api/equipo/lecturas` | `{"lecturas": [...]}` o `{"csv": "..."}` | `{"guardadas", "ignoradas", "filas"}`. Reenviar una lectura la sustituye. |
| `GET /api/equipo/ordenes` | — | `{"ordenes": [{"id", "zona", "zona_nombre", "inicio", "minutos", "litros", "estado"}], "ahora"}` |
| `POST /api/equipo/ordenes/<id>` | `{"estado": "en_curso" \| "ejecutada" \| "fallida", "inicio", "fin", "litros", "nota"}` | `{"id", "estado"}` |

Ejemplo de lecturas (hora local de la finca; la zona por su id o su nombre):

```json
{"lecturas": [
  {"ts": "2026-12-08T14:00", "zona": "Zona 1", "humedad": 21.4, "litros": 830, "caudal": 1000},
  {"ts": "2026-12-08T14:00", "lluvia": 0.2}
]}
```

**El contrato de las órdenes:**

- La lista de `GET /api/equipo/ordenes` es **la verdad vigente**: una orden que estaba y ya no aparece está anulada, y el equipo debe cancelarla.
- Recoger la lista es idempotente; solo las órdenes nuevas pasan a «enviada».
- Si el equipo pierde la conexión y no puede regar a su hora, informa «fallida».
- Si no informa de una orden en las 2 h siguientes a su fin, el gemelo la marca «sin confirmar».

Errores: 401 (clave no válida o dada de baja), 404, 413 (cuerpo demasiado grande) y 415 (falta JSON); el motivo va en castellano en `{"error": …}`. En «En marcha» → «Cómo se conecta un equipo (API)» está esta misma tabla, con la dirección del servidor y un ejemplo con `curl`.

## 7. Interoperabilidad: W3C SOSA/SSN

`GET /api/fincas/<id>/sosa` exporta la finca y lo que el gemelo sabe de ella en **JSON-LD con la ontología W3C SOSA/SSN** (W3C, 2017). Así otro sistema puede leerlo sin conocer esta aplicación.

| Concepto SOSA/SSN | Qué representa aquí |
|---|---|
| `sosa:Platform` | La finca, con su posición (`geo:lat`, `geo:long`). Aloja (`sosa:hosts`) los sensores y actuadores. |
| `sosa:FeatureOfInterest` | El suelo de cada zona y la parcela (para la lluvia). |
| `sosa:ObservableProperty` | Humedad del suelo, agua aplicada, caudal, lluvia, agotamiento Dr y Ks (FAO-56), con su unidad QUDT. |
| `sosa:ActuatableProperty` | El estado de la electroválvula de cada zona. |
| `sosa:Sensor` + `sosa:Observation` | Cada sonda, caudalímetro y pluviómetro con su última lectura. |
| `sosa:Sensor` virtual + `ssn:implements` | El propio gemelo, que implementa el procedimiento «FAO-56 con filtro de Kalman». Sus estimaciones son observaciones con incertidumbre típica (`qudt:standardUncertainty`, σ). |
| `sosa:Actuator` + `sosa:Actuation` | Las electroválvulas y cada riego ejecutado por orden del gemelo, con sus litros. |

El **registro de eventos** se descarga en CSV (`GET /api/fincas/<id>/gemelo/eventos`, con `;` y BOM para Excel).

## 8. Trazabilidad y seguridad

- **Registro** (tabla `eventos`): la puesta en marcha y la pausa, los cambios de modo, las altas y bajas de equipos, la llegada de lecturas (la primera y tras un silencio), las alertas nuevas y resueltas, los cambios de salud, cada orden y sus cambios, y los errores del ciclo. Se filtra en «En marcha» y se descarga en CSV.
- **Historial de cada orden**: estado, hora, nota y autor de cada cambio.
- **Revisiones de la finca**: el ciclo usa siempre la última revisión guardada. Un ajuste del modelo se guarda en la finca con su fecha (`calibrada`) y se puede deshacer.
- **Superficie expuesta**:
  - el servidor escucha en 127.0.0.1;
  - las rutas del navegador exigen `Host` local y, para escribir, `Origin` local y JSON;
  - las de equipos exigen clave.
- **Limitación del servidor en red.** Para conectar un equipo real de la red de la finca, el servidor se arranca con `python servidor.py --host 0.0.0.0`. Entonces **toda** la aplicación queda abierta a esa red, sin usuarios ni TLS: hacerlo solo en una red de confianza o detrás de un proxy inverso con TLS.

## 9. Validación

### Pruebas automáticas

- **Pruebas unitarias:** 197 pruebas (`python -m unittest discover`). `test_operacion.py` (28) cubre:
  - el intervalo del NIS;
  - la salud: un modelo perfecto queda «sincronizado» y uno sesgado queda «desviado», y vuelve a «sincronizado» tras ajustarse;
  - «sin datos» cuando la sonda calla;
  - el plan y los enclavamientos;
  - el nivel de integración;
  - el ciclo de vida de las órdenes, la histéresis y lo comprometido;
  - la API de equipos (claves, cabeceras, errores);
  - un **bucle cerrado de 60 h** con el servidor real y la finca simulada por HTTP.
- **Recorrido en Edge** (`comprobaciones/verificar_operacion_0180.py`, 12 grupos): de «modelo digital» a «gemelo digital» con la finca simulada, la salud, un riego manual que el equipo recoge, ejecuta y confirma (y que revela el atasco), las propuestas, el modo automático, el registro y el CSV, SOSA/SSN, alta y baja de un equipo, la pausa y el móvil. Sin errores de JavaScript.

### Experimento en bucle cerrado

`comprobaciones/experimento_bucle_cerrado_0180.py` reproduce el escenario completo y guarda sus resultados en `resultados/`. Una copia de esta versión está en [documentacion/](documentacion/). Es determinista: dos ejecuciones dan los mismos números, y tarda unos 35 s.

**Montaje:**

- **Finca:** 2 zonas de fresa en franco arenoso, el gemelo en modo automático y el equipo conectado por HTTP.
- **Clima:** el sintético de las pruebas (ET0 de 5 mm/día), para que no dependa de la red.
- **Fases:** fase A de 48 h con el modelo de diseño, ajuste del modelo con las lecturas y fase B de 72 h con el modelo ajustado.

La «realidad» de la finca simulada esconde lo siguiente:

- el cultivo consume un 15 % menos;
- el suelo drena más despacio (τ = 12 h);
- el agua moja un 25 % menos de superficie;
- la sonda marca 1 punto de más;
- los goteros de la zona 2 están atascados (llega el 72 %);
- en la zona 1 salió agua con la válvula cerrada la noche antes de conectarse.

![Gemelo y finca simulada en bucle cerrado](documentacion/experimento_bucle_cerrado_0180.png)

**1. Integración.**

- El nivel «gemelo digital» se alcanza en el primer intercambio, porque el equipo envía lecturas y recoge órdenes en su primera vuelta.
- Entran 2520 lecturas (10 días de historial y 5 de operación).
- Se ejecutan 7 órdenes y ninguna queda sin confirmar.

**2. Averías.**

| Avería escondida | Qué hace el gemelo |
|---|---|
| Goteros atascados (zona 2, 72 %) | La alerta «llega un 28 % menos de agua» aparece en el primer ciclo, con los caudales del historial. Las 4 órdenes ejecutadas confirman un **72,0 %** de cumplimiento, y cada una deja un aviso en el registro. |
| Agua con la válvula cerrada (zona 1) | Alerta en el primer ciclo. La orden de la zona 1 queda **retenida** 36,7 h, hasta que la evidencia sale de la ventana de 72 h; se libera y se riega a las 6:00, al abrir la ventana de riego. |

**3. Fidelidad.** Umbrales: 1,2 puntos de RMSE y ±0,36 de sesgo.

| Zona | Antes del ajuste | Mismo periodo, modelo ajustado | Después, fuera de muestra |
|---|---|---|---|
| Zona 1 | RMSE 24 h **0,72**, sesgo −0,60 → **desviado** («seca el suelo de más»). NIS 1,02, consistente; α = 0,37 | RMSE 0,29, sesgo 0,01 | RMSE **0,28**, sesgo 0,10 → **sincronizado**. NIS 0,55, conservador |
| Zona 2 | RMSE **0,83**, sesgo −0,72 → **desviado** («seca el suelo de más»). NIS 1,04, consistente; α = 0,81 | RMSE 0,27, sesgo −0,10 | RMSE **0,29**, sesgo −0,06 → **sincronizado**. NIS 0,60, conservador |

- **El diagnóstico es correcto.** El sesgo negativo dice que el modelo gasta más agua que la finca, y así es: la finca consume un 15 % menos.
- **El filtro compensaba la diferencia.** Antes del ajuste, el filtro adaptativo ya la absorbía (α alto) y su NIS era consistente.
- **Después del ajuste el NIS sale conservador.** Su banda es más ancha de lo necesario porque el error supuesto de la sonda (3 % del tramo, σ = 0,36 puntos) es mayor que el ruido de la sonda simulada (σ = 0,25). El NIS hace su trabajo: dice que R está sobreestimada.
- **«Fuera de muestra»** solo usa predicciones que empiezan después del ajuste (2 días completos).

**4. Identificación de los parámetros escondidos.** El ajuste baja el error de validación un 94,5 % (zona 1) y un 92,3 % (zona 2):

| Parámetro | Diseño | Ajuste zona 1 / zona 2 | Verdad |
|---|---|---|---|
| Factor de ET0 | 1,00 | 0,95 / 0,90 | 0,85 |
| Superficie mojada (m²) | 1152 / 1156 | 770 / **867** | 864 / 867 |
| Sesgo de la sonda (puntos) | 0 | 1,69 / 2,13 | 1,0 |
| Drenaje τ (h) | 4 | 4 / 4 | 12 |

La predicción mejora mucho más que la identificación de cada parámetro, y conviene decirlo:

- **Parámetros que se compensan.** Varias combinaciones de sesgo, factor de ET0 y superficie explican igual de bien las lecturas de estos días. Es la equifinalidad bien conocida en hidrología (Beven, 2006).
- **τ no se mueve.** Sin riegos que superen la capacidad de campo apenas hay drenaje (0,1–0,7 mm), así que las lecturas no informan de él.
- **Error de nivel.** Al sobreestimar el sesgo, el gemelo ve el suelo entre 0,7 y 1,1 puntos más seco de lo que está (la diferencia entre la línea verde y la discontinua de la figura). Cae del lado seguro: riega algo antes.
- **Cómo mejorarlo:**
  - fijar el sesgo de la sonda con una muestra gravimétrica al instalarla;
  - más variedad de datos (lluvias, riegos que lleguen a drenar);
  - una ventana de ajuste más larga.

**5. Control.** Medido en la finca de verdad durante las 120 h de operación:

| Zona | Horas con estrés (Ks < 0,95) | Ks mínimo | Riego | ETc | Drenaje |
|---|---|---|---|---|---|
| Zona 1 | 15 (8 en la fase A y 7 en la B) | 0,917 | 28,9 mm | 25,4 mm | 0,7 mm |
| Zona 2 | 2 (en la fase A) | 0,924 | 27,0 mm | 25,4 mm | 0,1 mm |

- **Zona 1: el coste del enclavamiento.** Todo su estrés cae entre las 16:00 del día 5 y las 6:00 del día 6, mientras el enclavamiento retiene el riego por la fuga. Ese estrés es el coste de no regar sin una persona que revise la fuga. Es leve: la transpiración baja un 8 % como mucho. En operación real, una persona habría revisado la instalación y aprobado la orden antes.
- **Zona 2: el sesgo de la sonda.** Sus 2 horas son anteriores al ajuste: la sonda, que marcaba de más, hacía creer al gemelo que el suelo estaba más húmedo.
- **Fase B.** Con el modelo ajustado no hay estrés salvo el final de esa retención.
- **Pérdidas.** El drenaje es menos del 3 % del agua aplicada.

## 10. Límites y trabajo futuro

- **Sin hardware real.** El bucle se ha validado con una finca simulada y un clima sintético; falta un piloto con un controlador real.
- **Una sola máquina.** Servidor local con SQLite, sin usuarios ni TLS (§8). Para producción harían falta:
  - autenticación de personas;
  - un intermediario de mensajes (MQTT u OPC UA) para equipos con conexión intermitente;
  - un despliegue en la red de la finca o en la nube.
- **Modelo agregado por zona.** Un punto hidráulico y un balance por zona; no representa la variabilidad dentro de la zona ni cada gotero.
- **Ajuste a petición.** El ajuste del modelo lo lanza una persona. El siguiente paso natural es estimarlo en línea: un filtro de Kalman aumentado con los parámetros, o un ajuste periódico automático cuando la salud pasa a «desviado», con su validación antes de aplicarse.
- **Identificabilidad.** Ver §9: sin una referencia independiente de la sonda, su sesgo y el consumo del cultivo se confunden.
- **Ruido de la sonda.** R es un valor genérico (3 % del tramo). Con el NIS ya calculado se podría ajustar R por sonda.
- **Hora local.** Se supone que el servidor está en la zona horaria de la finca.

## Referencias

- Allen, R. G., Pereira, L. S., Raes, D. y Smith, M. (1998). *Crop evapotranspiration: Guidelines for computing crop water requirements*. FAO Irrigation and Drainage Paper 56. FAO, Roma.
- Bar-Shalom, Y., Li, X. R. y Kirubarajan, T. (2001). *Estimation with Applications to Tracking and Navigation*. Wiley.
- Beven, K. (2006). A manifesto for the equifinality thesis. *Journal of Hydrology*, 320(1–2), 18–36.
- Grieves, M. (2014). *Digital Twin: Manufacturing Excellence through Virtual Factory Replication*. Libro blanco.
- ISO 23247-2:2021. *Automation systems and integration — Digital twin framework for manufacturing — Part 2: Reference architecture*.
- ISO/IEC 30173:2023. *Digital twin — Concepts and terminology*.
- Kalman, R. E. (1960). A new approach to linear filtering and prediction problems. *Journal of Basic Engineering*, 82(1), 35–45.
- Kritzinger, W., Karner, M., Traar, G., Henjes, J. y Sihn, W. (2018). Digital Twin in manufacturing: A categorical literature review and classification. *IFAC-PapersOnLine*, 51(11), 1016–1022.
- Mehra, R. K. (1970). On the identification of variances and adaptive Kalman filtering. *IEEE Transactions on Automatic Control*, 15(2), 175–184.
- Pylianidis, C., Osinga, S. y Athanasiadis, I. N. (2021). Introducing digital twins to agriculture. *Computers and Electronics in Agriculture*, 184, 105942.
- Tao, F., Zhang, M. y Nee, A. Y. C. (2019). *Digital Twin Driven Smart Manufacturing*. Academic Press.
- Verdouw, C., Tekinerdogan, B., Beulens, A. y Wolfert, S. (2021). Digital twins in smart farming. *Agricultural Systems*, 189, 103046.
- W3C (2017). *Semantic Sensor Network Ontology*. Recomendación W3C, 19 de octubre de 2017.
- Wilson, E. B. y Hilferty, M. M. (1931). The distribution of chi-square. *Proceedings of the National Academy of Sciences*, 17(12), 684–688.
