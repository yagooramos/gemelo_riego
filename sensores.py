"""Sensores del gemelo: une las lecturas de campo con el modelo, lo ajusta y detecta averías.

- `preparar`: lecturas guardadas → series horarias de cada zona sobre la rejilla del gemelo, y lluvia del
  pluviómetro en lugar de la de Open-Meteo donde la hay.
- `anomalias`: fugas, goteros atascados, agua con la válvula cerrada y sondas que fallan.
- `calibrar`: ajusta la superficie mojada, el factor de ET0, el drenaje τ y el sesgo de la sonda con las
  lecturas de los últimos días (2/3 para ajustar y 1/3 para validar).
- `simulados`: lecturas de prueba de un «campo» que no es igual al modelo y con dos averías conocidas,
  para ver el gemelo funcionar sin sensores reales. Se guardan marcadas como «simulado».
"""
from datetime import datetime, timedelta
import math
import random
import statistics
import zlib

import balance_hidrico as bh
import clima
from configuracion import CONFIGURACION
import gemelo
import lecturas as lect

UMBRALES = {"fuga_pct": 15, "fuga_critica_pct": 30, "atasco_pct": 15, "atasco_critico_pct": 30,
            "residual_pct": 15, "residual_horas": 3, "sonda_sin_datos_h": 6, "sonda_bloqueada_h": 24,
            "respuesta_minima": 0.25, "ventana_h": 72, "ventana_caudal_h": 168, "calibrar_min_h": 72, "mejora_min_pct": 10,
            **CONFIGURACION.get("sensores", {})}
FACTORES_ET0 = (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3)
TAUS_H = (1.0, 2.0, 4.0, 8.0, 16.0, 32.0)
AREAS = (0.5, 0.625, 0.75, 0.875, 1.0, 1.25, 1.5)  # superficie mojada respecto a la de partida


def rejilla(meteo):
    """Horas del gemelo, cuáles son previsión y el índice de «ahora» (la última hora pasada)."""
    horas = [h["ts"][:16] for h in meteo["horas"]]
    futuro = [bool(h.get("prevision")) for h in meteo["horas"]]
    ahora = max(0, (futuro.index(True) if True in futuro else len(futuro)) - 1)
    return horas, futuro, ahora


def preparar(meteo, cargar):
    """Lecturas de la finca alineadas con el clima: (medidas por zona, orígenes por zona, clima con la lluvia medida)."""
    horas, _, ahora = rejilla(meteo)
    if not cargar or not horas:
        return {}, {}, meteo["horas"]
    filas = cargar(_antes(horas[0]), horas[ahora])
    medidas = lect.alinear(filas, horas, ahora)
    origenes = {}
    for f in filas:
        origenes.setdefault(f["zona"], set()).add(f.get("origen") or "csv")
    lluvia = medidas.get("", {}).get("lluvia_mm")
    clima_horas = meteo["horas"]
    if lluvia and any(v is not None for v in lluvia):
        clima_horas = [dict(h, lluvia_mm=lluvia[k], lluvia_medida=True) if k < len(lluvia) and lluvia[k] is not None else h
                       for k, h in enumerate(meteo["horas"])]
    return medidas, origenes, clima_horas


def _antes(ts):
    """Marca de la hora anterior: las lecturas de (H−1, H] de la primera hora empiezan después de ella."""
    return (datetime.fromisoformat(ts) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")


def riego_medido(medidas, area):
    """Riego por hora (mm) donde hay caudalímetro; None donde no (allí lo decide el programa)."""
    litros = (medidas or {}).get("riego_l")
    if not litros or all(v is None for v in litros) or area <= 0:
        return None
    return [v / area if v is not None else None for v in litros]


def humedad_medida(medidas):
    h = (medidas or {}).get("humedad")
    return h if h and any(v is not None for v in h) else None


def _alerta(nivel, tipo, titulo, detalle, cuando=None, accion=None):
    return {"nivel": nivel, "tipo": tipo, "titulo": titulo, "detalle": detalle, "cuando_ts": cuando, "accion": accion}


def _fmt(v, d=1):
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",")


