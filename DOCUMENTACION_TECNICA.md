# Documentación técnica · Gemelo digital de riego 0.19.0

> La **memoria del proyecto** (CONOPS, requisitos, diseño, interfaces, maqueta, fichas de modelo, despliegue, verificación y sostenimiento) está en [docs/](docs/00_INDICE.md). Este documento es la referencia técnica de producto.

Este documento recoge lo vigente de las notas técnicas anteriores: Gemelo digital 0.13, Fincas y EPANET, Maqueta de finca, Espacios y fincas, Google Maps y Usabilidad 3D. Esas notas están en [archivo/documentacion/](archivo/documentacion/). Para usar la aplicación, ver el [README](README.md); para los cambios, el [CHANGELOG](CHANGELOG.md). El gemelo en marcha (ciclo automático, salud, órdenes, API de equipos, SOSA/SSN y su validación) se explica con detalle en [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md); aquí se resume en el apartado 5.

## 1. Arquitectura

```
Navegador (JS sin frameworks, Three.js local)          Servidor local (Python 3.12, solo biblioteca estándar + wntr)
┌───────────────────────────────────────────┐          ┌──────────────────────────────────────────────────────────┐
│ inicio.html   portada «Mis fincas»        │  HTTP    │ servidor.py   ThreadingHTTPServer en 127.0.0.1:8765      │
│ finca.html    editor en metros (/finca)   │◄────────►│   ├─ finca.py, terreno_local.py   validación y terreno   │
│                                           │          │   ├─ asistente_finca.py           «Crear finca nueva»    │
│               y sobre el mapa (/geografica)│  JSON   │   ├─ hidraulica.py                EPANET 2.2 (wntr)      │
└───────────────────────────────────────────┘          │   ├─ riego_finca.py               Comparar estrategias   │
                                                       │   ├─ balance_hidrico.py, gemelo.py FAO-56 y gemelo       │
                                                       │   ├─ lecturas.py, sensores.py     lecturas de campo      │
                                                       │   ├─ operacion.py, salud.py       gemelo en marcha       │
                                                       │   │    (hilo de fondo: ciclo, órdenes, equipos, registro)│
                                                       │   ├─ interoperabilidad.py         W3C SOSA/SSN           │
                                                       │   ├─ clima.py                     Open-Meteo con caché   │
                                                       │   └─ SQLite datos/ejecuciones.sqlite3 (fincas, lecturas, │
                                                       │        gemelos, órdenes, equipos, eventos)               │
                                                       └───────────────────────────▲──────────────────────────────┘
                                         equipos de campo (o campo_virtual.py) ────┘ API /api/equipo/… con clave
```

### Arranque

`Iniciar_Gemelo.cmd` prepara `.venv` con `requirements-lock.txt`. Un marcador `.venv\.dependencias_ok` con el hash del archivo evita repetir la comprobación. Después ejecuta `arranque.py`:

1. Pregunta a `/api/estado` del puerto: versión, **huella**, pid y carpeta.
   - La huella es un hash del tamaño y la fecha de los `*.py`, `*.js`, `*.html`, `*.css` y `configuracion_riego.json`, calculado al arrancar.
2. Si responde el mismo código, solo abre el navegador.
3. Si es otro, lo cierra:
   - con `POST /api/apagar` y el token de `datos/servidor.json`;
   - si es una versión sin esa ruta (0.13.1 o anterior), busca el pid que escucha en el puerto con `netstat`, comprueba que es el simulador y lo termina con `taskkill`.
4. Espera a que el puerto quede libre y arranca el nuevo servidor. Si no consigue cerrar el anterior, no arranca y lo explica.
5. Arranca el servicio de fondo del gemelo en marcha (`iniciar_operacion`). Al cerrar el servidor se detienen el servicio y las fincas simuladas.

En Windows el socket usa `SO_EXCLUSIVEADDRUSE`, así que dos servidores no pueden compartir el puerto.

### Configuración compartida

`configuracion_riego.json` es la única fuente de las constantes que usan el servidor y el navegador:

- límites;
- máximo de zonas;
- bomba y zona por defecto;
- correspondencia de cultivo FAO-56 a aspecto 3D (`aspecto_cultivo`);
- reglas del asistente y del caudal inicial de las zonas (`asistente`);
- umbrales de alertas, sensores, salud del gemelo (`salud`) y gemelo en marcha (`operacion`);
- versión.

El servidor la entrega como `/configuracion_riego.js` (`window.RiegoConfig`), con los nombres de cultivos y suelos, la Zr por cultivo, el umbral de estrés `ks_estres` y la huella. Al final de ese mismo archivo añade `aviso_version.js`. Esta pequeña comprobación pregunta a `/api/estado` al cargar la página, al volver a ella y cada minuto. Si la huella no coincide, muestra el aviso «Se ha abierto otra versión del gemelo…».

