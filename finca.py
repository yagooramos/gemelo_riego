"""Geometría y validación del proyecto de finca. Coordenadas GeoJSON: lon, lat."""
import copy
import math
import re
from pyproj import Geod
from configuracion import ASPECTO_CULTIVO, LIMITES, ZONA_DEFECTO
from terreno_local import GEOGRAFICO, LOCAL, VERSION_LOCAL, contiene, coordenada, cota, validar_terreno

GEOD = Geod(ellps="WGS84")
VERSION_FINCA = "1.0"


def numero(v, nombre, minimo=None, maximo=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{nombre}: se necesita un número finito")
    if minimo is not None and v < minimo or maximo is not None and v > maximo:
        raise ValueError(f"{nombre}: valor fuera de límites")
    return float(v)


def coord(p):
    if not isinstance(p, list) or len(p) != 2:
        raise ValueError("Coordenadas: usa longitud y latitud")
    return [numero(p[0], "Longitud", -180, 180), numero(p[1], "Latitud", -80, 80)]


def longitud(coords, local=False):
    if local:
        return sum(math.dist(a, b) for a, b in zip(coords, coords[1:]))
    return sum(GEOD.inv(*a, *b)[2] for a, b in zip(coords, coords[1:]))


def superficie(coords, local=False):
    if len(coords) < 3:
        return 0
    if local:
        return abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(coords, coords[1:] + coords[:1]))) / 2
    return abs(GEOD.polygon_area_perimeter(*zip(*coords))[0])


def validar_agronomia(a):
    """Datos agronómicos opcionales de una zona para el balance hídrico FAO-56."""
    from balance_hidrico import CULTIVOS, SUELOS
    if not isinstance(a, dict):
        raise ValueError("Los datos agronómicos deben ser un objeto")
    if a.get("cultivo") is not None and a["cultivo"] not in CULTIVOS:
        raise ValueError("Cultivo agronómico no reconocido")
    if a.get("suelo") is not None and a["suelo"] not in SUELOS:
        raise ValueError("Tipo de suelo no reconocido")
    # Los cuatro últimos los ajusta el gemelo con las lecturas de campo (pestaña «Sensores»).
    for clave, nombre, lo, hi in (("zr", "Profundidad radicular", .1, 3), ("fw", "Fracción mojada", .05, 1),
                                  ("superficie_mojada_m2", "Superficie mojada", .1, 1e6), ("factor_et0", "Factor de ET0", .2, 1.5),
                                  ("tau_drenaje_h", "Drenaje del suelo", .5, 240), ("sesgo_sonda", "Sesgo de la sonda", -30, 30)):
        if a.get(clave) is not None:
            numero(a[clave], nombre, lo, hi)
    for clave, nombre in (("inicio_cultivo", "inicio del cultivo"), ("calibrada", "ajuste con las lecturas")):
        if a.get(clave) is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(a[clave])):
            raise ValueError(f"Fecha de {nombre} no válida (AAAA-MM-DD)")
    if a.get("gemelo") is not None:
        g = a["gemelo"]
        if not isinstance(g, dict) or g.get("caso") not in ("arnesano", "paraguay") or not re.fullmatch(r"[1-9]", str(g.get("sector", ""))):
            raise ValueError("Enlace con el caso real no válido")