def _flujo(medidas, ahora, desde):
    """Caudal (L/h) de cada hora con lectura: el del caudalímetro instantáneo o, si no hay, los litros de esa hora."""
    caudal = medidas.get("caudal_l_h") or []
    litros = medidas.get("riego_l") or []
    salida = {}
    for k in range(desde, ahora + 1):
        if k < len(caudal) and caudal[k] is not None:
            salida[k] = caudal[k]
        elif k < len(litros) and litros[k] is not None:
            salida[k] = litros[k]
    return salida, bool(caudal and any(v is not None for v in caudal))


def eventos(serie, minimo):
    """Bloques de horas seguidas con valor ≥ `minimo`: [(inicio, fin inclusivo)]."""
    salida, inicio = [], None
    for k, v in enumerate(serie + [None]):
        if v is not None and v >= minimo:
            inicio = k if inicio is None else inicio
        elif inicio is not None:
            salida.append((inicio, k - 1))
            inicio = None
    return salida


def anomalias(nombre, medidas, pasos, horas, ahora, q_l_h, area, escala, u=None):
    """Averías y fallos de sensor de una zona en las últimas horas. Devuelve alertas sin la zona (la añade quien llama)."""
    u = {**UMBRALES, **(u or {})}
    salida = []
    medidas = medidas or {}
    desde = max(0, ahora - int(u["ventana_h"]) + 1)
    abierto = u["residual_pct"] / 100 * q_l_h  # por debajo de este caudal la válvula está cerrada (o casi)
    flujo, instantaneo = _flujo(medidas, ahora, max(0, ahora - int(u["ventana_caudal_h"]) + 1))

    # 1) Caudal al regar frente al esperado (última semana): horas completas de riego, no la primera ni la última de cada riego.
    if q_l_h > 0 and flujo:
        if instantaneo:
            muestras = [(k, v) for k, v in flujo.items() if v > abierto]
        else:
            muestras = [(k, v) for k, v in flujo.items() if v > abierto and (flujo.get(k - 1) or 0) > abierto and (flujo.get(k + 1) or 0) > abierto]
        muestras = muestras[-6:]  # las más recientes: una avería nueva no se diluye con los riegos de antes
        if len(muestras) >= 2:
            medido = statistics.median(v for _, v in muestras)
            ratio = medido / q_l_h
            cuando = horas[muestras[-1][0]]
            texto = (f"Al regar, el caudalímetro marca {_fmt(medido / 1000, 2)} m³/h y la zona debería recibir "
                     f"{_fmt(q_l_h / 1000, 2)} m³/h (el caudal de diseño).")
            if ratio >= 1 + u["fuga_pct"] / 100:
                salida.append(_alerta("critica" if ratio >= 1 + u["fuga_critica_pct"] / 100 else "aviso", "fuga",
                                      f"Posible fuga en {nombre}: entra un {_fmt(100 * (ratio - 1), 0)} % más de agua",
                                      texto + " Busca tuberías rotas, uniones sueltas o goteros arrancados.", cuando, "Revisar la instalación"))
            elif ratio <= 1 - u["atasco_pct"] / 100:
                salida.append(_alerta("critica" if ratio <= 1 - u["atasco_critico_pct"] / 100 else "aviso", "atasco",
                                      f"Goteros atascados o filtro sucio en {nombre}: llega un {_fmt(100 * (1 - ratio), 0)} % menos de agua",
                                      texto + " Limpia el filtro y revisa los goteros; si es cal, un lavado con ácido los recupera.", cuando,
                                      "Limpiar filtro y goteros"))

    # 2) Agua con la válvula cerrada: varias horas seguidas con un caudal pequeño, lejos de cualquier riego.
    if q_l_h > 0 and flujo:
        racha, mejor = [], []
        for k in range(desde, ahora + 1):
            v = flujo.get(k)
            cerca = any((flujo.get(j) or 0) > abierto for j in (k - 1, k, k + 1))
            if v is not None and 0 < v <= abierto and not cerca:
                racha.append(k)
                if len(racha) >= u["residual_horas"]:
                    mejor = list(racha)
            else:
                racha = []
        if mejor:
            media = sum(flujo[k] for k in mejor) / len(mejor)
            salida.append(_alerta("aviso", "agua_valvula_cerrada", f"Sale agua en {nombre} con la válvula cerrada",
                                  f"Desde las {horas[mejor[0]][11:16]} del {horas[mejor[0]][8:10]}/{horas[mejor[0]][5:7]}, "
                                  f"{len(mejor)} h seguidas con unos {_fmt(media, 0)} L/h sin riego. Puede ser una fuga o una "
                                  "electroválvula que no cierra bien.", horas[mejor[0]], "Revisar la electroválvula"))

    # 3) La sonda: si deja de enviar datos, si se queda clavada y si no responde a los riegos.
    hum = medidas.get("humedad") or []
    con_dato = [k for k in range(0, min(len(hum), ahora + 1)) if hum[k] is not None]
    if con_dato:
        ultima = con_dato[-1]
        if ahora - ultima > u["sonda_sin_datos_h"]:
            salida.append(_alerta("aviso", "sonda_sin_datos", f"La sonda de {nombre} no envía datos",
                                  f"La última lectura es de hace {ahora - ultima} h ({horas[ultima][8:10]}/{horas[ultima][5:7]} "
                                  f"{horas[ultima][11:16]}). Mientras tanto el gemelo sigue solo con el modelo. Revisa la batería y la conexión.",
                                  horas[ultima], "Revisar la sonda"))
        ultimas = [hum[k] for k in con_dato if k > ahora - u["sonda_bloqueada_h"] * 1.5]
        if len(ultimas) >= u["sonda_bloqueada_h"] and max(ultimas) - min(ultimas) < 0.05:
            salida.append(_alerta("aviso", "sonda_bloqueada", f"La sonda de {nombre} marca siempre lo mismo",
                                  f"Lleva {len(ultimas)} lecturas seguidas en {_fmt(ultimas[-1])} %. Una sonda que no varía "
                                  "suele estar averiada o fuera del suelo.", horas[ultima], "Revisar la sonda"))
        litros = medidas.get("riego_l") or []
        if litros and pasos:
            resultados = []
            for e, f in reversed(eventos(litros[:ahora + 1], max(1.0, abierto))):
                if len(resultados) >= 3 or e < ahora - 168:
                    break
                antes = next((hum[k] for k in range(e - 1, max(-1, e - 4), -1) if hum[k] is not None), None)
                despues = [hum[k] for k in range(e, min(ahora + 1, f + 4)) if hum[k] is not None]
                if antes is None or not despues or e == 0:
                    continue
                mm = sum(litros[e:f + 1]) / area if area else 0
                esperado = min(mm, pasos[e - 1]["dr"]) * escala.pendiente(-1)
                if esperado < 1.0:
                    continue
                resultados.append((max(despues) - antes, esperado))
            fallos = [r for r in resultados if r[0] < u["respuesta_minima"] * r[1]]
            if len(resultados) >= 2 and len(fallos) >= 2:
                sube = sum(r[0] for r in fallos) / len(fallos)
                esp = sum(r[1] for r in fallos) / len(fallos)
                salida.append(_alerta("aviso", "riego_no_llega", f"El riego no llega a la sonda de {nombre}",
                                      f"En {len(fallos)} de los {len(resultados)} últimos riegos la humedad apenas subió "
                                      f"({_fmt(max(0, sube))} puntos de {_fmt(esp)} esperados). Comprueba que la sonda está junto a un "
                                      "gotero y que los goteros de esa línea no están atascados.", accion="Revisar la sonda"))
    return salida


