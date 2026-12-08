"""Maqueta digital de una finca: estructura jerárquica con identificadores, vínculo con los tags y configuración.

La guía de la asignatura pide «estructura antes que geometría»: una descomposición activo → sistema → equipo →
componente con una marca funcional única por elemento, sus atributos nominales, su configuración tal como está
instalada (as-built) y los tags que la observan. La geometría 3D se cuelga de esta estructura: el visor exporta la
finca en glTF (.glb) con un nodo por equipo cuyo `extras` lleva el mismo `id`, su tipo y sus tags.

Marcas funcionales:
- `FINCA`: el activo. Sistemas: `FINCA.AGUA` (almacenamiento y bombeo), `FINCA.RED` (tuberías), `FINCA.RIEGO`
  (zonas) y `FINCA.MET` (medida del tiempo en la finca).
- Equipos: el `id` del editor (D1, B1, T1, Z1…), que es también el prefijo de sus tags (Z1.humedad.pv).
- Componentes de cada zona: `Z1.EV` electroválvula, `Z1.SH` sonda de humedad, `Z1.CT` contador o caudalímetro y
  `Z1.GO` goteros (emisor equivalente en el modelo hidráulico). En la finca, `FINCA.PLU` pluviómetro.
- Equipos de campo registrados (registradores o controladores que hablan con la API): `EQ.<id>`.

Estados de configuración: «as-designed» lo que dice el diseño; «as-built» lo confirmado en campo (una zona cuyo
modelo se ha ajustado con sus lecturas, un equipo que ya ha enviado datos). Lo que la finca no registra (número de
serie, firmware) se marca «TBD» en lugar de inventarlo.
"""
from configuracion import VERSION
import lecturas

TBD = "TBD"
AJUSTADOS = ("superficie_mojada_m2", "factor_et0", "tau_drenaje_h", "sesgo_sonda")  # lo que guarda «Ajustar el modelo»


def _tags(catalogo, equipo, magnitudes):
    return [t["tag"] for t in catalogo if t["elemento"] == equipo and t["tag"].split(".", 1)[1] in magnitudes]


def _componente(marca, tipo, nombre, tags, configuracion=None, atributos=None):
    return {"id": marca, "nivel": "componente", "tipo": tipo, "nombre": nombre, "atributos": atributos or {},
            "configuracion": {"estado": "as-designed", "numero_serie": TBD, "firmware": TBD, **(configuracion or {})},
            "tags": tags, "hijos": []}