### Navegador

| Archivo | Función |
|---|---|
| `finca.js` (`FincaEditor`) | Estado del proyecto, guardado y autoguardado, cálculo, historial y avisos. |
| `editor_maqueta.js` (`FincaModelApp`) | Herramientas del estudio 3D, inspector y panel de propiedades. |
| `visor_finca_3d.js`, `visor_entorno.js` | Escena Three.js: terreno suave, cultivos, equipos, semáforo de presión y humedad superpuesta. En el Gemelo, `setAmbiente` (sol según fecha y ubicación, nubes, lluvia) y `setTelemetry` (Ks, crecimiento, riego y alertas por zona: plantas, suelo húmedo, goteo, agua por las tuberías y nivel del depósito). Calidad alta o ligera, automática en el móvil o si el dibujo va lento. |
| `editor_terreno.js` | Pasos 1 y 2 del editor en metros: asistente «Crear finca nueva», forma rápida del terreno, alturas por bloque y barra de pasos. |
| `terreno_local.js` (`TerrenoLocal`) | Rejilla de bloques, sin DOM. `bloqueAuto(largo, ancho)` elige el bloque y `forma(terreno, opciones)` da las alturas de un terreno llano, en pendiente o en bancales. |
| `ayuda.js` (`FincaAyuda`) | Botones «?» junto a los términos marcados con `data-ayuda`, burbuja con la explicación, glosario con buscador y menú de ayuda de la cabecera. |
| `finca_moderno.js` | Controlador único de vista (`body[data-view]`: design, calc o gemelo, con el evento `vista-cambiada`), resumen de Calcular, galería e Inicio, guía rápida. En «Fincas sobre el mapa», el selector Diseñar · Calcular · Gemelo. |
| `finca_mejoras.js` (`FincaUX`) | Diálogos (`choose`), banda «Siguiente paso», historial, informe y atajos de deshacer. |
| `finca_core.js` (`FincaCore`) | Reglas sin DOM: clave hidráulica, comprobaciones para calcular, semáforo de presión, caudal inicial según la superficie, humedad relativa y borradores. |
| `gemelo.js` (`FincaGemelo`) | Paso 5: pestañas, ubicación, programa de 7 días, sensores (lecturas, ajuste del modelo), «Hoy en tu finca» y caso real. |
| `gemelo_operacion.js` (`FincaOperacion`) | Pestaña «En marcha»: nivel de integración, puesta en marcha y modo, finca simulada, salud, órdenes, riego manual, equipos, registro y exportaciones. Consulta el estado cada 4–30 s según lo que se vea. |
| `finca_ensayo.js` (`FincaEnsayo`) | Pestaña «Comparar estrategias». |
| `galeria_fincas.js`, `miniaturas_3d.js` | Tarjetas de «Mis fincas» con un único renderizador WebGL. |

## 2. Rutas de la API

Todas responden JSON. Los errores llevan `{"error": "…"}` en castellano y el detalle se guarda en `datos/servidor.log`. Solo se aceptan peticiones con `Host` local. Las que escriben exigen además `Origin` local y `Content-Type: application/json`.

