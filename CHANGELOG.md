# Registro de cambios

Las notas completas de las versiones 0.5 a 0.13 están en [archivo/documentacion/](archivo/documentacion/). Antes de cada cambio grande se guardó una copia en `entregas/`.

## 0.19.0 · 8 de diciembre de 2026 · memoria del proyecto, calidad del dato y despliegue

Esta versión documenta el gemelo como proyecto universitario, siguiendo la rúbrica y la guía de la asignatura, y completa lo que la guía exige a un gemelo para darlo por terminado: datos con calidad y hora, un modelo validado con datos reales, despliegue reproducible y trazabilidad desde el propósito hasta las pruebas.

### Memoria del proyecto ([docs/](docs/00_INDICE.md))

Once documentos, uno por entregable de la guía:

1. CONOPS.
2. Requisitos.
3. Diseño.
4. Interfaces y calidad del dato.
5. Maqueta.
6. Fichas de modelo.
7. Código y despliegue.
8. Verificación.
9. Sostenimiento.
10. Presentación y demostración.
11. Glosario y bibliografía.

Además, el índice con las cinco condiciones mínimas y su evidencia.

- **41 requisitos** con identificador, prioridad, capacidad de origen, método y lugar de verificación, en `docs/requisitos.csv`.
- **Matriz de verificación generada**, no escrita a mano: `comprobaciones/matriz_verificacion.py` ejecuta las pruebas, evalúa la evidencia de cada requisito y rellena las tablas de la memoria. Resultado: 40 de 41 requisitos cumplen; REQ-0084, acceso con usuarios y TLS, sigue pendiente.

### Lo que cambia para el usuario

- **Calidad del dato.** Una lectura imposible (humedad por encima de su rango, litros negativos…) ya no se rechaza: se guarda con su calidad marcada y el gemelo no la usa. La pestaña «Sensores» lo explica al subir un archivo. En el glosario se añade el término «Calidad del dato (V/Q/K)».
- **Horas en UTC.** Las lecturas pueden llevar la hora en UTC (`2026-12-07T13:00Z`), con desfase o en época Unix; el gemelo las pasa a la hora de la finca.

### Por dentro

- **Tags y V/Q/K** (guía, §4.5):
  - cada lectura se guarda con su valor, su bit de calidad Q, su código de coherencia K, la hora de la finca, la hora UTC de recepción y su origen;
  - los equipos pueden enviar tags `Z1.humedad.pv` en el formato de la guía;
  - catálogo de tags por finca (`GET /api/fincas/<id>/tags`) con el último valor y el histórico de cada tag;
  - las bases antiguas se migran solas.
- **Maqueta con marcas** (`estructura_finca.py`):
  - árbol finca → sistema → equipo → componente con una marca única por elemento, atributos, configuración as-designed / as-built y sus tags (`GET /api/fincas/<id>/maqueta`);
  - el glTF exportado lleva en cada zona sus tags.
- **Validación con datos reales** (`comprobaciones/validacion_datos_reales.py`):
  - 6 sectores de dos conjuntos publicados, con el área mojada ajustada en la primera mitad y las métricas en la segunda;
  - sincronizado una vez al día, el modelo cumple el RMSE ≤ 10 % del agua útil en 4 de 6 sectores (mediana del 9,1 %); sin sincronizar, en ninguno.
- **Despliegue:**
  - `compose.yaml` con la zona horaria de la finca y los procedimientos;
  - `copia_seguridad.py` para copias en caliente y restauración segura;
  - prueba completa en Docker desde cero (9 pasos, `documentacion/prueba_despliegue_docker.json`).
- **Pruebas:** 197 pruebas unitarias, todas correctas.
  - Las 5 de la geometría y del editor en JavaScript necesitan Node. La matriz usa el de Playwright si no hay otro.
  - Se corrigieron dos recorridos en Edge y una prueba del editor que tenían expectativas anteriores a la 0.15.0 (memoria, cap. 8, §8.5).

## 0.18.0 · 8 de diciembre de 2026 · el gemelo en marcha

Con esta versión el gemelo deja de ser un cálculo que se pide y pasa a ejecutarse solo, conectado a la finca en los dos sentidos: recibe sus lecturas, mide cuánto se parece a ella, decide el riego y lo envía a un equipo de campo, que confirma lo que hace. La memoria técnica está en [GEMELO_DIGITAL.md](GEMELO_DIGITAL.md).

### Pestaña «En marcha»

Nueva pestaña del paso 5, con estas partes:

