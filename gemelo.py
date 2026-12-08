"""Gemelo digital del riego: une los datos de campo, el clima real y el balance FAO-56.

- `caso()`: reproduce un caso real (sonda + riego medido) y compara el modelo con la medida.
  El área mojada equivalente se identifica solo con la primera mitad de las medidas
  (calibración) y las métricas se dan también para la segunda mitad (validación).
- `finca()`: aplica el mismo modelo a una finca diseñada en el editor, con su ubicación, el clima
  de Open-Meteo (últimos 14 días + previsión de 7) y el caudal de cada zona, y propone el riego.
"""
from datetime import date, timedelta

import balance_hidrico as bh
import clima
from configuracion import CONFIGURACION, ESCENARIO_DEFECTO, ZONA_DEFECTO
import datos_reales
import salud

VENTANA_RIEGO = (6, 20)  # horas en las que el programa propuesto puede regar
# Supuesto del depósito en el gemelo: se rellena hasta su capacidad cada noche, en estas horas.
GEMELO = {"relleno_desde_h": 0, "relleno_hasta_h": 6, "lluvia_aplaza_mm": 5, "horizonte_aplaza_h": 48,
          **CONFIGURACION.get("gemelo", {})}
TIEMPO = ("temp_c", "lluvia_mm", "nubes_pct", "viento_kmh")
COLUMNAS = ("ts", "sim", "med", "et0", "etc", "riego", "lluvia", "dp", "ks", "kcb", "ke", "dr", "exceso", "raw", "sync", "inc")


def columnas(pasos):
    return {c: [p[c] for p in pasos] for c in COLUMNAS}


def tiempo(ts, clima_horas):
    """Tiempo en cada instante de una serie (cielo, lluvia y viento de la maqueta; panel «Hoy»)."""
    por_hora = {h["ts"][:13]: h for h in clima_horas}
    filas = [por_hora.get(t[:13], {}) for t in ts]
    return {c: [f.get(c) for f in filas] for c in TIEMPO}


def deposito(horas, consumo_m3, escenario):
    """Nivel del depósito hora a hora: empieza con el agua indicada, cada hora sale el riego de las zonas y
    cada noche (horas de relleno) se rellena hasta su capacidad. `falta_m3` es el agua que el riego pidió sin haberla."""
    esc = {**ESCENARIO_DEFECTO, **(escenario or {})}
    cap = max(0.1, float(esc["capacidad_m3"]))
    agua = inicial = min(cap, max(0.0, float(esc["agua_m3"])))
    desde, hasta = int(GEMELO["relleno_desde_h"]), int(GEMELO["relleno_hasta_h"])
    ritmo = cap / max(1, hasta - desde)
    serie, relleno, falta, diario = [], 0.0, 0.0, {}
    for t, q in zip(horas, consumo_m3):
        if desde <= int(t[11:13]) < hasta:
            entra = min(ritmo, cap - agua)
            agua += entra
            relleno += entra
        agua -= q
        if agua < 0:
            falta -= agua
            agua = 0.0
        diario[t[:10]] = diario.get(t[:10], 0.0) + q
        serie.append(round(agua, 3))
    return {"capacidad_m3": cap, "reserva_m3": float(esc.get("reserva_m3") or 0), "inicial_m3": round(inicial, 3),
            "relleno_m3": round(relleno, 3), "consumo_m3": round(sum(consumo_m3), 3), "falta_m3": round(falta, 3),
            "final_m3": serie[-1] if serie else round(inicial, 3), "serie_m3": serie,
            "diario_m3": {d: round(v, 3) for d, v in diario.items()},
            "relleno_horas": [desde, hasta]}


def evento_riego(pasos, desde):
    """Primer riego a partir de la hora `desde`: (inicio, fin exclusivo, mm) o None."""
    e = next((k for k in range(desde, len(pasos)) if pasos[k]["riego"] > 0), None)
    if e is None:
        return None
    while e > 0 and pasos[e - 1]["riego"] > 0:
        e -= 1
    f = e
    while f < len(pasos) and pasos[f]["riego"] > 0:
        f += 1
    return e, f, sum(p["riego"] for p in pasos[e:f])


