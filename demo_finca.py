"""Finca reproducible que permite demostrar el editor y EPANET sin cotas externas."""
from configuracion import ESCENARIO_DEFECTO
from finca import validar_proyecto
from maqueta import generar
from terreno import elevacion_sintetica
from terreno_local import LOCAL, VERSION_LOCAL


def ejemplo_sintetico():
    def equipo(identificador, tipo, nombre, coordenadas, **extra):
        return {
            "id": identificador, "tipo": tipo, "nombre": nombre,
            "coordenadas": coordenadas, "cota_m": elevacion_sintetica(*coordenadas),
            "offset_m": 0, "fuente": "Relieve sintético de demostración",
            "datum": "LOCAL", **extra,
        }

    deposito = equipo("D01", "deposito", "Depósito", [-3.70015, 40.4001])
    bomba = equipo("B01", "bomba", "Bomba", [-3.70005, 40.4001])
    zonas = []
    tuberias = []
    for i, (lat, nombre, cultivo) in enumerate(
        [(40.40025, "Huerta sur", "hortaliza"), (40.40085, "Viñedo norte", "vinedo")], 1
    ):
        lon = -3.69935
        poligono = [[lon - .00008, lat - .000045], [lon + .00008, lat - .000045],
                    [lon + .00008, lat + .000045], [lon - .00008, lat + .000045]]
        zona = equipo(f"Z0{i}", "zona", nombre, [lon, lat], poligono=poligono,
                      forma="rectangulo", cultivo=cultivo, activa=True, caudal_m3h=1,
                      presion_bar=2, presion_max_bar=6)
        zonas.append(zona)
        tuberias.append({
            "id": f"T0{i}", "nombre": f"Ramal {i}", "desde": bomba["id"], "hasta": zona["id"],
            "coordenadas": [bomba["coordenadas"], [-3.69985, lat], zona["coordenadas"]],
            "diametro_mm": 32, "rugosidad_mm": .01, "perdidas_k": 1,
        })

    proyecto = {
        "nombre": "Finca de demostración · sintética", "bomba_seleccionada": "demo_150",
        "limite": [[-3.7005, 40.39985], [-3.69895, 40.39985],
                   [-3.69895, 40.40122], [-3.7005, 40.40122]],
        "nodos": [deposito, bomba, *zonas], "tuberias": tuberias,
        "escenario": {**ESCENARIO_DEFECTO, "capacidad_m3": 3, "agua_m3": 2,
                      "reserva_m3": .25, "presupuesto_m3": .6},
    }
    proyecto["maqueta"] = generar(proyecto, "sintetico")
    return validar_proyecto(proyecto, hidraulica=True)


def _zona(identificador, nombre, x0, y0, x1, y1, cultivo, caudal, **extra):
    return {"id": identificador, "tipo": "zona", "nombre": nombre,
            "coordenadas": [(x0 + x1) / 2, (y0 + y1) / 2], "forma": "rectangulo",
            "poligono": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "cultivo": cultivo, "caudal_m3h": caudal, "offset_m": .3, **extra}


PLANTILLAS_LOCALES = {
    "huerto": {
        "titulo": "Huerto familiar",
        "descripcion": "40 × 30 m en llano, una zona de hortalizas con goteo.",
    },
    "frutales": {
        "titulo": "Frutales en bancales",
        "descripcion": "120 × 80 m con tres bancales y dos parcelas de frutales.",
    },
    "vinedo": {
        "titulo": "Viñedo en ladera",
        "descripcion": "150 × 60 m con pendiente suave y dos sectores de viñedo.",
    },
    "arnesano": {
        "titulo": "Finca real: Arnesano (Italia)",
        "descripcion": "Cinco sectores con sensores reales de 2025 (tomate, calabacín y arándano) para el gemelo digital.",
    },
}