| Método y ruta | Uso |
|---|---|
| `GET /api/estado` | Versión, huella, pid y carpeta del servidor. |
| `POST /api/apagar` | Cierra el servidor. Solo desde 127.0.0.1 y con la cabecera `X-Gemelo-Token` del anuncio. |
| `GET /api/fincas` · `POST /api/fincas` | Lista o guarda una finca. Guardar sin cambios no crea revisión; una revisión base antigua devuelve 409. |
| `GET /api/fincas/<id>` · `…/revisiones` · `…/revisiones/<n>` · `…/ejecuciones` | Finca, revisiones y cálculos guardados. |
| `DELETE /api/fincas/<id>` | Oculta la finca de las listas y conserva sus revisiones. |
| `GET /api/fincas/miniaturas` | Datos ligeros de las tarjetas: fincas y ejemplos. |
| `GET /api/finca/ejemplo-local` · `/api/finca/plantilla-local?tipo=` · `/api/finca/plantillas` | Ejemplos en metros. |
| `POST /api/finca/validar` · `POST /api/finca/calcular` | Validación y cálculo EPANET, con comparación de bombas. |
| `POST /api/finca/diseno-basico` | Asistente «Crear finca nueva»: devuelve `{proyecto, resumen, avisos, zonas, bomba_id}`. Con `vista_previa: true` no ejecuta EPANET ni ocupa el turno de cálculo. |
| `POST /api/finca/ensayar` | «Comparar estrategias»: temporizador frente a control por humedad. |
| `GET /api/gemelo/casos` · `POST /api/gemelo/caso` | Casos reales y su simulación. |
| `POST /api/gemelo/finca` | Programa de 7 días de la finca, con `tiempo`, `deposito`, `hoy` por zona y `alertas`. Acepta `caudales` y `presiones` del último cálculo. Se guarda como ejecución de tipo «gemelo». |
| `GET /api/fincas/<id>/lecturas` · `POST …/lecturas` · `DELETE …/lecturas[?origen=]` | Lecturas de campo de una finca guardada: resumen por zona y sensor, subida (`{"csv": texto}` o `{"lecturas": [...]}`) y borrado. |
| `POST /api/fincas/<id>/lecturas/simular` | Diez días de lecturas simuladas, marcadas como `simulado`. |
| `POST /api/gemelo/calibrar` | Ajuste del modelo de cada zona con sus lecturas: antes, después y error de validación. |
| `GET /api/fincas/<id>/gemelo` · `POST …/gemelo` | Estado del gemelo en marcha (nivel, salud, órdenes, equipos, registro, finca simulada) y acciones: `activar`, `pausar`, `modo`, `sincronizar`, `orden` (aprobar, rechazar, anular), `regar`, `equipo`, `quitar_equipo` y `finca_simulada`. |
| `GET /api/fincas/<id>/gemelo/resultado` · `…/gemelo/eventos` | Último resultado del ciclo y registro en CSV (`;`, BOM). |
| `GET /api/fincas/<id>/sosa` | La finca y el gemelo en W3C SOSA/SSN (JSON-LD). |
| `GET /api/fincas/<id>/tags[?tag=Z1.humedad.pv&limite=n]` | Catálogo de tags de la finca con el último V/Q/K de cada uno o, con `tag`, su histórico (hasta 20 000 filas, 2000 por defecto). |
| `GET /api/fincas/<id>/maqueta` | Estructura de la maqueta: finca → sistema → equipo → componente, con marcas, atributos, configuración y tags. |
| `GET /api/equipo/config` · `POST /api/equipo/lecturas` · `GET /api/equipo/ordenes` · `POST /api/equipo/ordenes/<id>` | API de equipos de campo, con `Authorization: Bearer gdr_…`. No exige `Origin`; sí la clave (401 si no vale). |
| `GET /api/clima` | Clima de Open-Meteo con caché. |
| `GET /api/bombas` | Curvas de bomba disponibles. |
| `GET /api/ejecuciones` · `/api/ejecuciones/<id>` | Ejecuciones guardadas. |
| `POST /api/elevaciones` · `/api/perfil` · `/api/localizar` · `/api/finca/maqueta` · `/api/finca/copia-local` · `GET /api/terreno/tiles/…` | Solo en «Fincas sobre el mapa»: alturas, perfil, enlaces de Google Maps, maqueta del terreno y copia en metros. |

## 3. Asistente «Crear finca nueva» (`asistente_finca.py`)

El asistente del paso 1 tiene tres pantallas: medidas, forma del terreno y riego. El navegador manda el terreno con sus alturas, el número de zonas (1–6), el cultivo y la esquina del agua. El servidor devuelve un proyecto validado con `finca.validar_proyecto` y `red_conectada`.

- **Marco.** Se trabaja con el agua en la esquina (0, 0) y el lado largo sobre el eje x; las otras esquinas, y las fincas más anchas que largas, se obtienen por simetría.
- **Distribución.**
  - Un pasillo de `min(max(0,1·lado corto, 3), 8, lado corto/3)` m recorre el borde largo del lado del agua; el depósito y la bomba van en él, junto a la esquina.
  - El resto se reparte en franjas rectangulares iguales con márgenes de 1–3 m.
  - Si una franja quedaría por debajo de 4 m, se reducen las zonas y se avisa. Si ni una cabe, se pide dibujarla a mano.
  - Cada tubería va de la bomba al centro de su zona en «L» por el eje del pasillo.
- **Caudal de cada zona.** Superficie × `lamina_mm_h` (4 mm/h), entre `caudal_min_m3h` y `caudal_max_m3h`, y sin que la suma pase de `caudal_total_max_m3h`. Es la misma regla que da el caudal inicial a las zonas dibujadas a mano (`FincaCore.caudalSugerido`).
- **Diámetro.** El menor de 25, 32, 40, 50 y 63 mm con velocidad ≤ `velocidad_max_m_s`.
- **Depósito y escenario.** Capacidad para dos riegos de la duración por defecto más 1 m³, con el 80 % lleno, una reserva del 10 % y un agua máxima del 130 % de un riego.
- **Bomba.** Se calcula la red con todas las curvas (`calcular_red(…, comparar=True)`) y se aplica `recomendar`, la misma regla que «¿Qué bomba conviene?».
- **Resumen.** Superficie y caudal de las zonas, la lámina en mm/h, las horas de riego que pediría un día de calor (`dia_calor_mm`), el depósito, las tuberías y la bomba elegida.