def estado_zona(pasos, ahora, mm_h, taw):
    """Cómo está la zona ahora: agua útil, horas hasta el estrés, próximo riego y estado en palabras."""
    x = pasos[ahora]
    hasta_estres = next((k - ahora for k in range(ahora, len(pasos)) if pasos[k]["ks"] < bh.KS_ESTRES), None)
    ev = evento_riego(pasos, ahora)
    proximo = None
    if ev:
        e, f, mm = ev
        proximo = {"ts": pasos[max(e, ahora)]["ts"], "mm": round(mm, 1), "minutos": round(mm / mm_h * 60) if mm_h else None,
                   "en_curso": e <= ahora < f, "horas": max(0, e - ahora)}
    if x["ks"] < bh.KS_ESTRES:
        estado = "estres"
    elif proximo and proximo["horas"] <= 24:
        estado = "regar_pronto"
    else:
        estado = "bien"
    return {"ts": x["ts"], "humedad_pct": round(x["sim"], 1), "ks": round(x["ks"], 3),
            "agua_util_pct": round(100 * max(0.0, 1 - x["dr"] / taw), 1) if taw else None,
            "horas_hasta_estres": hasta_estres, "proximo_riego": proximo, "estado": estado}


def aplazable(horas, clima_horas, p, pasos, ahora, humedad=None):
    """¿Se puede saltar el próximo riego porque va a llover? Se vuelve a simular la zona sin ese riego (con las mismas
    lecturas de la sonda, si las hay) y se mira que no llegue a estrés en las horas siguientes. Devuelve {ts, lluvia_mm} o None."""
    ev = evento_riego(pasos, ahora)
    if not ev or ev[0] < ahora:
        return None
    e, f, _ = ev
    fin = min(len(pasos), e + int(GEMELO["horizonte_aplaza_h"]))
    lluvia = sum(x["lluvia"] for x in pasos[e:fin])
    if lluvia < GEMELO["lluvia_aplaza_mm"]:
        return None
    riego = [0.0 if e <= k < f else x["riego"] for k, x in enumerate(pasos)]
    sin = bh.simular(horas, clima_horas, riego, humedad, None, p)["pasos"]
    if min(x["ks"] for x in sin[e:fin]) < bh.KS_ESTRES:
        return None
    return {"ts": pasos[e]["ts"], "lluvia_mm": round(lluvia, 1), "riego_mm": round(ev[2], 1)}


def _corte(humedad):
    """Índice que deja la mitad de las medidas a cada lado (calibración | validación)."""
    total = sum(v is not None for v in humedad)
    vistos = 0
    for i, v in enumerate(humedad):
        vistos += v is not None
        if vistos * 2 >= total:
            return i + 1
    return len(humedad)


def _metricas(pasos, corte, escala):
    med, sim = [p["med"] for p in pasos], [p["sim"] for p in pasos]
    salida = {"calibracion": bh.metricas(med[:corte], sim[:corte]), "validacion": bh.metricas(med[corte:], sim[corte:]),
              "total": bh.metricas(med, sim)}
    if "madp" in escala:
        salida["acierto_clases_pct"] = bh.acierto_clases(pasos[corte:], escala)
    return salida


def _clima_caso(d):
    u = d["ubicacion"]
    return clima.historico(u["lat"], u["lon"], d["horas"][0][:10], d["horas"][-1][:10], zona_horaria=d["zona_horaria"])


