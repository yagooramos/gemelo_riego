"""Diseño básico de una finca propia a partir de pocas respuestas (asistente «Crear finca nueva»).

Coloca depósito y bomba en una esquina, reparte la finca en zonas rectangulares y las une a la bomba
con tuberías en «L» por un pasillo junto al borde largo. El caudal de cada zona sale de su superficie
y la bomba se elige calculando la red con las curvas de ejemplo.
"""
import math

from configuracion import ASPECTO_CULTIVO, BOMBA_DEFECTO, CONFIGURACION, ESCENARIO_DEFECTO, ZONA_DEFECTO
from finca import red_conectada, validar_proyecto
from terreno_local import LOCAL, VERSION_LOCAL, validar_terreno

ASISTENTE = CONFIGURACION["asistente"]
ESQUINAS = ("arriba-izquierda", "arriba-derecha", "abajo-izquierda", "abajo-derecha")
DIAMETROS_MM = (25, 32, 40, 50, 63)
# Separación de filas y plantas por aspecto, la misma que usa el editor 3D al dibujar una zona.
SEPARACION = {"hortaliza": (1.2, .6), "cereal": (.4, .2), "frutal": (5, 4), "vinedo": (2.5, 1), "barbecho": (2, 1)}
LADO_MIN_ZONA = 4


def _num(valor):
    """Número en formato español sin decimales sobrantes: 1,5 · 2 · 1.600 · 0,04."""
    if abs(valor - round(valor)) < 1e-9:
        return f"{round(valor):,}".replace(",", ".")
    return f"{valor:.{1 if abs(valor) >= 1 else 2}f}".replace(".", ",")


def caudal_zona(superficie_m2, zonas):
    """Caudal de una zona (m³/h): superficie × lámina de goteo, entre los límites y sin pasar del total."""
    q = superficie_m2 * ASISTENTE["lamina_mm_h"] / 1000
    q = min(max(q, ASISTENTE["caudal_min_m3h"]), ASISTENTE["caudal_max_m3h"], ASISTENTE["caudal_total_max_m3h"] / zonas)
    return round(q, 2)


def diametro(caudal_m3h):
    """El diámetro interior más pequeño de la serie con una velocidad del agua aceptable."""
    for d in DIAMETROS_MM:
        if caudal_m3h / 3600 / (math.pi * (d / 1000) ** 2 / 4) <= ASISTENTE["velocidad_max_m_s"]:
            return d
    return DIAMETROS_MM[-1]


def con_margen(zona):
    """Semáforo verde del editor (FincaCore.semaforoPresion): presión a más de un 10 % del mínimo y de un 8 % del máximo."""
    minima = zona.get("requerida_bar") or ZONA_DEFECTO["presion_bar"]
    maxima = zona.get("max_admitida_bar") or ZONA_DEFECTO["presion_max_bar"]
    return bool(zona.get("cumple")) and zona["presion_min_bar"] >= minima * 1.1 and zona["presion_max_bar"] <= maxima * .92


def recomendar(comparacion):
    """Bomba recomendada, con la misma regla que «¿Qué bomba conviene?» en el editor.

    Entre las que cumplen, primero las que dejan margen de presión en todas las zonas y, de ellas, la que gasta
    menos energía por m³. Devuelve (bomba, cumple). Si ninguna cumple, la que deja menos zonas fuera de rango.
    """
    opciones = [b for b in comparacion if b.get("estado") != "error"]
    if not opciones:
        return None, False

    def por_m3(b):
        if b.get("consumo_especifico_kwh_m3") is not None:
            return b["consumo_especifico_kwh_m3"]
        return b["energia_kwh"] / b["volumen_m3"] if b.get("volumen_m3") else math.inf
    buenas = sorted((b for b in opciones if b.get("cumple")),
                    key=lambda b: (not all(con_margen(z) for z in b.get("zonas", [])), por_m3(b)))
    if buenas:
        return buenas[0], True
    fallos = lambda b: sum(not z.get("cumple") for z in b.get("zonas", []))
    return min(opciones, key=lambda b: (fallos(b), por_m3(b))), False


