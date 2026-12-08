"""Datos ligeros para las maquetas en miniatura de «Mis fincas».

Solo se envía lo que la miniatura dibuja: cuadrícula de cotas, contorno y cultivo
de cada zona, posición de los equipos y trazado de las tuberías. El estado de la
tarjeta resume si la finca está calculada o qué le falta para poder calcularla.
"""

CAMPOS_NODO = ("id", "tipo", "coordenadas", "poligono", "cultivo",
               "separacion_filas_m", "separacion_plantas_m", "orientacion_grados")


def modelo(proyecto):
    terreno = proyecto.get("terreno") or {}
    return {
        "terreno": {k: terreno.get(k) for k in ("largo_m", "ancho_m", "bloque_m", "cotas_m")},
        "nodos": [{k: n[k] for k in CAMPOS_NODO if n.get(k) is not None}
                  for n in proyecto.get("nodos", [])],
        "tuberias": [{"coordenadas": t["coordenadas"]}
                     for t in proyecto.get("tuberias", []) if t.get("coordenadas")],
    }


def estado(proyecto, calculada=False):
    """Devuelve (clave, texto) del estado que se muestra en la tarjeta.

    «Lista para calcular» usa la misma regla que el cálculo (finca.red_conectada): zonas
    alcanzables desde la bomba, sin equipos aislados y con una referencia de cotas común.
    """
    nodos = proyecto.get("nodos", [])
    zonas = [n for n in nodos if n.get("tipo") == "zona"]
    if calculada:
        return "calculada", "Calculada"
    if not zonas:
        return "vacia", "Sin zonas"
    tipos = {n.get("tipo") for n in nodos}
    if "deposito" not in tipos or "bomba" not in tipos:
        return "pendiente", "Falta depósito o bomba"
    from finca import red_conectada
    try:
        red_conectada({**proyecto, "nodos": [{"datum": "LOCAL", **n} for n in nodos],
                       "tuberias": proyecto.get("tuberias", [])})
    except (ValueError, KeyError):
        bomba = next(n["id"] for n in nodos if n.get("tipo") == "bomba")
        vecinos = {}
        for t in proyecto.get("tuberias", []):
            vecinos.setdefault(t.get("desde"), set()).add(t.get("hasta"))
            vecinos.setdefault(t.get("hasta"), set()).add(t.get("desde"))
        vistos, pendientes = set(), [bomba]
        while pendientes:
            n = pendientes.pop()
            if n not in vistos:
                vistos.add(n)
                pendientes.extend(vecinos.get(n, set()) - vistos)
        sueltas = sum(1 for z in zonas if z["id"] not in vistos)
        if sueltas:
            return "pendiente", ("1 zona sin conectar" if sueltas == 1 else f"{sueltas} zonas sin conectar")
        return "pendiente", "Revisa la red antes de calcular"
    return "lista", "Lista para calcular"


def resumen(proyecto, actualizado=None, calculada=False):
    terreno = proyecto.get("terreno") or {}
    zonas = [n for n in proyecto.get("nodos", []) if n.get("tipo") == "zona"]
    clave, texto = estado(proyecto, calculada)
    return {
        "id": proyecto.get("id"), "nombre": proyecto.get("nombre"), "actualizado": actualizado,
        "largo_m": terreno.get("largo_m"), "ancho_m": terreno.get("ancho_m"),
        "superficie_m2": proyecto.get("superficie_m2"),
        "zonas": len(zonas), "cultivos": sorted({(z.get("agronomia") or {}).get("cultivo") or z.get("cultivo") or "hortaliza" for z in zonas}),
        "estado": clave, "estado_texto": texto, "modelo": modelo(proyecto),
    }


def ejemplos():
    """Finca de ejemplo y plantillas, con el mismo formato que las fincas guardadas."""
    from demo_finca import PLANTILLAS_LOCALES, ejemplo_local, plantilla_local
    datos = [{"id": "ejemplo", "titulo": "Finca de ejemplo",
              "descripcion": "100 × 60 m con dos huertas, lista para calcular.", "proyecto": ejemplo_local()}]
    datos += [{"id": k, **v, "proyecto": plantilla_local(k)} for k, v in PLANTILLAS_LOCALES.items()]
    salida = []
    for d in datos:
        r = resumen(d.pop("proyecto"))
        r.update(id=d["id"], nombre=d["titulo"], descripcion=d["descripcion"], ejemplo=True)
        salida.append(r)
    return salida