# Sectores del caso real de Arnesano (Mendeley Data c837v6p8ph). La distribución en planta es ilustrativa:
# el conjunto de datos no publica la geometría de la finca.
_ARNESANO = [
    ("Z1", "Sector 1 · Tomate", "hortaliza", "tomate", 1.1, {}),
    ("Z2", "Sector 2 · Tomate", "hortaliza", "tomate", 1.1, {}),
    ("Z3", "Sector 3 · Tomate en maceta", "hortaliza", "tomate", 1.1, {"suelo": "sustrato", "zr": 0.3}),
    ("Z4", "Sector 4 · Calabacín", "hortaliza", "calabacin", 1.1, {}),
    ("Z5", "Sector 5 · Arándano", "frutal", "arandano", 0.4, {}),
]


def plantilla_local(tipo):
    """Fincas de partida listas para calcular. Datos de diseño ficticios."""
    if tipo == "huerto":
        terreno = {"largo_m": 40, "ancho_m": 30, "bloque_m": 10, "cotas_m": [0] * 12}
        nodos = [
            {"id": "D1", "tipo": "deposito", "nombre": "Depósito", "coordenadas": [4, 4], "offset_m": .3},
            {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": [9, 4], "offset_m": .2},
            _zona("Z1", "Huerto", 12, 10, 36, 27, "hortaliza", 1.2),
        ]
        tuberias = [{"id": "T1", "desde": "B1", "hasta": "Z1",
                     "coordenadas": [[9, 4], [24, 4], [24, 18.5]], "diametro_mm": 32}]
        escenario = {"capacidad_m3": 5, "agua_m3": 4, "presupuesto_m3": 3}
        nombre = "Huerto familiar"
    elif tipo == "frutales":
        terreno = {"largo_m": 120, "ancho_m": 80, "bloque_m": 20,
                   "cotas_m": [0, 0, 1.5, 1.5, 3, 3] * 4}
        nodos = [
            {"id": "D1", "tipo": "deposito", "nombre": "Balsa", "coordenadas": [8, 10], "offset_m": .3},
            {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": [15, 10], "offset_m": .2},
            _zona("Z1", "Melocotoneros", 42, 6, 78, 38, "frutal", 2.5,
                  separacion_filas_m=5, separacion_plantas_m=4),
            _zona("Z2", "Almendros", 82, 42, 116, 76, "frutal", 2.5,
                  separacion_filas_m=6, separacion_plantas_m=5),
        ]
        tuberias = [
            {"id": "T1", "desde": "B1", "hasta": "Z1", "coordenadas": [[15, 10], [60, 10], [60, 22]], "diametro_mm": 50},
            {"id": "T2", "desde": "B1", "hasta": "Z2", "coordenadas": [[15, 10], [15, 59], [99, 59]], "diametro_mm": 50},
        ]
        escenario = {"capacidad_m3": 30, "agua_m3": 25, "presupuesto_m3": 20, "altura_deposito_m": 2.5}
        nombre = "Frutales en bancales"
    elif tipo == "vinedo":
        terreno = {"largo_m": 150, "ancho_m": 60, "bloque_m": 25,
                   "cotas_m": [0, 1, 2, 3, 4, 5] * 3}
        nodos = [
            {"id": "D1", "tipo": "deposito", "nombre": "Depósito", "coordenadas": [8, 8], "offset_m": .3},
            {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": [15, 8], "offset_m": .2},
            _zona("Z1", "Viña baja", 30, 14, 85, 54, "vinedo", 1.8,
                  separacion_filas_m=2.5, separacion_plantas_m=1.2),
            _zona("Z2", "Viña alta", 92, 14, 146, 54, "vinedo", 1.8,
                  separacion_filas_m=2.5, separacion_plantas_m=1.2),
        ]
        tuberias = [
            {"id": "T1", "desde": "B1", "hasta": "Z1", "coordenadas": [[15, 8], [57.5, 8], [57.5, 34]], "diametro_mm": 40},
            {"id": "T2", "desde": "B1", "hasta": "Z2", "coordenadas": [[15, 8], [119, 8], [119, 34]], "diametro_mm": 40},
        ]
        escenario = {"capacidad_m3": 20, "agua_m3": 16, "presupuesto_m3": 12}
        nombre = "Viñedo en ladera"
    elif tipo == "arnesano":
        terreno = {"largo_m": 48, "ancho_m": 30, "bloque_m": 6, "cotas_m": [0] * 40}
        nodos = [
            {"id": "D1", "tipo": "deposito", "nombre": "Depósito", "coordenadas": [3, 3], "offset_m": .3},
            {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": [8, 3], "offset_m": .2},
        ]
        tuberias = []
        for k, (ident, nombre_zona, forma, cultivo, litros_min, extra) in enumerate(_ARNESANO):
            x0 = 6 + 8 * k
            filas = {"separacion_filas_m": 1.5, "separacion_plantas_m": 1.0} if forma == "frutal" else {}
            nodos.append(_zona(ident, nombre_zona, x0, 9, x0 + 7, 26, forma, round(litros_min * 60 / 1000, 3),
                               # Superficie mojada: bulbo húmedo calibrado con la sonda del caso real (≈ 2,4 m² por sector).
                               agronomia={"cultivo": cultivo, "superficie_mojada_m2": 2.4, "gemelo": {"caso": "arnesano", "sector": str(k + 1)}, **extra}, **filas))
            tuberias.append({"id": f"T{k + 1}", "desde": "B1", "hasta": ident,
                             "coordenadas": [[8, 3], [x0 + 3.5, 3], [x0 + 3.5, 17.5]], "diametro_mm": 25})
        escenario = {"capacidad_m3": 5, "agua_m3": 4, "presupuesto_m3": 3}
        nombre = "Finca real: Arnesano (Italia)"
    else:
        raise ValueError("Plantilla no reconocida")
    proyecto = {
        "nombre": nombre, "formato": VERSION_LOCAL, "sistema_coordenadas": LOCAL,
        "terreno": terreno, "nodos": nodos, "tuberias": tuberias, "bomba_seleccionada": "demo_150",
        "escenario": {**ESCENARIO_DEFECTO, **escenario},
    }
    if tipo == "arnesano":
        proyecto["ubicacion"] = {"lat": 40.349306, "lon": 18.081556, "lugar": "Arnesano, Lecce (Italia)"}
        proyecto["gemelo_caso"] = "arnesano"
        proyecto["bomba_seleccionada"] = "demo_075"  # goteros de 1,1 L/min: la bomba pequeña no sobrepresiona
    if tipo == "huerto":
        proyecto["bomba_seleccionada"] = "demo_075"  # una sola zona en llano: con la de 1,5 kW pasaría de 6 bar
    return validar_proyecto(proyecto)


def ejemplo_local():
    nodes = [
        {"id": "D1", "tipo": "deposito", "nombre": "Depósito", "coordenadas": [8, 10], "offset_m": .3},
        {"id": "B1", "tipo": "bomba", "nombre": "Bomba", "coordenadas": [14, 10], "offset_m": .2},
        {"id": "Z1", "tipo": "zona", "nombre": "Huerta oeste", "coordenadas": [48, 24],
         "forma": "rectangulo", "poligono": [[28, 14], [65, 14], [65, 34], [28, 34]], "caudal_m3h": 1.5, "offset_m": .5},
        {"id": "Z2", "tipo": "zona", "nombre": "Huerta este", "coordenadas": [85, 46],
         "forma": "rectangulo", "poligono": [[68, 34], [97, 34], [97, 57], [68, 57]], "caudal_m3h": 1.5, "offset_m": .5},
    ]
    pipes = [
        {"id": "T1", "desde": "B1", "hasta": "Z1", "coordenadas": [[14, 10], [48, 10], [48, 24]], "diametro_mm": 40},
        {"id": "T2", "desde": "B1", "hasta": "Z2", "coordenadas": [[14, 10], [14, 46], [85, 46]], "diametro_mm": 40},
    ]
    return validar_proyecto({
        "nombre": "Finca de ejemplo", "formato": VERSION_LOCAL, "sistema_coordenadas": LOCAL,
        "terreno": {"largo_m": 100, "ancho_m": 60, "bloque_m": 20, "cotas_m": [0, 0, 2, 2, 4] * 3},
        "nodos": nodes, "tuberias": pipes, "bomba_seleccionada": "demo_150",
        "escenario": {**ESCENARIO_DEFECTO, "capacidad_m3": 15, "agua_m3": 12},
    })