def estructura(proyecto, revision=None, equipos=None, catalogo_bombas=None):
    """Árbol de la finca (dict) con todos sus equipos, componentes y tags. `equipos`: los de campo registrados."""
    nodos = [n for n in proyecto.get("nodos", []) if isinstance(n, dict)]
    zonas = [(n["id"], str(n.get("nombre") or n["id"])) for n in nodos if n.get("tipo") == "zona"]
    catalogo = lecturas.catalogo(zonas)
    bombas = {b["id"]: b for b in (catalogo_bombas or [])}
    con_datos = any((e.get("lecturas_ts") for e in equipos or []))

    def equipo(n):
        base = {"id": n["id"], "nivel": "equipo", "tipo": n.get("tipo"), "nombre": n.get("nombre") or n["id"],
                "geometria": {"glb_extras_id": n["id"], "coordenadas": n.get("coordenadas"), "cota_m": n.get("cota_m"),
                              "sistema_coordenadas": proyecto.get("sistema_coordenadas")},
                "atributos": {}, "configuracion": {"estado": "as-designed"}, "tags": [], "hijos": []}
        if n.get("tipo") == "deposito":
            esc = proyecto.get("escenario") or {}
            base["atributos"] = {k: esc.get(k) for k in ("capacidad_m3", "reserva_m3", "altura_deposito_m") if esc.get(k) is not None}
        elif n.get("tipo") == "bomba":
            b = bombas.get(proyecto.get("bomba_seleccionada"))
            base["atributos"] = {"bomba": proyecto.get("bomba_seleccionada"), "nombre_catalogo": b and b.get("nombre"),
                                 "potencia_kw": b and b.get("p2_kw")}
        elif n.get("tipo") == "zona":
            agr = n.get("agronomia") or {}
            base["atributos"] = {k: v for k, v in {"cultivo": agr.get("cultivo") or n.get("cultivo"), "suelo": agr.get("suelo"),
                                 "superficie_m2": n.get("superficie_m2"), "caudal_nominal_m3h": n.get("caudal_m3h"),
                                 "presion_min_bar": n.get("presion_min_bar"), "presion_max_bar": n.get("presion_max_bar"),
                                 "activa": n.get("activa", True)}.items() if v is not None}
            if agr.get("calibrada"):
                base["configuracion"] = {"estado": "as-built", "modelo_ajustado": agr.get("calibrada"),
                                         "parametros_ajustados": {k: agr[k] for k in AJUSTADOS if k in agr}}
            zid = n["id"]
            base["hijos"] = [
                _componente(f"{zid}.EV", "electrovalvula", "Electroválvula", _tags(catalogo, zid, ("riego.command", "riego.command.feedback"))),
                _componente(f"{zid}.SH", "sonda_humedad", "Sonda de humedad", _tags(catalogo, zid, ("humedad.pv",)),
                            {"estado": "as-built" if con_datos else "as-designed", "sesgo_ajustado": agr.get("sesgo_sonda")}),
                _componente(f"{zid}.CT", "caudalimetro", "Contador o caudalímetro", _tags(catalogo, zid, ("riego.acum", "riego.total", "caudal.pv")),
                            {"estado": "as-built" if con_datos else "as-designed"}),
                _componente(f"{zid}.GO", "goteros", "Goteros (emisor equivalente)", [],
                            atributos={"caudal_nominal_m3h": n.get("caudal_m3h"), "modelo": "emisor dependiente de la presión, Q ∝ √P"}),
            ]
        return base

    por_tipo = {}
    for n in nodos:
        por_tipo.setdefault(n.get("tipo"), []).append(equipo(n))
    tuberias = [{"id": t["id"], "nivel": "equipo", "tipo": "tuberia", "nombre": t.get("nombre") or t["id"],
                 "geometria": {"glb_extras_id": t["id"], "coordenadas": t.get("coordenadas")},
                 "atributos": {k: t.get(k) for k in ("desde", "hasta", "diametro_mm", "longitud_calculo_m") if t.get(k) is not None},
                 "configuracion": {"estado": "as-designed"}, "tags": [], "hijos": []}
                for t in proyecto.get("tuberias", []) if isinstance(t, dict) and t.get("id")]
    registrados = [{"id": f"EQ.{e['id']}", "nivel": "equipo", "tipo": "equipo_campo", "nombre": e.get("nombre"),
                    "atributos": {"simulado": e.get("simulado")},
                    "configuracion": {"estado": "as-built" if e.get("lecturas_ts") else "as-designed", "alta": e.get("creado"),
                                      "ultimas_lecturas": e.get("lecturas_ts"), "ultimas_ordenes": e.get("ordenes_ts"),
                                      "numero_serie": TBD, "firmware": TBD},
                    "tags": [], "hijos": []} for e in equipos or []]

    def sistema(marca, nombre, hijos):
        return {"id": marca, "nivel": "sistema", "tipo": "sistema", "nombre": nombre, "atributos": {}, "configuracion": {},
                "tags": [], "hijos": hijos}

    pluviometro = _componente(f"{lecturas.FINCA}.PLU", "pluviometro", "Pluviómetro", _tags(catalogo, lecturas.FINCA, ("lluvia.acum",)))
    raiz = {"id": lecturas.FINCA, "nivel": "activo", "tipo": "finca", "nombre": proyecto.get("nombre"),
            "atributos": {"id_finca": proyecto.get("id"), "superficie_m2": proyecto.get("superficie_m2"),
                          "ubicacion": proyecto.get("ubicacion")},
            "configuracion": {"estado": "as-designed", "revision": revision if revision is not None else proyecto.get("revision")},
            "tags": [], "hijos": [
                sistema("FINCA.AGUA", "Almacenamiento y bombeo", por_tipo.get("deposito", []) + por_tipo.get("bomba", [])),
                sistema("FINCA.RED", "Red de distribución", tuberias),
                sistema("FINCA.RIEGO", "Zonas de riego", por_tipo.get("zona", [])),
                sistema("FINCA.MET", "Medida del tiempo en la finca", [pluviometro]),
            ] + ([sistema("FINCA.CAMPO", "Equipos de campo conectados", registrados)] if registrados else [])}
    return {"formato": "estructura-maqueta-gemelo-riego/1", "version": VERSION, "nomenclatura_tags": "EQUIPO.magnitud.cualificador",
            "geometria": "glTF 2.0 (.glb) exportado desde el estudio 3D: cada nodo de equipo lleva extras.id = id de esta estructura",
            "raiz": raiz, "tags": catalogo}


def elementos(arbol):
    """Todos los elementos del árbol, en profundidad."""
    pila = [arbol["raiz"] if "raiz" in arbol else arbol]
    while pila:
        e = pila.pop()
        yield e
        pila.extend(reversed(e["hijos"]))
