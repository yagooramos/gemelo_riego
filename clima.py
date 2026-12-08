"""Clima real de Open-Meteo (CC BY 4.0): histórico ERA5 y previsión.

Devuelve series horarias de ET0 FAO-56 Penman-Monteith, precipitación, humedad
relativa y viento. Las respuestas se guardan en caché; sin red se usa la caché
y, si no existe, se lanza un error. Nunca se inventan datos.
"""
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

from configuracion import VERSION

CACHE = Path(__file__).resolve().parent / "datos" / "clima"
# Caché incluida en el proyecto para que los casos reales funcionen sin internet.
CACHE_INCLUIDA = Path(__file__).resolve().parent / "ejemplos" / "gemelo_reales" / "clima"
ARCHIVO = "https://archive-api.open-meteo.com/v1/archive"
PREVISION = "https://api.open-meteo.com/v1/forecast"
HORARIAS = ("et0_fao_evapotranspiration", "precipitation", "relative_humidity_2m", "wind_speed_10m", "temperature_2m")
# La previsión pide además la nubosidad (cielo de la maqueta). El histórico no, para no invalidar las copias guardadas.
HORARIAS_PREVISION = HORARIAS + ("cloud_cover",)
ATRIBUCION = {"texto": "Weather data by Open-Meteo.com", "url": "https://open-meteo.com/", "licencia": "CC BY 4.0",
              "cita": "Zippenfenig, P. (2023). Open-Meteo.com Weather API. Zenodo. https://doi.org/10.5281/ZENODO.7970649"}


class ClimaNoDisponible(RuntimeError):
    pass


TIEMPO_ESPERA_S = 8
RECORDAR_FALLO_S = 60
_fallos = {}  # url -> instante del último fallo de red (evita esperar otra vez al reintentar enseguida)


def cachear(path, raw):
    temporal = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporal.write_bytes(raw)
        temporal.replace(path)
    finally:
        temporal.unlink(missing_ok=True)


def _coord(lat, lon):
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Coordenadas fuera de rango")
    return round(lat, 4), round(lon, 4)


def _fecha(valor):
    return valor if isinstance(valor, date) else date.fromisoformat(str(valor)[:10])


def _descargar(url):
    with urlopen(Request(url, headers={"User-Agent": f"GemeloRiego/{VERSION} (balance hidrico)"}), timeout=TIEMPO_ESPERA_S) as r:
        raw = r.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError("Respuesta de clima demasiado grande")
    return raw


def _consultar(url, nombre, refrescar=False):
    for carpeta in (CACHE, CACHE_INCLUIDA):
        path = carpeta / nombre
        if path.is_file() and not refrescar:
            return json.loads(path.read_text(encoding="utf-8")), "cache"
    if time.monotonic() - _fallos.get(url, -1e9) < RECORDAR_FALLO_S:
        raise ClimaNoDisponible("Sin conexión con Open-Meteo y no hay datos guardados para este punto")
    try:
        raw = _descargar(url)
    except OSError as exc:
        _fallos[url] = time.monotonic()
        raise ClimaNoDisponible("Sin conexión con Open-Meteo y no hay datos guardados para este punto") from exc
    datos = json.loads(raw)
    if datos.get("error"):
        raise ClimaNoDisponible("Open-Meteo ha rechazado la consulta: " + str(datos.get("reason") or "sin motivo indicado"))
    CACHE.mkdir(parents=True, exist_ok=True)
    cachear(CACHE / nombre, raw)
    return datos, "open-meteo"


def _limpiar_previsiones(dias=7):
    limite = time.time() - dias * 86400
    for path in CACHE.glob("prevision_*.json"):
        try:
            if path.stat().st_mtime < limite:
                path.unlink()
        except OSError:
            pass


def _serie(datos, origen, url):
    h = datos.get("hourly") or {}
    tiempos = h.get("time") or []
    if not tiempos:
        raise ClimaNoDisponible("Open-Meteo no ha devuelto datos horarios")
    filas = []
    for i, t in enumerate(tiempos):
        fila = {"ts": t}
        for clave, nombre in (("et0_fao_evapotranspiration", "et0_mm"), ("precipitation", "lluvia_mm"),
                              ("relative_humidity_2m", "hr_pct"), ("wind_speed_10m", "viento_kmh"), ("temperature_2m", "temp_c"),
                              ("cloud_cover", "nubes_pct")):
            v = (h.get(clave) or [None] * len(tiempos))[i]
            fila[nombre] = None if v is None else float(v)
        filas.append(fila)
    return {"latitud": datos.get("latitude"), "longitud": datos.get("longitude"), "elevacion_m": datos.get("elevation"),
            "zona_horaria": datos.get("timezone"), "utc_offset_s": datos.get("utc_offset_seconds"), "horas": filas, "origen": origen, "consulta": url, "atribucion": ATRIBUCION}


