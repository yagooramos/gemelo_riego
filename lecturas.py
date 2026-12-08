"""Lecturas de campo de una finca: sondas de humedad, caudalímetros y pluviómetro.

Llegan en CSV (exportado de un registrador o de Excel) o en JSON (enviadas por un equipo). Cada lectura
lleva la hora local de la finca, la zona y uno o varios valores. Columnas reconocidas (da igual
mayúsculas, acentos o unidades entre paréntesis):

| Columna                                         | Qué es                                            | Unidad |
|-------------------------------------------------|---------------------------------------------------|--------|
| fecha_hora, ts, timestamp, fecha (+ hora)       | hora local de la finca, UTC («Z») o época Unix    |        |
| zona, sector                                    | id o nombre de la zona (vacío en el pluviómetro)  |        |
| humedad, humedad_pct, soil_moisture, vwc        | humedad del suelo                                 | % vol. |
| litros, riego_l, agua_l                         | agua aplicada desde la lectura anterior           | L      |
| contador_l, contador, totalizador               | lectura acumulada del contador                    | L      |
| caudal, caudal_l_h, flow                        | caudal instantáneo                                | L/h    |
| lluvia, lluvia_mm, pluviometro                  | lluvia desde la lectura anterior                  | mm     |
| q, calidad / k, coherencia (opcionales)         | calidad de comunicación y código de coherencia    |        |

También vale una columna por sensor, con la zona detrás del tipo: «Humedad Zona 1», «litros_Z2».

Un equipo también puede enviar cada valor como un tag de la guía de la asignatura (V/Q/K con marca de
tiempo): `{"t": "Z1.humedad.pv", "v": 23.4, "q": 0, "k": 0, "ts": "2026-12-08T09:00:00Z"}`, suelto o dentro
de `{"type": "tag", "body": {…}}`. El catálogo de tags de cada finca lo da `catalogo()`.

Calidad del dato: cada lectura se guarda con V (valor), Q (0 comunicación correcta, 1 fallo) y K (coherencia,
códigos en `K`). Un valor fuera de su rango físico con un 10 % de margen se guarda igualmente (todo lo que llega
queda en el histórico) pero con K=30 o K=40, y los modelos solo usan lecturas con Q=0 y K=0.

Las marcas de tiempo con zona horaria («Z», «+01:00») o en época Unix se pasan a la hora local del gemelo, que es
la del ordenador donde corre (sincronizado por NTP) y debe coincidir con la de la finca.

Las acumulaciones (litros, lluvia) cuentan en la hora que acaba en su marca, (H−1, H], como la lluvia
de Open-Meteo; la humedad y el caudal se promedian en esa misma hora.
"""
import csv
from datetime import datetime, timedelta, timezone
import io
import math
import re
import unicodedata

TIPOS = ("humedad", "riego_l", "caudal_l_h", "lluvia_mm")
ACUMULADOS = ("riego_l", "lluvia_mm")
ALIAS = {
    "ts": ("fecha_hora", "fechahora", "ts", "timestamp", "datetime", "marca_de_tiempo", "instante"),
    "fecha": ("fecha", "date", "dia"),
    "hora": ("hora", "hour", "time"),
    "zona": ("zona", "sector", "zone", "zona_id"),
    "humedad": ("humedad_pct", "humedad_suelo", "humedad", "soil_moisture", "moisture", "vwc", "sonda"),
    "riego_l": ("riego_l", "agua_l", "litros", "liters", "litres", "riego", "agua"),
    "contador_l": ("contador_l", "contador", "totalizador", "acumulado_l"),
    "caudal_l_h": ("caudal_l_h", "caudal_lh", "caudal", "flow"),
    "lluvia_mm": ("lluvia_mm", "lluvia", "rain", "pluviometro", "precipitacion"),
    "q": ("q", "calidad", "quality"),
    "k": ("k", "coherencia", "coherence"),
    "tag": ("tag",),
}
VALORES = ("humedad", "riego_l", "contador_l", "caudal_l_h", "lluvia_mm")
NOMBRES = {"humedad": "humedad", "riego_l": "litros", "contador_l": "contador", "caudal_l_h": "caudal", "lluvia_mm": "lluvia"}
MAX_FILAS = 50000
MAX_IGNORADAS = 20
ORIGENES = ("csv", "equipo", "simulado")