- **Nivel de integración** (modelo digital → sombra digital → gemelo digital). Se calcula con los flujos que ha habido de verdad en las últimas 24 h: qué equipos han enviado lecturas y cuáles han recogido órdenes. Dice además qué falta para subir de nivel.
- **Poner en marcha y Pausar.** En marcha, el gemelo se sincroniza solo cada 15 min y en cuanto llegan lecturas, aunque la página esté cerrada (basta con que la ventana negra del gemelo siga abierta). **Sincronizar ahora** fuerza un ciclo.
- **Modo asesor** (el gemelo propone y tú apruebas cada riego) o **automático** (el gemelo aprueba los que pasan sus enclavamientos de seguridad).
- **Salud del gemelo**, con una fila por zona:
  - el error al predecir 24 h sin mirar la sonda, y su sesgo;
  - el error a 1 h;
  - la consistencia del filtro de Kalman (NIS, con su intervalo del 95 %);
  - la última lectura.

  Con todo ello, cada zona queda «sincronizado», «desviado» o «sin datos». Si se desvía, un botón lleva a ajustar el modelo.
- **Órdenes de riego**, con su estado, su motivo y los botones aprobar, rechazar y anular. **Regar ahora** crea una orden manual.
- **Equipos de campo**: alta con una clave que solo se muestra una vez, último contacto y baja. «Cómo se conecta un equipo (API)» explica la API con ejemplos.
- **Registro** de todo lo que pasa en el gemelo, con filtro y descarga en CSV, y la **exportación en formato estándar W3C SOSA/SSN** (JSON-LD).
- **Probar con una finca simulada**: un equipo virtual que hace de finca y habla con el gemelo por la API, como uno de verdad. Su realidad no coincide con el modelo y esconde dos averías: el gemelo tiene que descubrirlas.

«Hoy en tu finca» muestra el estado del gemelo en marcha, su nivel y el próximo riego.

### Órdenes de riego

- **Ciclo de vida:**
  - propuesta → aprobada → enviada (el equipo la ha recogido) → en curso → ejecutada, con los litros medidos;
  - o bien retenida, rechazada, anulada, caducada, fallida o sin confirmar.
- **Historial.** Cada cambio guarda la hora, el motivo y quién lo hizo.
- **Enclavamientos.** La orden queda **retenida**, también en modo automático, hasta que una persona la revise o desaparezca el motivo, si:
  - hay una posible fuga;
  - sale agua con la válvula cerrada;
  - la presión está muy fuera de rango;
  - el depósito no basta.
- **Una sola orden abierta por zona.** Sigue al plan con histéresis: no se registran los retoques de menos de 90 min o del 20 %.
- **Lo comprometido no se toca:** ni lo que ya está en el equipo ni lo aprobado por una persona.
- **Entrega.** El equipo recoge cada orden 2 h antes de su hora; una orden que desaparece de su lista está anulada.
- **Cumplimiento.** Al ejecutarse, el gemelo compara los litros medidos con los previstos y avisa si se apartan más de un 15 % (goteros atascados, filtro sucio).

### Salud y alertas

- Nueva alerta **«El gemelo se ha desviado de la finca»**, que sustituye a la sugerencia de ajustar el modelo cuando la zona ya se desvía.
- Los umbrales de salud y de operación están en `configuracion_riego.json → salud` y `→ operacion`.

### Técnico

- **Módulos nuevos:**
  - `operacion.py`: gemelos en marcha, ciclo, órdenes, equipos, registro, nivel de integración y servicio de fondo;
  - `salud.py`: predicción a 24 h, innovaciones, NIS con el intervalo de Wilson–Hilferty y estado;
  - `interoperabilidad.py`: SOSA/SSN;
  - `campo_virtual.py`: la finca simulada, que también se puede lanzar desde la consola con `--clave`;
  - `gemelo_operacion.js` (`FincaOperacion`): la pestaña «En marcha».
- **`balance_hidrico.simular`** devuelve la innovación (`nu`) y el NIS de cada lectura, y el α del filtro adaptativo en `kalman.alfa`.
- **Rutas nuevas:**
  - API de equipos con clave (`Authorization: Bearer gdr_…`): `GET /api/equipo/config`, `POST /api/equipo/lecturas`, `GET /api/equipo/ordenes` y `POST /api/equipo/ordenes/<id>`;
  - gemelo en marcha: `GET` y `POST /api/fincas/<id>/gemelo`, `GET …/gemelo/resultado`, `GET …/gemelo/eventos` (CSV) y `GET /api/fincas/<id>/sosa`.
