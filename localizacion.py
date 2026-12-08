"""Ubicaciones aportadas por el usuario y enlaces compartidos de Google Maps.

No usa claves ni APIs de pago. Las coordenadas se leen del texto o de la
dirección del enlace; los enlaces cortos se resuelven por sus redirecciones.
"""
import re
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, unquote_plus, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SHORT_HOSTS={"maps.app.goo.gl","goo.gl"}
GOOGLE_HOSTS={"google.com","www.google.com","maps.google.com",
              "google.es","www.google.es","maps.google.es",
              "www.google.pt","www.google.fr","www.google.it","www.google.de",
              "www.google.co.uk","www.google.com.mx","www.google.com.ar",
              "www.google.cl","www.google.com.co","www.google.com.br"}
NUMBER=r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
PAIR=re.compile(rf"^\s*(?:loc:)?({NUMBER})\s*(?:,|;|\s)\s*({NUMBER})\s*$",re.I)
PLACE=re.compile(rf"!3d({NUMBER})!4d({NUMBER})(?=!|/|&|\?|#|$)")
VIEW=re.compile(rf"@({NUMBER}),\s*({NUMBER})(?:,({NUMBER})z)?")


class EnlaceNoDisponible(RuntimeError):
    pass


def _punto(lat,lon,tipo,zoom=None):
    lat,lon=float(lat),float(lon)
    if not -80<=lat<=80 or not -180<=lon<=180:
        raise ValueError("Las coordenadas están fuera del ámbito del editor (latitud ±80°, longitud ±180°)")
    try:
        zoom_value=float(zoom) if zoom is not None else 17
        if not math.isfinite(zoom_value):zoom_value=17
    except (ValueError,TypeError):
        zoom_value=17
    return {"coordenadas":[lon,lat],"tipo":tipo,"zoom":max(3,min(18,zoom_value))}


def _url(text):
    if re.match(r"^(?:www\.|maps\.|google\.|goo\.gl/)",text,re.I):
        text="https://"+text
    try:
        u=urlsplit(text)
        if u.scheme not in ("http","https") or u.username or u.password or u.port not in (None,443):
            raise ValueError()
    except ValueError:
        raise ValueError("Pega un enlace HTTPS de Google Maps o unas coordenadas") from None
    if u.scheme=="http":
        u=u._replace(scheme="https");text=u.geturl()
    host=(u.hostname or "").lower()
    if host in SHORT_HOSTS:
        if host=="goo.gl" and not u.path.startswith("/maps/"):
            raise ValueError("El enlace corto debe pertenecer a Google Maps")
        if not u.path.strip("/"):
            raise ValueError("El enlace de Google Maps está incompleto")
    elif host in GOOGLE_HOSTS:
        if not (u.path in ("/","/maps") or u.path.startswith("/maps/") or host.startswith("maps.google.")):
            raise ValueError("Utiliza el enlace de un punto de Google Maps")
        if u.path.startswith("/maps/dir/"):
            raise ValueError("Comparte un punto de la finca, en lugar de una ruta con varios destinos")
    else:
        raise ValueError("Solo se admiten enlaces de Google Maps o coordenadas")
    if any(ord(c)<32 for c in text):
        raise ValueError("El enlace contiene caracteres no válidos")
    return text,u


def _extraer(url):
    _,u=_url(url)
    if u.hostname in SHORT_HOSTS:
        return None
    decoded=unquote(unquote(u.path+"?"+u.query+"#"+u.fragment))
    # El lugar seleccionado tiene prioridad sobre el centro de la cámara.
    places=list(PLACE.finditer(decoded))
    if places:
        point=places[-1]
        return _punto(point[1],point[2],"punto_google")
    for prefix in ("/maps/search/","/maps/place/"):
        if u.path.startswith(prefix):
            value=unquote_plus(u.path[len(prefix):].split("/",1)[0])
            pair=PAIR.fullmatch(value)
            if pair:return _punto(pair[1],pair[2],"punto_google")
    params=parse_qs(u.query)
    for name in ("query","q"):
        for value in params.get(name,[]):
            pair=PAIR.fullmatch(value)
            if pair:return _punto(pair[1],pair[2],"punto_google")
    view=VIEW.search(decoded)
    if view:return _punto(view[1],view[2],"centro_google",view[3])
    for name in ("center","ll","sll"):
        for value in params.get(name,[]):
            pair=PAIR.fullmatch(value)
            if pair:return _punto(pair[1],pair[2],"centro_google",params.get("zoom",[None])[0])
    return None


class _SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def _redireccion(url,timeout):
    """Lee solo la cabecera del enlace corto; nunca descarga páginas de Maps."""
    opener=build_opener(_SinRedirecciones())
    request=Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; GemeloRiego/0.5; localizador)"})
    try:
        with opener.open(request,timeout=timeout) as response:
            return response.status,response.headers.get("Location")
    except HTTPError as error:
        try:
            return error.code,error.headers.get("Location")
        finally:
            error.close()
    except (URLError,TimeoutError,OSError):
        raise EnlaceNoDisponible("No se pudo abrir el enlace corto. Abre Google Maps y copia las coordenadas del punto, o vuelve a intentarlo.") from None


def localizar(entrada):
    if not isinstance(entrada,str) or not 1<=len(entrada.strip())<=8192:
        raise ValueError("Pega un enlace de Google Maps o latitud, longitud (máximo 8192 caracteres)")
    text=entrada.strip()
    pair=PAIR.fullmatch(text)
    if pair:
        return {**_punto(pair[1],pair[2],"coordenadas"),"enlace_corto":False}
    url,u=_url(text)
    shortened=u.hostname in SHORT_HOSTS
    visited=set();deadline=time.monotonic()+12
    for _ in range(5):
        point=_extraer(url)
        if point:return {**point,"enlace_corto":shortened}
        # Solo los dominios de enlaces cortos reciben peticiones de red.
        # Una redirección a otra web nunca se sigue ni se consulta.
        url,u=_url(url)
        if u.hostname not in SHORT_HOSTS:
            raise ValueError("El enlace no incluye una posición. En Google Maps, pulsa con el botón derecho sobre la finca y copia sus coordenadas.")
        if url in visited:
            raise ValueError("El enlace corto contiene un bucle. Copia otro enlace o las coordenadas del punto")
        visited.add(url)
        remaining=deadline-time.monotonic()
        if remaining<=0:
            raise EnlaceNoDisponible("El enlace corto tarda demasiado. Copia las coordenadas del punto desde Google Maps")
        status,target=_redireccion(url,min(6,remaining))
        if status not in (301,302,303,307,308) or not target:
            raise EnlaceNoDisponible("Google Maps no ha devuelto una ubicación para este enlace. Comprueba que abre correctamente o copia las coordenadas del punto.")
        url=urljoin(url,target)
    raise ValueError("El enlace tiene demasiadas redirecciones. Copia las coordenadas del punto desde Google Maps")