# ---------- Calidad del dato: V/Q/K (guía de la asignatura, 4.5.1) ----------
Q_OK, Q_FALLO = 0, 1
K_OK, K_SIN_INICIAR, K_SENSOR, K_ALTO, K_BAJO = 0, 10, 20, 30, 40
K = {0: "correcto", 10: "no inicializado (aún no hay lecturas)", 20: "fallo de sensor (lo indica el equipo)",
     30: "fuera de rango superior", 40: "fuera de rango inferior", 50: "discrepancia entre sensores duplicados",
     60: "rotura de hilo o sonda bloqueada", 80: "estados incompatibles"}
MARGEN = 0.10  # un valor es incoherente si supera el máximo del rango físico en más de un 10 %
FINCA = "FINCA"  # equipo de los sensores de toda la finca (pluviómetro)
# Magnitud → (sufijo del tag EQUIPO.magnitud.cualificador, unidad, rango físico, qué mide, de dónde sale).
MAGNITUDES = {
    "humedad": ("humedad.pv", "% vol.", (0, 60), "Humedad volumétrica del suelo en la zona de raíces", "sonda de humedad"),
    "riego_l": ("riego.acum", "L", (0, 200000), "Agua aplicada desde la lectura anterior", "contador de la zona"),
    "contador_l": ("riego.total", "L", (0, 1e9), "Lectura acumulada del contador (se convierte en riego.acum)", "contador de la zona"),
    "caudal_l_h": ("caudal.pv", "L/h", (0, 100000), "Caudal instantáneo del ramal", "caudalímetro de la zona"),
    "lluvia_mm": ("lluvia.acum", "mm", (0, 100), "Lluvia desde la lectura anterior", "pluviómetro de la finca"),
}
RANGOS = {c: m[2] for c, m in MAGNITUDES.items()}


def umbrales(tipo):
    """Límites de coherencia de una magnitud: por debajo de su mínimo físico (no hay litros ni humedad negativos)
    → K=40; por encima del máximo más un 10 % del rango → K=30."""
    lo, hi = RANGOS[tipo]
    return lo, hi + MARGEN * (hi - lo)


def coherencia(tipo, v):
    lo, hi = umbrales(tipo)
    return K_BAJO if v < lo else K_ALTO if v > hi else K_OK


def nombre_tag(zona, tipo):
    """«Z1», «humedad» → «Z1.humedad.pv»; el pluviómetro es de la finca: «FINCA.lluvia.acum»."""
    return f"{zona or FINCA}.{MAGNITUDES[tipo][0]}"


def _de_tag(texto):
    """«Z1.humedad.pv» → («Z1», «humedad»); también sin cualificador («Z1.humedad», «FINCA.lluvia»). None si no encaja."""
    partes = str(texto or "").strip().split(".")
    if len(partes) < 2 or not partes[0]:
        return None
    resto = ".".join(partes[1:]).lower()
    for tipo, m in MAGNITUDES.items():
        if resto in (m[0], m[0].split(".")[0] if tipo != "contador_l" else m[0]):
            equipo = partes[0]
            return ("" if equipo.upper() == FINCA else equipo), tipo
    return None