- **Base de datos:** tablas nuevas `gemelos`, `ordenes`, `equipos` y `eventos`. De cada clave solo se guarda su huella SHA-256.
- **Glosario:** 12 términos nuevos (nivel de integración, gemelo en marcha, modo, orden de riego, enclavamiento, salud, predicción a 24 h, NIS, equipo de campo, finca simulada, registro y SOSA/SSN); «gemelo digital» se actualiza.
- **Pruebas:**
  - nuevas pruebas `test_operacion.py` (28), entre ellas un bucle cerrado de 60 h con el servidor real y la finca simulada por HTTP;
  - comprobación en Edge `comprobaciones/verificar_operacion_0180.py`;
  - experimento reproducible `comprobaciones/experimento_bucle_cerrado_0180.py`, con sus resultados en `documentacion/`.

## 0.17.0 · 8 de diciembre de 2026 · sensores de campo

Esta versión conecta el gemelo con los sensores de la finca: lee sus lecturas, corrige con ellas el estado del suelo, ajusta el modelo y detecta averías.

### Lecturas de campo

- Nueva pestaña **Sensores** en el paso 5. Admite sondas de humedad, caudalímetros (litros, contador acumulado o caudal instantáneo) y un pluviómetro para toda la finca.
- **Subir un CSV** exportado de un registrador o de Excel:
  - separador `;`, `,` o tabulador, y coma decimal;
  - fecha `2026-12-07 14:00` o `07/12/2026 14:00`, o en dos columnas;
  - una columna por tipo con la zona en otra columna, o una columna por sensor («humedad Zona 1»);
  - la zona por su nombre o su código;
  - un contador acumulado se convierte en litros por intervalo, y un salto atrás cuenta como reinicio.
- Las filas con problemas no se guardan y se dice por qué, con su línea. Una hora con zona horaria se rechaza: las lecturas van en la hora local de la finca.
- **Descargar plantilla** con las zonas de la finca.
- Un **equipo** (registrador, ESP32…) puede enviar las lecturas en JSON a `POST /api/fincas/<id>/lecturas`.
- Las lecturas se guardan en la base local, en la tabla `lecturas`. Reenviar la misma lectura la sustituye. **Borrar lecturas** pide confirmación.

### El gemelo corregido con la sonda

- Con lecturas, el pasado del gemelo lleva el **riego medido** por el caudalímetro y la **lluvia del pluviómetro**; el futuro, el programa propuesto.
- El estado del suelo se corrige con cada lectura de la sonda mediante un **filtro de Kalman** escalar:
  - el modelo pierde precisión cada hora, más con más consumo, riego o lluvia;
  - la lectura la recupera según el error de la sonda;
  - el ruido del modelo se adapta a lo que se equivoca.
- La gráfica muestra la sonda, el **estado estimado** y su **incertidumbre (±2σ)**, que crece en la previsión porque ya no hay lecturas.
- «Hoy en tu finca» muestra la última lectura de cada sonda y la maqueta la rotula.
- En el ejemplo con datos reales, el filtro de Kalman con una lectura diaria se compara con el modelo libre y con la sincronización diaria. Queda a menos de un 10 % de la sincronización directa y además da la incertidumbre.

### Averías

Nuevas alertas, también en la tabla de «Sensores» y con «!» en la maqueta:

- **Posible fuga**: al regar entra un 15 % más de agua que el caudal de diseño (crítica desde un 30 %).
- **Goteros atascados o filtro sucio**: llega un 15 % menos (crítica desde un 30 %).
- **Sale agua con la válvula cerrada**: 3 h seguidas o más con un caudal pequeño, lejos de cualquier riego.
- **La sonda no envía datos** (más de 6 h) o **marca siempre lo mismo** (24 lecturas sin variar).
- **El riego no llega a la sonda**: en dos de los últimos riegos la humedad apenas subió.

Los umbrales están en `configuracion_riego.json → sensores`.

### Ajustar el modelo

- **Ajustar el modelo** busca la superficie mojada, el factor de ET0, el drenaje τ y el sesgo de la sonda que mejor explican las lecturas.
  - Ajusta con los dos primeros tercios de las horas con sonda y comprueba el error con el último tercio.
  - τ solo cambia si las lecturas muestran drenaje.
  - Se propone si el error de validación baja al menos un 10 %.
- **Aplicar el ajuste** lo guarda en las propiedades de cultivo de cada zona con la fecha (`calibrada`) y se puede deshacer. Hacen falta 72 h de sonda y el caudalímetro; si las hay y la zona no está ajustada, una alerta lo sugiere.

