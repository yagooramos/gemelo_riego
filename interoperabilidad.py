"""El gemelo en un formato estándar: W3C SOSA/SSN en JSON-LD.

SOSA (Sensor, Observation, Sample, and Actuator) es la ontología ligera de la recomendación W3C «Semantic Sensor
Network Ontology» (2017). Con ella, cualquier sistema que entienda JSON-LD puede leer qué hay en la finca y qué sabe
el gemelo de ella:

- `sosa:Platform`: la finca, que aloja (`sosa:hosts`) sensores y actuadores, con su posición (`geo:lat`, `geo:long`).
- `sosa:FeatureOfInterest`: el suelo de cada zona y la parcela (para la lluvia).
- `sosa:ObservableProperty` y `sosa:ActuatableProperty`: humedad del suelo, agua aplicada, caudal, lluvia, agotamiento,
  coeficiente de estrés y estado de la electroválvula.
- `sosa:Sensor`: sondas, caudalímetros y pluviómetro con lecturas, y el propio gemelo como sensor virtual que
  implementa (`ssn:implements`) el procedimiento FAO-56 con filtro de Kalman.
- `sosa:Observation`: la última lectura de cada sensor y la estimación del gemelo en cada zona, con su incertidumbre
  típica (`qudt:standardUncertainty`).
- `sosa:Actuator` y `sosa:Actuation`: las electroválvulas y los riegos ejecutados por orden del gemelo.
"""
from configuracion import VERSION

CONTEXTO = {
    "sosa": "http://www.w3.org/ns/sosa/",
    "ssn": "http://www.w3.org/ns/ssn/",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
    "qudt": "http://qudt.org/schema/qudt/",
    "unit": "http://qudt.org/vocab/unit/",
    "dcterms": "http://purl.org/dc/terms/",
    "gr": "urn:gemelo-riego:",
}
PROPIEDADES = {
    "humedad": ("Humedad volumétrica del suelo", "unit:PERCENT"),
    "riego_l": ("Agua aplicada por el riego", "unit:L"),
    "caudal_l_h": ("Caudal de riego", "unit:L-PER-HR"),
    "lluvia_mm": ("Precipitación", "unit:MilliM"),
    "agotamiento": ("Agotamiento del agua del suelo en la zona de raíces (Dr, FAO-56)", "unit:MilliM"),
    "ks": ("Coeficiente de estrés hídrico (Ks, FAO-56)", "unit:UNITLESS"),
}
SENSOR = {"humedad": ("sonda", "Sonda de humedad"), "riego_l": ("caudalimetro", "Caudalímetro"),
          "caudal_l_h": ("caudalimetro", "Caudalímetro"), "lluvia_mm": ("pluviometro", "Pluviómetro")}


def _fecha(ts):
    return {"@value": ts if len(ts) > 16 else ts + ":00", "@type": "xsd:dateTime"}