def caso(caso_id, sector_id=None, cambios=None, paso=1):
    d = datos_reales.cargar(caso_id)
    sectores = {s["id"]: s for s in d["sectores"]}
    sector = sectores.get(str(sector_id or d["sectores"][0]["id"]))
    if not sector:
        raise ValueError("Sector no encontrado en el caso real")
    cambios = dict(cambios or {})
    p = bh.parametros(sector, **cambios)
    serie = d["series"][sector["id"]]
    horas, humedad, litros = d["horas"], serie["humedad"], serie["riego_l"]
    meteo = _clima_caso(d)
    corte = _corte(humedad)
    escala = sector["escala"]
    if p["area_m2"] is None:
        area, eventos = bh.estimar_area(horas, litros, humedad, escala, p, hasta=corte)
        origen = "identificada" if area else "por_defecto"
        p["area_m2"] = area or 10.0
    else:
        eventos, origen = None, "usuario"
    riego = [l / p["area_m2"] for l in litros]
    r = bh.simular(horas, meteo["horas"], riego, humedad, escala, p)
    comparativa = {}
    # El filtro de Kalman se compara en las mismas condiciones que la sincronización diaria: una lectura cada medianoche.
    for modo, extra in (("nunca", {}), ("diaria", {}), ("kalman", {"asimilar_cada_h": 24})):
        q = dict(p, sincronizacion=modo, **extra)
        comparativa[modo] = _metricas(bh.simular(horas, meteo["horas"], riego, humedad, escala, q)["pasos"], corte, escala)
    paso = max(1, min(24, int(paso)))
    serie_cols = columnas(bh.reducir(r["pasos"], paso))
    return {
        "caso": {k: d[k] for k in ("id", "nombre", "resumen", "ubicacion", "zona_horaria", "fuente", "notas")},
        "sector": sector, "sectores": [{"id": s["id"], "nombre": s["nombre"]} for s in d["sectores"]],
        "parametros": p, "area": {"m2": p["area_m2"], "origen": origen, "eventos": eventos},
        "corte": {"indice": corte, "ts": horas[min(corte, len(horas) - 1)]},
        "metricas": _metricas(r["pasos"], corte, escala), "comparativa": comparativa,
        "diagnostico": bh.diagnostico(r["pasos"]), "balance_mm": r["balance_mm"], "suelo": r["suelo"], "escala": escala,
        "riego_total_l": round(sum(litros), 1), "paso_horas": paso, "serie": serie_cols,
        "clima": {"origen": meteo["origen"], "atribucion": meteo["atribucion"], "elevacion_m": meteo["elevacion_m"],
                  "utc_offset_s": meteo.get("utc_offset_s")},
        "tiempo": tiempo(serie_cols["ts"], meteo["horas"]),
        "catalogo": catalogo(),
    }


def catalogo():
    return {"cultivos": {k: v["nombre"] for k, v in bh.CULTIVOS.items()}, "suelos": {k: v["nombre"] for k, v in bh.SUELOS.items()},
            "sincronizacion": {"nunca": "Modelo libre", "tras_huecos": "Tras cortes de la sonda", "diaria": "Cada 24 h (gemelo)"}}


def ubicacion_finca(p):
    """Punto del clima: la ubicación indicada en la finca o, en fincas geográficas, el centro de sus equipos."""
    if not isinstance(p, dict):
        return None
    u = p.get("ubicacion")
    if isinstance(u, dict) and u.get("lat") is not None and u.get("lon") is not None:
        return u
    if p.get("sistema_coordenadas") != "local_m":
        coords = [n["coordenadas"] for n in p.get("nodos") or [] if isinstance(n, dict)
                  and isinstance(n.get("coordenadas"), (list, tuple)) and len(n["coordenadas"]) >= 2]
        if coords:
            return {"lat": round(sum(c[1] for c in coords) / len(coords), 6),
                    "lon": round(sum(c[0] for c in coords) / len(coords), 6), "lugar": "centro de la finca"}
    return None


def area_riego(n):
    """Superficie que recibe el agua de los emisores (m²): la mojada indicada o, si no, la de toda la zona."""
    agr = n.get("agronomia") or {}
    return float(agr.get("superficie_mojada_m2") or n.get("superficie_m2") or 0)