def resumen(nombre, medidas, origenes, pasos, horas, ahora, q_l_h, area, escala, calibrada=None):
    """Qué sensores tiene la zona, sus últimas lecturas y las averías detectadas."""
    medidas = medidas or {}
    hum = medidas.get("humedad") or []
    con_dato = [k for k, v in enumerate(hum[:ahora + 1]) if v is not None]
    litros = medidas.get("riego_l") or []
    cubierto = [k for k, v in enumerate(litros) if v is not None]
    caudal = medidas.get("caudal_l_h") or []
    n_hum, n_riego = len(con_dato), len(cubierto)
    if not (n_hum or n_riego or any(v is not None for v in caudal)):
        return None
    alertas = anomalias(nombre, medidas, pasos, horas, ahora, q_l_h, area, escala)
    if n_hum >= UMBRALES["calibrar_min_h"] and n_riego and not calibrada:
        alertas.append(_alerta("info", "calibrar", f"Ajusta el modelo de {nombre} con sus lecturas",
                               f"Hay {n_hum} h de sonda y caudalímetro: el gemelo puede ajustar la superficie mojada, el consumo "
                               "del cultivo y el drenaje para parecerse más a tu finca. Pestaña «Sensores».", accion="Ajustar el modelo"))
    ultima = con_dato[-1] if con_dato else None
    return {"humedad_h": n_hum, "riego_h": n_riego, "caudal_h": sum(v is not None for v in caudal),
            "origen": sorted(origenes or []), "kalman": bool(n_hum),
            "ultima_humedad": {"ts": horas[ultima], "valor": hum[ultima], "hace_h": ahora - ultima} if ultima is not None else None,
            "cobertura_riego": [horas[cubierto[0]], horas[cubierto[-1]]] if cubierto else None,
            "caudal_esperado_l_h": round(q_l_h, 1), "calibrada": calibrada, "anomalias": alertas}