def catalogo(zonas):
    """Catálogo de tags de una finca (ficha del anexo 10.2 de la guía): las lecturas de cada zona y de la finca y
    las órdenes de riego que el gemelo escribe en el equipo."""
    def ficha(equipo, tipo, servicios):
        sufijo, unidad, (lo, hi), que, origen = MAGNITUDES[tipo]
        bajo, alto = umbrales(tipo)
        return {"tag": f"{equipo}.{sufijo}", "elemento": equipo, "tipo": "FLOAT", "unidad": unidad, "rango": [lo, hi],
                "descripcion": que, "origen": origen, "sentido": "lectura",
                "periodo": "el del equipo (15 min por defecto); cuenta en la hora que acaba en su marca",
                "calidad": f"Q=1 si el equipo lo indica; K=40 si < {bajo:g}, K=30 si > {alto:g} {unidad}, K=20 si el equipo "
                           "informa fallo de sensor. Solo Q=0 y K=0 entran en los modelos.",
                "servicios": servicios}
    salida = []
    for ident, _ in zonas:
        salida.append(ficha(ident, "humedad", ["estado del suelo (filtro de Kalman)", "ajuste del modelo", "salud del gemelo",
                                               "sonda bloqueada o con deriva"]))
        salida.append(ficha(ident, "riego_l", ["riego pasado medido", "cumplimiento de órdenes", "fuga y goteros atascados"]))
        salida.append(ficha(ident, "contador_l", ["se convierte en riego.acum"]))
        salida.append(ficha(ident, "caudal_l_h", ["fuga y goteros atascados", "agua con la válvula cerrada"]))
        salida.append({"tag": f"{ident}.riego.command", "elemento": ident, "tipo": "JSON", "unidad": "min / L", "rango": None,
                       "descripcion": "Orden de riego aprobada: inicio, minutos y litros previstos", "origen": "gemelo (operación)",
                       "sentido": "escritura (lista blanca: solo órdenes de riego de esta zona)", "periodo": "por evento (el equipo "
                       "consulta GET /api/equipo/ordenes cada 15 min)", "calidad": "Enclavamientos antes de aprobar; caduca si no se "
                       "recoge a su hora y queda «sin confirmar» tras 2 h sin noticias", "servicios": ["programa de riego", "modo automático"]})
        salida.append({"tag": f"{ident}.riego.command.feedback", "elemento": ident, "tipo": "JSON", "unidad": "L", "rango": None,
                       "descripcion": "Informe del equipo: en curso, ejecutada o fallida, con los litros aplicados",
                       "origen": "equipo de campo", "sentido": "lectura", "periodo": "por evento",
                       "calidad": "Solo de la orden entregada a ese equipo", "servicios": ["cumplimiento de órdenes", "registro"]})
    salida.append(ficha(FINCA, "lluvia_mm", ["lluvia medida en lugar de la de Open-Meteo"]))
    return salida