## 4. Modelo hidráulico (paso 4)

- **Motor.** EPANET 2.2 se ejecuta realmente mediante WNTR.
- **Red.** Un depósito cilíndrico finito y una bomba con curva Q-H con aspiración. Tuberías Darcy-Weisbach con pérdidas locales. Uniones.
- **Zonas.** Cada zona es un emisor equivalente dependiente de la presión (Q ∝ √P), ajustado a su caudal nominal a su presión nominal. Representa un punto hidráulico, no cada gotero.
- **Escenario.** Todas las zonas activas abiertas a la vez, entre 1 y 480 minutos. La bomba para al llegar a la reserva protegida o al agua máxima del riego. El reparto y la energía se registran por minuto.
- **Semáforo** (`FincaCore.semaforoPresion`, el mismo en el resumen, la leyenda y la maqueta):
  - **rojo:** fuera del rango de la zona;
  - **ámbar:** dentro, pero a menos de un 10 % del mínimo o de un 8 % del máximo;
  - **verde:** con margen.
- **Lámina** (mm/h): caudal de la zona entre la superficie mojada. Si no se indica, se usa la superficie de la zona.
- **Bombas.** Las curvas A, B y C son de ejemplo: no son modelos comerciales. «Importar curva real» admite un JSON como `ejemplos/FORMATO_BOMBA.json` con potencia, rendimientos constantes, entre 3 y 30 puntos de la curva y su origen. Se recomienda, entre las que cumplen, la que deja margen (semáforo verde) en todas las zonas con menos kWh/m³; si ninguna deja margen, la que cumple con menos kWh/m³. La misma regla está en el editor y en `asistente_finca.recomendar`.
- **Fuera del alcance:** NPSH y cavitación, transitorios, rendimiento variable y la distribución interna de cada zona.

## 5. Balance hídrico FAO-56 (paso 5)

`balance_hidrico.py` sigue FAO-56 (Allen et al., 1998), con paso horario.

### Coeficientes y tablas

- **Coeficiente dual.** Kc = Ks·Kcb + Ke.
  - Kcb varía por etapas, con la corrección climática de la ecuación 70.
  - La evaporación usa la capa superficial (TEW, REW) y la fracción mojada del goteo, fw = 0,35.
- **Tablas.** 9 cultivos (tablas 11, 17 y 22) y 6 texturas de la tabla 19, más un sustrato de maceta. El parámetro p se ajusta según la ETc.

### Agua en el suelo

- TAW = 1000·(θFC − θWP)·Zr y RAW = p·TAW.
- Ks = (TAW − Dr)/((1 − p)·TAW).
- Dr = Dr₋₁ − P − I + ETc + DP.
- Por encima de capacidad de campo, el agua drena de forma exponencial, con τ = 4 h.

### Estrés

Se considera estrés hídrico cuando **Ks < 0,95** (`KS_ESTRES`), es decir, un 5 % menos de transpiración. Con Ks < 1 a secas, la hora en que el programa decide regar ya contaría como estrés.

### Programa de 7 días (`gemelo.finca`)

- Cada zona usa su cultivo, suelo, raíces, siembra y superficie mojada, definidos en «Necesidades de riego».
- El caudal es el de EPANET del último cálculo vigente o, si no hay, el nominal.
- Se simulan 14 días de clima observado y 7 de previsión.
- La regla de riego del modelo: empezar al agotar la RAW, solo entre las 6 y las 20 h, hasta volver a capacidad de campo.
- **Caudal suficiente:** sin estrés en los 7 días y con las horas de riego necesarias dentro de esa ventana. Si no basta, se indican las horas al día que harían falta.

### Hoy en tu finca y alertas (0.16)

- **Ahora** es la última hora observada (la anterior a la primera de previsión). Por zona, `hoy` da la humedad, el agua útil restante (`1 − Dr/TAW`), las horas hasta que Ks baja de 0,95, el próximo riego (hora, mm y minutos con la lámina de la zona) y un estado: «estrés» si Ks < 0,95 ahora, «regar pronto» si el próximo riego es en menos de 24 h, y «bien» en otro caso.
- **Depósito:** empieza con `escenario.agua_m3`, cada hora sale el riego de todas las zonas y entre `relleno_desde_h` y `relleno_hasta_h` (0–6 h) se rellena hasta su capacidad. `falta_m3` es el agua que el riego pidió sin haberla. Cierre: inicial + relleno − consumo + falta = final.
- **Aplazar por lluvia:** si en las 48 h siguientes al próximo riego llueven 5 mm o más, se vuelve a simular la zona sin ese riego; si Ks no baja de 0,95 en esas horas, se propone aplazarlo.
- **`alertas.evaluar`** (función pura) ordena por gravedad (crítica, aviso, información) y hora. Umbrales en `configuracion_riego.json → alertas`: estrés en 48 h (crítica si es antes de 24 h), caudal insuficiente, aplazar por lluvia, drenaje tras el riego de 1 mm o más con eficiencia < 90 %, día de riego mayor que la capacidad útil del depósito, presión fuera de rango (crítica si se sale más de un 10 %), máxima ≥ 35 °C, mínima ≤ 0 °C y previsión guardada sin conexión.