### Probar sin sensores

**Probar con sensores simulados** crea 10 días de lecturas de un «campo» distinto del modelo:

- el cultivo consume un 15 % menos;
- el suelo drena más despacio;
- el agua moja un 25 % menos de superficie;
- la sonda marca 1 punto de más.

Lleva dos averías escondidas: goteros atascados en una zona y agua con la válvula cerrada la última noche en otra. Esas lecturas se marcan como **simuladas** en todas partes.

### Técnico

- Nuevos módulos `lecturas.py` (lectura y alineado de las lecturas) y `sensores.py` (lecturas en el gemelo, averías, ajuste y sensores simulados).
- `balance_hidrico.simular` admite `sincronizacion="kalman"`, `sesgo_sonda` y `asimilar_cada_h`, devuelve `inc` (±2σ) por hora y acepta riego medido solo en parte de las horas.
- Rutas nuevas: `GET`, `POST` y `DELETE /api/fincas/<id>/lecturas`, `POST /api/fincas/<id>/lecturas/simular` y `POST /api/gemelo/calibrar`. `/api/gemelo/finca` usa las lecturas de la finca guardada y devuelve `sensores` por zona.
- `finca.validar_agronomia` acepta `factor_et0`, `tau_drenaje_h`, `sesgo_sonda` y `calibrada`.
- Nuevos términos del glosario: filtro de Kalman, ajuste del modelo, factor de ET0, drenaje τ, sesgo de la sonda y fuga.
- Nuevas pruebas `test_sensores.py` (22) y comprobación `comprobaciones/verificar_sensores_0170.py`.

## 0.16.0 · 8 de diciembre de 2026 · un gemelo más realista y «Hoy en tu finca»

Esta versión hace que la maqueta se parezca más a una finca real y que el gemelo diga cómo está la finca ahora y qué requiere atención. Desde esta versión, cada versión se guarda como commit con etiqueta en el repositorio git del proyecto, sin zip.

### La maqueta, más realista

- **Terreno suave:** las pendientes se dibujan continuas y con sombreado suave; los saltos grandes siguen siendo bancales con su muro de piedra. Solo cambia el dibujo: la presión se calcula con la altura de cada bloque, como antes.
- **Texturas con relieve** (mapas de normales) en la hierba, los terrones, la piedra y el hormigón, y **matas de hierba** por el terreno libre.
- **Cielo físico:** el color del cielo y de la bruma depende de la altura del sol.

### Día, noche y clima

- En el Gemelo, **el sol sale y se pone según la fecha, la hora y la ubicación** de la finca. De noche la escena se oscurece y queda la luz de la luna.
- **Lluvia** sobre la finca cuando la previsión la da, más intensa con más milímetros e inclinada con el viento.
- **Nubes** en el horizonte según la nubosidad de la previsión (Open-Meteo ya la devuelve), con una luz más gris si el cielo está cubierto.

### Cultivos que reaccionan

- Con estrés hídrico las plantas **amarillean, se aplastan y se inclinan**; al recuperarse vuelven a su verde.
- Los cultivos anuales (hortalizas y cereal) **crecen** según su fecha de siembra.
- Al regar aparecen **manchas de suelo húmedo** al pie de las plantas, que se secan poco a poco.

### Agua en movimiento

- El agua **corre por las tuberías** que llevan a las zonas que riegan, y solo por esas.
- **Goteo** en las zonas mientras riegan.
- El **depósito** sube y baja con suavidad y su agua se mueve cuando la bomba funciona. En «Mi finca» el nivel es el simulado hora a hora: baja con el riego y se supone que se rellena cada noche (de 0 a 6 h).

### Hoy en tu finca

- Panel nuevo arriba del paso 5: la hora y el tiempo de ahora, el depósito, y una tarjeta por zona con el **agua útil que queda en el suelo**, su estado (bien, regar pronto o con estrés) y el **próximo riego** (cuándo, cuántos minutos y cuántos milímetros).
- **Alertas**, ordenadas por gravedad: estrés próximo, caudal insuficiente, lluvia que permite aplazar un riego, riego que se pierde por debajo de las raíces, depósito que no basta para un día, presión fuera de rango, calor fuerte, helada y previsión sin actualizar. «Ver» lleva la maqueta y el reproductor a la zona y la hora de la alerta.
- Las zonas con alerta llevan un **«!»** en su etiqueta de la maqueta y el paso 5 muestra cuántas alertas hay.
- Al abrir el paso 5 el gemelo **se calcula solo** si la finca tiene ubicación y el último cálculo tiene más de una hora.

