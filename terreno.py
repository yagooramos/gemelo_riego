"""Fuentes de terreno reales. Fallos y ausencia de datos nunca se convierten en cota cero."""
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

from finca import coord

ROOT = Path(__file__).resolve().parent / "datos" / "terreno"
ROOT.mkdir(parents=True, exist_ok=True)


def descargar(url, limite=4000000):
    with urlopen(Request(url, headers={"User-Agent":"GemeloRiego/0.5 (consulta de terreno)"}), timeout=18) as r:
        raw = r.read(limite + 1)
    if len(raw) > limite:
        raise ValueError("El proveedor ha devuelto un área demasiado grande")
    return raw


def cachear(path,raw):
    temporal=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        temporal.write_bytes(raw)
        temporal.replace(path)
    finally:
        temporal.unlink(missing_ok=True)


def tesela(z, x, y):
    if not 0 <= z <= 17 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        raise ValueError("Tesela no válida")
    path = ROOT / f"dem_{z}_{x}_{y}.webp"
    if path.is_file():
        return path.read_bytes()
    raw = descargar(f"https://tiles.mapterhorn.com/{z}/{x}/{y}.webp", 2000000)
    from PIL import Image
    Image.open(BytesIO(raw)).verify()
    cachear(path,raw)
    return raw


def tesela_visual(z,x,y):
    """Respaldo visual Mapzen/AWS. Nunca se usa como cota Mapterhorn."""
    if not 0<=z<=17 or not 0<=x<2**z or not 0<=y<2**z:
        raise ValueError("Tesela no válida")
    path=ROOT/f"visual_{z}_{x}_{y}.webp"
    if path.is_file():
        return path.read_bytes()
    try:
        return tesela(z,x,y)
    except Exception:
        from PIL import Image
        parent=min(z,15);scale=2**(z-parent)
        raw=descargar(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{parent}/{x//scale}/{y//scale}.png",2000000)
        im=Image.open(BytesIO(raw)).convert("RGB")
        width,height=im.size
        left,top=(x%scale)*width/scale,(y%scale)*height/scale
        im=im.crop((left,top,left+width/scale,top+height/scale))
        # Los canales codifican números: no interpolarlos como colores.
        im=im.resize((512,512),Image.Resampling.NEAREST)
        out=BytesIO();im.save(out,format="WEBP",lossless=True)
        result=out.getvalue();cachear(path,result)
        return result


@lru_cache(maxsize=48)
def mdt_ign(lon_bin, lat_bin):
    # Recortes de 0,01 grados: tamaño acotado y caché reutilizable en una finca.
    lon, lat = lon_bin / 100, lat_bin / 100
    path = ROOT / f"ign_{lon_bin}_{lat_bin}.tif"
    if not path.exists():
        args = [("service","WCS"),("version","2.0.1"),("request","GetCoverage"),
                ("CoverageId","Elevacion4258_5"),("subset",f"lat({lat-.0001},{lat+.0101})"),
                ("subset",f"long({lon-.0001},{lon+.0101})"),("format","image/tiff")]
        raw = descargar("https://servicios.idee.es/wcs-inspire/mdt?" + urlencode(args))
        from rasterio.io import MemoryFile
        with MemoryFile(raw) as mf, mf.open() as ds:
            if ds.count < 1:
                raise ValueError("El recorte de terreno está vacío")
        cachear(path,raw)
    return path


def elevacion_ign(lon, lat):
    import rasterio
    from pyproj import Transformer
    path = mdt_ign(math.floor(lon * 100), math.floor(lat * 100))
    with rasterio.open(path) as ds:
        tx = Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True)
        x, y = tx.transform(lon, lat)
        if not ds.bounds.left <= x <= ds.bounds.right or not ds.bounds.bottom <= y <= ds.bounds.top:
            raise ValueError("Fuera del recorte disponible")
        value = next(ds.sample([(x,y)], masked=True))[0]
        if getattr(value, "mask", False) or not math.isfinite(float(value)) or float(value) < -500:
            raise ValueError("El modelo del terreno no tiene datos en este punto")
        return {"cota_m":round(float(value), 3),"fuente":"IGN MDT05 · estimada",
                "datum":"IGN_MDT05","resolucion_m":5,"incertidumbre_m":None,
                "atribucion":"CC BY 4.0 IGN / Sistema Cartográfico Nacional"}


def elevacion_global(lon, lat):
    from PIL import Image
    z = 14
    n = 2**z
    fx = (lon + 180) / 360 * n
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    x, y = min(n-1, math.floor(fx)), min(n-1, math.floor(fy))
    im = Image.open(BytesIO(tesela(z,x,y))).convert("RGB")
    px = min(im.width-1, max(0,int((fx-x)*im.width)))
    py = min(im.height-1, max(0,int((fy-y)*im.height)))
    r,g,b = im.getpixel((px,py))
    value = r*256 + g + b/256 - 32768
    if value < -500 or value > 9000:
        raise ValueError("No hay una altura terrestre utilizable en ese punto")
    return {"cota_m":round(value, 3),"fuente":"Mapterhorn · estimada; origen local por contrastar",
            "datum":"MAPTERHORN","resolucion_m":None,"incertidumbre_m":None,
            "atribucion":"© Mapterhorn y fuentes: https://mapterhorn.com/attribution/"}


def elevacion_sintetica(lon, lat):
    """Superficie ficticia para el ejemplo, expresada en una referencia local."""
    x = (lon + 3.7) * 85000
    y = (lat - 40.4) * 111000
    return round(650 + 4 * math.sin(x / 75) + 3 * math.sin(y / 65), 3)


def consultar(puntos, proveedor="ign"):
    if proveedor not in ("ign","global","sintetico") or not isinstance(puntos,list) or not 1 <= len(puntos) <= 40:
        raise ValueError("Consulta entre 1 y 40 puntos con una fuente de terreno válida")
    out = []
    for p in puntos:
        lon,lat = coord(p)
        try:
            if proveedor == "sintetico":
                item = {"cota_m": elevacion_sintetica(lon, lat), "estado": "sintetica",
                        "fuente": "Relieve sintético de demostración", "datum": "LOCAL"}
            else:
                item = elevacion_ign(lon,lat) if proveedor=="ign" else elevacion_global(lon,lat)
                item["estado"]="estimada"
        except Exception as error:
            item={"cota_m":None,"estado":"sin_dato","fuente":proveedor,
                  "error":str(error)[:200],"datum":None}
        item["coordenadas"]=[lon,lat]
        item["consultado_utc"]=datetime.now(timezone.utc).isoformat()
        out.append(item)
    return out