def historico(lat, lon, inicio, fin, zona_horaria="auto", refrescar=False):
    """Serie horaria del archivo de reanálisis (ERA5/ERA5-Land, «best match»)."""
    lat, lon = _coord(lat, lon)
    inicio, fin = _fecha(inicio), _fecha(fin)
    if fin < inicio or (fin - inicio).days > 400:
        raise ValueError("El periodo debe tener entre 1 y 400 días")
    if fin > date.today():
        raise ValueError("El histórico no incluye fechas futuras; usa la previsión")
    params = {"latitude": lat, "longitude": lon, "start_date": inicio.isoformat(), "end_date": fin.isoformat(),
              "hourly": ",".join(HORARIAS), "timezone": zona_horaria}
    url = ARCHIVO + "?" + urlencode(params)
    clave = hashlib.sha1(url.encode()).hexdigest()[:16]
    datos, origen = _consultar(url, f"archivo_{lat}_{lon}_{inicio}_{fin}_{clave}.json", refrescar)
    return _serie(datos, origen, url)


def prevision(lat, lon, dias_pasados=14, dias_futuros=7, zona_horaria="auto"):
    """Últimos días observados y previsión (hasta 16 días). Caché por hora de consulta."""
    lat, lon = _coord(lat, lon)
    dias_pasados = max(0, min(92, int(dias_pasados)))
    dias_futuros = max(1, min(16, int(dias_futuros)))
    params = {"latitude": lat, "longitude": lon, "past_days": dias_pasados, "forecast_days": dias_futuros,
              "hourly": ",".join(HORARIAS_PREVISION), "timezone": zona_horaria}
    url = PREVISION + "?" + urlencode(params)
    hora = datetime.now().strftime("%Y%m%d%H")
    base = f"prevision_{lat}_{lon}_{dias_pasados}_{dias_futuros}_"
    copia = None
    try:
        datos, origen = _consultar(url, f"{base}{hora}.json")
        if origen == "open-meteo":
            _limpiar_previsiones()
    except ClimaNoDisponible:
        # Sin red: la previsión guardada más reciente del mismo punto, si tiene menos de 24 h.
        guardadas = sorted(CACHE.glob(base + "*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if CACHE.is_dir() else []
        reciente = next((p for p in guardadas if time.time() - p.stat().st_mtime < 86400), None)
        if not reciente:
            raise
        datos, origen = json.loads(reciente.read_text(encoding="utf-8")), "cache"
        copia = round((time.time() - reciente.stat().st_mtime) / 3600, 1)
    serie = _serie(datos, origen, url)
    serie["copia_guardada"] = copia  # horas de antigüedad de la previsión usada sin conexión
    hoy = datetime.now().strftime("%Y-%m-%dT%H:00")
    for fila in serie["horas"]:
        fila["prevision"] = fila["ts"] > hoy
    return serie


def diario(horas):
    """Agrega una serie horaria a días: ET0 y lluvia sumadas, HR mínima y viento a 2 m medio (FAO-56 ec. 47)."""
    dias = {}
    for f in horas:
        d = dias.setdefault(f["ts"][:10], {"fecha": f["ts"][:10], "et0_mm": 0.0, "lluvia_mm": 0.0, "hr_min": None, "u2": [], "n": 0})
        d["n"] += 1
        d["et0_mm"] += f.get("et0_mm") or 0.0
        d["lluvia_mm"] += f.get("lluvia_mm") or 0.0
        if f.get("hr_pct") is not None:
            d["hr_min"] = f["hr_pct"] if d["hr_min"] is None else min(d["hr_min"], f["hr_pct"])
        if f.get("viento_kmh") is not None:
            d["u2"].append(f["viento_kmh"] / 3.6 * 0.748)  # 4.87/ln(67.8·10−5.42) para pasar de 10 m a 2 m
    salida = []
    for d in dias.values():
        d["u2_ms"] = sum(d["u2"]) / len(d["u2"]) if d["u2"] else 2.0
        del d["u2"]
        salida.append(d)
    return salida