### Ambiente de la maqueta

- **Sol:** algoritmo simplificado de la NOAA (`FincaEntorno.sol`), con la hora local de la serie y el desfase de Open-Meteo. En las fincas locales el «fondo» de la vista en planta hace de norte. Por debajo del horizonte la luz principal pasa a ser la luna.
- **Cielo:** `Sky` de Three.js (dispersión de Preetham) con una ganancia para la exposición de la escena; la turbidez y la bruma siguen a la nubosidad.
- **Terreno suave:** en cada esquina se agrupan los bloques vecinos con saltos ≤ 0,35 × bloque y cada uno toma la media de su grupo (`G.esquinas`, `G.alturaVisual`). Los equipos y las plantas se apoyan en esa superficie; la hidráulica sigue usando la altura del bloque.

### Sensores de campo (0.17)

- **Lecturas** (`lecturas.py`). CSV o JSON con la hora local de la finca. Cada lectura cuenta en la hora que acaba en su marca, (H−1, H], como la lluvia de Open-Meteo. Por hora, la humedad y el caudal se promedian y los litros y la lluvia se suman; entre la primera y la última lectura, una hora sin litros cuenta como 0.
- **Uso en el gemelo.** El pasado lleva el riego medido donde hay caudalímetro y el programa donde no. La lluvia del pluviómetro sustituye a la de Open-Meteo. Lo posterior a «ahora» no se usa.
- **Filtro de Kalman** sobre el agua del suelo x (mm), escalar:
  - Predicción: el balance FAO-56 da x⁻ y la varianza crece P⁻ = P + α·q, con q = (0,1 + 0,25·ETc + 0,1·(riego + lluvia))² mm².
  - Corrección con la lectura z (llevada a mm con la escala de la sonda): K = P⁻/(P⁻ + R), x = x⁻ + K·(z − x⁻), P = (1 − K)·P⁻. R es el error de la sonda: un 3 % del tramo PWP–FC (1σ).
  - α se adapta con las sorpresas (z − x⁻)²/(P⁻ + R): media móvil de peso 0,1, entre 0,25 y 100.
  - La banda de la gráfica es ±2σ en la escala de la sonda.
- **Averías** (`sensores.anomalias`): caudal al regar frente al de diseño (mediana de las 6 últimas horas completas de riego, en una semana); agua con la válvula cerrada (≥ 3 h con caudal > 0 y por debajo del 15 % del de diseño, lejos de un riego); sonda sin datos (> 6 h), bloqueada (24 lecturas con menos de 0,05 de variación) o que no responde (subida < 25 % de la esperada en 2 de los 3 últimos riegos).
- **Ajuste** (`sensores.calibrar`): búsqueda en rejilla del factor de ET0 (0,6–1,3), la superficie mojada (0,5–1,5 veces la estimada con `bh.estimar_area`) y el sesgo (±2 puntos); después τ (1–32 h, solo si baja el error más de un 3 %) y un afinado. Ajuste con los 2/3 primeros de las horas con sonda y validación con el último tercio; se propone si el RMSE de validación baja ≥ 10 %.

### Calidad del dato (0.19)

- Cada lectura se guarda con la estructura **V/Q/K** de la guía: valor, bit de calidad Q (0 buena, 1 mala, la indica el equipo) y código de coherencia K (0 normal, 20 fallo del sensor, 30 por encima y 40 por debajo de su rango físico con un 10 % de margen). Además: hora local de la finca, hora UTC de recepción y origen (`csv`, `equipo`, `simulado`).
- Una lectura incoherente **se guarda y no se usa**: el gemelo solo lee Q = 0 y K = 0. La respuesta del conector la lista en `anomalas`.
- Las marcas de tiempo pueden ir en hora local, en UTC (`Z`), con desfase ISO 8601 o en época Unix; se pasan a la hora de la finca. Una marca más de 10 min en el futuro se rechaza (`ignoradas`).
- Los equipos pueden enviar **tags** `{t, v, q, k, ts}` (`Z1.humedad.pv`, `Z1.caudal.pv`, `Z1.riego.acum`, `Z1.riego.total`, `FINCA.lluvia.acum`) o `{"type": "tag", "body": {…}}`.
- Las bases anteriores se migran solas: sus lecturas quedan con Q = 0 y K = 0.
- Rangos, códigos y ejemplos literales: [docs/04_INTERFACES.md](docs/04_INTERFACES.md).