def validar_proyecto(data, hidraulica=False):
    if not isinstance(data, dict):
        raise ValueError("Proyecto no válido")
    p = copy.deepcopy(data)
    sistema = p.get("sistema_coordenadas", GEOGRAFICO)
    if sistema not in (LOCAL, GEOGRAFICO):
        raise ValueError("Sistema de coordenadas no reconocido")
    local = sistema == LOCAL
    version = VERSION_LOCAL if local else VERSION_FINCA
    if p.get("formato", version) != version:
        raise ValueError("Formato de finca incompatible con su sistema de coordenadas")
    p["sistema_coordenadas"] = sistema
    if local:
        p["terreno"] = terreno = validar_terreno(p.get("terreno"))
        largo, ancho = terreno["largo_m"], terreno["ancho_m"]
        p["limite"] = [[0, 0], [largo, 0], [largo, ancho], [0, ancho]]
        p.pop("maqueta", None)

    def leer_punto(punto):
        return coordenada(punto, terreno) if local else coord(punto)
    if not isinstance(p.get("nombre"), str) or not 1 <= len(p["nombre"]) <= 100:
        raise ValueError("Pon un nombre de hasta 100 caracteres")
    if not isinstance(p.get("escenario",{}),dict):
        raise ValueError("La configuración del escenario debe ser un objeto")
    if p.get("ubicacion") is not None:
        u = p["ubicacion"]
        if not isinstance(u, dict):
            raise ValueError("La ubicación debe tener latitud y longitud")
        p["ubicacion"] = {"lat": numero(u.get("lat"), "Latitud", -60, 75), "lon": numero(u.get("lon"), "Longitud", -180, 180),
                          **({"lugar": str(u["lugar"])[:120]} if u.get("lugar") else {})}
    if p.get("gemelo_caso") is not None and p["gemelo_caso"] not in ("arnesano", "paraguay"):
        raise ValueError("Caso real no reconocido")
    p.setdefault("nodos",[])
    p.setdefault("tuberias",[])
    p.setdefault("limite",[])
    p.setdefault("escenario",{})
    nodes = p.get("nodos", [])
    pipes = p.get("tuberias", [])
    if not isinstance(nodes, list) or not isinstance(pipes, list) or len(nodes) > LIMITES['nodos'] or len(pipes) > LIMITES['tramos']:
        raise ValueError(f"Máximo {LIMITES['nodos']} equipos y {LIMITES['tramos']} tramos en esta versión")
    ids = set()
    for n in nodes:
        if not isinstance(n,dict):
            raise ValueError("Cada equipo debe ser un objeto")
        ident = n.get("id", "")
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,24}", ident) or ident in ids or ident in ("DEP","ASP"):
            raise ValueError("Los identificadores deben ser únicos y de hasta 25 caracteres")
        ids.add(ident)
        if n.get("tipo") not in ("deposito", "bomba", "zona", "union"):
            raise ValueError("Tipo de equipo no válido")
        n["coordenadas"] = leer_punto(n.get("coordenadas"))
        if local:
            n["cota_m"] = cota(n["coordenadas"], terreno)
            n["datum"] = "LOCAL"
            n["fuente"] = "Bloque de terreno"
        if n.get("cota_m") is not None:
            numero(n["cota_m"], "Cota", -500, 9000)
        elif hidraulica:
            raise ValueError(f"Falta la cota de {n.get('nombre', ident)}. Consulta el terreno o introdúcela.")
        numero(n.get("offset_m", 0), "Altura sobre terreno", -500, 500)
        if n["tipo"] == "zona":
            if "forma" in n and n["forma"] not in ("rectangulo","cuadrado"):
                raise ValueError("Forma de cultivo no válida")
            # Un solo cultivo por zona: el agronómico (FAO-56). El aspecto 3D («cultivo») se deduce de él.
            if n.get("cultivo", "hortaliza") not in set(ASPECTO_CULTIVO.values()):
                raise ValueError("Tipo de cultivo no válido")
            if n.get("agronomia") is not None and not isinstance(n["agronomia"], dict):
                raise ValueError("Los datos agronómicos deben ser un objeto")
            agr = n.setdefault("agronomia", {})
            if not agr.get("cultivo"):
                agr["cultivo"] = n.get("cultivo", "hortaliza")
            if agr["cultivo"] in ASPECTO_CULTIVO:
                n["cultivo"] = ASPECTO_CULTIVO[agr["cultivo"]]
            numero(n.get("separacion_filas_m",1.2),"Separación de filas",.2,30)
            numero(n.get("separacion_plantas_m",.6),"Separación de plantas",.1,30)
            numero(n.get("orientacion_grados",0),"Orientación de filas",0,360)
            if not isinstance(n.get("activa",True),bool):
                raise ValueError("El estado de la zona debe ser activo o inactivo")
            numero(n.get("caudal_m3h", ZONA_DEFECTO["caudal_m3h"]), "Caudal de zona", .001, 500)
            numero(n.get("presion_bar", ZONA_DEFECTO["presion_bar"]), "Presión de zona", .1, 20)
            numero(n.get("presion_max_bar", ZONA_DEFECTO["presion_max_bar"]), "Presión máxima", .1, 30)
            if n.get("presion_max_bar", ZONA_DEFECTO["presion_max_bar"]) < n.get("presion_bar", ZONA_DEFECTO["presion_bar"]):
                raise ValueError("La presión máxima no puede ser inferior a la requerida")
            if n.get("agronomia") is not None:
                validar_agronomia(n["agronomia"])
        poly = n.get("poligono", [])
        if not isinstance(poly, list) or len(poly) > 200:
            raise ValueError("Polígono demasiado grande")
        if poly:
            poly = n["poligono"] = [leer_punto(point) for point in poly]
        if local and n["tipo"] == "zona" and (
                len(poly) < 3 or superficie(poly, local=True) <= 0 or not contiene(n["coordenadas"], poly)):
            raise ValueError("El emisor debe estar dentro de su zona de cultivo")
        n["superficie_m2"] = superficie(poly, local)
    pipe_ids = set()
    lookup = {n["id"]: n for n in nodes}
    for t in pipes:
        if not isinstance(t,dict):
            raise ValueError("Cada tramo debe ser un objeto")
        ident=t.get("id","")
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,24}", ident) or ident in pipe_ids or ident in ("PUMP","ASPIRACION"):
            raise ValueError("Identificador de tramo no válido o duplicado")
        pipe_ids.add(t["id"])
        if t.get("desde") not in ids or t.get("hasta") not in ids or t["desde"] == t["hasta"]:
            raise ValueError("Cada tubería debe conectar dos equipos diferentes del proyecto")
        points = t.get("coordenadas", [])
        if not isinstance(points, list) or not 2 <= len(points) <= 200:
            raise ValueError("Cada tramo necesita entre 2 y 200 puntos")
        t["coordenadas"] = [leer_punto(x) for x in points]
        # Los extremos están ligados a IDs, no se conectan los cruces implícitamente.
        t["coordenadas"][0] = lookup[t["desde"]]["coordenadas"]
        t["coordenadas"][-1] = lookup[t["hasta"]]["coordenadas"]
        real = longitud(t["coordenadas"], local)
        if local:
            t["longitud_planta_m"] = round(real, 3)
        t["longitud_mapa_m"] = round(real, 3)
        manual = t.get("longitud_manual_m")
        if manual is not None:
            numero(manual, "Longitud medida", .05, 100000)
        t["longitud_calculo_m"] = manual if manual is not None else max(.05, real)
        numero(t.get("diametro_mm", 32), "Diámetro interior", 5, 1000)
        numero(t.get("rugosidad_mm", .01), "Rugosidad", .0001, 10)
        numero(t.get("perdidas_k", 0), "Pérdidas locales", 0, 10000)
    finca = p.get("limite", [])
    if not isinstance(finca, list) or len(finca) > 500:
        raise ValueError("Límite de finca no válido")
    for point in finca:
        leer_punto(point)
    p["superficie_m2"] = superficie(finca, local)
    if local and p["escenario"].get("aspiracion_longitud_m") is not None:
        numero(p["escenario"]["aspiracion_longitud_m"], "Longitud medida de aspiracion", .05, 100000)
    if p.get("maqueta") is not None:
        from maqueta import validar_maqueta
        validar_maqueta(p["maqueta"])
    p["formato"] = version
    return p


