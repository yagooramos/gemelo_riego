"""Comparar estrategias de riego en la finca: hidráulica EPANET, suelo FAO-56 con clima real y control por zonas.

Cada zona toma su cultivo, su suelo y su profundidad radicular (FAO-56) y la finca, el clima horario
de Open-Meteo. Con ellos se calculan el agua útil (TAW), el umbral de riego (RAW), el consumo
ETc = (Ks·Kcb + Ke)·ET0 de cada minuto, la lluvia y el estado del suelo al empezar. El caudal, la
presión y la energía por m³ salen de EPANET según el agua que queda en el depósito.

Se comparan dos estrategias con el mismo depósito y las mismas condiciones iniciales:
- «horario»: un temporizador. Riega cada zona unos minutos de cada hora, sin mirar el sensor; el agua
  que no cabe en el suelo se pierde por drenaje.
- «inteligente» (por humedad): riega una zona cuando su sensor baja del umbral y para al acercarse a
  capacidad de campo. Sin señal del sensor no empieza ningún riego.
"""
from bisect import bisect_left
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import math
import random
import uuid

import balance_hidrico as bh
import clima
from finca import numero, validar_proyecto
from gemelo import area_riego, simular_zona, ubicacion_finca
from hidraulica import calcular_red
from configuracion import ENSAYO_DEFECTO, LIMITES, VERSION

MAX_ZONAS = LIMITES["zonas_ensayo"]
U2_KMH = 2 / 0.748 * 3.6  # viento a 10 m equivalente a u2 = 2 m/s (valor por defecto de FAO-56)


def clima_manual(et0_dia, dia, dias_pasados=14, dias_futuros=2):
    """Clima de respaldo sin ubicación ni red: ET0 diaria repartida con un perfil solar de 6 a 20 h, sin lluvia."""
    t0 = datetime.combine(dia - timedelta(days=dias_pasados), datetime.min.time())
    horas = []
    for i in range(24 * (dias_pasados + dias_futuros + 1)):
        t = t0 + timedelta(hours=i)
        sol = math.sin(math.pi * (t.hour + .5 - 6) / 14) if 6 <= t.hour < 20 else 0.0
        horas.append({"ts": t.strftime("%Y-%m-%dT%H:%M"), "et0_mm": et0_dia * math.pi / 28 * sol, "lluvia_mm": 0.0,
                      "hr_pct": 45.0, "viento_kmh": U2_KMH, "temp_c": None, "prevision": t.date() > dia})
    return {"horas": horas, "origen": "manual", "atribucion": None}


def precalentar_clima(proyecto):
    """Descarga (o lee de la caché) el clima de la finca antes de ocupar el turno de cálculo. Nunca falla."""
    try:
        u = ubicacion_finca(proyecto)
        if u:
            clima.prevision(float(u["lat"]), float(u["lon"]), 14, 7)
    except Exception:
        pass


def _clima(p, cfg):
    """Clima horario de la finca (Open-Meteo) o, si no hay ubicación o red, la ET0 de referencia indicada."""
    u = ubicacion_finca(p)
    if u:
        try:
            meteo = clima.prevision(u["lat"], u["lon"], 14, 7)
            pasadas = [h for h in meteo["horas"] if not h.get("prevision")]
            hoy = date.fromisoformat((pasadas[-1] if pasadas else meteo["horas"][0])["ts"][:10])
            meteo["ubicacion"] = u
            nota = (f"Sin conexión: se usa la previsión guardada hace {meteo['copia_guardada']:g} h."
                    if meteo.get("copia_guardada") is not None else None)
            return meteo, hoy, nota
        except (clima.ClimaNoDisponible, OSError, ValueError, KeyError):
            nota = f"Open-Meteo no está disponible: se usa una ET0 de referencia de {cfg['et0_mm_dia']:g} mm/día, sin lluvia."
    else:
        nota = (f"La finca no tiene ubicación: se usa una ET0 de referencia de {cfg['et0_mm_dia']:g} mm/día, sin lluvia. "
                "Indica la ubicación arriba, en este mismo paso, para usar su clima real.")
    hoy = date.today()
    meteo = clima_manual(cfg["et0_mm_dia"], hoy)
    meteo["ubicacion"] = u
    return meteo, hoy, nota


