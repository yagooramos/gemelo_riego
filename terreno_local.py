"""Rectángulo en metros y cotas por bloque, ordenadas por filas."""
import math

LOCAL = "local_m"
GEOGRAFICO = "geografico"
VERSION_LOCAL = "2.0"
MAX_BLOQUES = 1600


def dimensiones(terreno):
    from finca import numero

    if not isinstance(terreno, dict):
        raise ValueError("Define las dimensiones y cotas del terreno")
    largo = numero(terreno.get("largo_m"), "Largo", 1, 5000)
    ancho = numero(terreno.get("ancho_m"), "Ancho", 1, 5000)
    bloque = numero(terreno.get("bloque_m"), "Tamaño de bloque", .5, 5000)
    columnas = math.ceil(largo / bloque - 1e-10)
    filas = math.ceil(ancho / bloque - 1e-10)
    if filas * columnas > MAX_BLOQUES:
        raise ValueError(f"La cuadrícula admite hasta {MAX_BLOQUES} bloques")
    return largo, ancho, bloque, columnas, filas


def validar_terreno(terreno):
    from finca import numero

    largo, ancho, bloque, columnas, filas = dimensiones(terreno)
    cotas = terreno.get("cotas_m")
    if not isinstance(cotas, list) or len(cotas) != columnas * filas:
        raise ValueError("Debe haber una cota por bloque del terreno")
    return {"largo_m": largo, "ancho_m": ancho, "bloque_m": bloque,
            "cotas_m": [numero(c, "Cota", -500, 9000) for c in cotas]}


def coordenada(punto, terreno):
    from finca import numero

    if not isinstance(punto, list) or len(punto) != 2:
        raise ValueError("Introduce las coordenadas X e Y en metros")
    return [numero(punto[0], "X dentro de la finca", 0, terreno["largo_m"]),
            numero(punto[1], "Y dentro de la finca", 0, terreno["ancho_m"])]


def cota(punto, terreno):
    _, _, bloque, columnas, filas = dimensiones(terreno)
    x, y = punto
    columna = min(columnas - 1, int(x / bloque + 1e-10))
    fila = min(filas - 1, int(y / bloque + 1e-10))
    return terreno["cotas_m"][fila * columnas + columna]


def contiene(punto, poligono):
    x, y = punto
    dentro = False
    for (ax, ay), (bx, by) in zip(poligono, poligono[1:] + poligono[:1]):
        cruz = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        if abs(cruz) < 1e-7 and min(ax, bx) - 1e-9 <= x <= max(ax, bx) + 1e-9 and min(ay, by) - 1e-9 <= y <= max(ay, by) + 1e-9:
            return True
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            dentro = not dentro
    return dentro

def copia_desde_geografica(proyecto, tamano):
    """Proyecta el diseño de forma explícita, con un origen nuevo sobre el rectángulo."""
    from finca import validar_proyecto
    from maqueta import a_local, marco_local

    copia = validar_proyecto(proyecto)
    if copia["sistema_coordenadas"] != GEOGRAFICO or len(copia["limite"]) < 3:
        raise ValueError("Selecciona una finca geográfica con contorno")
    marco = marco_local(copia["limite"])
    puntos = list(copia["limite"])
    for nodo in copia["nodos"]:
        puntos.extend([nodo["coordenadas"], *nodo.get("poligono", [])])
    for tramo in copia["tuberias"]:
        puntos.extend(tramo["coordenadas"])
    xs, ys = zip(*(a_local(p, marco) for p in puntos))
    x0, y0 = min(xs), min(ys)
    largo = max(1, math.ceil((max(xs) - x0) * 100) / 100)
    ancho = max(1, math.ceil((max(ys) - y0) * 100) / 100)
    base = {"largo_m": largo, "ancho_m": ancho, "bloque_m": tamano}
    _, _, paso, columnas, filas = dimensiones(base)

    def trasladar(p):
        x, y = a_local(p, marco)
        return [x - x0, y - y0]

    maqueta = copia.pop("maqueta", None)
    alturas = []
    if maqueta and maqueta["estado"] == "estimado":
        from maqueta import a_geografica

        for fila in range(filas):
            for col in range(columnas):
                x = (col * paso + min((col + 1) * paso, largo)) / 2 + x0
                y = (fila * paso + min((fila + 1) * paso, ancho)) / 2 + y0
                alturas.append(_muestrear_maqueta(maqueta, a_geografica(x, y, marco)))

    tiene_relieve = bool(alturas) and all(altura is not None for altura in alturas)
    base["cotas_m"] = alturas if tiene_relieve else [0.] * (filas * columnas)
    for nodo in copia["nodos"]:
        nodo["coordenadas"] = trasladar(nodo["coordenadas"])
        if nodo.get("poligono"):
            nodo["poligono"] = [trasladar(p) for p in nodo["poligono"]]
            if nodo["tipo"] == "zona" and not contiene(nodo["coordenadas"], nodo["poligono"]):
                raise ValueError("Coloca los emisores dentro de sus zonas antes de convertir la finca")
        for campo in ("elevacion", "cota_anterior", "cota_version", "cota_m"):
            nodo.pop(campo, None)
    for tramo in copia["tuberias"]:
        tramo["coordenadas"] = [trasladar(p) for p in tramo["coordenadas"]]
    for campo in ("id", "revision", "actualizado"):
        copia.pop(campo, None)
    copia.update(nombre=copia["nombre"][:89] + " (en metros)", sistema_coordenadas=LOCAL,
                 formato=VERSION_LOCAL, terreno=base)
    return validar_proyecto(copia), tiene_relieve


def _muestrear_maqueta(maqueta, p):
    from maqueta import a_local

    x, y = a_local(p, maqueta["marco"])
    x0, y0, x1, y1 = maqueta["limites_m"]
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return None
    n = maqueta["n"]
    u, v = (x - x0) / (x1 - x0) * (n - 1), (y - y0) / (y1 - y0) * (n - 1)
    i, j = min(n - 2, int(u)), min(n - 2, int(v))
    du, dv = u - i, v - j
    z = maqueta["cotas_m"]
    k = j * n + i
    return round((z[k] * (1 - du) + z[k + 1] * du) * (1 - dv)
                 + (z[k + n] * (1 - du) + z[k + n + 1] * du) * dv, 3)