### Calidad del dibujo

- «Opciones de la vista» y el reproductor del Gemelo tienen **Calidad: Alta / Ligera**. «Ligera» quita hierba, nubes, lluvia y goteo. Se elige sola en el móvil y si el dibujo va lento; con «reducir movimiento» del sistema, todo se ve pero nada se anima.

### Técnico

- `clima.py` pide la nubosidad en la previsión (no en el histórico, para no invalidar las copias guardadas) y devuelve el desfase horario.
- `gemelo.finca` añade `tiempo`, `deposito`, `ahora` y, por zona, `hoy`, `aplazable` y `etapas`. Nuevo módulo `alertas.py`; la ruta `/api/gemelo/finca` acepta `presiones` y devuelve `alertas`.
- Nuevas pruebas `test_alertas.py` y comprobación `comprobaciones/verificar_gemelo_vivo_0160.py`.

## 0.15.0 · 8 de diciembre de 2026 · más sencilla: tu finca en 3 pasos

Esta versión simplifica la interfaz, explica cada término y hace mucho más fácil montar una finca propia. La copia previa es `entregas/copia_antes_0150_2026-12-07.zip`.

### Crear una finca

- **Asistente «Crear finca nueva»** en tres pantallas (Medidas · Terreno · Riego), con la finca dibujada en planta mientras contestas.
  - **Medidas:** el tamaño de bloque se elige solo (un valor redondo, unos 10 bloques en el lado largo). Cambiarlo a mano queda en «Avanzado».
  - **Terreno:** llano, en pendiente (desnivel y hacia dónde sube) o en bancales (escalones y altura de cada uno).
  - **Riego:** número de zonas, cultivo y esquina del depósito y la bomba. La vista previa dibuja las zonas y las tuberías que se van a crear.
- **«Crear mi finca»** coloca depósito y bomba, reparte las zonas, las une con tuberías y elige la bomba calculando la red. La finca se guarda y queda lista para calcular: de la portada al veredicto hay 6 clics.
- **«Prefiero dibujar el riego yo»** crea solo el terreno, como antes.
- Nueva ruta `POST /api/finca/diseno-basico` (`asistente_finca.py`), con las reglas en `configuracion_riego.json → asistente`.

### Paso 2 · Definir alturas

- **Forma rápida** con las mismas tres formas del asistente. Pide confirmación si sustituye alturas retocadas a mano y se deshace de una vez.
- La entrada explica por qué importan las alturas: cada metro que sube el agua le quita unos 0,1 bar.

### Paso 3 · Diseñar el riego

- Las zonas nuevas salen **alineadas con la finca** (giro 0) y con un **caudal según su superficie** (unos 4 mm/h), no 1 m³/h fijo.
- Con la herramienta Tubería, **pulsar en cualquier punto de una zona** la conecta.
- **«Conectar todo»** en la banda «Siguiente paso»: une las zonas sueltas a la bomba en un solo paso de deshacer. Sustituye al aviso flotante «¿La conecto a la bomba?».
- Una sola indicación de qué hacer: la banda «Siguiente paso». «Qué falta para calcular» se llama igual en todas partes y ya no lista las alturas de una finca en metros, que siempre estaban bien.
- La ayuda para moverse por la escena se queda en «Cómo moverse» y el aviso de la rueda.
- **Propiedades:**
  - Arriba, lo básico de cada elemento: nombre, cultivo, caudal (con su equivalencia en mm/h y L/h) y «Riega en este cálculo» en una zona; capacidad, agua al empezar y reserva en el depósito; el **modelo de bomba** en la bomba; el diámetro en una tubería.
  - Lo demás, plegado en «Forma y tamaño», «Suelo y plantas» y «Avanzado» (presiones, aspiración, rugosidad, posición, mover 1 m). Cada sección recuerda si la abriste.
  - **Los cambios se aplican solos** al salir de cada campo, con un paso de deshacer por cambio. Desaparece «Aplicar cambios».
  - Subtítulos legibles («Zona de riego · Tomate · 600 m²») y sin «LOCAL».
- «Opciones de la vista» reúne etiquetas y relieve. El modelo GLB, la captura, la red para EPANET, los resultados y la curva de bomba van a «Esta finca → Exportar e importar».

### Paso 4 · Calcular