def _curva_hidraulica(one, bomba_id, minutos):
    """Caudal, presión y energía específica de la zona según el volumen del depósito (vaciado continuo con EPANET)."""
    one = deepcopy(one)
    one["escenario"]["minutos"] = min(minutos, LIMITES["minutos"])
    r = calcular_red(one, bomba_id)["principal"]
    puntos = {}
    for fila in r["historial"]:
        q = fila["caudal_m3h"]
        if not fila["bomba_activa"] or q <= 1e-9:
            continue
        zona = next(iter(fila["zonas"].values()))
        puntos[round(fila["deposito_m3"], 6)] = (zona["caudal_m3h"], fila["potencia_electrica_kw"] / q, zona["presion_bar"])
    vols = sorted(puntos)
    return [[v, *puntos[v]] for v in vols]


def interpolar(curva, volumen):
    """Valores (caudal m³/h, kWh/m³, presión bar) de la curva para un volumen de depósito."""
    if not curva:
        return 0.0, 0.0, 0.0
    vols = [c[0] for c in curva]
    if volumen <= vols[0]:
        return tuple(curva[0][1:])
    if volumen >= vols[-1]:
        return tuple(curva[-1][1:])
    j = bisect_left(vols, volumen)
    a, b = curva[j - 1], curva[j]
    f = (volumen - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
    return tuple(x + f * (y - x) for x, y in zip(a[1:], b[1:]))


def _suelo_sector(z, meteo, hoy, cfg):
    """Agua útil, umbrales y clima por hora de la zona a partir del balance FAO-56 de los días anteriores."""
    horas = [h["ts"][:16] for h in meteo["horas"]]
    inicio = f"{hoy.isoformat()}T{cfg['hora_inicio']:02d}:00"
    if inicio not in horas:
        raise ValueError("El clima disponible no cubre la hora de inicio del ensayo")
    i0 = horas.index(inicio)
    n_horas = math.ceil(cfg["minutos"] / 60) + 1
    if i0 + n_horas > len(horas):
        raise ValueError("El clima disponible no cubre toda la duración del ensayo")
    cultivo, par, area, _, r = simular_zona(z, horas, meteo["horas"])
    pasos = r["pasos"]
    s = bh.SUELOS[par["suelo"]]
    taw = r["suelo"]["taw_mm"]
    raw = pasos[i0]["raw"]
    wp, fc = 100 * s["wp"], 100 * s["fc"]
    theta = lambda dr: fc - (fc - wp) * dr / taw
    if cfg["estado_inicial"] == "balance":
        dr0 = pasos[i0 - 1]["dr"] if i0 else 0.0
    else:
        dr0 = min(taw, raw * 1.02)
    return {"cultivo": cultivo, "cultivo_nombre": bh.CULTIVOS[cultivo]["nombre"], "suelo": par["suelo"],
            "suelo_nombre": s["nombre"], "zr_m": par["zr"], "p": round(raw / taw, 3), "taw_mm": taw, "raw_mm": raw,
            "theta_wp": wp, "theta_fc": fc, "umbral_pct": theta(raw), "objetivo_pct": theta(0.05 * taw),
            "critico_pct": theta(raw + 0.5 * (taw - raw)), "dr_inicial_mm": round(dr0, 3), "area_riego_m2": area,
            "capacidad_m3": area * taw / 1000, "pp_por_m3": (fc - wp) / (area * taw / 1000),
            "clima": [{"ts": pasos[i]["ts"], "et0_mm": pasos[i]["et0"], "lluvia_mm": pasos[i]["lluvia"], "kcb": pasos[i]["kcb"],
                       "ke": pasos[i]["ke"]} for i in range(i0, i0 + n_horas)]}


def preparar(proyecto, bomba_id, opciones=None):
    raw = {} if opciones is None else opciones
    if not isinstance(raw, dict) or set(raw) - ENSAYO_DEFECTO.keys():
        raise ValueError("Opciones del ensayo no válidas")
    elegidas = raw.get("zonas") or []
    if not isinstance(elegidas, list) or not all(isinstance(i, str) for i in elegidas) or len(set(elegidas)) != len(elegidas):
        raise ValueError("Zonas del ensayo no válidas")
    if elegidas and isinstance(proyecto, dict) and isinstance(proyecto.get("nodos"), list):
        # Solo se ensayan las zonas elegidas: las demás no intervienen ni se validan como activas.
        proyecto = deepcopy(proyecto)
        for n in proyecto["nodos"]:
            if isinstance(n, dict) and n.get("tipo") == "zona":
                n["activa"] = n.get("id") in elegidas
    p = validar_proyecto(proyecto, hidraulica=True)
    todas = {n["id"]: n for n in p["nodos"] if n["tipo"] == "zona"}
    if any(i not in todas for i in elegidas):
        raise ValueError("Zonas del ensayo no válidas")
    zones = [todas[str(i)] for i in elegidas] if elegidas else [n for n in todas.values() if n.get("activa", True)]
    bounds = {"minutos": (1, LIMITES["minutos_ensayo"]), "hora_inicio": (0, 23), "et0_mm_dia": (0, 15), "minutos_turno": (1, 60),
              "ruido_pp": (0, 2), "semilla": (0, 1000000),
              "corte_inicio_min": (0, LIMITES["minutos_ensayo"]), "corte_duracion_min": (0, LIMITES["minutos_ensayo"])}
    cfg = {k: numero(raw.get(k, v), k, *bounds[k]) for k, v in ENSAYO_DEFECTO.items() if k in bounds}
    cfg["estado_inicial"] = raw.get("estado_inicial", ENSAYO_DEFECTO["estado_inicial"])
    cfg["zonas"] = [z["id"] for z in zones]
    if cfg["estado_inicial"] not in ("balance", "umbral"):
        raise ValueError("El estado inicial debe ser «balance» o «umbral»")
    for key in ("minutos", "semilla", "corte_inicio_min", "corte_duracion_min", "hora_inicio", "minutos_turno"):
        if cfg[key] != int(cfg[key]):
            raise ValueError("La duración, la hora de inicio, los minutos por turno, la semilla y los minutos del fallo deben ser enteros")
        cfg[key] = int(cfg[key])
    if not zones:
        raise ValueError("La finca no tiene zonas de cultivo para el ensayo.")
    maximo = min(MAX_ZONAS, 60 // cfg["minutos_turno"])
    if len(zones) > maximo:
        raise ValueError(f"Con turnos de {cfg['minutos_turno']} min caben hasta {maximo} zonas en cada hora "
                         f"(el ensayo admite hasta {MAX_ZONAS}). Elige menos zonas o acorta el turno.")
    inicio, duracion = cfg["corte_inicio_min"], cfg["corte_duracion_min"]
    if duracion and (inicio < 1 or inicio + duracion - 1 > cfg["minutos"]):
        raise ValueError("El fallo del sensor debe empezar a partir del minuto 1 y quedar dentro del ensayo")
    for z in zones:
        if area_riego(z) < .2:
            raise ValueError("Dibuja un polígono con superficie para " + str(z.get("nombre", z["id"])))
    meteo, hoy, nota = _clima(p, cfg)
    cfg["clima"] = {"origen": meteo["origen"], "atribucion": meteo.get("atribucion"), "ubicacion": meteo.get("ubicacion"), "nota": nota,
                    "inicio_local": f"{hoy.isoformat()}T{cfg['hora_inicio']:02d}:00"}
    sectors = []
    for z in zones:
        one = deepcopy(p)
        for n in one["nodos"]:
            if n["tipo"] == "zona":
                n["activa"] = n["id"] == z["id"]
        one["escenario"]["minutos"] = 1
        r = calcular_red(one, bomba_id)["principal"]
        row = next(v for v in r["zonas"] if v["id"] == z["id"])
        curva = _curva_hidraulica(one, bomba_id, cfg["minutos"])
        motivo = None
        if not r["hidraulica_correcta"]:
            if row["presion_min_bar"] < row["requerida_bar"] - .005:
                motivo = f"Presión insuficiente ({row['presion_min_bar']:.2f} de {row['requerida_bar']:g} bar)"
            elif row["presion_max_bar"] > row["max_admitida_bar"] + .005:
                motivo = f"Presión excesiva ({row['presion_max_bar']:.2f} de máximo {row['max_admitida_bar']:g} bar)"
            else:
                motivo = (r["advertencias"] or ["La red no cumple el escenario"])[0]
        sector = {"id": z["id"], "nombre": str(z.get("nombre", z["id"])), "superficie_m2": z["superficie_m2"],
                  "caudal_m3h": row["caudal_inicial_m3h"], "caudal_final_m3h": curva[0][1] if curva else row["caudal_inicial_m3h"],
                  "energia_kwh_m3": r["consumo_especifico_kwh_m3"] or 0,
                  "presion_bar": row["presion_min_bar"], "presion_final_bar": curva[0][3] if curva else row["presion_min_bar"],
                  "presion_requerida_bar": row["requerida_bar"], "curva": curva, "habilitado": bool(r["hidraulica_correcta"]),
                  "motivo_bloqueo": motivo, "advertencias": r["advertencias"]}
        sector.update(_suelo_sector(z, meteo, hoy, cfg))
        sectors.append(sector)
    return p, cfg, sectors


def perdida_m3(s, minuto, humedad_pct):
    """ETc del minuto (FAO-56): (Ks·Kcb + Ke)·ET0, con Ks según el agotamiento que indica la humedad."""
    c = s["clima"][min(len(s["clima"]) - 1, minuto // 60)]
    dr = max(0.0, (s["theta_fc"] - humedad_pct) / (s["theta_fc"] - s["theta_wp"]) * s["taw_mm"])
    k = bh.ks(dr, s["taw_mm"], s["raw_mm"])
    return s["area_riego_m2"] / 1000 * (k * c["kcb"] + c["ke"]) * c["et0_mm"] / 60


def lluvia_m3(s, minuto):
    c = s["clima"][min(len(s["clima"]) - 1, minuto // 60)]
    return s["area_riego_m2"] / 1000 * c["lluvia_mm"] / 60


class Planta:
    """Estado físico simulado (depósito y suelo), separado de lo que observa el controlador."""
    def __init__(self, p, cfg, sectors):
        self.sectors = sectors; self.cfg = cfg
        self.water = float(p["escenario"]["agua_m3"]); self.initial = self.water
        self.floor = max(float(p["escenario"]["reserva_m3"]), self.water - float(p["escenario"]["presupuesto_m3"]))
        self.soil = {s["id"]: s["capacidad_m3"] * (1 - s["dr_inicial_mm"] / s["taw_mm"]) for s in sectors}
        self.initial_soil = sum(self.soil.values()); self.used = 0.; self.loss = 0.; self.rain = 0.; self.drain = 0.; self.energy = 0.

    def hidraulica(self, s):
        """Caudal (m³/h), energía (kWh/m³) y presión (bar) de la zona con el nivel actual del depósito."""
        return interpolar(s["curva"], self.water) if s["curva"] else (s["caudal_m3h"], s["energia_kwh_m3"], s["presion_bar"])

    def avanzar(self, minuto, ident, requested):
        available = max(0, self.water - self.floor)
        delivered = min(max(0, requested), available) if ident else 0.
        energia = next((self.hidraulica(s)[1] for s in self.sectors if s["id"] == ident), 0.)
        self.water -= delivered; self.used += delivered; self.energy += delivered * energia
        for s in self.sectors:
            key = s["id"]; before = self.soil[key]
            received = delivered if key == ident else 0.
            rain = lluvia_m3(s, minuto); total = before + received + rain
            lost = min(total, perdida_m3(s, minuto, self.humedad(s)))
            total -= lost
            # Lo que no cabe por encima de capacidad de campo drena bajo las raíces.
            drained = max(0., total - s["capacidad_m3"]); total -= drained
            self.loss += lost; self.rain += rain; self.drain += drained; self.soil[key] = total
        return delivered

    def humedad(self, s):
        return s["theta_wp"] + (s["theta_fc"] - s["theta_wp"]) * self.soil[s["id"]] / s["capacidad_m3"]


def llenado(s, h):
    return (h - s["theta_wp"]) / (s["theta_fc"] - s["theta_wp"])


class Control:
    def __init__(self, cfg, sectors, modo):
        self.cfg = cfg; self.sectors = sectors; self.modo = modo
        self.requests = {s["id"]: False for s in sectors}; self.last = {s["id"]: -1000 for s in sectors}

    def decidir(self, minute, observations, plant):
        if self.modo == "horario":
            return self._horario(minute, plant)
        if any(v is None for v in observations.values()):
            return None, "Sin señal del sensor: no se inicia ningún riego"
        candidates = []; baja = False
        for s in self.sectors:
            key = s["id"]; h = observations[key]
            if h >= s["objetivo_pct"]:
                self.requests[key] = False
            elif h < s["umbral_pct"]:
                self.requests[key] = True
            if not s["habilitado"]:
                continue
            quiere = self.requests[key] and minute - self.last[key] >= 6
            if quiere and plant.hidraulica(s)[2] < s["presion_requerida_bar"] - .005:
                baja = True; continue
            if quiere:
                candidates.append(s)
        if not candidates:
            return None, ("Presión insuficiente con el nivel actual del depósito" if baja else "Espera: ninguna zona por debajo de su umbral")
        critico = lambda s: observations[s["id"]] < s["critico_pct"]
        chosen = min(candidates, key=lambda s: (not critico(s), self.last[s["id"]] if critico(s) else llenado(s, observations[s["id"]]), self.last[s["id"]]))
        self.last[chosen["id"]] = minute
        return chosen, "Riego por humedad: " + chosen["nombre"] + " bajo su umbral"

    def _horario(self, minute, plant):
        """Temporizador: cada zona riega `minutos_turno` minutos de cada hora, en turnos que no se solapan."""
        turno = self.cfg["minutos_turno"]
        index = minute % 60 // turno
        if index >= len(self.sectors):
            return None, "Temporizador: fuera de turno"
        s = self.sectors[index]
        if not s["habilitado"]:
            return None, f"Temporizador: {s['nombre']} no puede regar ({s.get('motivo_bloqueo') or 'límites hidráulicos'})"
        if plant.hidraulica(s)[2] < s["presion_requerida_bar"] - .005:
            return None, "Presión insuficiente con el nivel actual del depósito"
        self.last[s["id"]] = minute
        return s, "Temporizador: turno de " + s["nombre"]


class MotorEnsayo:
    def __init__(self, p, cfg, sectors):
        self.proyecto = p; self.cfg = cfg; self.sectors = sectors; self.minute = 0
        self.id = str(uuid.uuid4())
        self.start = datetime.fromisoformat(cfg["clima"]["inicio_local"])
        self.modes = {}
        for mode in ("inteligente", "horario"):
            plant = Planta(p, cfg, sectors)
            # La misma secuencia de errores de observación en ambas estrategias.
            self.modes[mode] = {"plant": plant, "control": Control(cfg, sectors, mode), "rng": random.Random(cfg["semilla"]),
                                "history": [], "errors": [], "inrange": 0, "critical": 0}
            self._record(mode, 0, None, 0, "Estado inicial")

    def con_senal(self):
        start = self.cfg.get("corte_inicio_min", 0)
        return not start <= self.minute < start + self.cfg.get("corte_duracion_min", 0)

    def _observations(self, data):
        return {s["id"]: max(0, min(100, data["plant"].humedad(s) + data["rng"].gauss(0, self.cfg["ruido_pp"]))) if self.con_senal() else None
                for s in self.sectors}

    def _record(self, mode, minute, chosen, delivered, reason, observations=None, predictions=None):
        d = self.modes[mode]; plant = d["plant"]; obs = observations if observations is not None else self._observations(d)
        clima_min = self.sectors[0]["clima"][min(len(self.sectors[0]["clima"]) - 1, minute // 60)]
        row = {"minuto": minute, "ts": (self.start + timedelta(minutes=minute)).isoformat(timespec="minutes"), "deposito_m3": plant.water,
               "agua_acumulada_m3": plant.used, "energia_kwh": plant.energy, "riego_m3": delivered,
               "caudal_m3h": plant.hidraulica(chosen)[0] if chosen and delivered > 0 else 0.,
               "et0_mm_h": clima_min["et0_mm"], "lluvia_mm_h": clima_min["lluvia_mm"],
               "zona_activa": chosen["id"] if chosen and delivered > 0 else None, "motivo": reason, "calidad": 0 if self.con_senal() else 1,
               "zonas": {s["id"]: {"humedad_pct": obs[s["id"]], "referencia_pct": plant.humedad(s),
                                   "prediccion_pct": (predictions or {}).get(s["id"])} for s in self.sectors}}
        d["history"].append(row)
        if minute:
            for s in self.sectors:
                h = plant.humedad(s); d["inrange"] += s["umbral_pct"] <= h <= s["theta_fc"] + 1e-9; d["critical"] += h < s["critico_pct"]
        return row

    def step(self):
        if self.minute >= self.cfg["minutos"]:
            return False
        self.minute += 1
        for mode, d in self.modes.items():
            # El controlador lee el sensor en este minuto: durante un fallo no recibe nada.
            plant = d["plant"]; previous = d["history"][-1]["zonas"]; senal = self.con_senal()
            observed = {k: v["humedad_pct"] if senal else None for k, v in previous.items()}
            chosen, reason = d["control"].decidir(self.minute - 1, observed, plant)
            requested = 0.
            if chosen:
                if mode == "horario":
                    requested = plant.hidraulica(chosen)[0] / 60  # el temporizador abre la válvula todo el minuto
                else:
                    # El controlador por humedad limita el aporte a la capacidad libre y al objetivo según su sensor.
                    free = max(0, chosen["capacidad_m3"] - plant.soil[chosen["id"]])
                    deficit = max(0, (chosen["objetivo_pct"] - observed[chosen["id"]]) / chosen["pp_por_m3"])
                    requested = min(plant.hidraulica(chosen)[0] / 60, free, deficit)
            delivered = plant.avanzar(self.minute - 1, chosen["id"] if chosen else None, requested)
            if chosen and plant.water <= plant.floor + 1e-9 and delivered <= 1e-12:
                reason = "Se ha alcanzado la reserva o el agua máxima: no queda agua para regar"
            now = self._observations(d); predictions = {}
            for s in self.sectors:
                key = s["id"]; before = observed[key]
                if before is None:
                    pred = None
                else:
                    aporte = (delivered if chosen and key == chosen["id"] else 0) + lluvia_m3(s, self.minute - 1) - perdida_m3(s, self.minute - 1, before)
                    pred = max(s["theta_wp"], min(s["theta_fc"], before + aporte * s["pp_por_m3"]))
                predictions[key] = pred
                if pred is not None and now[key] is not None:
                    d["errors"].append(abs(pred - now[key]))
            self._record(mode, self.minute, chosen if delivered > 0 else None, delivered, reason, now, predictions)
        return True

    def result(self):
        modes = {}
        for mode, d in self.modes.items():
            plant = d["plant"]; count = max(1, self.minute * len(self.sectors)); errors = d["errors"]
            modes[mode] = {"historial": deepcopy(d["history"]), "resumen": {
                "agua_m3": plant.used, "energia_kwh": plant.energy, "deposito_final_m3": plant.water,
                "tiempo_en_rango_pct": d["inrange"] / count * 100, "tiempo_critico_pct": d["critical"] / count * 100,
                "etc_m3": plant.loss, "lluvia_m3": plant.rain, "drenaje_m3": plant.drain,
                "error_balance_deposito_m3": plant.initial - plant.water - plant.used,
                "error_balance_suelo_m3": plant.initial_soil + plant.used + plant.rain - plant.loss - plant.drain - sum(plant.soil.values()),
                "mae_observacion_pp": sum(errors) / len(errors) if errors else None,
                "humedades_finales": {s["id"]: plant.humedad(s) for s in self.sectors}}}
        manual = self.cfg["clima"]["origen"] == "manual"
        return {"id": self.id, "version": VERSION, "ensayo": True, "modelo": "fao56", "geometria": deepcopy(self.proyecto), "configuracion": deepcopy(self.cfg),
                "sectores": deepcopy(self.sectors), "modos": modes, "minuto": self.minute, "inicio_reloj_simulado": self.start.isoformat(timespec="minutes"),
                "producido_utc": datetime.now(timezone.utc).isoformat(), "conclusion": conclusion(modes, self.sectors, self.minute),
                "origen": "Caudal y presión de EPANET 2.2 según el nivel del depósito · suelo FAO-56 · " + ("ET0 de referencia" if manual else "clima horario de Open-Meteo"),
                "limitaciones": [f"Hasta {MAX_ZONAS} zonas, regadas de una en una: el temporizador da {self.cfg['minutos_turno']} min de cada hora a cada zona, por orden.",
                                 "El temporizador no mira el sensor: si el suelo ya está lleno, el agua drena bajo las raíces. El control por humedad riega al bajar del umbral (RAW) y para cerca de capacidad de campo, con 6 min de reposo entre riegos de una zona.",
                                 "Caudal, presión y energía por m³ se interpolan de un vaciado continuo calculado con EPANET para cada zona; no se resuelven transitorios.",
                                 "Suelo, umbrales y consumo según FAO-56 (tablas de cultivo y textura), sin calibrar con una sonda de esta finca. El drenaje por encima de capacidad de campo es inmediato (en el paso Gemelo, gradual).",
                                 "La humedad es contenido volumétrico (% vol.) entre punto de marchitez y capacidad de campo; los sensores simulados añaden un ruido opcional.",
                                 "Sin ubicación o sin conexión, la ET0 es un valor de referencia y no hay lluvia." if manual else "ET0 y lluvia horarias de Open-Meteo (observadas hasta la hora actual y previstas después).",
                                 "El depósito no se rellena durante el ensayo; la reserva y el agua máxima del paso Calcular limitan lo que se puede regar."]}


def conclusion(modes, sectors, minutos):
    """Frase que resume la comparación para quien no quiere leer la tabla."""
    h, s = modes["horario"]["resumen"], modes["inteligente"]["resumen"]
    horas = f"{minutos / 60:g} h"
    fmt = lambda v: f"{v:.2f}".replace(".", ",")
    if h["agua_m3"] < 1e-6 and s["agua_m3"] < 1e-6:
        bloqueadas = [x["nombre"] for x in sectors if not x["habilitado"]]
        if bloqueadas:
            return f"Ninguna estrategia ha podido regar en {horas}: revisa la presión de {', '.join(bloqueadas)} en el paso Calcular."
        return f"Ninguna estrategia ha regado en {horas}."
    if s["agua_m3"] < 1e-6:
        return (f"En estas {horas} no hace falta regar: todas las zonas siguen por encima de su umbral, así que el control por humedad no gasta agua. "
                f"El temporizador gasta {fmt(h['agua_m3'])} m³, de los que {fmt(h['drenaje_m3'])} m³ acaban drenando bajo las raíces.")
    ahorro = h["agua_m3"] - s["agua_m3"]
    texto = (f"Por humedad se usan {fmt(s['agua_m3'])} m³ frente a {fmt(h['agua_m3'])} m³ del temporizador "
             + (f"(ahorra {fmt(ahorro)} m³)" if ahorro > 1e-3 else f"(gasta {fmt(-ahorro)} m³ más)" if ahorro < -1e-3 else "(lo mismo)")
             + f", con el {s['tiempo_en_rango_pct']:.0f} % del tiempo en rango frente al {h['tiempo_en_rango_pct']:.0f} %.")
    if s["tiempo_critico_pct"] > h["tiempo_critico_pct"] + 1:
        texto += " Ojo: por humedad hay más tiempo en estado crítico; el caudal no da para recuperar todas las zonas a tiempo."
    elif max(s["tiempo_critico_pct"], h["tiempo_critico_pct"]) > 1:
        texto += " Hay zonas en estado crítico con ambas estrategias: el caudal o el agua disponible no bastan."
    return texto


def ejecutar(proyecto, bomba_id, opciones=None):
    model = MotorEnsayo(*preparar(proyecto, bomba_id, opciones))
    while model.step():
        pass
    return model.result()