def _zonas(proyecto):
    for n in proyecto.get("nodos", []):
        if n.get("tipo") == "zona" and n.get("activa", True) is not False and gemelo.area_riego(n) >= 0.1:
            yield n


def _caudal(n, caudales):
    q = (caudales or {}).get(n["id"]) if isinstance(caudales, dict) else None
    if isinstance(q, (int, float)) and not isinstance(q, bool) and q > 0:
        return float(q)
    return float(n.get("caudal_m3h") or gemelo.ZONA_DEFECTO["caudal_m3h"])


def _meteo(proyecto):
    u = gemelo.ubicacion_finca(proyecto)
    if not u:
        raise ValueError("Indica la ubicación de la finca para usar su clima real")
    return clima.prevision(u["lat"], u["lon"], 14, 7)


def simulados(proyecto, caudales=None, dias=10):
    """Lecturas de prueba de los últimos `dias`: sonda de humedad y caudalímetro por zona y pluviómetro.

    El «campo» simulado no es igual al modelo por defecto, para que el ajuste tenga algo que encontrar:
    el cultivo consume un 15 % menos, el suelo drena más despacio (τ = 12 h), el agua moja un 25 % menos de
    superficie y la sonda marca 1 punto de más. Además lleva dos averías: goteros atascados (72 % del
    caudal en los 6 últimos días) en una zona y agua con la válvula cerrada la última noche en otra. El programador
    del campo riega cuando el suelo pierde unos 4 mm: riegos cortos y casi diarios, como el goteo real.
    """
    meteo = _meteo(proyecto)
    horas, _, ahora = rejilla(meteo)
    zonas = list(_zonas(proyecto))
    if not zonas:
        raise ValueError("La finca no tiene zonas de cultivo con superficie")
    rng = random.Random(zlib.crc32(str(proyecto.get("id") or proyecto.get("nombre")).encode()))
    inicio = max(0, ahora - 24 * dias + 1)
    clima_real = [dict(h, lluvia_mm=(h.get("lluvia_mm") or 0.0) * 1.1) for h in meteo["horas"]]
    atasco = zonas[1] if len(zonas) > 1 else zonas[0]
    fuga = zonas[0] if len(zonas) > 1 else None
    # La última noche, de 1 a 5 h (las cuatro horas anteriores a las 5 más recientes).
    cinco = next((k for k in range(ahora, -1, -1) if horas[k][11:13] == "05"), None)
    noche = set(range(cinco - 4, cinco)) if cinco is not None and cinco >= 4 else set()
    filas, averias = [], []
    for n in zonas:
        _, p = gemelo.parametros_zona(n, horas)
        area, q = gemelo.area_riego(n), _caudal(n, caudales)
        real = dict(p, factor_et0=p["factor_et0"] * 0.85, tau_drenaje_h=12.0, sincronizacion="nunca", sesgo_sonda=0.0)
        area_real = area * 0.75
        raw = real["p"] * bh.capacidad(real)[0]
        umbral = max(0.05, min(0.4, 4.0 / raw)) if raw > 0 else 0.4
        factor_q = [0.72 if n is atasco and k > ahora - 144 else 1.0 for k in range(len(horas))]
        r = bh.simular(horas, clima_real, None, None, None, real,
                       programa={"mm_h": [q * 1000 * f / area_real for f in factor_q], "ventana": gemelo.VENTANA_RIEGO, "umbral": umbral})
        for k in range(inicio, ahora + 1):
            x = r["pasos"][k]
            filas.append({"zona": n["id"], "tipo": "humedad", "ts": horas[k], "valor": round(x["sim"] + 1.0 + rng.gauss(0, 0.25), 1)})
            litros = x["riego"] * area_real * (1 + rng.gauss(0, 0.02)) if x["riego"] > 0 else 0.0
            if n is fuga and k in noche:
                litros += 18 + 4 * rng.random()
            filas.append({"zona": n["id"], "tipo": "riego_l", "ts": horas[k], "valor": round(max(0.0, litros), 1)})
            # Caudalímetro con lectura instantánea (media de la hora mientras pasa agua), como los contadores con emisor.
            caudal = q * 1000 * factor_q[k] * (1 + rng.gauss(0, 0.01)) if x["riego"] > 0 else (litros if n is fuga and k in noche else 0.0)
            filas.append({"zona": n["id"], "tipo": "caudal_l_h", "ts": horas[k], "valor": round(max(0.0, caudal), 1)})
        if n is atasco:
            averias.append({"zona_id": n["id"], "zona": n.get("nombre", n["id"]), "tipo": "atasco",
                            "detalle": "goteros atascados: llega el 72 % del caudal en los 6 últimos días"})
        if n is fuga and noche:
            averias.append({"zona_id": n["id"], "zona": n.get("nombre", n["id"]), "tipo": "agua_valvula_cerrada",
                            "detalle": "fuga o electroválvula que no cierra: unos 20 L/h con la válvula cerrada de 1 a 5 h la última noche"})
    for k in range(inicio, ahora + 1):
        filas.append({"zona": "", "tipo": "lluvia_mm", "ts": horas[k], "valor": round(clima_real[k]["lluvia_mm"], 2)})
    return filas, {"desde": horas[inicio], "hasta": horas[ahora], "zonas": len(zonas), "averias": averias,
                   "campo": "El cultivo consume un 15 % menos que el modelo por defecto, el suelo drena más despacio, el agua moja "
                            "un 25 % menos de superficie y la sonda marca 1 punto de más."}