- Rótulo «Presión en cada zona». A la vista quedan el veredicto, las zonas, «¿Qué bomba conviene?» y el coste. Las gráficas y tablas pasan a «Detalle técnico»; el filtro de potencia y el recálculo automático, a «Opciones del cálculo».
- **Bomba recomendada con margen:** entre las que cumplen, primero las que dejan margen de presión en todas las zonas (semáforo verde) y, de ellas, la que menos energía gasta. Antes se elegía la que menos gastaba aunque alguna zona quedara justa. El asistente usa la misma regla.
- «Presupuesto» pasa a «agua máxima del riego» en todos los textos.

### Paso 5 · Gemelo

- En las fincas propias se ven dos pestañas. «Ejemplo con datos reales» solo aparece en los ejemplos con sonda, como Arnesano.
- Sin sonda no se muestran la columna «Sonda» ni Ks/Kcb. Las descargas de cada pestaña se reúnen en un menú.

### Ayuda

- **«?» junto a cada término técnico** (bar, caudal, lámina, EPANET, FAO-56, RMSE…): una burbuja lo explica en una o dos frases y enlaza al glosario.
- **Glosario** con unos 40 términos en cuatro grupos y buscador. El «?» de la cabecera ofrece la guía rápida y el glosario; en la portada, donde no hay guía, abre el glosario directamente.
- La guía rápida está reescrita sin jerga para el nuevo paso 1.

### Menos ruido

- El título de la página muestra el nombre de la finca, sus medidas y el número de zonas. Se quita el menú «⋯», que tenía un solo enlace; «Fincas sobre el mapa» pasa al pie de la portada.
- El estado de guardado dice solo «Guardado», «Cambios sin guardar» o «Copia sin guardar».
- Los pies de página dicen «Estudio orientativo: comprueba los datos de tus equipos antes de comprar o instalar». Las atribuciones de mapas solo se ven sobre el mapa.

### Pruebas

- `test_asistente.py`: distribución en las cuatro esquinas, fincas estrechas y diminutas, caudal y diámetro, bomba con margen en llano, pendiente y bancales, vista previa sin EPANET y la ruta.
- `comprobaciones/verificar_sencillez_0150.py`: el recorrido completo en Edge, de la portada al veredicto verde en 6 clics, y todo lo anterior a 375 px.
- Las comprobaciones anteriores se adaptan a los cambios: sin «Aplicar cambios», con las secciones plegadas y las exportaciones en «Esta finca».
- Corregido al probarlo:
  - tras aplicarse un cambio, el campo siguiente perdía la selección que hace Tab y lo escrito se añadía al valor anterior («12» + «18» → «1218»);
  - «Crear finca» con un borrador pendiente: tras «Descartar» se abría la galería en lugar del asistente, y el aviso «Cambios recuperados del borrador» se quedaba;
  - al abrir el asistente ya no aparece «Última finca recuperada · revisión N»; al reabrir la última finca, el aviso dice su nombre;
  - en el móvil, la vista previa del asistente cabe entera (antes había que desplazarla para ver la última zona);
  - los chips de estado de la maqueta se quedaban en blanco y sin texto al pasar el ratón;
  - «reserva protegida» pasa a «reserva que no se usa» también en las notas del depósito y de «Comparar estrategias».

## 0.14.0 · 5 de diciembre de 2026 · revisión general

Esta versión revisa toda la aplicación. Busca puntos débiles, textos difíciles de entender, cosas que no tenían sentido e interacciones que hacían lo mismo. La copia previa es `entregas/copia_antes_0140_2026-12-05.zip`.

### Arranque y servidor

- **Un solo servidor por puerto.** En Windows dos servidores podían compartir el 8765 y responder con código distinto; ahora el segundo falla con «puerto ocupado».
- **El iniciador reconoce el código, no solo el número de versión.** `/api/estado` devuelve una huella del código (Python, páginas, scripts, estilos y configuración), el `pid` y la carpeta.
  - Si el gemelo abierto es otro, se cierra con `POST /api/apagar`, que exige un token local guardado en `datos/servidor.json`.
  - Las versiones hasta la 0.13.1 no tienen esa ruta: se identifican y se cierran por su pid.
- **Aviso de versión en el navegador.** Una pestaña que se quedó abierta con archivos de otra versión muestra «Se ha abierto otra versión del gemelo…» y el botón **Recargar**.
- **Errores en castellano y en JSON**, también en las peticiones GET. La consola solo muestra los errores; el detalle va a `datos/servidor.log`.
- **Cabecera `Host` comprobada.** Solo se aceptan nombres locales, lo que cierra el hueco de *DNS rebinding*.
- **Versión puesta por el servidor.** Las páginas usan `?v=__VERSION__` y el servidor la sustituye al servirlas, así que no quedan cachés con versiones viejas.
- **Clima.** Espera como máximo unos 8 s. Sin red, usa la última previsión del mismo punto, si tiene menos de 24 h, y lo indica. Las cachés de más de 7 días se borran.
- **Iniciador.**
  - El título de la ventana dice que no se cierre.
  - Si falta Python, sugiere el comando `winget`.
  - Las dependencias no se comprueban en cada arranque.