def finca(proyecto, cambios=None, caudales=None, dias_pasados=14, dias_futuros=7, lecturas=None):
    """Balance de cada zona de una finca del editor con clima real y riego programado según su caudal.

    `caudales` ({id de zona: m³/h}) son los del último cálculo con EPANET; sin ellos se usa el caudal nominal.
    `lecturas(desde, hasta)` devuelve las lecturas de campo guardadas de la finca: con ellas el pasado lleva el
    riego medido, la lluvia del pluviómetro y el estado del suelo corregido con la sonda (filtro de Kalman).
    """
    import sensores
    u = ubicacion_finca(proyecto)
    if not u:
        raise ValueError("Indica la ubicación de la finca para usar su clima real")
    meteo = clima.prevision(u["lat"], u["lon"], dias_pasados, dias_futuros)
    horas, futuro, ahora = sensores.rejilla(meteo)
    medidas, origenes, clima_horas = sensores.preparar(meteo, lecturas)
    cambios = cambios or {}
    caudales = caudales if isinstance(caudales, dict) else {}
    zonas, sin_contorno = [], []
    consumo = [0.0] * len(horas)
    for n in proyecto.get("nodos", []):
        if n.get("tipo") != "zona" or n.get("activa", True) is False:
            continue
        if area_riego(n) < 0.1:
            sin_contorno.append(str(n.get("nombre", n["id"])))
            continue
        q = caudales.get(n["id"])
        q = float(q) if isinstance(q, (int, float)) and not isinstance(q, bool) and q > 0 else None
        medida = medidas.get(n["id"])
        cultivo, p, area, mm_h, r = simular_zona(n, horas, clima_horas, cambios.get(n["id"]), q, medida)
        pasos = r["pasos"]
        proximos = [x for x, f in zip(pasos, futuro) if f] or pasos[-24:]
        siguiente = next((x["ts"] for x in proximos if x["riego"] > 0), None)
        riego_7d = sum(x["riego"] for x in proximos)
        etc_7d = sum(x["etc"] for x in proximos)
        lluvia_7d = sum(x["lluvia"] for x in proximos)
        etc_pot_7d = sum((x["kcb"] + x["ke"]) * x["et0"] for x in proximos)
        dias = max(1, len(proximos) / 24)
        horas_ventana = VENTANA_RIEGO[1] - VENTANA_RIEGO[0]
        necesidad_dia = max(0.0, etc_pot_7d - lluvia_7d) / dias
        horas_dia = necesidad_dia / mm_h if mm_h else None
        dias_estres = len({x["ts"][:10] for x in proximos if x["ks"] < bh.KS_ESTRES})
        # Suficiente si, regando dentro de la ventana, el cultivo no llega a estrés en los 7 días y el riego que necesita
        # cabe en esa ventana. (No se mira el agotamiento de la última hora: puede ser de noche, justo antes de regar.)
        suficiente = dias_estres == 0 and (horas_dia is None or horas_dia <= horas_ventana)
        esc = r["escala"]
        raw0, taw = proximos[0]["raw"], r["suelo"]["taw_mm"]
        for k, x in enumerate(pasos):
            consumo[k] += x["riego"] * area / 1000
        escala = bh.Escala(esc, taw)
        sens = sensores.resumen(n.get("nombre", n["id"]), medida, origenes.get(n["id"]), pasos, horas, ahora, mm_h * area, area,
                                escala, (n.get("agronomia") or {}).get("calibrada"))
        # Fidelidad del gemelo frente a la sonda (solo con lecturas): error de predicción a 24 h y consistencia del filtro.
        sal = salud.zona(pasos, horas, ahora, clima_horas, p, escala, (r.get("kalman") or {}).get("alfa")) if sens and sens["kalman"] else None
        zonas.append({
            "id": n["id"], "nombre": n.get("nombre", n["id"]), "cultivo": cultivo, "area_m2": round(area, 1),
            "area_zona_m2": round(float(n.get("superficie_m2") or 0), 1), "lamina_mm_h": round(mm_h, 3),
            "caudal_m3h": round(mm_h * area / 1000, 4), "origen_caudal": "epanet" if q else "nominal",
            "parametros": p, "suelo": r["suelo"], "escala": esc,
            "umbral_pct": round(esc["fc"] - (esc["fc"] - esc["pwp"]) * raw0 / taw, 2) if taw else None,
            "diagnostico": bh.diagnostico(pasos),
            "recomendacion": {"siguiente_riego": siguiente, "riego_mm_7d": round(riego_7d, 1),
                              "riego_m3_7d": round(riego_7d * area / 1000, 2), "horas_bomba_7d": round(riego_7d / mm_h, 1) if mm_h else None,
                              "etc_mm_7d": round(etc_7d, 1), "lluvia_mm_7d": round(lluvia_7d, 1),
                              "capacidad_mm_7d": round(mm_h * horas_ventana * dias, 1), "caudal_suficiente": suficiente,
                              "horas_dia_necesarias": round(horas_dia, 1) if horas_dia is not None else None, "horas_ventana": horas_ventana,
                              "dias_estres_7d": dias_estres},
            "hoy": estado_zona(pasos, ahora, mm_h, taw),
            "aplazable": aplazable(horas, clima_horas, p, pasos, ahora, sensores.humedad_medida(medida)),
            "etapas": list(bh.CULTIVOS[cultivo]["etapas"]), "sensores": sens, "salud": sal,
            "serie": columnas(pasos),
        })
    if not zonas:
        raise ValueError("Dibuja el contorno de alguna zona de cultivo activa: sin superficie no se puede calcular su riego"
                         if sin_contorno else "La finca no tiene zonas de cultivo activas")
    return {"ubicacion": u, "horas_prevision": futuro.index(True) if True in futuro else len(futuro), "zonas": zonas,
            "sin_contorno": sin_contorno, "ventana_riego": list(VENTANA_RIEGO), "ahora": ahora,
            "clima": {"origen": meteo["origen"], "atribucion": meteo["atribucion"], "copia_guardada": meteo.get("copia_guardada"),
                      "utc_offset_s": meteo.get("utc_offset_s"), "lluvia_medida": clima_horas is not meteo["horas"]},
            "lecturas": {"zonas": sum(1 for z in zonas if z["sensores"]), "origen": sorted({o for s in origenes.values() for o in s})},
            "tiempo": tiempo(horas, clima_horas), "deposito": deposito(horas, consumo, proyecto.get("escenario")),
            "salud": salud.resumen(zonas), "catalogo": catalogo()}