def sosa(proyecto, resumen_lecturas, resultado=None, ordenes=None):
    """Documento JSON-LD con la finca, sus sensores y actuadores, las últimas observaciones y estimaciones y los riegos."""
    fid = proyecto["id"]
    base = f"gr:finca/{fid}"
    zonas = {n["id"]: n for n in proyecto.get("nodos", []) if n.get("tipo") == "zona"}
    grafo, alojados = [], []
    parcela = f"{base}/parcela"
    foi = {z: f"{base}/zona/{z}/suelo" for z in zonas}
    for clave, (nombre, unidad) in PROPIEDADES.items():
        grafo.append({"@id": f"gr:propiedad/{clave}", "@type": "sosa:ObservableProperty", "rdfs:label": nombre, "qudt:unit": {"@id": unidad}})
    grafo.append({"@id": "gr:propiedad/valvula", "@type": "sosa:ActuatableProperty", "rdfs:label": "Estado de la electroválvula de riego"})
    grafo.append({"@id": "gr:procedimiento/fao56-kalman", "@type": "sosa:Procedure",
                  "rdfs:label": "Balance hídrico FAO-56 (coeficiente dual, paso horario) con filtro de Kalman escalar adaptativo",
                  "rdfs:comment": "Allen et al. (1998), FAO Irrigation and Drainage Paper 56. El filtro corrige el agua del suelo con "
                                  "cada lectura de la sonda según la varianza del modelo y de la sonda."})
    grafo.append({"@id": parcela, "@type": "sosa:FeatureOfInterest", "rdfs:label": f"Parcela de «{proyecto.get('nombre', fid)}»"})
    for z, n in zonas.items():
        grafo.append({"@id": foi[z], "@type": "sosa:FeatureOfInterest", "rdfs:label": f"Suelo de {n.get('nombre', z)}",
                      "dcterms:description": f"Zona de riego de {n.get('superficie_m2') or 0:.0f} m², cultivo {n.get('cultivo') or 'hortaliza'}"})
        valvula = f"{base}/zona/{z}/valvula"
        alojados.append(valvula)
        grafo.append({"@id": valvula, "@type": "sosa:Actuator", "rdfs:label": f"Electroválvula de {n.get('nombre', z)}",
                      "ssn:forProperty": {"@id": "gr:propiedad/valvula"}})
    # Sensores con lecturas y su última observación.
    sensores = {}
    for fila in resumen_lecturas or []:
        tipo, zona = fila["tipo"], fila["zona"]
        if tipo not in SENSOR or (zona and zona not in zonas):
            continue
        clase, nombre = SENSOR[tipo]
        sid = f"{base}/zona/{zona}/{clase}" if zona else f"{base}/{clase}"
        if sid not in sensores:
            sensores[sid] = {"@id": sid, "@type": "sosa:Sensor", "rdfs:label": f"{nombre} de {zonas[zona].get('nombre', zona)}" if zona else nombre,
                             "sosa:observes": []}
            alojados.append(sid)
        sensores[sid]["sosa:observes"].append({"@id": f"gr:propiedad/{tipo}"})
        grafo.append({"@id": f"{sid}/observacion/{tipo}/{fila['hasta']}", "@type": "sosa:Observation",
                      "sosa:madeBySensor": {"@id": sid}, "sosa:observedProperty": {"@id": f"gr:propiedad/{tipo}"},
                      "sosa:hasFeatureOfInterest": {"@id": foi[zona] if zona else parcela},
                      "sosa:hasSimpleResult": fila["ultimo"], "sosa:resultTime": _fecha(fila["hasta"]),
                      "dcterms:source": ", ".join(fila.get("origen") or [])})
    grafo += list(sensores.values())
    # El gemelo como sensor virtual: su estimación del estado de cada zona en la hora actual.
    gid = f"{base}/gemelo"
    alojados.append(gid)
    grafo.append({"@id": gid, "@type": "sosa:Sensor", "rdfs:label": f"Gemelo digital de riego {VERSION}",
                  "ssn:implements": {"@id": "gr:procedimiento/fao56-kalman"},
                  "sosa:observes": [{"@id": "gr:propiedad/humedad"}, {"@id": "gr:propiedad/agotamiento"}, {"@id": "gr:propiedad/ks"}]})
    if resultado:
        i = resultado.get("ahora", 0)
        for z in resultado.get("zonas", []):
            s = z["serie"]
            ts = s["ts"][i]
            inc = (s.get("inc") or [None] * len(s["ts"]))[i]
            for prop, valor, incertidumbre, unidad in (("humedad", s["sim"][i], inc / 2 if inc is not None else None, "unit:PERCENT"),
                                                       ("agotamiento", s["dr"][i], None, "unit:MilliM"), ("ks", s["ks"][i], None, "unit:UNITLESS")):
                valor_q = {"@type": "qudt:QuantityValue", "qudt:numericValue": valor, "qudt:unit": {"@id": unidad}}
                if incertidumbre is not None:
                    valor_q["qudt:standardUncertainty"] = round(incertidumbre, 3)
                grafo.append({"@id": f"{gid}/estimacion/{z['id']}/{prop}/{ts}", "@type": "sosa:Observation",
                              "sosa:madeBySensor": {"@id": gid}, "sosa:usedProcedure": {"@id": "gr:procedimiento/fao56-kalman"},
                              "sosa:observedProperty": {"@id": f"gr:propiedad/{prop}"},
                              "sosa:hasFeatureOfInterest": {"@id": foi.get(z["id"], f"{base}/zona/{z['id']}/suelo")},
                              "sosa:hasResult": valor_q, "sosa:resultTime": _fecha(ts)})
    # Riegos ejecutados por orden del gemelo.
    for o in ordenes or []:
        if o["estado"] != "ejecutada" or o["zona"] not in zonas:
            continue
        res = o.get("resultado") or {}
        litros = res.get("litros", o["litros"])
        grafo.append({"@id": f"{base}/zona/{o['zona']}/valvula/actuacion/{o['id']}", "@type": "sosa:Actuation",
                      "sosa:madeByActuator": {"@id": f"{base}/zona/{o['zona']}/valvula"},
                      "sosa:actsOnProperty": {"@id": "gr:propiedad/valvula"},
                      "sosa:hasFeatureOfInterest": {"@id": foi[o["zona"]]},
                      "sosa:hasSimpleResult": f"abierta {o['minutos']:.0f} min, {litros:.0f} L",
                      "sosa:resultTime": _fecha(res.get("fin") or o["actualizada"]),
                      "dcterms:description": o.get("motivo")})
    u = proyecto.get("ubicacion") or {}
    plataforma = {"@id": base, "@type": "sosa:Platform", "rdfs:label": proyecto.get("nombre", fid),
                  "sosa:hosts": [{"@id": a} for a in alojados]}
    if u.get("lat") is not None:
        plataforma.update({"geo:lat": u["lat"], "geo:long": u["lon"]})
    return {"@context": CONTEXTO, "@graph": [plataforma] + grafo}
