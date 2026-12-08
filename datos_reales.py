"""Casos reales de campo para el gemelo digital.

- Arnesano (Lecce, Italia, 2025): 5 sectores con sonda de humedad, válvulas y agua aplicada.
  Mendeley Data c837v6p8ph v2, CC BY 4.0.
- Fresa en Paraguay (2022): humedad, caudalímetro acumulado y relé de la electroválvula.
  Mendeley Data cjb4vy4mzj v3, CC BY 4.0.

`descargar()` baja los originales a datos/reales/<caso>/original (no se incluyen en el proyecto).
`normalizar()` los convierte en una serie horaria compacta que sí se incluye en
ejemplos/gemelo_reales/<caso>.json, junto con el clima de Open-Meteo de ese periodo, para que
la demostración funcione sin internet. Uso: python datos_reales.py [--descargar]
"""
import csv
from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil
import sys
from urllib.request import Request, urlopen

import clima

RAIZ = Path(__file__).resolve().parent
ORIGINALES = RAIZ / "datos" / "reales"
INCLUIDOS = RAIZ / "ejemplos" / "gemelo_reales"
API = "https://data.mendeley.com/public-api/datasets"

FUENTES = {
    "arnesano": {
        "dataset": "c837v6p8ph", "version": 2,
        "carpetas": {"merged": "f4c460a9-f342-4df1-99bc-92d2abd1b670", "preprocessed": "ad576e88-68c2-43a9-ad63-a6a357632dc5",
                     "irrigation_events": "b2437385-f171-4ad7-a256-cb1dd2d481b0"},
        "titulo": "Soil Moisture, Irrigation Actuator and Weather Dataset from a Multi-Sector Precision-Irrigation",
        "doi": "10.17632/c837v6p8ph.2", "url": "https://data.mendeley.com/datasets/c837v6p8ph/2", "licencia": "CC BY 4.0",
        "citas": [
            "Adamo, T., Colizzi, L., Dimauro, G., Guerriero, E., & Lomonte, N. (2026). Empirical decision model learning for multi-sector greenhouse irrigation under water supply restrictions. Smart Agricultural Technology, 15, 102558. https://doi.org/10.1016/j.atech.2026.102558",
            "Colizzi, L., Dimauro, G., Guerriero, E., & Lomonte, N. (2025). Artificial intelligence and IoT for water saving in agriculture: A systematic review. Smart Agricultural Technology, 11, 101008. https://doi.org/10.1016/j.atech.2025.101008",
        ],
    },
    "paraguay": {
        "dataset": "cjb4vy4mzj", "version": 3, "carpetas": {"": "root"},
        "titulo": "Smart irrigation control system data with soil moisture, flow meter and electrovalve relay",
        "doi": "10.17632/cjb4vy4mzj.3", "url": "https://data.mendeley.com/datasets/cjb4vy4mzj/3", "licencia": "CC BY 4.0",
        "citas": [
            "Orihuela, L., Pacheco, E., Bareiro, J., Tapia, A., & Manzano, J. M. (2023). Smart irrigation control system data with soil moisture, flow meter and electrovalve relay [Data set]. Mendeley Data, V3. https://doi.org/10.17632/cjb4vy4mzj.3",
        ],
    },
}