def _rmse(pasos, desde, hasta, sesgo=0.0):
    r = [(x["med"] - sesgo) - x["sim"] for x in pasos[desde:hasta] if x["med"] is not None]
    return math.sqrt(sum(v * v for v in r) / len(r)) if r else None, (sum(r) / len(r) if r else 0.0)


def calibrar(proyecto, cargar, caudales=None):
    """Ajuste del modelo de cada zona con sus lecturas: superficie mojada, factor de ET0, drenaje τ y sesgo de la sonda.

    Con las horas que tienen sonda: los primeros 2/3 sirven para ajustar y el último tercio para validar. Se propone
    el ajuste si el error en la validación baja al menos un `mejora_min_pct` %.
    """
    meteo = _meteo(proyecto)
    horas, _, ahora = rejilla(meteo)
    medidas, _, clima_horas = preparar(meteo, cargar)
    salida = []
    for n in _zonas(proyecto):
        nombre = n.get("nombre", n["id"])
        m = medidas.get(n["id"], {})
        hum = humedad_medida(m)
        con_dato = [k for k, v in enumerate(hum or []) if v is not None]
        base = {"zona_id": n["id"], "zona": nombre, "horas": len(con_dato), "aplicable": False}
        if len(con_dato) < UMBRALES["calibrar_min_h"]:
            salida.append({**base, "motivo": f"Hacen falta al menos {UMBRALES['calibrar_min_h']} h con lectura de la sonda (hay {len(con_dato)})."})
            continue
        litros = m.get("riego_l")
        if not litros or all(v is None for v in litros):
            salida.append({**base, "motivo": "Hace falta también el agua aplicada (caudalímetro) para ajustar el modelo."})
            continue
        i0, i1 = con_dato[0], con_dato[-1] + 1
        tramo = horas[i0:i1]
        hum_t = hum[i0:i1]
        litros_t = litros[i0:i1]
        corte = con_dato[(2 * len(con_dato)) // 3] - i0
        _, p0 = gemelo.parametros_zona(n, horas)
        agr = n.get("agronomia") or {}
        area0 = gemelo.area_riego(n)
        q = _caudal(n, caudales)

        def correr(p, area):
            mm_h = q * 1000 / area
            riego = [v / area if v is not None else None for v in litros_t]
            return bh.simular(tramo, clima_horas, riego, hum_t, None, p,
                              programa={"mm_h": mm_h, "ventana": gemelo.VENTANA_RIEGO, "umbral": 1.0})["pasos"]

        libre = dict(p0, sincronizacion="nunca")
        antes = correr(libre, area0)
        rmse_antes, _ = _rmse(antes, corte, len(tramo))
        # 1) Punto de partida de la superficie mojada: la subida de la sonda en cada riego (bh.estimar_area).
        estimada, eventos_area = bh.estimar_area(tramo, [v or 0.0 for v in litros_t], hum_t, bh.escala_volumetrica(p0["suelo"]),
                                                 libre, hasta=corte)
        centro = min(area0 * 2, max(area0 / 2, estimada)) if estimada else area0

        def error(f, tau, area, sesgo):
            """Error en la parte de ajuste y el sesgo que queda: el candidato fija el estado inicial (primera lectura
            corregida) y el resto medio se suma al sesgo."""
            pasos = correr(dict(libre, factor_et0=f, tau_drenaje_h=tau, sesgo_sonda=round(sesgo, 2)), area)
            _, resto = _rmse(pasos, 0, corte)
            err, _ = _rmse(pasos, 0, corte, resto)
            return (err if err is not None else math.inf), sesgo + resto

        primero = lambda m: m[0]
        s0, tau_actual = p0["sesgo_sonda"], p0["tau_drenaje_h"]
        # 2) Superficie, factor de ET0 y sesgo de la sonda a la vez: están ligados (menos superficie se parece a más
        #    consumo; una sonda que marca de más arranca el suelo demasiado húmedo).
        err, sesgo, f, tau, area = min(((*error(f, tau_actual, centro * a, s0 + ds), f, tau_actual, centro * a)
                                        for f in FACTORES_ET0 for a in AREAS for ds in (-2, -1, 0, 1, 2)), key=primero)
        # 3) τ solo cambia si las lecturas lo distinguen: hace falta que el suelo pase de capacidad de campo y drene.
        con_tau = min(((*error(f, t, area, sesgo), f, t, area) for t in TAUS_H), key=primero)
        tau_distinguible = con_tau[0] < 0.97 * err
        if tau_distinguible:
            err, sesgo, f, tau, area = con_tau
        # 4) Afinado alrededor del mejor punto.
        finos = [(*error(ff, tau, aa, sesgo), ff, tau, aa) for ff in (f - 0.05, f, f + 0.05) for aa in (area * 0.93, area, area * 1.07)
                 if 0.2 <= ff <= 1.5]
        err, sesgo, f, tau, area = min([(err, sesgo, f, tau, area)] + finos, key=primero)
        f, tau, area = round(f, 2), round(tau, 1), round(area, 1)
        # 5) Sesgo de la sonda: se afina con el estado inicial ya corregido.
        for _ in range(2):
            pasos = correr(dict(libre, factor_et0=f, tau_drenaje_h=tau, sesgo_sonda=round(sesgo, 2)), area)
            _, resto = _rmse(pasos, 0, corte)
            sesgo = max(-20.0, min(20.0, sesgo + resto))
        sesgo = round(sesgo, 2)
        despues = correr(dict(libre, factor_et0=f, tau_drenaje_h=tau, sesgo_sonda=sesgo), area)
        rmse_despues, _ = _rmse(despues, corte, len(tramo))
        mejora = 100 * (rmse_antes - rmse_despues) / rmse_antes if rmse_antes else 0.0
        aplicable = mejora >= UMBRALES["mejora_min_pct"]
        salida.append({**base, "aplicable": aplicable, "eventos_area": eventos_area,
                       "periodo": [tramo[0], tramo[-1]], "validacion_desde": tramo[corte],
                       "antes": {"superficie_mojada_m2": round(area0, 1), "factor_et0": p0["factor_et0"], "tau_drenaje_h": p0["tau_drenaje_h"],
                                 "sesgo_sonda": p0["sesgo_sonda"], "rmse": round(rmse_antes, 2)},
                       "despues": {"superficie_mojada_m2": round(area, 1), "factor_et0": f, "tau_drenaje_h": tau,
                                   "sesgo_sonda": sesgo, "rmse": round(rmse_despues, 2)},
                       "mejora_pct": round(mejora, 1), "ya_calibrada": agr.get("calibrada"), "tau_distinguible": tau_distinguible,
                       "motivo": None if aplicable else "El modelo actual ya se parece a las lecturas: el ajuste apenas mejora."})
    if not salida:
        raise ValueError("La finca no tiene zonas de cultivo con superficie")
    return {"zonas": salida, "ahora": horas[ahora]}