### Gemelo en marcha (0.18)

Resumen; el detalle está en [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md).

- **Ciclo** (`operacion.Operacion.ciclo`). Se lanza:
  - desde el hilo `Servicio`, cada `periodo_min` (15 min);
  - en cuanto un equipo envía lecturas.

  Con la última revisión guardada de la finca, sus lecturas y el clima, ejecuta `gemelo.finca` y `alertas.evaluar`. Registra las alertas nuevas y resueltas y los cambios de salud, y replanifica las órdenes. Si falla, deja el error en el registro y el servicio sigue.
- **Salud** (`salud.zona`):
  - error a 24 h: predicción sin sonda desde cada medianoche de la última semana, con el riego y la lluvia reales;
  - RMSE de las innovaciones;
  - media del NIS frente al intervalo del 95 % de χ²(N)/N (Wilson–Hilferty);
  - α.

  Con ellos, el estado: «sincronizado»; «desviado» (RMSE a 24 h > 10 % del tramo PWP–FC, o sesgo > 3 %); o «sin datos» (> 6 h sin sonda). La alerta `desviacion` sustituye a `calibrar`.
- **Nivel de integración** (`operacion.nivel`): según los equipos que han enviado lecturas o recogido órdenes en las últimas 24 h.
- **Órdenes**:
  - el plan es el siguiente riego de cada zona en 24 h;
  - una orden abierta por zona, con histéresis (90 min, 20 %);
  - las comprometidas no se tocan;
  - los enclavamientos (fuga, agua con la válvula cerrada, presión crítica, depósito crítico) retienen la orden;
  - el equipo la recoge 2 h antes y confirma `en_curso`, `ejecutada` (con litros: cumplimiento) o `fallida`;
  - caduca si pasa su hora sin enviarse y queda «sin confirmar» si pasan 2 h sin noticias.
- **Equipos**: clave `gdr_` + 24 bytes aleatorios; se guarda su huella SHA-256.
- **Finca simulada** (`campo_virtual.CampoVirtual`): habla solo por la API de equipos. Su realidad es otro FAO-56 (consumo × 0,85, τ = 12 h, superficie mojada × 0,75, sonda + 1, lluvia × 1,1) con goteros atascados en la segunda zona (72 %) y agua con la válvula cerrada en la primera la noche antes de conectarse.
- **SOSA/SSN** (`interoperabilidad.sosa`): plataforma, suelos, propiedades con unidades QUDT, sensores con su última observación, el gemelo como sensor virtual con incertidumbre típica, y válvulas con sus actuaciones.

### Caso real (`gemelo.caso`)

- El modelo recibe el riego medido y se compara hora a hora con la sonda.
- La escala de la sonda es lineal entre los umbrales publicados.
- El área del bulbo se identifica con la mitad de calibración: A = L / Δagua.
- Sincronización: modelo libre, tras cortes de la sonda o cada 24 h. Se compara además el filtro de Kalman con una lectura cada 24 h.
- Métricas: RMSE, MAE, sesgo, R², NSE y KGE, y acierto de la clase agronómica.
- El balance de masa cierra a 0 en todas las simulaciones.

### Comparar estrategias (`riego_finca.py`)

- Mismo depósito, bomba y clima para las dos estrategias. Las zonas se riegan de una en una.
- **Temporizador:** N minutos por zona y hora, sin mirar el sensor.
- **Control por humedad:** riega por debajo del umbral, con histéresis y prioridad.
- **Hidráulica:** caudal, presión y energía interpolados según el agua que queda en el depósito, a partir de un vaciado continuo calculado con EPANET.
- **Diferencia con el Gemelo:** el suelo de esta pestaña drena al instante por encima de capacidad de campo, mientras que el Gemelo usa τ y la capa de evaporación. Es una simplificación conocida, que se explica en «Supuestos y límites».

## 6. Fuentes de datos y licencias