# Configuración de sectores publicada en el README del conjunto (§3 y §5.1). Escala de la sonda: 0–100 relativo.
SECTORES_ARNESANO = [
    {"id": "1", "nombre": "Sector 1 · Tomate al aire libre", "cultivo": "tomate", "sustrato": "suelo", "pwp": 20, "madp": 40, "fc": 60, "sp": 80, "inicio": 40, "parada": 60, "caudal_l_min": 1.1},
    {"id": "2", "nombre": "Sector 2 · Tomate al aire libre", "cultivo": "tomate", "sustrato": "suelo", "pwp": 20, "madp": 40, "fc": 60, "sp": 80, "inicio": 40, "parada": 60, "caudal_l_min": 1.1},
    {"id": "3", "nombre": "Sector 3 · Tomate en maceta", "cultivo": "tomate", "sustrato": "maceta", "pwp": 30, "madp": 60, "fc": 80, "sp": 90, "inicio": 60, "parada": 80, "caudal_l_min": 1.1},
    {"id": "4", "nombre": "Sector 4 · Calabacín", "cultivo": "calabacin", "sustrato": "suelo", "pwp": 40, "madp": 80, "fc": 90, "sp": 95, "inicio": 80, "parada": 90, "caudal_l_min": 1.1},
    {"id": "5", "nombre": "Sector 5 · Arándano", "cultivo": "arandano", "sustrato": "suelo", "pwp": 35, "madp": 70, "fc": 90, "sp": 95, "inicio": 50, "parada": 60, "caudal_l_min": 0.4},
]


def _json(url):
    with urlopen(Request(url, headers={"User-Agent": "GemeloRiego/0.13", "Accept": "application/json"}), timeout=60) as r:
        return json.loads(r.read())


def descargar(caso=None):
    """Descarga los ficheros publicados con la API pública de Mendeley Data."""
    for clave, f in FUENTES.items():
        if caso and clave != caso:
            continue
        destino = ORIGINALES / clave / "original"
        for carpeta, ident in f["carpetas"].items():
            lista = _json(f"{API}/{f['dataset']}/files?folder_id={ident}&version={f['version']}")
            (destino / carpeta).mkdir(parents=True, exist_ok=True)
            for fichero in lista:
                path = destino / carpeta / fichero["filename"]
                if path.is_file() and path.stat().st_size == fichero["size"]:
                    continue
                with urlopen(Request(fichero["content_details"]["download_url"], headers={"User-Agent": "GemeloRiego/0.13"}), timeout=300) as r:
                    path.write_bytes(r.read())
                print("descargado", path.relative_to(RAIZ))
        (ORIGINALES / clave / "FUENTE.md").write_text(
            f"# {f['titulo']}\n\nDOI: {f['doi']}\n\nURL: {f['url']}\n\nLicencia: {f['licencia']}\n\n" + "\n".join("- " + c for c in f["citas"]) + "\n",
            encoding="utf-8")


def _hora(ts):
    return ts.replace(minute=0, second=0, microsecond=0)


def _float(valor):
    try:
        return float(valor) if valor not in ("", None) else None
    except ValueError:
        return None


def _rejilla(inicio, fin):
    horas, t = [], _hora(inicio)
    while t <= fin:
        horas.append(t)
        t += timedelta(hours=1)
    return horas


def _medias(acumulado):
    return {h: round(sum(v) / len(v), 2) for h, v in acumulado.items() if v}


def _clima_incluido(lat, lon, inicio, fin, zona):
    clima.historico(lat, lon, inicio, fin, zona_horaria=zona)
    origen = next(clima.CACHE.glob(f"archivo_{round(lat, 4)}_{round(lon, 4)}_{inicio}_{fin}_*.json"), None)
    if origen:
        clima.CACHE_INCLUIDA.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, clima.CACHE_INCLUIDA / origen.name)