- **Prototipo archivado.** El laboratorio inicial (`panel_riego.html`, `simulador.py` y su motor) está en `archivo/prototipo_04/`. Se quitan sus rutas y sus enlaces «Laboratorio».

### Editor

- **Un único selector de cultivo** con los 9 cultivos de FAO-56. El aspecto 3D se deduce del cultivo (por ejemplo, tomate → hortaliza, arándano → frutal). Las fincas antiguas se convierten solas.
- **«Necesidades de riego» de cada zona:** suelo, profundidad de raíces, fecha de siembra y la nueva **superficie mojada**.
  - La lámina de riego se calcula sobre la superficie mojada.
  - En Arnesano se usa el bulbo calibrado de 2,4 m², así que el ejemplo deja de salir «insuficiente».
- **Un solo vocabulario:**
  - «zona» (botón «Zona», «N zonas»);
  - «altura» en lugar de «cota» en el editor en metros;
  - «Punto de conexión»;
  - «Ya hay un depósito», que además selecciona el existente.
- **Deshacer y rehacer** con un único manejador: Ctrl+Z, Ctrl+Y y Ctrl+Mayús+Z, que no actúa dentro de campos de texto. En Alturas también hay **Rehacer**.
- **Avisos flotantes.** Los errores se quedan hasta que se cierran y el autoguardado no los tapa.
- **Panel de propiedades según el paso:** abierto en «Diseñar el riego» y plegado en Calcular y Gemelo, también al pasar de móvil a escritorio.

### Navegación

- **«Esta finca»** sustituye a «Mis fincas» en la cabecera: renombrar, cálculos anteriores, exportar, importar y **eliminar**. Las fincas se abren desde Inicio.
  - Se quitan la portada duplicada del menú y el clic oculto en el título.
- **Eliminar fincas** desde «Esta finca» y desde las tarjetas, con confirmación. La finca desaparece de la galería, pero sus revisiones se conservan.
- **Ejemplos sin guardados silenciosos.** Se abren como «Copia sin guardar», siempre en «Diseñar el riego».
  - Al salir con cambios se pregunta Guardar, Descartar o Cancelar.
  - Guardar sin cambios no crea una revisión.
  - Si se calcula una copia, se guarda para conservar el resultado y se avisa.
- **Un solo camino para calcular:** el paso 4 o la banda «Siguiente paso». «Fincas sobre el mapa» no tiene barra de pasos: allí un selector «Diseñar · Calcular · Gemelo» en la cabecera de la maqueta sustituye a los antiguos botones «Calcular riego →» y «← Volver al diseño».
- **Marcas de paso hecho** según el estado real: terreno, red conectada, resultado vigente y gemelo calculado.
- **Al reabrir una finca calculada** se restaura su último resultado.
- **Portada:**
  - «Cómo funciona» tiene 5 pasos;
  - «Continuar donde lo dejé» solo aparece si hay algo que continuar;
  - las tarjetas muestran el cultivo real («Tomate, Calabacín…»).
- **Exportaciones** con el nombre de la finca.

### Paso 4 · Calcular (solo hidráulica)

- **Veredicto:** «La presión llega bien a las N zonas», con el escenario simulado y un enlace al Gemelo para ver si el agua es suficiente.
- **Semáforo de tres estados** (verde con margen, ámbar cerca del límite, rojo fuera de rango). Es el mismo en el resumen, la leyenda y la maqueta 3D.
- **Etiquetas 3D** con la presión («· 4,8 bar»), nunca «sin señal».
- **Valores legibles:**
  - «4,8 bar» cuando el mínimo y el máximo coinciden;
  - dos decimales si la zona falla por poco (6,02 bar frente a un máximo de 6);
  - lámina «≈ 42,7 mm/h sobre 2,4 m² mojados».
- **Bombas:**
  - «No cumple» dice el motivo, por ejemplo «supera 6 bar en Sector 1»;
  - se recomienda la que menos energía gasta por m³ entre las que cumplen;
  - el Huerto familiar usa la bomba de 0,75 kW, porque con la de 1,5 kW pasaba de 6 bar.