def parametros_zona(n, horas, cambios=None):
    """Parámetros FAO-56 de una zona del editor: su `agronomia` (cultivo, suelo, Zr, p, fw, siembra) o los valores por defecto."""
    agr = dict(n.get("agronomia") or {})
    for clave in ("gemelo", "superficie_mojada_m2", "calibrada"):
        agr.pop(clave, None)
    cultivo = agr.pop("cultivo", None) or n.get("cultivo") or "hortaliza"
    if cultivo not in bh.CULTIVOS:
        cultivo = "hortaliza"
    inicio = agr.pop("inicio_cultivo", None) or inicio_por_defecto(cultivo, horas)
    ajustes = {"cultivo": cultivo, "sincronizacion": "nunca", "inicio_cultivo": inicio, **agr, **(cambios or {})}
    p = bh.parametros({"cultivo": cultivo, "sustrato": "maceta" if agr.get("suelo") == "sustrato" else "suelo"}, **ajustes)
    return cultivo, p


def simular_zona(n, horas, clima_horas, cambios=None, caudal_m3h=None, medidas=None):
    """Balance FAO-56 de una zona regada por su programa: arranca al agotar la RAW, dentro de la ventana de riego.

    Con `medidas` (lecturas alineadas de la zona), las horas con caudalímetro llevan el riego medido y, si hay sonda,
    el estado se corrige con el filtro de Kalman."""
    import sensores
    humedad = sensores.humedad_medida(medidas)
    if humedad:
        cambios = {**(cambios or {}), "sincronizacion": "kalman"}
    cultivo, p = parametros_zona(n, horas, cambios)
    area = area_riego(n)
    if area < 0.1:
        raise ValueError(f"Dibuja el contorno de {n.get('nombre', n.get('id'))} para conocer su superficie")
    q = float(caudal_m3h or n.get("caudal_m3h", ZONA_DEFECTO["caudal_m3h"]))
    mm_h = q / area * 1000
    r = bh.simular(horas, clima_horas, sensores.riego_medido(medidas, area), humedad, None, p,
                   programa={"mm_h": mm_h, "ventana": VENTANA_RIEGO, "umbral": 1.0})
    return cultivo, p, area, mm_h, r


def inicio_por_defecto(cultivo, horas):
    """Sin fecha de siembra, se supone el cultivo recién entrado en su etapa media al empezar la serie."""
    ini, des, _, _ = bh.CULTIVOS[cultivo]["etapas"]
    return (date.fromisoformat(horas[0][:10]) - timedelta(days=ini + des)).isoformat()