| Fuente | Contenido | Licencia y cita |
|---|---|---|
| **Arnesano (Lecce, Italia), feb–sep 2025** · Mendeley Data [10.17632/c837v6p8ph.2](https://data.mendeley.com/datasets/c837v6p8ph/2) | 5 sectores: humedad de la sonda, riegos reconstruidos de las válvulas y umbrales por sector. | CC BY 4.0. Adamo et al. (2026), *Smart Agricultural Technology* 15, 102558; Colizzi et al. (2025), *Smart Agricultural Technology* 11, 101008. |
| **Fresa (Paraguay), jul–sep 2022** · Mendeley Data [10.17632/cjb4vy4mzj.3](https://data.mendeley.com/datasets/cjb4vy4mzj/3) | Sonda capacitiva, caudalímetro y relé de la electroválvula. | CC BY 4.0. Orihuela, Pacheco, Bareiro, Tapia y Manzano. |
| **Open-Meteo**: histórico ERA5 y previsión | ET0 FAO-56 Penman-Monteith, lluvia, humedad, viento y temperatura, horarios. | CC BY 4.0, «Weather data by Open-Meteo.com». Zippenfenig (2023), doi:10.5281/ZENODO.7970649. |
| **IGN MDT05, PNOA y mapa IGN** | Alturas y fondos en «Fincas sobre el mapa». | CC BY 4.0, scne.es. |
| **Mapterhorn** y respaldo Mapzen/AWS | Relieve global y teselas 3D. | Según cada fuente; se atribuyen en el pie de página. |
| **Three.js** (`vendor/`) | Motor 3D, servido localmente. | MIT. |

Sobre el clima y los datos de campo:

- El clima de los casos reales está guardado en `ejemplos/gemelo_reales/clima/`, así que funciona sin red.
- `python datos_reales.py --descargar` reproduce la normalización de los datos de campo.
- `clima.py` espera como máximo unos 8 s. Sin red, usa la última previsión del mismo punto si tiene menos de 24 h; nunca inventa datos.

## 7. Pruebas

### Pruebas unitarias

```powershell
.\.venv\Scripts\python.exe -m unittest discover
```

Son 197 pruebas en total, unos 40 s. Las 5 de la geometría y del editor en JavaScript necesitan Node (vale el que trae Playwright); sin él se omiten. Destacan:

| Archivo | Qué cubre |
|---|---|
| `test_servidor.py` | Errores en castellano, `Host` ajeno, versión servida, apagado con token, borrado de fincas, guardado sin cambios y 409, migración de la base, puerto exclusivo, aviso de versión y ejemplos que cumplen con su bomba. |
| `test_arranque.py` | Reutilizar el mismo gemelo, cerrar el anterior con y sin token, y no arrancar si no se puede. |
| `test_gemelo.py` | FAO-56, cierre del balance, métricas, Open-Meteo simulado, programa de 7 días y veredicto de caudal. |
| `test_mejoras.py`, `test_finca.py` | Validación, EPANET, «Comparar estrategias» y miniaturas. |
| `test_alertas.py` | Cada regla de alerta, su orden y sus umbrales; depósito con relleno nocturno y su cierre; «Hoy» de cada zona; lluvia que permite aplazar un riego; nubosidad y desfase horario de Open-Meteo. |
| `test_sensores.py` | Lectura de CSV y JSON (formatos, errores, contador, alineado por hora), filtro de Kalman (corrige, incertidumbre, sesgo), cada avería, sensores simulados que se detectan, ajuste que recupera el sesgo y mejora la validación, y las rutas. |
| `test_operacion.py` | Intervalo del NIS; salud de un modelo perfecto, de uno sesgado antes y después de ajustarlo y sin sonda; plan; enclavamientos; nivel de integración; ciclo de vida de las órdenes, histéresis y lo comprometido; API de equipos; y un bucle cerrado de 60 h con el servidor real y la finca simulada por HTTP. |
| `test_despliegue.py` | Copia en caliente íntegra, restauración que guarda la base anterior y se niega con el gemelo abierto o con una copia rota, migración de una base sin V/Q/K, y coherencia de `Dockerfile`, `compose.yaml`, `.dockerignore` y `requirements-lock.txt`. |
| `test_maqueta.py` | Malla y geometría de la maqueta, y estructura con marcas únicas, tags y estado as-designed / as-built. |
| `test_asistente.py` | Asistente: zonas dentro y sin solaparse en las cuatro esquinas, fincas estrechas o diminutas, caudal y diámetro, bomba con margen en llano, pendiente y bancales, vista previa sin EPANET y la ruta. |

### Recorridos en Edge

Usan Playwright: está en `.venv` o en `%TEMP%\riego-qa-deps`. Cada uno arranca su propio servidor con una base temporal y, sin red, simula el clima.

| Comprobación | Qué recorre |
|---|---|
| `exportar_maqueta_0190.py` | Exportación glTF desde el estudio 3D: nodos con la marca de cada equipo y los tags de cada zona; estructura de la maqueta. |
| `verificar_operacion_0180.py` | Lo nuevo de la 0.18: pestaña «En marcha», de modelo a gemelo digital con la finca simulada, salud, riego manual recogido, ejecutado y confirmado, propuestas, modo automático, registro y CSV, SOSA/SSN, alta y baja de un equipo, pausa y móvil. |
| `verificar_sensores_0170.py` | Lo nuevo de la 0.17: pestaña «Sensores», plantilla, sensores simulados con sus averías, banda de incertidumbre, «Hoy» con la sonda, ajuste y su aplicación, CSV con una fila errónea, lecturas de un equipo por la API, móvil y borrado. |
| `verificar_gemelo_vivo_0160.py` | Lo nuevo de la 0.16: cálculo automático, «Hoy en tu finca» con alertas e insignia, sol de día y de noche, lluvia, plantas con estrés, agua solo por las tuberías de la zona que riega, depósito, «Ver», calidad, movimiento reducido y móvil. |
| `verificar_sencillez_0150.py` | Lo nuevo de la 0.15: de la portada al veredicto verde con el asistente en 6 clics, «Prefiero dibujar el riego yo», forma rápida, zonas alineadas, tubería que se conecta al pulsar la zona, «Conectar todo», Propiedades básicas y «Avanzado», cambios que se aplican solos, «?» y glosario, textos sin jerga y 375 px. |
| `verificar_mejoras_0140.py` | Lo nuevo de la 0.14: entrada única, ejemplos sin guardado silencioso, paso 4 solo hidráulico, pestañas del Gemelo, avisos, aviso de versión, eliminar una finca y 375 px. |
| `verificar_navegacion.py` | Pasos en cualquier orden y «Comparar estrategias» con las cinco zonas de Arnesano. |
| `verificar_gemelo.py` | Caso real, reproducción en 3D, programa de 7 días, tema claro y móvil. |
| `verificar_galeria.py` | «Mis fincas» con maquetas, búsqueda, Inicio y sin WebGL. |
| `verificar_estudio.py`, `verificar_maqueta.py`, `verificar_espacios.py`, `verificar_localizacion.py` | Estudio 3D, maqueta geográfica, varias fincas y localización con Google Maps. |

Cada recorrido deja su informe JSON y sus capturas en `resultados/`.

### Experimento en bucle cerrado

`comprobaciones/experimento_bucle_cerrado_0180.py` conecta el gemelo con la finca simulada durante 5 días acelerados (48 h, ajuste del modelo, 72 h) y mide:

- el nivel de integración;
- la detección de las averías;
- la identificación de los parámetros escondidos;
- la salud antes del ajuste y después, fuera de muestra;
- el estrés y el agua de la finca de verdad.

Los resultados de esta versión y su discusión están en [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md), §9, y en `documentacion/`.

### Validación con datos reales

`comprobaciones/validacion_datos_reales.py` simula los 6 sectores reales con su riego medido y el clima guardado de Open-Meteo, ajusta el área mojada con la primera mitad de las lecturas y mide la segunda: RMSE en % del tramo PWP–FC (criterio ≤ 10 %), MAE, sesgo, R², NSE y KGE, en tres modos (libre, reinicio diario y Kalman cada 24 h). Resultado en `documentacion/validacion_datos_reales.json` y `.png`; discusión en [docs/06_MODELOS.md](docs/06_MODELOS.md), §6.10.

### Matriz de verificación

`comprobaciones/matriz_verificacion.py` ejecuta las pruebas unitarias, lee los informes de los recorridos y de los experimentos, y evalúa cada requisito de `docs/requisitos.csv` con su evidencia. Escribe el estado en el CSV, `docs/generado/` y las tablas generadas de la memoria (caps. 2, 3 y 8).

### Contenedor

`Dockerfile` (python:3.12-slim, usuario sin privilegios, comprobación de salud) y `compose.yaml` (volumen `riego_datos`, puerto solo en 127.0.0.1, zona horaria de la finca). Copia y restauración con `copia_seguridad.py`. Procedimientos y prueba desde cero: [docs/07_CODIGO_Y_DESPLIEGUE.md](docs/07_CODIGO_Y_DESPLIEGUE.md).

## 8. Límites conocidos

- No se ha probado con equipos reales. El gemelo en marcha intercambia lecturas y órdenes con cualquier equipo que use su API, pero solo se ha validado con la finca simulada. Para equipos de otra máquina, el servidor se abre a la red (`servidor.py --host 0.0.0.0`) sin usuarios ni TLS: hacerlo solo en una red de confianza.
- La hora del clima es la del servidor; no se gestionan zonas horarias distintas.
- La base de datos conserva todas las ejecuciones, porque no se purgan. La columna `tipo` evita decodificarlas al listar.
- Las curvas de bomba incluidas son de ejemplo, y las alturas automáticas son estimaciones que hay que contrastar.