def clave(texto):
    """«Humedad (%) Zona 1» → «humedad_zona_1»: sin acentos, unidades ni signos."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(texto or ""))
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def numero(texto):
    """Número con coma o punto decimal («12,5», «1.234,5», «1,234.5»); None si la celda está vacía."""
    if isinstance(texto, bool):
        raise ValueError("valor no numérico")
    if isinstance(texto, (int, float)):
        v = float(texto)
    else:
        s = str(texto or "").strip().replace(" ", "").replace(" ", "")
        if not s:
            return None
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        elif "," in s:
            s = s.replace(",", ".")
        v = float(s)
    if not math.isfinite(v):
        raise ValueError("valor no numérico")
    return v


_FECHA = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})|(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
_HORA = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,]\d+)?)?")


def _local(t):
    """Instante con zona horaria → hora local del gemelo (la del ordenador), sin zona."""
    return t.astimezone().replace(tzinfo=None, second=0, microsecond=0)


def instante(texto, hora=None):
    """Fecha y hora local: «2026-12-07 14:00», «2026-12-07T14:00:00», «07/12/2026 14:00» (día primero).

    Con zona horaria («…T13:00:00Z», «…+01:00») o en época Unix (segundos) se pasa a la hora local del gemelo."""
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        texto = repr(float(texto))
    s = str(texto or "").strip()
    if hora not in (None, ""):
        s = f"{s} {str(hora).strip()}"
    if re.fullmatch(r"\d{9,10}(\.\d+)?", s):
        return _local(datetime.fromtimestamp(float(s), timezone.utc))
    m = _FECHA.match(s)
    if not m:
        raise ValueError("fecha no válida")
    resto = s[m.end():].lstrip("T ").strip()
    hh = mm = 0
    if resto:
        h = _HORA.match(resto)
        if not h:
            raise ValueError("hora no válida")
        hh, mm = int(h.group(1)), int(h.group(2))
        cola = resto[h.end():].strip()
        if cola:
            z = re.fullmatch(r"(Z|UTC|GMT)|([+-])(\d{2}):?(\d{2})", cola, re.I)
            if not z:
                raise ValueError("hora no válida")
            desfase = timedelta(0) if z.group(1) else (1 if z.group(2) == "+" else -1) * timedelta(hours=int(z.group(3)), minutes=int(z.group(4)))
            if abs(desfase) > timedelta(hours=14):
                raise ValueError("zona horaria no válida")
            zona_horaria = timezone(desfase)
        else:
            zona_horaria = None
    if m.group(1):
        a, me, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        d, me, a = int(m.group(4)), int(m.group(5)), int(m.group(6))
    try:
        t = datetime(a, me, d, hh, mm)
    except ValueError:
        raise ValueError("fecha no válida") from None
    return _local(t.replace(tzinfo=zona_horaria)) if zona_horaria else t


def _frase(texto):
    return texto[:1].upper() + texto[1:]


def etiqueta(ts):
    """Hora del gemelo a la que pertenece una marca: la que acaba en ella, (H−1, H]. «…T13:20» → «…T14:00»."""
    t = datetime.fromisoformat(ts) if isinstance(ts, str) else ts
    if t.minute or t.second:
        t = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return t.strftime("%Y-%m-%dT%H:00")


def _columnas(cabecera):
    """Qué es cada columna: (campo, zona de la columna o None). Las columnas desconocidas se ignoran."""
    salida = []
    for nombre in cabecera:
        k = clave(nombre)
        campo = next((c for c, alias in ALIAS.items() if k in alias), None)
        if campo:
            salida.append((campo, None))
            continue
        # Una columna por sensor: tipo y, detrás, la zona («humedad_zona_1»).
        ancha = None
        for c in VALORES:
            for a in sorted(ALIAS[c], key=len, reverse=True):
                if k.startswith(a + "_") and len(k) > len(a) + 1:
                    ancha = (c, k[len(a) + 1:])
                    break
            if ancha:
                break
        salida.append(ancha or (None, None))
    return salida


def _filas_csv(texto):
    texto = texto.lstrip("﻿")
    lineas = texto.splitlines()
    if not lineas:
        raise ValueError("El archivo está vacío")
    primera = lineas[0]
    sep = max((";", "\t", ","), key=lambda c: (primera.count(c), c == ";"))
    lector = csv.reader(io.StringIO(texto), delimiter=sep)
    cabecera = next(lector, None)
    if not cabecera:
        raise ValueError("El archivo está vacío")
    return cabecera, ((n, fila) for n, fila in enumerate(lector, start=2))


def _desde_tag(d):
    """Mensaje tag de la guía ({"t","v","q","k","ts"}, suelto o en {"type":"tag","body":…}) → fila con columnas."""
    if d.get("type") == "tag" and isinstance(d.get("body"), dict):
        d = d["body"]
    if "t" not in d or "v" not in d:
        return d
    fila = {"ts": d.get("ts"), "q": d.get("q"), "k": d.get("k")}
    destino = _de_tag(d["t"])
    if destino is None:
        fila["tag"] = str(d["t"])[:80]
    else:
        fila["zona"], fila[destino[1]] = destino[0], d["v"]
    return fila


def _filas_json(lista):
    if not isinstance(lista, list):
        raise ValueError("Las lecturas deben ser una lista")
    lista = [_desde_tag(d) if isinstance(d, dict) else d for d in lista]
    cabecera = []
    for d in lista:
        if isinstance(d, dict):
            for k in d:
                if k not in cabecera:
                    cabecera.append(k)
    return cabecera, ((n, [d.get(k) if isinstance(d, dict) else None for k in cabecera]) for n, d in enumerate(lista, start=1))


def _codigo(celda, maximo):
    """Q o K enviados por el equipo: entero entre 0 y `maximo`; vacío → 0."""
    v = numero(celda)
    if v is None:
        return 0
    if v != int(v) or not 0 <= v <= maximo:
        raise ValueError
    return int(v)


def leer(datos, zonas, ahora=None):
    """Lecturas de un CSV (texto) o de una lista JSON, con las zonas de la finca [(id, nombre)].

    Devuelve {"filas": [{zona, tipo, ts, valor[, q, k]}], "ignoradas": [{linea, motivo}], "anomalas": [{linea,
    motivo}], "total": n}. Las filas que no se pueden interpretar (fecha, zona, número) no se guardan y se explica
    por qué. Las que sí, se guardan con su calidad: Q y K solo aparecen cuando no son 0, y entonces la fila se
    anota también en «anomalas» (se guarda, pero los modelos no la usan). Con `ahora` (hora del gemelo), una
    marca más de 10 minutos en el futuro se rechaza: el reloj del equipo no está sincronizado.
    """
    cabecera, filas = _filas_csv(datos) if isinstance(datos, str) else _filas_json(datos)
    cols = _columnas(cabecera)
    campos = {c for c, _ in cols}
    if not ({"ts", "fecha"} & campos):
        raise ValueError("Falta la columna de fecha y hora (fecha_hora, ts o fecha)")
    if not any(c in VALORES for c in campos):
        raise ValueError("No hay ninguna columna de lecturas (humedad, litros, contador, caudal o lluvia)")
    por_clave = {}
    for ident, nombre in zonas:
        por_clave.setdefault(clave(ident), ident)
        por_clave.setdefault(clave(nombre), ident)
    unica = zonas[0][0] if len(zonas) == 1 else None
    salida, ignoradas, anomalas, total, contadores = [], [], [], 0, {}
    limite = ahora + timedelta(minutes=10) if ahora else None

    def anotar(lista, linea, motivo):
        if len(lista) < MAX_IGNORADAS:
            lista.append({"linea": linea, "motivo": motivo})
        else:
            lista[-1] = {"linea": None, "motivo": "y más filas con problemas"}

    def ignorar(linea, motivo):
        anotar(ignoradas, linea, motivo)

    for linea, celdas in filas:
        if not any(str(c or "").strip() for c in celdas):
            continue
        total += 1
        if total > MAX_FILAS:
            raise ValueError(f"Como máximo {MAX_FILAS:,} lecturas por envío".replace(",", "."))
        valores = dict(zip((c for c, _ in cols), celdas))
        if str(valores.get("tag") or "").strip():
            ignorar(linea, f"El tag «{str(valores['tag']).strip()}» no está en el catálogo de la finca")
            continue
        try:
            t = instante(valores.get("ts") or valores.get("fecha"), valores.get("hora") if "ts" not in valores else None)
        except ValueError as error:
            ignorar(linea, _frase(str(error)))
            continue
        if limite and t > limite:
            ignorar(linea, f"La hora {t:%d/%m/%Y %H:%M} es posterior a la del gemelo: revisa el reloj del equipo")
            continue
        try:
            q_fila, k_fila = _codigo(valores.get("q"), 1), _codigo(valores.get("k"), 255)
        except (TypeError, ValueError):
            ignorar(linea, "Q debe ser 0 o 1 y K un código entre 0 y 255")
            continue
        ts = t.strftime("%Y-%m-%dT%H:%M")
        zona_fila = str(valores.get("zona") or "").strip()
        problemas, nuevas = [], []
        for (campo, zona_col), celda in zip(cols, celdas):
            if campo not in VALORES:
                continue
            try:
                v = numero(celda)
            except (TypeError, ValueError):
                problemas.append(f"{NOMBRES[campo]} no numérico")
                continue
            if v is None:
                continue
            k = k_fila or coherencia(campo, v)
            if campo == "lluvia_mm":
                nuevas.append(("", campo, v, k))  # el pluviómetro es de toda la finca
                continue
            texto = zona_col if zona_col is not None else zona_fila
            ident = por_clave.get(clave(texto)) if texto else unica
            if ident is None:
                problemas.append(f"la zona «{texto}» no existe en la finca" if texto else "indica la zona")
                continue
            nuevas.append((ident, campo, v, k))
        if problemas:
            ignorar(linea, _frase("; ".join(problemas)))
            continue
        malas = []
        for ident, campo, v, k in nuevas:
            if q_fila or k:
                malas.append(f"{NOMBRES[campo]} {v:g}: " + (f"K={k}, {K.get(k, 'código del equipo')}" if k else "Q=1, fallo de comunicación"))
            if campo == "contador_l":
                if not (q_fila or k):  # un totalizador incoherente no se resta: se pierde ese tramo
                    contadores.setdefault(ident, []).append((ts, v))
                continue
            fila = {"zona": ident, "tipo": campo, "ts": ts, "valor": round(v, 4)}
            if q_fila:
                fila["q"] = q_fila
            if k:
                fila["k"] = k
            salida.append(fila)
        if malas:
            anotar(anomalas, linea, _frase("; ".join(malas)) + ". Se guarda, pero el gemelo no la usa")
    # Contador acumulado → litros de cada intervalo (un salto atrás es un reinicio y no cuenta).
    for ident, serie in contadores.items():
        serie.sort()
        for (_, a), (ts, b) in zip(serie, serie[1:]):
            if 0 <= b - a < 1e6:
                salida.append({"zona": ident, "tipo": "riego_l", "ts": ts, "valor": round(b - a, 4)})
    if not salida and not ignoradas:
        raise ValueError("No hay lecturas en el archivo")
    return {"filas": salida, "ignoradas": ignoradas, "anomalas": anomalas, "total": total}


def alinear(filas, horas, hasta=None):
    """Lecturas guardadas → series horarias sobre la rejilla del gemelo: {zona: {tipo: [valor o None]}}.

    Humedad y caudal: media de la hora. Litros y lluvia: suma; entre la primera y la última lectura de ese
    tipo, una hora sin lectura cuenta como 0 (el contador no registró agua). `hasta`: índice de la última hora
    que se considera (la actual): lo posterior no se usa.
    """
    indice = {h[:13]: i for i, h in enumerate(horas)}
    limite = len(horas) - 1 if hasta is None else hasta
    acum = {}
    for f in filas:
        if f.get("q") or f.get("k"):  # solo lecturas válidas (Q=0, K=0)
            continue
        i = indice.get(etiqueta(f["ts"])[:13])
        if i is None or i > limite:
            continue
        acum.setdefault((f["zona"], f["tipo"]), {}).setdefault(i, []).append(f["valor"])
    salida = {}
    for (zona, tipo), por_hora in acum.items():
        serie = [None] * len(horas)
        if tipo in ACUMULADOS:
            for i in range(min(por_hora), max(por_hora) + 1):
                serie[i] = round(sum(por_hora.get(i, [])), 4)
        else:
            for i, v in por_hora.items():
                serie[i] = round(sum(v) / len(v), 3)
        salida.setdefault(zona, {})[tipo] = serie
    return salida