def red_conectada(p):
    pumps = [n for n in p["nodos"] if n["tipo"] == "bomba"]
    tanks = [n for n in p["nodos"] if n["tipo"] == "deposito"]
    zones = [n for n in p["nodos"] if n["tipo"] == "zona" and n.get("activa", True)]
    if len(pumps) != 1 or len(tanks) != 1 or not zones:
        raise ValueError("El cálculo necesita un depósito, una bomba y al menos una zona activa")
    graph = {n["id"]: set() for n in p["nodos"] if n["tipo"] != "deposito"}
    for t in p["tuberias"]:
        if t["desde"] not in graph or t["hasta"] not in graph:
            raise ValueError("La aspiración del depósito se configura en la bomba; no la dupliques como tubería")
        graph[t["desde"]].add(t["hasta"]);graph[t["hasta"]].add(t["desde"])
    seen, todo = set(), [pumps[0]["id"]]
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n);todo.extend(graph[n] - seen)
    if any(z["id"] not in seen for z in zones):
        raise ValueError("Hay zonas activas sin tubería conectada a la bomba")
    if any(n not in seen for n in graph):
        raise ValueError("Hay equipos aislados. Conéctalos a la red o elimínalos antes de calcular")
    datums = {n.get("datum", "sin_definir") for n in p["nodos"]}
    if len(datums) > 1 or datums.intersection({None,"","sin_definir"}):
        raise ValueError("Las cotas tienen referencias distintas. Unifícalas antes de calcular")
    return pumps[0], tanks[0], zones


def perfil(puntos, max_puntos=25):
    points = [coord(x) for x in puntos]
    if not 2 <= len(points) <= 200:
        raise ValueError("Selecciona un tramo válido")
    total = longitud(points)
    if total < .05:
        raise ValueError("El recorrido es demasiado corto para obtener un perfil")
    samples = []
    count = min(max_puntos, max(2, math.ceil(total / 20) + 1))
    targets = [total*k/(count-1) for k in range(count)]
    cumulative = 0
    for a,b in zip(points,points[1:]):
        cumulative+=GEOD.inv(*a,*b)[2]
        targets.append(cumulative)
    targets=sorted(set(round(t,6) for t in targets))
    if len(targets)>40:
        raise ValueError("Divide este recorrido en varios tramos para consultar su perfil (máximo 40 puntos)")
    for target in targets:
        passed = 0
        for a, b in zip(points, points[1:]):
            az, _, d = GEOD.inv(*a, *b)
            if passed + d >= target - 1e-5:
                lon, lat, _ = GEOD.fwd(*a, az, max(0, target - passed))
                samples.append({"distancia_m":round(target, 3), "coordenadas":[lon, lat]})
                break
            passed += d
    return samples