def _entero(valor, nombre, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor != int(valor) or not minimo <= valor <= maximo:
        raise ValueError(f"{nombre}: elige un número entero de {minimo} a {maximo}")
    return int(valor)


def diseno_basico(datos):
    if not isinstance(datos, dict):
        raise ValueError("Petición no válida")
    nombre = datos.get("nombre")
    if not isinstance(nombre, str) or not 1 <= len(nombre.strip()) <= 100:
        raise ValueError("Pon un nombre de hasta 100 caracteres")
    terreno = validar_terreno(datos.get("terreno"))
    pedidas = _entero(datos.get("zonas", 2), "Número de zonas", 1, ASISTENTE["zonas_max"])
    cultivo = datos.get("cultivo", "hortaliza")
    if cultivo not in ASPECTO_CULTIVO:
        raise ValueError("Cultivo no reconocido")
    esquina = datos.get("esquina", "arriba-izquierda")
    if esquina not in ESQUINAS:
        raise ValueError("Esquina no reconocida")
    largo, ancho = terreno["largo_m"], terreno["ancho_m"]
    avisos = []

    # Marco canónico: el agua en la esquina (0, 0) y el lado largo (A) sobre el eje x'.
    girada = ancho > largo
    a, b = (ancho, largo) if girada else (largo, ancho)
    pasillo = min(max(.1 * b, 3), 8, b / 3)
    margen = min(max(.02 * a, 1), 3)
    alto = b - pasillo - margen
    zonas = pedidas
    lado = lambda n: (a - 2 * margen - (n - 1) * margen) / n
    while zonas > 1 and lado(zonas) < LADO_MIN_ZONA:
        zonas -= 1
    if lado(zonas) < LADO_MIN_ZONA or alto < LADO_MIN_ZONA:
        raise ValueError("La finca es demasiado pequeña para un diseño automático. Usa «Prefiero dibujarlo yo».")
    if zonas < pedidas:
        avisos.append(f"La finca solo admite {zonas} {'zona' if zonas == 1 else 'zonas'} de al menos {LADO_MIN_ZONA} m de ancho.")

    def real(xc, yc):
        x, y = (yc, xc) if girada else (xc, yc)
        if esquina.endswith("derecha"):
            x = largo - x
        if esquina.startswith("abajo"):
            y = ancho - y
        return [round(x, 2), round(y, 2)]

    eje = pasillo / 2
    deposito_x = max(1.5, margen)
    bomba = real(deposito_x + min(max(pasillo, 3), 6), eje)
    from balance_hidrico import CULTIVOS
    nombre_cultivo = CULTIVOS[cultivo]["nombre"].split(" (")[0]
    aspecto = ASPECTO_CULTIVO[cultivo]
    filas, plantas = SEPARACION[aspecto]
    nodos = [
        {"id": "D1", "tipo": "deposito", "nombre": "Depósito", "coordenadas": real(deposito_x, eje), "offset_m": .3},
        {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": bomba, "offset_m": .2},
    ]
    tuberias = []
    w = lado(zonas)
    for k in range(zonas):
        x0 = margen + k * (w + margen)
        x1, y0, y1 = x0 + w, pasillo, b - margen
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        superficie = w * alto
        q = caudal_zona(superficie, zonas)
        ident = f"Z{k + 1}"
        nodos.append({
            "id": ident, "tipo": "zona", "nombre": f"Zona {k + 1} · {nombre_cultivo}",
            "coordenadas": real(cx, cy), "forma": "rectangulo",
            "poligono": [real(x0, y0), real(x1, y0), real(x1, y1), real(x0, y1)],
            "cultivo": aspecto, "agronomia": {"cultivo": cultivo}, "caudal_m3h": q,
            "presion_bar": ZONA_DEFECTO["presion_bar"], "presion_max_bar": ZONA_DEFECTO["presion_max_bar"],
            "activa": True, "offset_m": .3, "separacion_filas_m": filas, "separacion_plantas_m": plantas,
        })
        puntos = [bomba, real(cx, eje), real(cx, cy)]
        puntos = [p for i, p in enumerate(puntos) if i == 0 or p != puntos[i - 1]]
        if len(puntos) < 2:
            puntos.append(real(cx, cy))
        tuberias.append({"id": f"T{k + 1}", "nombre": f"Tubería a la zona {k + 1}", "desde": "B1", "hasta": ident,
                         "coordenadas": puntos, "diametro_mm": diametro(q)})

    total = sum(n["caudal_m3h"] for n in nodos if n["tipo"] == "zona")
    minutos = ESCENARIO_DEFECTO["minutos"]
    gasto = total * minutos / 60
    capacidad = max(2, math.ceil(2 * gasto + 1))
    escenario = {**ESCENARIO_DEFECTO, "capacidad_m3": capacidad, "agua_m3": round(.8 * capacidad, 1),
                 "reserva_m3": round(.1 * capacidad, 1), "presupuesto_m3": round(max(1, 1.3 * gasto), 1)}
    proyecto = validar_proyecto({
        "nombre": nombre.strip(), "formato": VERSION_LOCAL, "sistema_coordenadas": LOCAL, "terreno": terreno,
        "nodos": nodos, "tuberias": tuberias, "bomba_seleccionada": BOMBA_DEFECTO, "escenario": escenario,
    })
    red_conectada(proyecto)

    zona1 = next(n for n in proyecto["nodos"] if n["tipo"] == "zona")
    lamina = zona1["caudal_m3h"] / zona1["superficie_m2"] * 1000
    # Horas de riego que pediría un día de calor: orientación para el usuario; el programa real sale en el Gemelo.
    horas = ASISTENTE["dia_calor_mm"] / lamina
    resumen = [
        (f"1 zona de {nombre_cultivo.lower()} de unos {_num(round(zona1['superficie_m2']))} m² con {_num(zona1['caudal_m3h'])} m³/h"
         if zonas == 1 else
         f"{zonas} zonas de {nombre_cultivo.lower()} de unos {_num(round(zona1['superficie_m2']))} m² con {_num(zona1['caudal_m3h'])} m³/h cada una")
        + f" (≈ {_num(lamina)} mm/h: un día de calor pediría unas {_num(round(horas, 1))} h de riego).",
        f"Depósito de {_num(capacidad)} m³ y tuberías de {_num(diametro(zona1['caudal_m3h']))} mm por un pasillo junto al borde.",
    ]
    if horas > 12:
        avisos.append("Las zonas son grandes para el caudal de las bombas de ejemplo: un día de calor pediría más de 12 h de riego."
                      " Prueba con más zonas o revisa el programa en el Gemelo.")

    bomba_elegida = None
    if not datos.get("vista_previa"):
        from hidraulica import CATALOGO, calcular_red
        resultado = None
        for candidata in [BOMBA_DEFECTO] + [c["id"] for c in CATALOGO if c["id"] != BOMBA_DEFECTO]:
            try:
                resultado = calcular_red(proyecto, candidata, comparar=True)
                break
            except ValueError:
                continue
        elegida, cumple = recomendar(resultado["comparacion"]) if resultado else (None, False)
        if elegida:
            proyecto["bomba_seleccionada"] = bomba_elegida = elegida["bomba_id"]
            nombre_bomba = elegida["bomba_nombre"].split(" (")[0]
            if cumple and all(con_margen(z) for z in elegida.get("zonas", [])):
                resumen.append(f"{nombre_bomba}, elegida calculando la red: da la presión con margen en todas las zonas"
                               " y es la que menos energía gasta de las que lo consiguen.")
            elif cumple:
                resumen.append(f"{nombre_bomba}, elegida calculando la red: da la presión necesaria, aunque alguna zona queda con poco margen.")
            else:
                avisos.append(f"Ninguna bomba de ejemplo da la presión justa en todas las zonas. Se ha elegido {nombre_bomba}; revísalo en «Calcular».")
        else:
            avisos.append("No se ha podido calcular la red para elegir la bomba. Revísalo en «Calcular».")
    return {"proyecto": proyecto, "resumen": resumen, "avisos": avisos, "zonas": zonas, "bomba_id": bomba_elegida}