- **Una sola presentación de cada resultado.** Las tablas pasan a «Detalle técnico» y los rótulos son más claros:
  - «Mostrar solo bombas de hasta… kW»;
  - «Agua máxima para este riego (m³)»;
  - «€ al mes si repites este riego una vez al día».
- **Historial.** «Abrir» muestra el resultado en su paso: hidráulica, comparación o programa de 7 días.

### Paso 5 · Gemelo (todo el agua del cultivo)

- **Tres pestañas:** «Programa de 7 días», «Comparar estrategias» (el laboratorio, que sale del paso 4) y «Ejemplo con datos reales».
  - La ubicación es compartida.
  - El caudal es el de EPANET del último cálculo, o el nominal si no hay cálculo.
- **«Caudal suficiente»** se decide con la simulación: sin estrés en 7 días y con el riego necesario dentro de la ventana de 6 a 20 h.
  - El estrés se cuenta con Ks < 0,95. Así la hora en que el modelo decide regar ya no cuenta como «día de estrés».
  - Si no basta, dice cuántas horas de riego al día harían falta.
- **Gráficas:**
  - umbral de riego p·TAW;
  - eje hasta capacidad de campo + 3;
  - riego pasado rayado («supuesto por el modelo»);
  - tarjetas de la zona elegida.
- **Comparar estrategias:**
  - un temporizador real («Minutos por zona y hora») frente al control por humedad;
  - 24 h desde las 6:00;
  - un solo botón, **Simular y comparar**, que muestra el tiempo transcurrido;
  - una frase de conclusión;
  - **Reproducir**;
  - eje en hora local con *tooltip*;
  - aviso de resultado desactualizado.
  - Se quitan el activo simulado en directo y la validación del modelo antiguo.
- **Caso real:**
  - leyenda de RMSE, NSE y KGE;
  - agua aplicada en m³ y en mm/día sobre el bulbo;
  - «sin dato de sonda» cuando falta la lectura.
- **CSV** con BOM, punto y coma y coma decimal, para que Excel en español los abra bien.
- En el Gemelo se oculta la leyenda de presión: la maqueta muestra humedad, con un tono neutro.

### Pruebas

- **Pruebas nuevas:**
  - `test_servidor.py`: errores, apagado, borrado, versión servida, puerto exclusivo, aviso de versión y ejemplos que cumplen con su bomba;
  - `test_arranque.py`: reutilizar el mismo gemelo, cerrar el anterior con y sin token, no arrancar si no se puede.
- **Prueba nueva del veredicto de caudal** en `test_gemelo.py`.
- **Comprobaciones en Edge** adaptadas a la nueva navegación.

## 0.13.1 · zonas del ensayo y menú libre

- El laboratorio ensaya hasta 12 zonas, regadas de una en una.
- El paso 1 se llama «Inicio» y muestra Mis fincas sin cerrar la finca abierta.
- Ningún paso queda bloqueado: sin finca abierta, los pasos 2 a 5 dicen qué falta.

## 0.13.0 · gemelo digital con datos reales

- Paso 5 «Gemelo»:
  - balance hídrico FAO-56 horario con clima real de Open-Meteo;
  - contraste con sondas de humedad de Arnesano (Italia, 2025) y Paraguay (2022);
  - métricas de ajuste y sincronización con la sonda.
- Programa de riego de 7 días para la finca del usuario.
- El laboratorio de la finca pasa a usar el suelo FAO-56 y el caudal de EPANET según el agua del depósito.

## 0.12.0 · «Mis fincas» con maquetas 3D

- El paso 1 y la portada son una galería con la maqueta 3D de cada finca, su estado (calculada, lista o qué falta) y los ejemplos.
- Un único renderizador WebGL dibuja todas las tarjetas.

## 0.11.0 · interfaz renovada

- Portada nueva, cabecera con los pasos y cajón lateral para las fincas.
- Plantillas de huerto, frutales y viñedo.
- Resultados en lenguaje llano: semáforo por zona, coste de cada riego y bomba recomendada.
- Maqueta 3D realista: terreno con muros de piedra, cultivos con su forma, cielo y sombras.
- Guía rápida.

## 0.10.0 · editor en metros

- Fincas en metros sin mapa: largo, ancho y bloques con alturas, y diseño del riego sobre ellas.

## 0.9.0 · guardado, informe y laboratorio de la finca

- Las propiedades se aplican al guardar, cambiar de elemento o calcular.
- Preparación guiada para calcular.
- Historial de cálculos y revisiones.
- Informe imprimible.
- Laboratorio de humedad y turnos sobre la propia finca.