def normalizar_arnesano():
    base = ORIGINALES / "arnesano" / "original"
    humedad, riego, horas_todas = {}, {}, set()
    for s in SECTORES_ARNESANO:
        acum = {}
        with (base / "preprocessed" / f"dataset_zone_{s['id']}_preprocessed.csv").open(encoding="utf-8") as fh:
            for fila in csv.DictReader(fh):
                v = _float(fila["soil_moisture"])
                if v is not None:
                    acum.setdefault(_hora(datetime.fromisoformat(fila["ts"])), []).append(v)
        humedad[s["id"]] = _medias(acum)
        litros = {}
        with (base / "merged" / f"dataset_zone_{s['id']}.csv").open(encoding="utf-8") as fh:
            for fila in csv.DictReader(fh):
                t = _hora(datetime.fromisoformat(fila["ts"]))
                horas_todas.add(t)
                litros[t] = litros.get(t, 0.0) + (_float(fila["liters_total"]) or 0.0)
        riego[s["id"]] = litros
    eventos = []
    with (base / "irrigation_events" / "final_irrigation_events.csv").open(encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            eventos.append({"sector": fila["sector"], "inicio": fila["start"][:16], "fin": fila["end"][:16], "tipo": fila["type"],
                            "motivo_fin": fila["stop_reason"], "humedad_inicial": _float(fila["initial_humidity"]),
                            "humedad_final": _float(fila["final_humidity"])})
    horas = _rejilla(min(horas_todas), max(horas_todas))
    lat, lon = 40.349306, 18.081556
    _clima_incluido(lat, lon, horas[0].date(), horas[-1].date(), "Europe/Rome")
    sectores = [{"id": s["id"], "nombre": s["nombre"], "cultivo": s["cultivo"], "sustrato": s["sustrato"],
                 "escala": {"pwp": s["pwp"], "madp": s["madp"], "fc": s["fc"], "sp": s["sp"], "estimada": False,
                            "unidad": "% relativo de la sonda (0–100)"},
                 "umbrales_riego": {"inicio": s["inicio"], "parada": s["parada"]}, "caudal_l_min": s["caudal_l_min"]}
                for s in SECTORES_ARNESANO]
    return {
        "id": "arnesano", "nombre": "Arnesano (Lecce, Italia) · 2025", "resumen": "Cinco sectores de riego localizado con sonda de humedad, válvulas y agua aplicada medida.",
        "ubicacion": {"lat": lat, "lon": lon, "lugar": "Arnesano, Lecce, Apulia (Italia)", "aproximada": False},
        "zona_horaria": "Europe/Rome", "paso_horas": 1,
        "fuente": {k: FUENTES["arnesano"][k] for k in ("titulo", "doi", "url", "licencia", "citas")},
        "notas": [
            "Humedad: salida relativa de la sonda (0–100), serie depurada por los autores (capa preprocessed) y promediada por hora.",
            "Agua aplicada: litros reconstruidos de las válvulas (capa merged) con 1,1 L/min, y 0,4 L/min en el sector 5.",
            "Las marcas de tiempo son hora local de Italia sin corrección del cambio de hora.",
            "La granja combina aire libre e invernadero; el conjunto no indica qué sectores están cubiertos.",
        ],
        "sectores": sectores, "eventos": eventos,
        "horas": [h.strftime("%Y-%m-%dT%H:%M") for h in horas],
        "series": {s["id"]: {"humedad": [humedad[s["id"]].get(h) for h in horas],
                             "riego_l": [round(riego[s["id"]].get(h, 0.0), 2) for h in horas]} for s in SECTORES_ARNESANO},
    }


def _leer_paraguay(nombre, columna):
    with (ORIGINALES / "paraguay" / "original" / nombre).open(encoding="utf-8") as fh:
        return [(datetime.strptime(f["time_stamp"].strip(), "%d-%b-%Y %H:%M:%S"), float(f[columna])) for f in csv.DictReader(fh)]


def litros_por_hora(acumulado):
    """Convierte un contador acumulado (L) en litros por hora; los saltos negativos (reinicios) no cuentan."""
    por_hora, previo = {}, None
    for t, v in sorted(acumulado):
        if previo is not None:
            delta = v - previo
            if 0 < delta < 5000:  # más de 5 m³ en 5 min sería un error del contador
                por_hora[_hora(t)] = por_hora.get(_hora(t), 0.0) + delta
        previo = v
    return por_hora


def escala_estimada(valores):
    """Escala de la sonda cuando el conjunto no la publica: FC ≈ mediana (nivel al que vuelve tras drenar),
    SP ≈ percentil 99, PWP extrapolado con la misma relación que en Arnesano (FC−PWP ≈ 2·(SP−FC))."""
    v = sorted(x for x in valores if x is not None)
    q = lambda p: v[min(len(v) - 1, int(p * (len(v) - 1)))]
    fc, sp = round(q(0.5), 1), round(q(0.99), 1)
    pwp = round(fc - 2 * max(1.0, sp - fc), 1)
    madp = round(pwp + 0.5 * (fc - pwp), 1)
    return {"pwp": pwp, "madp": madp, "fc": fc, "sp": sp, "estimada": True, "unidad": "% de la sonda capacitiva"}


def normalizar_paraguay():
    humedad = _leer_paraguay("D_moisture.txt", "moisture")
    litros = litros_por_hora(_leer_paraguay("D_flowmeter.txt", "litres"))
    valvula = _leer_paraguay("D_valve.txt", "relay")
    acum = {}
    for t, v in humedad:
        acum.setdefault(_hora(t), []).append(v)
    medias = _medias(acum)
    abierta = {}
    for t, v in valvula:
        abierta[_hora(t)] = max(abierta.get(_hora(t), 0), int(v))
    horas = _rejilla(min(t for t, _ in humedad), max(t for t, _ in humedad))
    lat, lon = -25.31, -57.38
    _clima_incluido(lat, lon, horas[0].date(), horas[-1].date(), "GMT")
    return {
        "id": "paraguay", "nombre": "Fresa en producción (Paraguay) · 2022", "resumen": "Un sector de fresa con sonda capacitiva, caudalímetro y electroválvula.",
        "ubicacion": {"lat": lat, "lon": lon, "lugar": "Areguá, Central (Paraguay)", "aproximada": True},
        "zona_horaria": "GMT", "paso_horas": 1,
        "fuente": {k: FUENTES["paraguay"][k] for k in ("titulo", "doi", "url", "licencia", "citas")},
        "notas": [
            "El conjunto no publica la ubicación exacta: se usa la zona fresera de Areguá como aproximación para el clima.",
            "Agua aplicada: diferencias del caudalímetro acumulado (litros desde el 1 de julio de 2022).",
            "La escala de la sonda (FC, PWP) no está publicada; se estima de la propia serie y se marca como estimada.",
            "Marcas de tiempo en UTC.",
        ],
        "sectores": [{"id": "1", "nombre": "Fresa", "cultivo": "fresa", "sustrato": "suelo", "escala": escala_estimada([v for _, v in humedad]),
                      "umbrales_riego": None, "caudal_l_min": None}],
        "eventos": [],
        "horas": [h.strftime("%Y-%m-%dT%H:%M") for h in horas],
        "series": {"1": {"humedad": [medias.get(h) for h in horas], "riego_l": [round(litros.get(h, 0.0), 1) for h in horas],
                         "valvula": [abierta.get(h) for h in horas]}},
    }


def normalizar():
    INCLUIDOS.mkdir(parents=True, exist_ok=True)
    for clave, funcion in (("arnesano", normalizar_arnesano), ("paraguay", normalizar_paraguay)):
        datos = funcion()
        (INCLUIDOS / f"{clave}.json").write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(clave, len(datos["horas"]), "horas")


def casos():
    """Metadatos de los casos incluidos (sin las series)."""
    salida = []
    for path in sorted(INCLUIDOS.glob("*.json")):
        d = cargar(path.stem)
        salida.append({k: d[k] for k in ("id", "nombre", "resumen", "ubicacion", "zona_horaria", "fuente", "notas")} |
                      {"periodo": [d["horas"][0], d["horas"][-1]], "sectores": d["sectores"],
                       "medidas": {s: sum(v is not None for v in d["series"][s]["humedad"]) for s in d["series"]}})
    return salida


_CARGADOS = {}


def cargar(caso):
    if caso not in _CARGADOS:
        path = INCLUIDOS / f"{caso}.json"
        if caso not in FUENTES or not path.is_file():
            raise KeyError("Caso real no encontrado")
        _CARGADOS[caso] = json.loads(path.read_text(encoding="utf-8"))
    return _CARGADOS[caso]


if __name__ == "__main__":
    if "--descargar" in sys.argv:
        descargar()
    normalizar()
